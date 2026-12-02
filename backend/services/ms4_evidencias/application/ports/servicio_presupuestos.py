from typing import Protocol


class PresupuestoNoEncontrado(Exception):
    """El presupuesto no existe o no es visible para el usuario."""


class ServicioPresupuestosNoDisponible(Exception):
    """MS3 no respondió de forma utilizable; no se puede validar el presupuesto."""


class VerificadorPresupuestos(Protocol):
    def orden_del_presupuesto(self, presupuesto_id: int, token: str) -> int:
        """`orden_id` al que pertenece el presupuesto.

        Lanza PresupuestoNoEncontrado o ServicioPresupuestosNoDisponible.
        """
