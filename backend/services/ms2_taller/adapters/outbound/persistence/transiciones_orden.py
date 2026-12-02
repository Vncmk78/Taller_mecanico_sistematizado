"""Adaptador transaccional de MS2 sobre la sesión SQLAlchemy de la petición."""
from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from services.ms2_taller.adapters.outbound.persistence import historial_ordenes
from services.ms2_taller.application.use_cases.ordenes.errores import (
    OrdenNoEncontradaError,
    PersistenciaOrdenError,
)
from services.ms2_taller.application.ports.ordenes import (
    OrdenParaTransicion,
    ReferenciaTransicion,
    TipoReferenciaTransicion,
    TransicionAplicada,
)
from services.ms2_taller.adapters.outbound.persistence.models.cliente import Cliente
from services.ms2_taller.adapters.outbound.persistence.models.historial_estado import HistorialEstado
from services.ms2_taller.adapters.outbound.persistence.models.orden_trabajo import OrdenTrabajo
from services.ms2_taller.adapters.outbound.persistence.models.vehiculo import Vehiculo


_CAMPO_HISTORIAL = {
    TipoReferenciaTransicion.DECISION: "decision_presupuesto_id",
    TipoReferenciaTransicion.ENVIO: "envio_presupuesto_id",
    TipoReferenciaTransicion.DISPONIBILIDAD: "disponibilidad_repuestos_clave_operacion",
}


class OrdenBloqueadaSQL:
    orden_persistida: OrdenTrabajo

    def __init__(self, db: Session) -> None:
        self.db = db

    @contextmanager
    def transaccion(self, mensaje_error: str) -> Iterator[None]:
        try:
            yield
            self.db.commit()
        except SQLAlchemyError as exc:
            self.db.rollback()
            raise PersistenciaOrdenError(mensaje_error) from exc
        except Exception:
            self.db.rollback()
            raise

    def bloquear_orden(self, orden_id: int) -> OrdenParaTransicion:
        orden = self.db.scalar(historial_ordenes.consulta_orden_para_actualizacion(orden_id))
        if orden is None:
            raise OrdenNoEncontradaError("Orden no encontrada")
        self.orden_persistida = orden
        return OrdenParaTransicion(orden.orden_id, orden.estado_codigo, orden.mecanico_actual_id)

    def obtener_propietario(self, orden_id: int) -> int | None:
        return self.db.scalar(
            select(Cliente.usuario_id)
            .join(Vehiculo, Vehiculo.cliente_id == Cliente.cliente_id)
            .join(OrdenTrabajo, OrdenTrabajo.vehiculo_id == Vehiculo.vehiculo_id)
            .where(OrdenTrabajo.orden_id == orden_id)
        )


class TransicionesOrdenSQL(OrdenBloqueadaSQL):
    def buscar_transicion(self, referencia: ReferenciaTransicion) -> TransicionAplicada | None:
        columna = getattr(HistorialEstado, _CAMPO_HISTORIAL[referencia.tipo])
        historial = self.db.scalar(select(HistorialEstado).where(columna == referencia.valor))
        return _transicion_aplicada(historial) if historial is not None else None

    def registrar_cambio(
        self,
        orden: OrdenParaTransicion,
        destino: int,
        actor_id: int,
        observacion: str | None = None,
        referencia: ReferenciaTransicion | None = None,
    ) -> TransicionAplicada:
        referencias = {}
        if referencia is not None:
            referencias[_CAMPO_HISTORIAL[referencia.tipo]] = referencia.valor
        else:
            # El cambio directo actualizaba la orden antes de agregar el historial.
            self.orden_persistida.estado_codigo = destino

        historial = historial_ordenes.registrar_historial_estado(
            self.db,
            orden_id=orden.orden_id,
            estado_anterior=orden.estado_codigo,
            estado_nuevo=destino,
            actor_usuario_id=actor_id,
            origen="usuario",
            observacion=observacion,
            **referencias,
        )
        if referencia is not None:
            self.orden_persistida.estado_codigo = destino
        self.db.flush()
        if referencia is None:
            self.db.refresh(self.orden_persistida)
        return _transicion_aplicada(historial)


def _transicion_aplicada(historial: HistorialEstado) -> TransicionAplicada:
    return TransicionAplicada(
        historial.orden_id,
        historial.estado_nuevo,
        historial.historial_id,
        historial.actor_usuario_id,
    )
