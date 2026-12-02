"""Historial y vigencia de umbrales en PostgreSQL."""

from collections.abc import Iterator

from sqlalchemy import func, select

from services.ms3_presupuestos.adapters.outbound.persistence import RecursoNoEncontrado, UnidadDeTrabajo
from services.ms3_presupuestos.adapters.outbound.persistence.models import HistorialUmbral, ParametroInventario, Repuesto
from services.ms3_presupuestos.application.ports.umbral_inventario import StockParaUmbral, UmbralVigente
from services.ms3_presupuestos.services.avisos import registrar_alerta


class RegistroUmbralSQL:
    def __init__(self, uow: UnidadDeTrabajo):
        self.uow = uow
        self._bloqueados: dict[int, Repuesto] = {}

    def transaccion(self):
        return self.uow.transaccion()

    def bloquear_umbral(self) -> int | None:
        self._anterior = self.uow.parametros.vigente_para_actualizar()
        return self._anterior.umbral_general if self._anterior is not None else None

    def guardar_cambio(
        self, valor: int, anterior: int | None, actor_id: int, observacion: str | None,
    ) -> None:
        sesion = self.uow.sesion
        instante = sesion.scalar(select(func.clock_timestamp()))
        if self._anterior is not None:
            self._anterior.vigente_hasta = instante
            sesion.flush()
        self.uow.parametros.agregar(ParametroInventario(
            umbral_general=valor, actualizado_por_id=actor_id, vigente_desde=instante,
        ))
        sesion.add(HistorialUmbral(
            repuesto_id=None, valor_anterior=anterior, valor_nuevo=valor,
            administrador_id=actor_id, observacion=observacion,
        ))
        sesion.flush()

    def bloquear_repuestos(self, *, incluir_particulares: bool) -> Iterator[StockParaUmbral]:
        consulta = select(Repuesto).order_by(Repuesto.repuesto_id).with_for_update()
        if not incluir_particulares:
            consulta = consulta.where(Repuesto.umbral_particular.is_(None))
        for repuesto in self.uow.sesion.scalars(consulta.execution_options(populate_existing=True)):
            self._bloqueados[repuesto.repuesto_id] = repuesto
            yield StockParaUmbral(repuesto.repuesto_id, repuesto.stock, repuesto.umbral_particular)

    def alertar(self, repuesto_id: int, efectivo: int) -> None:
        registrar_alerta(self.uow, self._bloqueados[repuesto_id], efectivo)

    def vigente(self) -> UmbralVigente:
        fila = self.uow.parametros.vigente()
        if fila is None:
            return UmbralVigente(None, None, None)
        return UmbralVigente(fila.umbral_general, fila.vigente_desde, fila.actualizado_por_id)


def consultar_historial(
    uow: UnidadDeTrabajo, *, repuesto_id: int | None, solo_general: bool, limite: int,
) -> list[HistorialUmbral]:
    consulta = select(HistorialUmbral)
    if repuesto_id is not None:
        if uow.repuestos.obtener(repuesto_id) is None:
            raise RecursoNoEncontrado(f"Repuesto {repuesto_id} no existe")
        consulta = consulta.where(HistorialUmbral.repuesto_id == repuesto_id)
    elif solo_general:
        consulta = consulta.where(HistorialUmbral.repuesto_id.is_(None))
    consulta = consulta.order_by(HistorialUmbral.fecha_hora.desc(), HistorialUmbral.historial_id.desc()).limit(limite)
    return list(uow.sesion.scalars(consulta))
