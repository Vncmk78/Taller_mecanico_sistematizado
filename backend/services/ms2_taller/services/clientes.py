"""Composición del perfil local con el repositorio SQL."""

from sqlalchemy.orm import Session

from services.ms2_taller.adapters.outbound.persistence.clientes_sql import ClientesSQL
from services.ms2_taller.adapters.outbound.persistence.models.cliente import Cliente
from services.ms2_taller.application.ports.repositorio_clientes import (
    ClienteDuplicadoError, PersistenciaClienteError, PerfilClienteConflictoError,
)
from services.ms2_taller.application.use_cases.clientes import perfil


def buscar_cliente_por_usuario_id(db: Session, usuario_id: int) -> Cliente | None:
    return ClientesSQL(db).buscar(usuario_id)


def crear_cliente(db: Session, usuario_id: int, telefono: str | None = None) -> Cliente:
    return perfil.crear(ClientesSQL(db), usuario_id, telefono)


def asegurar_cliente(db: Session, usuario_id: int, telefono: str | None = None) -> Cliente:
    return perfil.asegurar(ClientesSQL(db), usuario_id, telefono)


def preparar_perfil_cliente(
    db: Session, usuario_id: int, telefono: str | None = None,
) -> tuple[Cliente, bool]:
    return perfil.preparar(ClientesSQL(db), usuario_id, telefono)
