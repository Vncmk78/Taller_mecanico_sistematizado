from typing import Protocol


class OrdenNoVisible(Exception):
    """La orden no existe o no pertenece al usuario."""


class ServicioOrdenesNoDisponible(Exception):
    """MS2 no respondió de forma utilizable; no se puede validar la orden."""


class VerificadorOrdenes(Protocol):
    def verificar_acceso(self, orden_id: int, token: str) -> int | None:
        """Devuelve el `estado_codigo` de la orden (None si MS2 no lo informa).

        Lanza OrdenNoVisible o ServicioOrdenesNoDisponible si no hay acceso.
        """
