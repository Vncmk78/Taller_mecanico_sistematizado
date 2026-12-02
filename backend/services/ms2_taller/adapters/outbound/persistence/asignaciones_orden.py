"""Persistencia de la asignación, su historial y el primer cambio de estado."""
from services.ms2_taller.adapters.outbound.persistence import historial_ordenes
from services.ms2_taller.adapters.outbound.persistence.transiciones_orden import OrdenBloqueadaSQL
from services.ms2_taller.application.ports.ordenes import OrdenParaTransicion
from services.ms2_taller.adapters.outbound.persistence.models.historial_asignacion import HistorialAsignacion
from services.ms2_taller.services.capacidad_mecanicos import validar_capacidad_para_asignacion


class AsignacionesOrdenSQL(OrdenBloqueadaSQL):
    def validar_capacidad(
        self, orden: OrdenParaTransicion, mecanico_id: int, administrador_id: int,
    ) -> None:
        validar_capacidad_para_asignacion(
            self.db,
            orden_id=orden.orden_id,
            mecanico_anterior_id=orden.mecanico_actual_id,
            mecanico_id=mecanico_id,
            administrador_id=administrador_id,
        )

    def guardar_asignacion(
        self,
        orden: OrdenParaTransicion,
        mecanico_id: int,
        administrador_id: int,
        observacion: str | None,
        estado_nuevo: int | None,
    ) -> None:
        self.orden_persistida.mecanico_actual_id = mecanico_id
        self.db.add(
            HistorialAsignacion(
                orden_id=orden.orden_id,
                mecanico_anterior_id=orden.mecanico_actual_id,
                mecanico_nuevo_id=mecanico_id,
                administrador_id=administrador_id,
                observacion=observacion,
            )
        )
        if estado_nuevo is not None:
            self.orden_persistida.estado_codigo = estado_nuevo
            historial_ordenes.registrar_historial_estado(
                self.db,
                orden_id=orden.orden_id,
                estado_anterior=orden.estado_codigo,
                estado_nuevo=estado_nuevo,
                actor_usuario_id=administrador_id,
                origen="usuario",
            )
        self.db.flush()
        self.db.refresh(self.orden_persistida)
