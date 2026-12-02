"""Aplica un movimiento una sola vez y registra el cruce de umbral."""

from collections.abc import Callable

from services.ms3_presupuestos.application.ports.errores import ConflictoDeDatos
from services.ms3_presupuestos.application.ports.movimientos import MovimientoSolicitado, RegistroMovimientos
from services.ms3_presupuestos.application.ports.reservas import Faltante
from services.ms3_presupuestos.domain.rules.inventario import (
    LiberacionExcedeReserva, StockNoDisponible, esta_bajo_umbral, resolver_umbral, stock_resultante,
)


class MovimientoSinStock(Exception):
    def __init__(self, mensaje: str, faltante: Faltante):
        super().__init__(mensaje)
        self.faltante = faltante


def registrar[Movimiento, Salida](
    registro: RegistroMovimientos[Movimiento], datos: MovimientoSolicitado, usuario_id: int,
    presentar: Callable[[Movimiento, int | None, bool, bool, bool], Salida],
) -> Salida:
    orden_compromiso = datos.orden_id if datos.tipo == "compromiso" else None
    with registro.transaccion():
        if orden_compromiso is not None:
            registro.bloquear_orden(orden_compromiso)
        repuesto = registro.bloquear_repuesto(datos.repuesto_id)
        previo = registro.buscar(datos.clave_operacion)
        if previo is not None:
            movimiento, aplicado = previo
            _verificar_reintento(datos, aplicado)
            general = registro.umbral_general()
            bajo = esta_bajo_umbral(repuesto.stock, resolver_umbral(repuesto.umbral_particular, general))
            return presentar(movimiento, general, bajo, False, True)

        if orden_compromiso is not None:
            registro.exigir_orden_activa(orden_compromiso)
        general = registro.umbral_general()
        umbral = resolver_umbral(repuesto.umbral_particular, general)
        estaba_bajo = esta_bajo_umbral(repuesto.stock, umbral)
        try:
            stock = stock_resultante(
                stock=repuesto.stock, nombre=repuesto.nombre, tipo=datos.tipo,
                cantidad=datos.cantidad, orden_id=datos.orden_id, compromisos=registro.compromisos(),
            )
        except StockNoDisponible as exc:
            disponible = max(0, exc.disponible)
            raise MovimientoSinStock(str(exc), Faltante(
                datos.repuesto_id, repuesto.nombre, exc.solicitado, disponible, exc.solicitado - disponible,
            )) from exc
        except LiberacionExcedeReserva as exc:
            raise ConflictoDeDatos(str(exc)) from exc

        registro.asignar_stock(stock)
        proveedor_id = None
        if datos.tipo == "ingreso":
            proveedor_id = datos.proveedor_id or repuesto.proveedor_id
            registro.proveedor_valido(proveedor_id)
        movimiento = registro.guardar(datos, proveedor_id, usuario_id)
        queda_bajo = esta_bajo_umbral(stock, umbral)
        nueva_alerta = queda_bajo and not estaba_bajo
        if nueva_alerta and umbral is not None:
            registro.alertar(umbral)
        return presentar(movimiento, general, queda_bajo, nueva_alerta, False)


def _verificar_reintento(solicitado: MovimientoSolicitado, aplicado: MovimientoSolicitado) -> None:
    solicitado_con_proveedor = solicitado.proveedor_id is not None
    coincide_proveedor = not solicitado_con_proveedor or aplicado.proveedor_id == solicitado.proveedor_id
    if not coincide_proveedor or (
        aplicado.repuesto_id, aplicado.tipo, aplicado.cantidad, aplicado.orden_id,
    ) != (solicitado.repuesto_id, solicitado.tipo, solicitado.cantidad, solicitado.orden_id):
        raise ConflictoDeDatos(
            f"La clave_operacion {solicitado.clave_operacion!r} ya se usó para otro movimiento"
        )
