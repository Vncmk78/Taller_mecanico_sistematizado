"""Persistencia y bloqueos de la decisión sobre un presupuesto."""
from collections.abc import Callable
from decimal import Decimal

from sqlalchemy import func, select

from services.ms3_presupuestos.application.ports.envio_presupuesto import VersionParaEnviar
from services.ms3_presupuestos.application.ports.decision_guardada import DecisionGuardada
from services.ms3_presupuestos.application.use_cases.inventario.consultar_disponibilidad import (
    consultar_disponibilidad, pendientes_de_partidas,
)

from services.ms3_presupuestos.adapters.outbound.persistence import UnidadDeTrabajo, RecursoNoEncontrado
from services.ms3_presupuestos.adapters.outbound.persistence.models import (
    DecisionPresupuesto, Presupuesto, VersionPresupuesto,
)
from services.ms3_presupuestos.domain.rules.decision_presupuesto import RepuestoFaltante, VersionEnDecision
from services.ms3_presupuestos.adapters.outbound.persistence.inventario_sql import (
    Bloqueo, ConsultaInventarioSQL, bloquear_y_leer_compromisos, consumido_por_orden,
)
from services.ms3_presupuestos.adapters.outbound.persistence.presupuesto_vigente_sql import partidas_de_version
from services.ms3_presupuestos.adapters.outbound.persistence.reservas_sql import RegistroReservasSQL
from services.ms3_presupuestos.application.use_cases.inventario.reservas import ajustar
from services.ms3_presupuestos.services.avisos import registrar_hecho
from services.ms3_presupuestos.services.cancelaciones import exigir_orden_no_cancelada


class RegistroDecisionSQL:
    """Vincula la decisión con las consultas y bloqueos de la transacción vigente."""

    def __init__(self, uow: UnidadDeTrabajo, presupuesto_id: int, numero: int):
        self.uow = uow
        self.presupuesto_id = presupuesto_id
        self.numero = numero

    def transaccion(self):
        return self.uow.transaccion()

    def cargar_version(self) -> VersionEnDecision:
        self.presupuesto = self.uow.presupuestos.obtener_para_actualizar(self.presupuesto_id)
        self.version = version_de(self.presupuesto, self.numero)
        return VersionEnDecision(
            self.numero, self.presupuesto.versiones[-1].numero, self.version.enviada,
            self.version.decision is not None, self.presupuesto.version_vigente is None,
            self.presupuesto.orden_id,
        )

    def bloquear_inventario_vigente(self, orden_id: int) -> None:
        self.uow.bloquear_inventario_de_orden(orden_id)
        exigir_orden_no_cancelada(self.uow, orden_id)

    def calcular_pendientes(self) -> dict[int, int]:
        return _pendientes(self.uow, self.version)

    def bloquear_y_consultar_faltantes(self, pendientes: dict[int, int]) -> list[RepuestoFaltante]:
        self._bloqueo_stock = (
            bloquear_y_leer_compromisos(self.uow, pendientes) if pendientes else None
        )
        return _repuestos_faltantes(self.uow, self.version, pendientes, bloqueo=self._bloqueo_stock)

    def ajustar_reserva(self, pendientes: dict[int, int], cliente_usuario_id: int) -> None:
        ajustar(
            RegistroReservasSQL(self.uow, self._bloqueo_stock), self.presupuesto.orden_id,
            pendientes, cliente_usuario_id,
        )

    def guardar_decision(
        self, cliente_usuario_id: int, decision: str, motivo: str | None,
        repuestos_disponibles: bool | None,
    ) -> int:
        registro = DecisionPresupuesto(
            version=self.version, cliente_usuario_id=cliente_usuario_id, decision=decision,
            motivo=motivo, repuestos_disponibles=repuestos_disponibles,
        )
        self.uow.sesion.add(registro)
        self.uow.sesion.flush()
        # El trigger completa la fecha de bloqueo. Basta releer esa columna.
        self.uow.sesion.refresh(self.version, attribute_names=["bloqueada_en"])
        registrar_hecho(
            self.uow, "presupuesto.decidido", presupuesto_id=self.presupuesto_id,
            orden_id=self.presupuesto.orden_id, version=self.numero, decision_id=registro.decision_id,
            decision=decision,
        )
        return registro.decision_id


