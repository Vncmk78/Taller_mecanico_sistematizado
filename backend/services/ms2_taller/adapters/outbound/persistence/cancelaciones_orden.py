"""Persistencia de solicitudes de cancelación e historial del taller."""
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from services.ms2_taller.adapters.outbound.persistence import historial_ordenes
from services.ms2_taller.adapters.outbound.persistence.transiciones_orden import OrdenBloqueadaSQL
from services.ms2_taller.application.use_cases.ordenes.cancelar_orden import SolicitudParaCancelar
from services.ms2_taller.application.ports.ordenes import OrdenParaTransicion
from services.ms2_taller.adapters.outbound.persistence.models.solicitud_cancelacion import SolicitudCancelacion


class CancelacionesOrdenSQL(OrdenBloqueadaSQL):
    solicitud_persistida: SolicitudCancelacion

    def buscar_solicitud(self, orden_id: int) -> SolicitudParaCancelar | None:
        solicitud = self.db.scalar(
            select(SolicitudCancelacion)
            .where(SolicitudCancelacion.orden_id == orden_id)
            .with_for_update()
        )
        if solicitud is None:
            return None
        self.solicitud_persistida = solicitud
        return SolicitudParaCancelar(solicitud.cliente_usuario_id, solicitud.motivo, solicitud.estado)

    def guardar_solicitud(
        self, orden: OrdenParaTransicion, cliente_id: int, motivo: str,
    ) -> None:
        solicitud = SolicitudCancelacion(
            orden_id=orden.orden_id,
            cliente_usuario_id=cliente_id,
            estado_al_solicitar=orden.estado_codigo,
            motivo=motivo,
        )
        self.db.add(solicitud)
        self.db.flush()
        self.db.refresh(solicitud)
        self.solicitud_persistida = solicitud

    def guardar_confirmacion(
        self, orden: OrdenParaTransicion, destino: int, administrador_id: int, motivo: str,
    ) -> None:
        self.orden_persistida.estado_codigo = destino
        self.solicitud_persistida.estado = "confirmada"
        self.solicitud_persistida.administrador_id = administrador_id
        self.solicitud_persistida.confirmada_en = func.now()
        historial_ordenes.registrar_historial_estado(
            self.db, orden_id=orden.orden_id, estado_anterior=orden.estado_codigo,
            estado_nuevo=destino, actor_usuario_id=administrador_id, origen="usuario",
            observacion=motivo,
        )
        self.db.flush()
        self.db.refresh(self.orden_persistida)


def listar_solicitudes_cancelacion_pendientes(
    db: Session, *, limite: int | None = None, desde: int = 0
) -> tuple[list[SolicitudCancelacion], int]:
    """Solicitudes pendientes en orden de llegada, paginadas si se pide."""

    consulta = select(SolicitudCancelacion).where(
        SolicitudCancelacion.estado == "pendiente"
    )
    total = db.scalar(
        select(func.count()).select_from(consulta.order_by(None).subquery())
    ) or 0
    consulta = consulta.order_by(
        SolicitudCancelacion.solicitada_en, SolicitudCancelacion.solicitud_id
    )
    if limite is not None:
        consulta = consulta.limit(limite).offset(desde)
    return list(db.scalars(consulta)), int(total)
