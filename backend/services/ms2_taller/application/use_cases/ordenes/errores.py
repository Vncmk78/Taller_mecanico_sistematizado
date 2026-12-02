"""Errores de los casos de uso de órdenes expuestos a sus adaptadores."""

from services.ms2_taller.domain.rules.observaciones_orden import (
    OrdenObservacionInvalidaError as OrdenObservacionInvalidaError,
)


class OrdenNoEncontradaError(Exception):
    """La orden no existe o no es visible para la identidad autenticada."""


class OrdenTerminalError(Exception):
    """Una orden entregada o cancelada ya no admite cambios de responsable."""


class PersistenciaOrdenError(Exception):
    """La operación sobre órdenes no pudo completarse de forma segura."""


class OrdenEstadoInvalidoError(Exception):
    """El estado de destino no pertenece al catálogo oficial de estados."""


class OrdenTransicionNoPermitidaError(Exception):
    """La transición solicitada no está permitida o la orden es terminal."""


class OrdenEstadoNoAutorizadoError(Exception):
    """La identidad autenticada no puede cambiar el estado de la orden."""


class DecisionNoVisibleError(Exception):
    """La decisión no existe o no corresponde al usuario autenticado."""


class DecisionNoAplicableError(Exception):
    """La decisión carece de los hechos necesarios para aplicar el efecto."""


class ServicioPresupuestosNoDisponibleError(Exception):
    """No se pudo obtener una decisión verificable desde MS3."""


class DisponibilidadRepuestosNoVisibleError(Exception):
    """La reserva de repuestos no existe o no corresponde a la orden."""


class DisponibilidadRepuestosNoAplicableError(Exception):
    """MS3 no confirmó la reserva para esa orden."""


class EnvioPresupuestoNoVisibleError(Exception):
    """El presupuesto no existe o no tiene un envío inicial verificable."""


class EnvioPresupuestoNoAplicableError(Exception):
    """La versión inicial de ese presupuesto todavía no fue enviada."""


class VehiculoNoEncontradoError(Exception):
    """El vehículo indicado para la nueva orden no existe."""


class VehiculoConOrdenActivaError(Exception):
    """El vehículo ya tiene una atención no terminal."""

    def __init__(self, orden_id: int) -> None:
        self.orden_id = orden_id
        super().__init__(f"El vehículo ya tiene una orden activa (n° {orden_id})")


class EntregaOrdenInconsistenteError(Exception):
    """La orden entregada no conserva sus datos de auditoría esperados."""


class SalidaVehiculoNoPermitidaError(Exception):
    """El ingreso físico no permite registrar la salida solicitada."""


class AutoasignacionMecanicoError(Exception):
    """Un administrador con rol mecánico intentó asignarse su propia orden."""
