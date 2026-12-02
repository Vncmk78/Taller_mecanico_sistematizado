"""Lectura de existencias y reservas dentro de la transacción de MS3."""
from collections.abc import Collection
from sqlalchemy import func, select

from services.ms3_presupuestos.adapters.outbound.persistence import UnidadDeTrabajo
from services.ms3_presupuestos.adapters.outbound.persistence.models import MovimientoInventario, Repuesto
from services.ms3_presupuestos.adapters.outbound.persistence.repositorios import FiltroRepuestos
from services.ms3_presupuestos.application.ports.repositorio_inventario import ExistenciaConUmbral
from services.ms3_presupuestos.domain.rules.disponibilidad import Existencia

from services.ms3_presupuestos.application.ports.catalogo import FichaRepuesto
from services.ms3_presupuestos.application.ports.movimientos import MovimientoSolicitado
from services.ms3_presupuestos.services.avisos import registrar_alerta
from services.ms3_presupuestos.services.cancelaciones import exigir_orden_no_cancelada

Bloqueo = tuple[dict[int, Repuesto], dict[int, dict[int, int]]]


def existencia_de(repuesto: Repuesto) -> Existencia:
    return Existencia(repuesto.repuesto_id, repuesto.nombre, repuesto.proveedor.nombre, repuesto.stock)


def bloquear_y_leer_compromisos(uow: UnidadDeTrabajo, ids: Collection[int]) -> Bloqueo:
    """Reutiliza la lectura bloqueada al evaluar y reservar en la misma transacción."""
    return uow.repuestos.bloquear_varios(ids), uow.movimientos.comprometido_por_ordenes(ids)


def leer_umbral_general(uow: UnidadDeTrabajo) -> int | None:
    vigente = uow.parametros.vigente()
    return vigente.umbral_general if vigente is not None else None


def _existencia_con_umbral(repuesto: Repuesto) -> ExistenciaConUmbral:
    return ExistenciaConUmbral(existencia_de(repuesto), repuesto.umbral_particular)


class ConsultaStockSQL:
    def __init__(self, uow: UnidadDeTrabajo, repuesto: Repuesto | None = None):
        self.uow = uow
        self.repuesto = repuesto

    def leer_repuesto(self, repuesto_id: int) -> ExistenciaConUmbral:
        repuesto = self.repuesto
        if repuesto is None or repuesto.repuesto_id != repuesto_id:
            repuesto = self.uow.repuestos.obtener_o_error(repuesto_id)
        return _existencia_con_umbral(repuesto)

    def compromisos_del_repuesto(self, repuesto_id: int) -> dict[int, int]:
        return self.uow.movimientos.comprometido_por_orden(repuesto_id)

    def umbral_general(self) -> int | None:
        return leer_umbral_general(self.uow)

    def bajo_umbral(self, general: int | None, limite: int) -> list[ExistenciaConUmbral]:
        filtro = FiltroRepuestos(solo_bajo_umbral=True, umbral_general=general)
        return [_existencia_con_umbral(fila) for fila in self.uow.repuestos.buscar(filtro, limite=limite)]


class ConsultaInventarioSQL:
    def __init__(self, uow: UnidadDeTrabajo, bloquear: bool, bloqueo: Bloqueo | None):
        self.uow = uow
        self.bloquear = bloquear
        self.bloqueo = bloqueo

    def existencias(self, ids: Collection[int]) -> dict[int, Existencia]:
        if self.bloqueo is not None:
            filas = self.bloqueo[0].values()
        elif self.bloquear:
            filas = self.uow.repuestos.bloquear_varios(ids).values()
        else:
            filas = self.uow.sesion.scalars(select(Repuesto).where(Repuesto.repuesto_id.in_(ids)))
        return {r.repuesto_id: existencia_de(r) for r in filas if r.repuesto_id in ids}

    def compromisos(self, ids: Collection[int]) -> dict[int, dict[int, int]]:
        if self.bloqueo is not None:
            return self.bloqueo[1]
        return self.uow.movimientos.comprometido_por_ordenes(ids)

    def consumido_por_orden(self, orden_id: int) -> dict[int, int]:
        return consumido_por_orden(self.uow, orden_id)


class RegistroMovimientosSQL:
    def __init__(self, uow: UnidadDeTrabajo):
        self.uow = uow

    def transaccion(self):
        return self.uow.transaccion()

    def bloquear_orden(self, orden_id: int) -> None:
        self.uow.bloquear_inventario_de_orden(orden_id)

    def bloquear_repuesto(self, repuesto_id: int) -> FichaRepuesto:
        self.repuesto = self.uow.repuestos.obtener_para_actualizar(repuesto_id)
        return FichaRepuesto(
            self.repuesto.proveedor_id, self.repuesto.nombre, self.repuesto.stock,
            self.repuesto.umbral_particular,
        )

    def buscar(self, clave: str) -> tuple[MovimientoInventario, MovimientoSolicitado] | None:
        movimiento = self.uow.movimientos.por_clave_operacion(clave)
        if movimiento is None:
            return None
        datos = MovimientoSolicitado(
            clave, movimiento.repuesto_id, movimiento.tipo, movimiento.cantidad,
            movimiento.orden_id, movimiento.proveedor_id,
        )
        return movimiento, datos

    def exigir_orden_activa(self, orden_id: int) -> None:
        exigir_orden_no_cancelada(self.uow, orden_id)

    def umbral_general(self) -> int | None:
        vigente = self.uow.parametros.vigente()
        return vigente.umbral_general if vigente is not None else None

    def compromisos(self) -> dict[int, int]:
        return self.uow.movimientos.comprometido_por_orden(self.repuesto.repuesto_id)

    def asignar_stock(self, stock: int) -> None:
        self.repuesto.stock = stock

    def proveedor_valido(self, proveedor_id: int) -> None:
        self.uow.proveedores.obtener_o_error(proveedor_id)

    def guardar(
        self, datos: MovimientoSolicitado, proveedor_id: int | None, usuario_id: int,
    ) -> MovimientoInventario:
        return self.uow.movimientos.agregar(MovimientoInventario(
            clave_operacion=datos.clave_operacion, repuesto=self.repuesto, tipo=datos.tipo,
            cantidad=datos.cantidad, orden_id=datos.orden_id, proveedor_id=proveedor_id,
            registrado_por_id=usuario_id,
        ))

    def alertar(self, umbral: int) -> None:
        registrar_alerta(self.uow, self.repuesto, umbral)


def consumido_por_orden(uow: UnidadDeTrabajo, orden_id: int) -> dict[int, int]:
    """Unidades ya consumidas por la orden, por repuesto."""
    filas = uow.sesion.execute(
        select(MovimientoInventario.repuesto_id, func.sum(MovimientoInventario.cantidad))
        .where(MovimientoInventario.orden_id == orden_id,
               MovimientoInventario.tipo == "consumo")
        .group_by(MovimientoInventario.repuesto_id)
    ).all()
    return {rid: int(total) for rid, total in filas}
