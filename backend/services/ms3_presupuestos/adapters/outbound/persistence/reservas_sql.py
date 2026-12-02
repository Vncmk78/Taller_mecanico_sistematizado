"""Lee y actualiza las existencias con la sesión y los locks de MS3."""

from collections.abc import Collection

from services.ms3_presupuestos.adapters.outbound.persistence import UnidadDeTrabajo
from services.ms3_presupuestos.adapters.outbound.persistence.models import MovimientoInventario, OrdenCancelada
from services.ms3_presupuestos.adapters.outbound.persistence.models import Repuesto
from services.ms3_presupuestos.application.ports.reservas import MovimientoGuardado, StockRepuesto
from services.ms3_presupuestos.adapters.outbound.persistence.inventario_sql import (
    Bloqueo, ConsultaInventarioSQL, leer_umbral_general,
)
from services.ms3_presupuestos.adapters.outbound.persistence.presupuesto_vigente_sql import ConsultaPresupuestoVigenteSQL
from services.ms3_presupuestos.application.use_cases.inventario.consultar_disponibilidad import pendientes_de_orden
from services.ms3_presupuestos.services.avisos import registrar_alerta
from services.ms3_presupuestos.services.cancelaciones import exigir_orden_no_cancelada
from services.ms3_presupuestos.domain.rules.inventario import esta_bajo_umbral, resolver_umbral


class RegistroReservasSQL:
    def __init__(self, uow: UnidadDeTrabajo, bloqueo: Bloqueo | None = None):
        self.uow = uow
        self.bloqueo = bloqueo
        self.repuestos: dict[int, Repuesto] = {}

    def transaccion(self):
        return self.uow.transaccion()

    def bloquear_orden(self, orden_id: int) -> None:
        self.uow.bloquear_inventario_de_orden(orden_id)

    def exigir_orden_activa(self, orden_id: int) -> None:
        exigir_orden_no_cancelada(self.uow, orden_id)

    def marcar_cancelada(self, orden_id: int) -> bool:
        if self.uow.sesion.get(OrdenCancelada, orden_id) is not None:
            return False
        self.uow.sesion.add(OrdenCancelada(orden_id=orden_id))
        return True

    def pendientes(self, orden_id: int) -> dict[int, int]:
        _, _, pendientes = pendientes_de_orden(
            ConsultaPresupuestoVigenteSQL(self.uow), ConsultaInventarioSQL(self.uow, False, None), orden_id,
        )
        return pendientes

    def bloquear_repuestos(self, ids: Collection[int]) -> dict[int, StockRepuesto]:
        self.repuestos = self.bloqueo[0] if self.bloqueo is not None else self.uow.repuestos.bloquear_varios(ids)
        return {rid: StockRepuesto(r.nombre, r.stock) for rid, r in self.repuestos.items()}

    def compromisos(self, ids: Collection[int]) -> dict[int, dict[int, int]]:
        if self.bloqueo is not None:
            return self.bloqueo[1]
        return self.uow.movimientos.comprometido_por_ordenes(ids)

    def por_clave(self, clave: str) -> MovimientoGuardado[MovimientoInventario] | None:
        registro = self.uow.movimientos.por_clave_operacion(clave)
        return _movimiento(registro) if registro is not None else None

    def movimientos_orden(self, orden_id: int) -> list[MovimientoGuardado[MovimientoInventario]]:
        return [_movimiento(movimiento) for movimiento in self.uow.movimientos.de_orden(orden_id)]

    def mover(
        self, repuesto_id: int, tipo: str, cantidad: int, orden_id: int, usuario_id: int, clave: str,
    ) -> MovimientoInventario:
        return _mover(self.uow, self.repuestos[repuesto_id], tipo, cantidad, orden_id, usuario_id, clave)


def _movimiento(registro: MovimientoInventario) -> MovimientoGuardado[MovimientoInventario]:
    return MovimientoGuardado(
        registro, registro.repuesto_id, registro.orden_id, registro.tipo, registro.cantidad,
        registro.clave_operacion,
    )


def _mover(uow: UnidadDeTrabajo, repuesto: Repuesto, tipo: str, cantidad: int, orden_id: int,
           usuario_id: int, clave: str) -> MovimientoInventario:
    efectivo = resolver_umbral(repuesto.umbral_particular, leer_umbral_general(uow))
    estaba_bajo=esta_bajo_umbral(repuesto.stock,efectivo)
    if tipo == "consumo":
        repuesto.stock -= cantidad
    movimiento = uow.movimientos.agregar(MovimientoInventario(
        clave_operacion=clave, repuesto=repuesto, tipo=tipo, cantidad=cantidad,
        orden_id=orden_id, registrado_por_id=usuario_id))
    if esta_bajo_umbral(repuesto.stock,efectivo) and not estaba_bajo:
        registrar_alerta(uow,repuesto,efectivo)
    return movimiento  # fecha_hora llega con RETURNING (eager_defaults)
