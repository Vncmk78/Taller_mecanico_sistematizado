"""Regla de capacidad aplicada al conteo protegido por el bloqueo de MS2."""
class CapacidadMecanicoNoConfiguradaError(Exception):
    """Aún no se ha configurado el máximo por mecánico."""


class CapacidadMecanicoExcedidaError(Exception):
    """El mecánico de destino ya alcanzó el máximo de órdenes activas."""


def evaluar_capacidad(ordenes_activas: int, maximo: int | None) -> None:
    if maximo is None:
        raise CapacidadMecanicoNoConfiguradaError(
            "Configura el máximo de órdenes activas por mecánico antes de asignar"
        )
    if ordenes_activas >= maximo:
        raise CapacidadMecanicoExcedidaError("El mecánico ya alcanzó el máximo de órdenes activas")
