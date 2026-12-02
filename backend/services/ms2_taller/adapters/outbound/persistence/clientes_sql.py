"""Resuelve y persiste el perfil local de MS2."""

from contextlib import contextmanager
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from services.ms2_taller.adapters.outbound.persistence.models.cliente import Cliente
from services.ms2_taller.application.ports.repositorio_clientes import ClienteDuplicadoError, PersistenciaClienteError

_RESTRICCION_USUARIO_UNICO = "uq_cliente_usuario_id"


class ClientesSQL:
    def __init__(self, db: Session):
        self.db = db

    def buscar(self, usuario_id: int) -> Cliente | None:
        try:
            return self.db.scalar(select(Cliente).where(Cliente.usuario_id == usuario_id))
        except SQLAlchemyError as exc:
            self.db.rollback()
            raise PersistenciaClienteError("No fue posible resolver el perfil de cliente") from exc

    @contextmanager
    def alta(self):
        try:
            yield
            self.db.commit()
        except ClienteDuplicadoError:
            self.db.rollback()
            raise
        except IntegrityError as exc:
            self.db.rollback()
            if _es_conflicto_usuario_id(exc):
                raise ClienteDuplicadoError("Ya existe un perfil de cliente para el usuario") from exc
            raise PersistenciaClienteError("No fue posible crear el perfil de cliente") from exc
        except SQLAlchemyError as exc:
            self.db.rollback()
            raise PersistenciaClienteError("No fue posible crear el perfil de cliente") from exc

    def agregar(self, usuario_id: int, telefono: str | None) -> Cliente:
        cliente = Cliente(usuario_id=usuario_id, telefono=telefono)
        self.db.add(cliente)
        self.db.flush()
        self.db.refresh(cliente)
        return cliente


def _es_conflicto_usuario_id(exc: IntegrityError) -> bool:
    """Reconoce únicamente la restricción del usuario lógico de MS2."""

    error_original = exc.orig
    diagnostico = getattr(error_original, "diag", None)
    nombre_restriccion = getattr(diagnostico, "constraint_name", None)
    return (
        nombre_restriccion == _RESTRICCION_USUARIO_UNICO
        or _RESTRICCION_USUARIO_UNICO in str(error_original)
    )
