"""Persistencia del registro público en MS1, con auditoría de rol."""
from collections.abc import Callable
from contextlib import contextmanager

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from services.ms1_auth.adapters.outbound.persistence.models.historial_rol import HistorialRol
from services.ms1_auth.adapters.outbound.persistence.models.rol import Rol, UsuarioRol
from services.ms1_auth.adapters.outbound.persistence.models.usuario import Usuario
from services.ms1_auth.application.ports.intentos_acceso import PersistenciaAutenticacionError
from services.ms1_auth.application.ports.repositorio_usuarios import ConfiguracionRolesError, CorreoRegistradoError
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
