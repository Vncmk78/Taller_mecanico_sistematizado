"""Importaciones de órdenes usadas por los consumidores anteriores de MS2."""

from services.ms2_taller.adapters.outbound.persistence.historial_ordenes import (
    consulta_orden_para_actualizacion as _consulta_orden_para_actualizacion,
    registrar_historial_estado as registrar_historial_estado,
)
from services.ms2_taller.application.use_cases.ordenes.errores import (
    VehiculoNoEncontradoError as VehiculoNoEncontradoError,
    VehiculoConOrdenActivaError as VehiculoConOrdenActivaError,
    OrdenNoEncontradaError as OrdenNoEncontradaError,
    OrdenTerminalError as OrdenTerminalError,
    PersistenciaOrdenError as PersistenciaOrdenError,
    OrdenEstadoInvalidoError as OrdenEstadoInvalidoError,
    OrdenTransicionNoPermitidaError as OrdenTransicionNoPermitidaError,
    OrdenEstadoNoAutorizadoError as OrdenEstadoNoAutorizadoError,
    OrdenObservacionInvalidaError as OrdenObservacionInvalidaError,
    EntregaOrdenInconsistenteError as EntregaOrdenInconsistenteError,
    SalidaVehiculoNoPermitidaError as SalidaVehiculoNoPermitidaError,
)
from services.ms2_taller.adapters.outbound.persistence.registro_orden import (
    consulta_vehiculo_para_actualizacion as _consulta_vehiculo_para_actualizacion,
)
from services.ms2_taller.adapters.outbound.persistence.cancelaciones_orden import (
    listar_solicitudes_cancelacion_pendientes as listar_solicitudes_cancelacion_pendientes,
)
from services.ms2_taller.infrastructure.composicion import (
    asignar_mecanico as asignar_mecanico,
    aplicar_decision_presupuesto as aplicar_decision_presupuesto,
    aplicar_disponibilidad_repuestos as aplicar_disponibilidad_repuestos,
    aplicar_envio_inicial_presupuesto as aplicar_envio_inicial_presupuesto,
    cambiar_estado_orden as cambiar_estado_orden,
    confirmar_cancelacion_orden as confirmar_cancelacion_orden,
    solicitar_cancelacion_orden as solicitar_cancelacion_orden,
    crear_orden as crear_orden,
    registrar_orden_sin_confirmar as registrar_orden_sin_confirmar,
    registrar_devolucion_fisica as registrar_devolucion_fisica,
    registrar_entrega_fisica as registrar_entrega_fisica,
    listar_ordenes as listar_ordenes,
    listar_historial_ordenes_vehiculo as listar_historial_ordenes_vehiculo,
    obtener_orden_visible as obtener_orden_visible,
    obtener_historial_orden as obtener_historial_orden,
)
