"""Bloqueo de la estancia y registro de salidas físicas en PostgreSQL."""
from sqlalchemy import func, select

from services.ms2_taller.adapters.outbound.persistence import historial_ordenes
from services.ms2_taller.adapters.outbound.persistence.registro_orden import consulta_vehiculo_para_actualizacion
from services.ms2_taller.adapters.outbound.persistence.transiciones_orden import OrdenBloqueadaSQL
from services.ms2_taller.application.use_cases.ordenes.errores import (
    OrdenNoEncontradaError,
    SalidaVehiculoNoPermitidaError,
)
from services.ms2_taller.application.use_cases.ordenes.salida_vehiculo import EstanciaDeOrden
from services.ms2_taller.adapters.outbound.persistence.models.historial_estado import HistorialEstado
from services.ms2_taller.adapters.outbound.persistence.models.ingreso_vehiculo import IngresoVehiculo
from services.ms2_taller.adapters.outbound.persistence.models.orden_trabajo import OrdenTrabajo
from shared.domain.estados_orden import CANCELADO, ENTREGADO


class SalidasVehiculoSQL(OrdenBloqueadaSQL):
    ingreso_persistido: IngresoVehiculo
    historial_entrega: HistorialEstado

    def bloquear_estancia(self, orden_id: int) -> EstanciaDeOrden:
        """Comparte el orden de bloqueos del alta, primero vehículo y luego orden."""
        vehiculo_id = self.db.scalar(
            select(OrdenTrabajo.vehiculo_id).where(OrdenTrabajo.orden_id == orden_id)
        )
        if vehiculo_id is None:
            raise OrdenNoEncontradaError("Orden no encontrada")
        self.db.scalar(consulta_vehiculo_para_actualizacion(vehiculo_id))

        # Recargar las filas, incluso si la sesión las leyó antes de esperar.
        orden = self.db.scalar(
            historial_ordenes.consulta_orden_para_actualizacion(orden_id)
            .execution_options(populate_existing=True)
        )
        if orden is None:
            raise OrdenNoEncontradaError("Orden no encontrada")
        ingreso = self.db.scalar(
            select(IngresoVehiculo)
            .where(IngresoVehiculo.ingreso_id == orden.ingreso_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if ingreso is None or ingreso.vehiculo_id != orden.vehiculo_id:
            raise SalidaVehiculoNoPermitidaError(
                "El ingreso de la orden no corresponde al vehículo; requiere revisión"
            )
        self.ingreso_persistido = ingreso
        self.orden_persistida = orden
        return EstanciaDeOrden(
            orden.orden_id, orden.estado_codigo, ingreso.ingreso_id, ingreso.salida_en,
            orden.devuelto_en, orden.devuelto_por_id, orden.entregado_en, orden.entregado_por_id,
        )

    def buscar_otra_orden_activa(self, estancia: EstanciaDeOrden) -> int | None:
        return self.db.scalar(
            select(OrdenTrabajo.orden_id)
            .where(
                OrdenTrabajo.ingreso_id == estancia.ingreso_id,
                OrdenTrabajo.orden_id != estancia.orden_id,
                OrdenTrabajo.estado_codigo.not_in((ENTREGADO, CANCELADO)),
            )
            .order_by(OrdenTrabajo.orden_id)
            .limit(1)
        )

    def buscar_registro_entrega(self, orden_id: int) -> bool:
        historial = self.db.scalar(
            select(HistorialEstado)
            .where(
                HistorialEstado.orden_id == orden_id,
                HistorialEstado.estado_nuevo == ENTREGADO,
            )
            .order_by(HistorialEstado.historial_id)
            .limit(1)
        )
        if historial is None:
            return False
        self.historial_entrega = historial
        return True

    def guardar_devolucion(self, administrador_id: int) -> None:
        fecha = self.db.scalar(select(func.now()))
        self.orden_persistida.devuelto_en = fecha
        self.orden_persistida.devuelto_por_id = administrador_id
        self.ingreso_persistido.salida_en = fecha
        self.db.flush()
        self.db.refresh(self.orden_persistida)

    def guardar_entrega(
        self, estancia: EstanciaDeOrden, destino: int, administrador_id: int,
        observacion: str | None,
    ) -> None:
        self.orden_persistida.estado_codigo = destino
        fecha = self.db.scalar(select(func.now()))
        self.orden_persistida.entregado_en = fecha
        self.orden_persistida.entregado_por_id = administrador_id
        self.ingreso_persistido.salida_en = fecha
        self.historial_entrega = historial_ordenes.registrar_historial_estado(
            self.db,
            orden_id=estancia.orden_id,
            estado_anterior=estancia.estado_codigo,
            estado_nuevo=destino,
            actor_usuario_id=administrador_id,
            origen="usuario",
            observacion=observacion,
        )
        self.db.flush()
        self.db.refresh(self.orden_persistida)
