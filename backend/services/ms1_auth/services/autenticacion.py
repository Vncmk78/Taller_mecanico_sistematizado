"""Operaciones de aplicación para registro público y autenticación."""

from __future__ import annotations

from datetime import datetime, timezone

from services.ms1_auth.application.ports.intentos_acceso import PersistenciaAutenticacionError
from services.ms1_auth.adapters.outbound.persistence.intentos_acceso_sql import IntentosAccesoSQL
from services.ms1_auth.application.use_cases.autenticacion.iniciar_sesion import validar_ingreso
from services.ms1_auth.domain.entities.cuenta import CredencialesCuenta
from services.ms1_auth.domain.rules.autenticacion import (
    CredencialesInvalidasError, CuentaBloqueadaError,
)

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session, selectinload

from services.ms1_auth.infrastructure.config import settings
from services.ms1_auth.adapters.outbound.persistence.models.historial_rol import HistorialRol
from services.ms1_auth.adapters.outbound.persistence.models.rol import Rol, UsuarioRol
from services.ms1_auth.adapters.outbound.persistence.models.usuario import Usuario
from services.ms1_auth.adapters.outbound.security.passwords import hash_contrasena, verificar_contrasena
from services.ms1_auth.services.notificaciones import encolar_bienvenida_cliente
from shared.auth import NombreRol


# Hash dummy para normalizar el tiempo de verificación y evitar enumeración
# de usuarios por diferencias de tiempo entre cuentas existentes e inexistentes.
_DUMMY_HASH_VERIFICACION = hash_contrasena("TallerMecanico_Dummy_Timing_9f3e8a2b!")


class CorreoRegistradoError(Exception):
    """El correo ya pertenece a una cuenta."""


class UsuarioNoEncontradoError(Exception):
    """El usuario objetivo no existe en MS1."""


class ConfiguracionRolesError(Exception):
    """Los roles oficiales todavía no están disponibles en la base de MS1."""


class UsuarioSinRolesError(Exception):
    """La cuenta es correcta, pero no tiene ningún rol asignado."""


def registrar_cliente(
    db: Session,
    *,
    correo: str,
    contrasena: str,
    nombre: str,
) -> Usuario:
    """Crea una cuenta pública y le asigna exclusivamente el rol Cliente."""

    correo_normalizado = correo.strip().lower()
    try:
        if db.scalar(select(Usuario.usuario_id).where(Usuario.correo == correo_normalizado)):
            raise CorreoRegistradoError("El correo ya está registrado")

        rol_cliente = db.scalar(
            select(Rol).where(Rol.nombre == NombreRol.CLIENTE.value)
        )
        if rol_cliente is None:
            raise ConfiguracionRolesError("El rol cliente no está configurado")

        usuario = Usuario(
            correo=correo_normalizado,
            nombre=nombre,
            contrasena_hash=hash_contrasena(contrasena),
            activo=True,
        )
        usuario.roles.append(UsuarioRol(rol=rol_cliente))
        db.add(usuario)
        # El alta inicial de `cliente` la hace el sistema: se registra en el
        # historial sin responsable, pero con su fecha y hora.
        db.flush()
        _registrar_cambio_de_rol(
            db,
            usuario_id=usuario.usuario_id,
            rol_id=rol_cliente.rol_id,
            accion="asignado",
            responsable_id=None,
        )
        encolar_bienvenida_cliente(db, usuario_id=usuario.usuario_id)
        db.commit()
        return usuario
    except (CorreoRegistradoError, ConfiguracionRolesError, ValueError):
        db.rollback()
        raise
    except IntegrityError as exc:
        db.rollback()
        raise CorreoRegistradoError("El correo ya está registrado") from exc
    except SQLAlchemyError as exc:
        db.rollback()
        raise PersistenciaAutenticacionError(
            "No fue posible registrar el usuario"
        ) from exc


