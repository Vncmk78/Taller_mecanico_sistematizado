"""Endpoints de registro, autenticación y usuario actual de MS1."""

from __future__ import annotations

from collections.abc import Iterable

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.orm import Session

from services.ms1_auth.infrastructure.config import settings
from services.ms1_auth.infrastructure.database import get_db
from services.ms1_auth.infrastructure.dependencies import obtener_usuario_actual, requerir_roles
from services.ms1_auth.adapters.outbound.persistence.models.usuario import Usuario
from services.ms1_auth.adapters.inbound.http.schemas.auth import (
    LoginSolicitud,
    RegistroClienteSolicitud,
    RolAsignarSolicitud,
    TokenRespuesta,
    UsuarioRespuesta,
)
from services.ms1_auth.services.autenticacion import (
    ConfiguracionRolesError,
    CorreoRegistradoError,
    CredencialesInvalidasError,
    CuentaBloqueadaError,
    PersistenciaAutenticacionError,
    UsuarioNoEncontradoError,
    UsuarioSinRolesError,
    asignar_rol_restringido,
    autenticar_usuario,
    buscar_usuario_por_id,
    contar_usuarios,
    listar_usuarios,
    registrar_cliente,
    retirar_rol_restringido,
    roles_del_usuario,
)
from shared.auth import NombreRol, PrincipalAutenticado, crear_token_acceso
from shared.errores_auth import error_no_autenticado

router_auth = APIRouter(prefix="/auth", tags=["autenticación y usuarios"])


@router_auth.post(
    "/register",
    response_model=UsuarioRespuesta,
    status_code=status.HTTP_201_CREATED,
)
def registrar(
    body: RegistroClienteSolicitud,
    db: Session = Depends(get_db),
) -> UsuarioRespuesta:
    try:
        usuario = registrar_cliente(
            db,
            correo=str(body.email),
            contrasena=body.password,
            nombre=body.full_name,
        )
        return _serializar_usuario(usuario)
    except CorreoRegistradoError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc
    except (ConfiguracionRolesError, UsuarioSinRolesError) as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(exc),
        ) from exc
    except PersistenciaAutenticacionError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="No fue posible registrar el usuario",
        ) from exc


@router_auth.post(
    "/login",
    response_model=TokenRespuesta,
    responses={
        status.HTTP_401_UNAUTHORIZED: {
            "description": "Credenciales inválidas",
        },
        status.HTTP_403_FORBIDDEN: {
            "description": (
                "La cuenta no tiene roles asignados: credenciales correctas, "
                "pero no puede emitirse un token"
            ),
        },
        status.HTTP_429_TOO_MANY_REQUESTS: {
            "description": (
                "Demasiados intentos fallidos: la cuenta está bloqueada "
                "temporalmente (cabecera `Retry-After`)"
            ),
        },
    },
)
def login(
    body: LoginSolicitud,
    db: Session = Depends(get_db),
) -> TokenRespuesta:
    try:
        usuario = autenticar_usuario(
            db,
            correo=str(body.email),
            contrasena=body.password,
        )
        roles = roles_del_usuario(usuario)
        token = crear_token_acceso(
            usuario.usuario_id,
            roles,
            clave_secreta=settings.JWT_SECRET_KEY.get_secret_value(),
            algoritmo=settings.JWT_ALGORITHM,
            minutos_expiracion=settings.JWT_EXPIRE_MINUTES,
        )
        return TokenRespuesta(
            access_token=token,
            user=_serializar_usuario(usuario),
        )
    except CredencialesInvalidasError as exc:
        raise error_no_autenticado(str(exc)) from exc
    except CuentaBloqueadaError as exc:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=str(exc),
            headers={"Retry-After": str(exc.segundos_restantes)},
        ) from exc
    except UsuarioSinRolesError as exc:
        # Credenciales correctas, pero no puede emitirse un token: el contrato
        # del JWT exige un claim `roles` no vacío. No es un fallo del servidor.
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=str(exc),
        ) from exc
    except ConfiguracionRolesError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(exc),
        ) from exc
    except PersistenciaAutenticacionError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="No fue posible autenticar el usuario",
        ) from exc


@router_auth.get("/me", response_model=UsuarioRespuesta)
def consultar_usuario_actual(
    usuario: Usuario = Depends(obtener_usuario_actual),
) -> UsuarioRespuesta:
    return _serializar_usuario_para_consulta(usuario)


@router_auth.get(
    "/usuarios",
    response_model=list[UsuarioRespuesta],
    summary="Listar todos los usuarios",
    dependencies=[Depends(requerir_roles(NombreRol.ADMINISTRADOR))],
    responses={
        status.HTTP_401_UNAUTHORIZED: {"description": "JWT ausente o inválido"},
        status.HTTP_403_FORBIDDEN: {"description": "Se requiere rol Administrador"},
        status.HTTP_500_INTERNAL_SERVER_ERROR: {
            "description": "No fue posible consultar los usuarios"
        },
    },
)
def consultar_usuarios(
    response: Response,
    limite: int = Query(default=50, ge=1, le=100),
    desde: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> list[UsuarioRespuesta]:
    try:
        response.headers["X-Total-Count"] = str(contar_usuarios(db))
        return [
            _serializar_usuario_para_consulta(usuario)
            for usuario in listar_usuarios(db, limite=limite, desde=desde)
        ]
    except (ConfiguracionRolesError, PersistenciaAutenticacionError) as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="No fue posible consultar los usuarios",
        ) from exc


