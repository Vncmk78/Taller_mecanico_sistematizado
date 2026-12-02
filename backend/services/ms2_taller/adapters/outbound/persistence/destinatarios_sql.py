"""Consulta el identificador externo del cliente propietario de la orden."""
from sqlalchemy import select
from sqlalchemy.orm import Session

from services.ms2_taller.adapters.outbound.persistence.models import Cliente, OrdenTrabajo, Vehiculo


def consultar_destinatario(db: Session, orden_id: int) -> dict[str, int] | None:
    fila = (
        db.execute(
            select(
                OrdenTrabajo.orden_id,
                OrdenTrabajo.vehiculo_id,
                Cliente.usuario_id.label("cliente_usuario_id"),
            )
            .join(Vehiculo, Vehiculo.vehiculo_id == OrdenTrabajo.vehiculo_id)
            .join(Cliente, Cliente.cliente_id == Vehiculo.cliente_id)
            .where(OrdenTrabajo.orden_id == orden_id)
        )
        .mappings()
        .first()
    )
    return None if fila is None else dict(fila)