class RegistroEnvioSQL:
    def __init__(
        self, uow: UnidadDeTrabajo, presupuesto_id: int, numero: int, publicar: Callable[..., None],
    ):
        self.uow = uow
        self.presupuesto_id = presupuesto_id
        self.numero = numero
        self.publicar = publicar

    def transaccion(self):
        return self.uow.transaccion()

    def bloquear_version(self) -> VersionParaEnviar:
        self.presupuesto = self.uow.presupuestos.obtener_para_actualizar(self.presupuesto_id)
        self.version = version_de(self.presupuesto, self.numero)
        return VersionParaEnviar(
            self.numero, self.presupuesto.versiones[-1].numero, self.version.enviada,
            bool(self.version.items),
            tuple(item.descripcion for item in self.version.items if item.precio_unitario <= 0),
            self.presupuesto.version_vigente is not None,
        )

    def confirmar_envio(self) -> None:
        self.version.enviado_en = func.now()
        self.uow.sesion.flush()
        self.uow.sesion.refresh(self.version, attribute_names=["enviado_en"])
        self.publicar(
            self.uow, "presupuesto.enviado", presupuesto_id=self.presupuesto_id,
            orden_id=self.presupuesto.orden_id, version=self.numero,
        )


def version_de(presupuesto: Presupuesto, numero: int) -> VersionPresupuesto:
    """Versión `numero` entre las ya cargadas; mismo 404 que el repositorio."""
    for version in presupuesto.versiones:
        if version.numero == numero:
            return version
    raise RecursoNoEncontrado(
        f"El presupuesto {presupuesto.presupuesto_id} no tiene versión {numero}")


def _pendientes(uow: UnidadDeTrabajo, version: VersionPresupuesto) -> dict[int, int]:
    """Unidades de cada repuesto que la orden todavía tiene que usar con esta versión."""
    consumido = consumido_por_orden(uow, version.presupuesto.orden_id)
    return pendientes_de_partidas(partidas_de_version(version), consumido)


def _repuestos_faltantes(
    uow: UnidadDeTrabajo, version: VersionPresupuesto, pendientes: dict[int, int] | None = None,
    *, bloqueo: Bloqueo | None = None,
) -> list[RepuestoFaltante]:
    """Repuestos de la versión cuya disponibilidad no cubre lo que falta usar.

    El caso de uso calcula la disponibilidad: para la
    orden cuenta su propia reserva, pero no lo comprometido por OTRAS órdenes
    (§4.6). Los repuestos quedan bloqueados (FOR UPDATE) hasta el commit de la
    decisión, así dos aprobaciones simultáneas no cuentan las mismas unidades.
    """
    if pendientes is None:
        pendientes = _pendientes(uow, version)
    if not pendientes:
        return []
    resultado = consultar_disponibilidad(
        ConsultaInventarioSQL(uow, bloquear=True, bloqueo=bloqueo),
        pendientes,
        version.presupuesto.orden_id,
    )
    return [
        RepuestoFaltante(repuesto_id=d.repuesto_id, nombre=d.nombre,
                         requerido=Decimal(d.requerido).quantize(Decimal('0.01')), disponible=d.disponible)
        for d in resultado if not d.alcanza
    ]



def buscar_decision(
    uow: UnidadDeTrabajo, decision_id: int, cliente_usuario_id: int,
) -> DecisionGuardada | None:
    registro = uow.sesion.scalar(select(DecisionPresupuesto).where(
        DecisionPresupuesto.decision_id == decision_id,
        DecisionPresupuesto.cliente_usuario_id == cliente_usuario_id,
    ))
    if registro is None:
        return None
    return DecisionGuardada(
        decision_id=registro.decision_id, orden_id=registro.version.presupuesto.orden_id,
        cliente_usuario_id=registro.cliente_usuario_id, decision=registro.decision,
        primera_decision=not registro.version.es_modificacion,
        repuestos_disponibles=registro.repuestos_disponibles, motivo=registro.motivo,
    )


def existe_aprobacion_inicial(
    uow: UnidadDeTrabajo, *, orden_id: int,
) -> bool:
    """Comprueba la decisión inicial persistida, incluso si MS2 no aplicó el efecto."""
    return uow.sesion.scalar(
        select(DecisionPresupuesto.decision_id)
        .join(VersionPresupuesto, DecisionPresupuesto.version_id == VersionPresupuesto.version_id)
        .join(Presupuesto, VersionPresupuesto.presupuesto_id == Presupuesto.presupuesto_id)
        .where(
            Presupuesto.orden_id == orden_id,
            VersionPresupuesto.es_modificacion.is_(False),
            DecisionPresupuesto.decision == "aprobado",
        )
        .limit(1)
    ) is not None