@router_auth.get(
    "/usuarios/{usuario_id}",
    response_model=UsuarioRespuesta,
    summary="Consultar un usuario por su identificador",
    dependencies=[Depends(requerir_roles(NombreRol.ADMINISTRADOR))],
    responses={
        status.HTTP_401_UNAUTHORIZED: {"description": "JWT ausente o inválido"},
        status.HTTP_403_FORBIDDEN: {"description": "Se requiere rol Administrador"},
        status.HTTP_404_NOT_FOUND: {"description": "El usuario no existe"},
        status.HTTP_500_INTERNAL_SERVER_ERROR: {
            "description": "No fue posible consultar el usuario"
        },
    },
)
def consultar_usuario_por_id(
    usuario_id: int,
    db: Session = Depends(get_db),
) -> UsuarioRespuesta:
    try:
        usuario = buscar_usuario_por_id(db, usuario_id=usuario_id)
        return _serializar_usuario_para_consulta(usuario)
    except UsuarioNoEncontradoError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)
        ) from exc
    except (ConfiguracionRolesError, PersistenciaAutenticacionError) as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="No fue posible consultar el usuario",
        ) from exc


@router_auth.post(
    "/usuarios/{usuario_id}/roles",
    response_model=UsuarioRespuesta,
    summary="Asignar un rol restringido a un usuario",
    responses={
        status.HTTP_401_UNAUTHORIZED: {"description": "JWT ausente o inválido"},
        status.HTTP_403_FORBIDDEN: {"description": "Se requiere rol Administrador"},
        status.HTTP_404_NOT_FOUND: {"description": "El usuario no existe"},
        status.HTTP_500_INTERNAL_SERVER_ERROR: {
            "description": "No fue posible completar la persistencia"
        },
    },
)
def asignar_rol_a_usuario(
    usuario_id: int,
    body: RolAsignarSolicitud,
    db: Session = Depends(get_db),
    principal: PrincipalAutenticado = Depends(
        requerir_roles(NombreRol.ADMINISTRADOR)
    ),
) -> UsuarioRespuesta:
    try:
        usuario = asignar_rol_restringido(
            db,
            usuario_id=usuario_id,
            rol=body.rol,
            administrador_id=principal.usuario_id,
        )
        return _serializar_usuario(usuario)
    except UsuarioNoEncontradoError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)
        ) from exc
    except (
        ConfiguracionRolesError,
        UsuarioSinRolesError,
        PersistenciaAutenticacionError,
    ) as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="No fue posible asignar el rol",
        ) from exc


@router_auth.delete(
    "/usuarios/{usuario_id}/roles/{rol}",
    response_model=UsuarioRespuesta,
    summary="Retirar un rol restringido a un usuario",
    responses={
        status.HTTP_401_UNAUTHORIZED: {"description": "JWT ausente o inválido"},
        status.HTTP_403_FORBIDDEN: {"description": "Se requiere rol Administrador"},
        status.HTTP_404_NOT_FOUND: {"description": "El usuario no existe"},
        status.HTTP_500_INTERNAL_SERVER_ERROR: {
            "description": "No fue posible completar la persistencia"
        },
    },
)
def retirar_rol_de_usuario(
    usuario_id: int,
    rol: NombreRol,
    db: Session = Depends(get_db),
    principal: PrincipalAutenticado = Depends(
        requerir_roles(NombreRol.ADMINISTRADOR)
    ),
) -> UsuarioRespuesta:
    try:
        usuario = retirar_rol_restringido(
            db,
            usuario_id=usuario_id,
            rol=rol,
            administrador_id=principal.usuario_id,
        )
        # La retirada ya está confirmada: si fue la última, la cuenta queda
        # legítimamente con `roles: []` y la respuesta no debe fallar.
        return _serializar_usuario_para_consulta(usuario)
    except UsuarioNoEncontradoError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)
        ) from exc
    except (ConfiguracionRolesError, PersistenciaAutenticacionError) as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="No fue posible retirar el rol",
        ) from exc


def _serializar_usuario(usuario: Usuario) -> UsuarioRespuesta:
    """Serializa una cuenta exigiendo al menos un rol.

    Es la vía de registro, login y asignación de roles: allí una lista vacía
    solo puede venir de una configuración rota, no del estado de la cuenta.
    """
    return _respuesta_usuario(usuario, roles_del_usuario(usuario))


def _serializar_usuario_para_consulta(usuario: Usuario) -> UsuarioRespuesta:
    """Serializa una cuenta sin exigirle asignaciones de rol.

    Es la vía de la consulta administrativa y de `/me`: una cuenta sin roles se
    emite con `roles: []` en lugar de fallar, porque poder consultarla es
    justamente el objetivo de esos endpoints. Un rol desconocido sí sigue siendo
    un error de configuración.
    """
    roles = roles_del_usuario(usuario) if usuario.roles else frozenset()
    return _respuesta_usuario(usuario, roles)


def _respuesta_usuario(usuario: Usuario, roles: Iterable[NombreRol]) -> UsuarioRespuesta:
    return UsuarioRespuesta(
        id=usuario.usuario_id,
        email=usuario.correo,
        full_name=usuario.nombre,
        roles=sorted(roles, key=lambda rol: rol.value),
        is_active=usuario.activo,
    )

