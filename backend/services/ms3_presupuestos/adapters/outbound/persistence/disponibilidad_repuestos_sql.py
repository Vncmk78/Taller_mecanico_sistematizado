"""Persistencia de reservas de stock aprobado en MS3."""

from collections.abc import Iterable

from sqlalchemy import select

from services.ms3_presupuestos.adapters.outbound.persistence import UnidadDeTrabajo
from services.ms3_presupuestos.adapters.outbound.persistence.models import MovimientoInventario, Presupuesto, VersionPresupuesto
from services.ms3_presupuestos.application.ports.disponibilidad_repuestos import MovimientoDeReserva, VersionParaReserva
from services.ms3_presupuestos.services.cancelaciones import exigir_orden_no_cancelada


class ReservaDisponibilidadSQL:
    def __init__(self, uow: UnidadDeTrabajo):
        self.uow = uow
        self._presupuesto: Presupuesto | None = None

    def transaccion(self):
        return self.uow.transaccion()

    def liberar_conexion(self) -> None:
        self.uow.liberar_conexion()

    def bloquear_presupuesto(self, orden_id: int) -> None:
        self._presupuesto = self.uow.presupuestos.obtener_de_orden_para_actualizar(orden_id)

    def bloquear_orden(self, orden_id: int) -> None:
        self.uow.bloquear_inventario_de_orden(orden_id)

    def exigir_orden_no_cancelada(self, orden_id: int) -> None:
        exigir_orden_no_cancelada(self.uow, orden_id)

    def version_vigente(self) -> VersionParaReserva | None:
        assert self._presupuesto is not None
        version = self._presupuesto.version_vigente
        return self._proyectar(version) if version is not None else None

    def consultar_version(self, version_id: int) -> VersionParaReserva | None:
        version = self.uow.sesion.scalar(
            select(VersionPresupuesto).where(VersionPresupuesto.version_id == version_id)
        )
        if version is None:
            return None
        presupuesto = version.presupuesto
        vigente = presupuesto.version_vigente
        return self._proyectar(
            version, orden_id=presupuesto.orden_id, vigente=vigente is not None and vigente.version_id == version_id,
        )

    @staticmethod
    def _proyectar(
        version: VersionPresupuesto, *, orden_id: int | None = None, vigente: bool = False,
    ) -> VersionParaReserva:
        aprobada = version.decision is not None and version.decision.decision == "aprobado"
        partidas = tuple(
            (item.repuesto_id, item.cantidad)
            for item in version.items if item.tipo == "repuesto" and item.repuesto_id is not None
        ) if aprobada else ()
        return VersionParaReserva(
            version.version_id, version.numero, aprobada, partidas, orden_id, version.bloqueada, vigente,
        )

    def movimientos_por_prefijo(self, prefijo: str) -> list[MovimientoDeReserva]:
        return [
            MovimientoDeReserva(m.repuesto_id, m.orden_id, m.tipo, m.cantidad)
            for m in self.uow.movimientos.por_prefijo_clave_operacion(prefijo)
        ]

    def repuestos_de_orden(self, orden_id: int) -> Iterable[int]:
        return (m.repuesto_id for m in self.uow.movimientos.de_orden(orden_id))

    def bloquear_stock(self, repuesto_id: int) -> int:
        return self.uow.repuestos.obtener_para_actualizar(repuesto_id).stock

    def compromisos(self, repuestos: Iterable[int]) -> dict[int, dict[int, int]]:
        return self.uow.movimientos.comprometido_por_ordenes(repuestos)

    def agregar_movimiento(
        self, *, clave_operacion: str, repuesto_id: int, orden_id: int,
        tipo: str, cantidad: int, registrado_por_id: int,
    ) -> None:
        self.uow.movimientos.agregar(MovimientoInventario(
            clave_operacion=clave_operacion, repuesto_id=repuesto_id, orden_id=orden_id,
            tipo=tipo, cantidad=cantidad, registrado_por_id=registrado_por_id,
        ))
