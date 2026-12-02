"""Validación del efecto de un movimiento sobre existencias y reservas."""
from collections.abc import Mapping


class StockNoDisponible(Exception):
    def __init__(self, mensaje: str, solicitado: int, disponible: int):
        super().__init__(mensaje)
        self.solicitado = solicitado
        self.disponible = disponible


class LiberacionExcedeReserva(Exception):
    pass


def stock_resultante(
    *, stock: int, nombre: str, tipo: str, cantidad: int, orden_id: int | None,
    compromisos: Mapping[int, int],
) -> int:
    n = cantidad
    comprometido = sum(compromisos.values())
    propio = compromisos.get(orden_id, 0) if orden_id else 0

    if tipo == "ingreso":
        return stock + n
    if tipo == "ajuste":
        if stock + n < 0:
            raise StockNoDisponible(
                f"El ajuste dejaría el stock de {nombre!r} en {stock + n}",
                -n, stock)
        return stock + n
    if tipo == "compromiso":
        disponible = stock - comprometido
        if n > disponible:
            raise StockNoDisponible(
                f"Stock insuficiente de {nombre!r}: se piden {n}, disponibles {disponible} "
                f"(stock {stock}, comprometidas {comprometido})",
                n, disponible)
        return stock
    if tipo == "consumo":
        utilizable = stock - (comprometido - propio)
        if n > utilizable:
            raise StockNoDisponible(
                f"Stock insuficiente de {nombre!r}: se consumen {n}, la orden puede usar "
                f"{utilizable} (reservadas por ella {propio}, libres {stock - comprometido})",
                n, utilizable)
        return stock - n
    # liberacion
    if n > propio:
        raise LiberacionExcedeReserva(
            f"La orden {orden_id} tiene {propio} unidad(es) de {nombre!r} "
            f"comprometidas; no se pueden liberar {n}")
    return stock


def esta_bajo_umbral(stock: int, efectivo: int | None) -> bool:
    """El stock igual al umbral no genera alerta."""
    return efectivo is not None and stock < efectivo



def resolver_umbral(particular: int | None, general: int | None) -> int | None:
    """Un umbral general habilita los avisos, incluidos los particulares."""
    if general is None:
        return None
    return particular if particular is not None else general
