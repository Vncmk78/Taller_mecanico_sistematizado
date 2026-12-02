"""Conecta las operaciones de presupuestos y la integración con MS2."""

from services.ms3_presupuestos.adapters.outbound.persistence import UnidadDeTrabajo
from services.ms3_presupuestos.application.ports.coordinacion_presupuestos import (
    CabeceraPresupuesto, DecisionConfirmada,
)
from services.ms3_presupuestos.application.ports.servicio_ordenes import VerificadorOrdenes
from services.ms3_presupuestos.application.use_cases.presupuestos.sincronizar_orden import (
    CoordinacionPresupuestos,
)
from services.ms3_presupuestos.services import presupuestos


class ConsultasPresupuestosSQL:
    def __init__(self, uow: UnidadDeTrabajo):
        self.uow = uow

    def cabecera(self, presupuesto_id: int) -> CabeceraPresupuesto:
        presupuesto = presupuestos.obtener_presupuesto(self.uow, presupuesto_id)
        return CabeceraPresupuesto(presupuesto.orden_id, presupuesto.version_vigente is not None)

    def exigir_version_enviada(self, presupuesto_id: int, numero: int) -> None:
        presupuestos.obtener_version(self.uow, presupuesto_id, numero, solo_enviadas=True)

    def envio_inicial(self, presupuesto_id: int) -> int:
        return presupuestos.consultar_envio_inicial(self.uow, presupuesto_id=presupuesto_id).orden_id

    def decision(self, decision_id: int, usuario_id: int) -> DecisionConfirmada:
        decision = presupuestos.consultar_decision(self.uow, decision_id, usuario_id)
        return DecisionConfirmada(decision.orden_id, decision.decision_id, decision.primera_decision)

    def liberar_conexion(self) -> None:
        self.uow.liberar_conexion()

    def liberar_reservas(self, orden_id: int, usuario_id: int) -> None:
        presupuestos.liberar_reservas_de_orden_cerrada(self.uow, orden_id, usuario_id=usuario_id)


def coordinacion(uow: UnidadDeTrabajo, ordenes: VerificadorOrdenes) -> CoordinacionPresupuestos:
    return CoordinacionPresupuestos(ConsultasPresupuestosSQL(uow), ordenes)
