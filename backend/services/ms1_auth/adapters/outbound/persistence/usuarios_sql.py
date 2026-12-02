"""Persistencia del registro público en MS1, con auditoría de rol."""
from collections.abc import Callable
from contextlib import contextmanager

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session, selectinload

from services.ms1_auth.adapters.outbound.persistence.models.historial_rol import HistorialRol
from services.ms1_auth.adapters.outbound.persistence.models.rol import Rol, UsuarioRol
from services.ms1_auth.adapters.outbound.persistence.models.usuario import Usuario
from services.ms1_auth.application.ports.intentos_acceso import PersistenciaAutenticacionError
from services.ms1_auth.application.ports.repositorio_usuarios import (
    ConfiguracionRolesError, CorreoRegistradoError, UsuarioNoEncontradoError,
)
from shared.domain.identidad import NombreRol


class AltaUsuariosSQL:
    def __init__(self, db: Session, encolar_bienvenida: Callable[..., None]):
        self.db = db
        self.encolar_bienvenida = encolar_bienvenida
        self._rol: Rol | None = None

    @contextmanager
    def transaccion(self):
        try:
            yield
            self.db.commit()
        except (CorreoRegistradoError, ConfiguracionRolesError, ValueError):
            self.db.rollback()
            raise
        except IntegrityError as exc:
            self.db.rollback()
            raise CorreoRegistradoError("El correo ya está registrado") from exc
        except SQLAlchemyError as exc:
            self.db.rollback()
            raise PersistenciaAutenticacionError("No fue posible registrar el usuario") from exc

    def existe_correo(self, correo: str) -> bool:
        return bool(self.db.scalar(select(Usuario.usuario_id).where(Usuario.correo == correo)))

    def rol_cliente(self) -> int | None:
        self._rol = self.db.scalar(select(Rol).where(Rol.nombre == NombreRol.CLIENTE.value))
        return self._rol.rol_id if self._rol is not None else None

    def crear_cliente(self, correo: str, nombre: str, contrasena_hash: str, rol_id: int) -> Usuario:
        usuario = Usuario(correo=correo, nombre=nombre, contrasena_hash=contrasena_hash, activo=True)
        usuario.roles.append(UsuarioRol(rol=self._rol))
        self.db.add(usuario)
        self.db.flush()
        registrar_cambio_de_rol(
            self.db, usuario_id=usuario.usuario_id, rol_id=rol_id,
            accion="asignado", responsable_id=None,
        )
        self.encolar_bienvenida(self.db, usuario_id=usuario.usuario_id)
        return usuario


def registrar_cambio_de_rol(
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



class AdministracionRolesSQL:
    def __init__(self, db: Session):
        self.db = db

    @contextmanager
    def operacion(self, accion: str):
        try:
            yield
        except (UsuarioNoEncontradoError, ConfiguracionRolesError):
            self.db.rollback()
            raise
        except SQLAlchemyError as exc:
            self.db.rollback()
            raise PersistenciaAutenticacionError(f"No fue posible {accion} el rol") from exc

    def cargar(self, usuario_id: int) -> None:
        self.usuario = self.recargar(usuario_id)

    def rol_configurado(self, rol: NombreRol) -> int | None:
        self.rol = self.db.scalar(select(Rol).where(Rol.nombre == rol.value))
        return None if self.rol is None else self.rol.rol_id

    def roles_asignados(self) -> set[int]:
        return {asignacion.rol_id for asignacion in self.usuario.roles}

    def rol_asignado(self, rol: NombreRol) -> int | None:
        self.asignacion = next(
            (item for item in self.usuario.roles if item.rol is not None and item.rol.nombre == rol.value),
            None,
        )
        return None if self.asignacion is None else self.asignacion.rol_id

    def asignar(self, rol_id: int, administrador_id: int) -> None:
        self.usuario.roles.append(UsuarioRol(rol=self.rol, asignado_por_id=administrador_id))
        registrar_cambio_de_rol(
            self.db, usuario_id=self.usuario.usuario_id, rol_id=rol_id,
            accion="asignado", responsable_id=administrador_id,
        )

    def retirar(self, rol_id: int, administrador_id: int) -> None:
        self.usuario.roles.remove(self.asignacion)
        registrar_cambio_de_rol(
            self.db, usuario_id=self.usuario.usuario_id, rol_id=rol_id,
            accion="retirado", responsable_id=administrador_id,
        )

    def confirmar(self) -> None:
        self.db.commit()

    def recargar(self, usuario_id: int) -> Usuario:
        usuario = self.db.scalar(_consulta_usuario_completo().where(Usuario.usuario_id == usuario_id))
        if usuario is None:
            raise UsuarioNoEncontradoError("El usuario no existe")
        return usuario


def buscar_usuario_por_correo(db: Session, correo: str) -> Usuario | None:
    try:
        return db.scalar(_consulta_usuario_completo().where(Usuario.correo == correo))
    except SQLAlchemyError as exc:
        raise PersistenciaAutenticacionError("No fue posible consultar el usuario") from exc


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


def _consulta_usuario_completo():
    return (
        select(Usuario)
        .options(selectinload(Usuario.roles).selectinload(UsuarioRol.rol))
        .execution_options(populate_existing=True)
    )