def autenticar_usuario(db: Session, *, correo: str, contrasena: str) -> Usuario:
    """Valida credenciales sin revelar si el correo existe.

    Si la cuenta acumula `LOGIN_MAX_INTENTOS` fallos consecutivos queda
    bloqueada `LOGIN_BLOQUEO_MINUTOS` minutos: mientras el bloqueo siga
    vigente no se verifica la contraseña y se lanza `CuentaBloqueadaError`.
    Un ingreso correcto reinicia el contador y el bloqueo.

    Para evitar enumeración de usuarios, cuando el correo no existe se
    ejecuta una verificación con hash dummy con el mismo tiempo aproximado,
    se registra el fallo sin usuario y se devuelve el mismo error genérico.
    """

    try:
        usuario = db.scalar(
            _consulta_usuario_completo().where(
                Usuario.correo == correo.strip().lower()
            )
        )
    except SQLAlchemyError as exc:
        raise PersistenciaAutenticacionError(
            "No fue posible consultar el usuario"
        ) from exc

    cuenta = (
        CredencialesCuenta(usuario.activo, usuario.contrasena_hash, usuario.bloqueado_hasta)
        if usuario is not None else None
    )
    validar_ingreso(
        cuenta, contrasena, ahora=_ahora(), verificar=verificar_contrasena,
        hash_alternativo=_DUMMY_HASH_VERIFICACION, intentos=IntentosAccesoSQL(db, usuario),
    )
    assert usuario is not None
    return usuario


def _ahora() -> datetime:
    """Instante actual en UTC, consciente de zona horaria."""

    return datetime.now(timezone.utc)


def buscar_usuario_activo_por_id(db: Session, usuario_id: int) -> Usuario | None:
    """Consulta el usuario actual de MS1 para el endpoint /auth/me."""

    try:
        return db.scalar(
            _consulta_usuario_completo().where(
                Usuario.usuario_id == usuario_id,
                Usuario.activo.is_(True),
            )
        )
    except SQLAlchemyError as exc:
        raise PersistenciaAutenticacionError(
            "No fue posible consultar el usuario"
        ) from exc


def listar_usuarios(
    db: Session,
    *,
    limite: int | None = None,
    desde: int = 0,
) -> list[Usuario]:
    """Consulta las cuentas de MS1, activas y desactivadas, en orden de alta.

    A diferencia de `buscar_usuario_activo_por_id` no filtra por `activo`: el
    administrador necesita ver también las cuentas desactivadas. Los roles
    vienen ya cargados, así que serializar la lista no dispara una consulta
    adicional por cada usuario. Con ``limite`` se devuelve una página desde
    ``desde``; sin él se conserva el listado completo histórico.
    """

    try:
        consulta = _consulta_usuario_completo().order_by(Usuario.usuario_id)
        if limite is not None:
            consulta = consulta.limit(limite).offset(desde)
        return list(db.scalars(consulta))
    except SQLAlchemyError as exc:
        raise PersistenciaAutenticacionError(
            "No fue posible consultar los usuarios"
        ) from exc


def contar_usuarios(db: Session) -> int:
    """Total de cuentas de MS1, activas y desactivadas, para paginar."""

    try:
        return int(db.scalar(select(func.count(Usuario.usuario_id))) or 0)
    except SQLAlchemyError as exc:
        raise PersistenciaAutenticacionError(
            "No fue posible consultar los usuarios"
        ) from exc


def buscar_usuario_por_id(db: Session, *, usuario_id: int) -> Usuario:
    """Consulta una cuenta concreta por su identificador, activa o no."""

    try:
        usuario = db.scalar(
            _consulta_usuario_completo().where(Usuario.usuario_id == usuario_id)
        )
    except SQLAlchemyError as exc:
        raise PersistenciaAutenticacionError(
            "No fue posible consultar el usuario"
        ) from exc

    if usuario is None:
        raise UsuarioNoEncontradoError("El usuario no existe")
    return usuario


def asignar_rol_restringido(
    db: Session,
    *,
    usuario_id: int,
    rol: NombreRol,
    administrador_id: int,
) -> Usuario:
    """Agrega un rol restringido a una cuenta existente. Idempotente.

    Repetir el mismo rol no duplica la asignación: la clave primaria compuesta
    (usuario_id, rol_id) lo impide y aquí se devuelve el estado sin error.
    """

    try:
        usuario = db.scalar(
            _consulta_usuario_completo().where(Usuario.usuario_id == usuario_id)
        )
        if usuario is None:
            raise UsuarioNoEncontradoError("El usuario no existe")

        registro_rol = db.scalar(select(Rol).where(Rol.nombre == rol.value))
        if registro_rol is None:
            raise ConfiguracionRolesError("El rol no está configurado")

        ya_asignado = any(
            asignacion.rol_id == registro_rol.rol_id for asignacion in usuario.roles
        )
        if not ya_asignado:
            usuario.roles.append(
                UsuarioRol(rol=registro_rol, asignado_por_id=administrador_id)
            )
            _registrar_cambio_de_rol(
                db,
                usuario_id=usuario_id,
                rol_id=registro_rol.rol_id,
                accion="asignado",
                responsable_id=administrador_id,
            )
            db.commit()
        return _recargar_usuario(db, usuario_id)
    except (UsuarioNoEncontradoError, ConfiguracionRolesError):
        db.rollback()
        raise
    except SQLAlchemyError as exc:
        db.rollback()
        raise PersistenciaAutenticacionError("No fue posible asignar el rol") from exc


def retirar_rol_restringido(
    db: Session,
    *,
    usuario_id: int,
    rol: NombreRol,
    administrador_id: int,
) -> Usuario:
    """Quita un rol restringido a una cuenta existente. Idempotente."""

    try:
        usuario = db.scalar(
            _consulta_usuario_completo().where(Usuario.usuario_id == usuario_id)
        )
        if usuario is None:
            raise UsuarioNoEncontradoError("El usuario no existe")

        asignacion = next(
            (
                item
                for item in usuario.roles
                if item.rol is not None and item.rol.nombre == rol.value
            ),
            None,
        )
        if asignacion is not None:
            rol_id = asignacion.rol_id
            usuario.roles.remove(asignacion)
            _registrar_cambio_de_rol(
                db,
                usuario_id=usuario_id,
                rol_id=rol_id,
                accion="retirado",
                responsable_id=administrador_id,
            )
            db.commit()
        return _recargar_usuario(db, usuario_id)
    except UsuarioNoEncontradoError:
        db.rollback()
        raise
    except SQLAlchemyError as exc:
        db.rollback()
        raise PersistenciaAutenticacionError("No fue posible retirar el rol") from exc


def roles_del_usuario(usuario: Usuario) -> frozenset[NombreRol]:
    """Obtiene y valida todos los roles ORM asociados a una cuenta.

    Un rol desconocido sigue siendo error de configuración; una cuenta sin
    asignaciones lanza `UsuarioSinRolesError`, que es un estado legítimo que
    produce la propia retirada de roles.
    """

    try:
        roles = frozenset(NombreRol(asignacion.rol.nombre) for asignacion in usuario.roles)
    except ValueError as exc:
        raise ConfiguracionRolesError("El usuario posee un rol desconocido") from exc
    if not roles:
        raise UsuarioSinRolesError("El usuario no posee roles")
    return roles


def _registrar_cambio_de_rol(
    db: Session,
    *,
    usuario_id: int,
    rol_id: int,
    accion: str,
    responsable_id: int | None,
) -> None:
    """Añade una fila al historial de roles.

    No confirma: la fila se persiste junto con el cambio de `usuario_rol` en la
    misma transacción, de modo que historia y estado vigente nunca divergen.
    """

    db.add(
        HistorialRol(
            usuario_id=usuario_id,
            rol_id=rol_id,
            accion=accion,
            responsable_id=responsable_id,
        )
    )


def _recargar_usuario(db: Session, usuario_id: int) -> Usuario:
    """Relee la cuenta con sus roles ya cargados tras confirmar la escritura."""

    usuario = db.scalar(
        _consulta_usuario_completo().where(Usuario.usuario_id == usuario_id)
    )
    if usuario is None:  # pragma: no cover - la cuenta existe tras el commit
        raise UsuarioNoEncontradoError("El usuario no existe")
    return usuario


def _consulta_usuario_completo():
    return (
        select(Usuario)
        .options(selectinload(Usuario.roles).selectinload(UsuarioRol.rol))
        .execution_options(populate_existing=True)
    )
