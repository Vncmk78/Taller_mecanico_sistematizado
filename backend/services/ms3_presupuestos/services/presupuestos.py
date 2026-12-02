"""Casos de uso iniciales de presupuestos (Semana 5).

- crear_presupuesto: presupuesto lógico de una orden + versión 1 en borrador.
- listar_presupuestos / obtener_presupuesto / obtener_version: consultas.
- reemplazar_items: edita los ítems de una versión mientras es borrador.
- crear_version: versión siguiente sin sobrescribir las anteriores.
- enviar_version: congela la versión y la deja lista para el cliente.
- decidir_version: registra la aprobación o el rechazo del cliente.

Cada escritura local es UNA transacción (`with uow.transaccion()`). La aplicación
en MS2 ocurre después del commit de la decisión y no puede revertirlo. Las reglas de
versionado las garantiza la base (triggers 0003_ms3); aquí se anticipan para
responder 409/422 con mensajes claros.

Enviar y decidir son operaciones TRANSACCIONALES: bloquean el presupuesto
(SELECT ... FOR UPDATE), validan, escriben y confirman todo junto; si algo
falla no queda nada a medias. Crear una versión también: bloquea el
presupuesto para que dos peticiones simultáneas no creen dos "versión 3".
"""
from __future__ import annotations

from services.ms3_presupuestos.adapters.outbound.persistence.borradores_sql import RegistroBorradoresSQL
from services.ms3_presupuestos.application.ports.borradores import Partida
from services.ms3_presupuestos.application.use_cases.presupuestos import borradores
from services.ms3_presupuestos.application.use_cases.presupuestos.decidir import decidir
from services.ms3_presupuestos.application.use_cases.presupuestos.enviar import enviar
from services.ms3_presupuestos.services.avisos import registrar_hecho

from collections.abc import Sequence
from decimal import Decimal

from sqlalchemy import select

from services.ms3_presupuestos.adapters.outbound.persistence.presupuestos_sql import (
    RegistroDecisionSQL, RegistroEnvioSQL, version_de,
)
from services.ms3_presupuestos.adapters.outbound.persistence.models import (
    DecisionPresupuesto,
    ItemPresupuesto,
    Presupuesto,
    VersionPresupuesto,
)
from services.ms3_presupuestos.adapters.outbound.persistence import (
    ConflictoDeDatos,
    RecursoNoEncontrado,
    UnidadDeTrabajo,
)
from services.ms3_presupuestos.adapters.inbound.http.schemas.presupuesto import (
    DecisionSalida,
    ItemEntrada,
    ItemSalida,
    PresupuestoDetalle,
    PresupuestoResumen,
    RepuestoFaltante,
    ResultadoOperacion,
    VersionDetalle,
)
from services.ms3_presupuestos.services import reservas
from shared.contratos_decisiones import (
    DecisionPresupuestoVerificada,
    EnvioPresupuestoVerificado,
)


# ------------------------------------------------- conexión con la orden --
def liberar_reservas_de_orden_cerrada(uow: UnidadDeTrabajo, orden_id: int, *, usuario_id: int) -> int:
    """Libera lo que una orden cerrada aún tenía reservado. Idempotente.

    Devuelve cuántas unidades se liberaron (0 si no tenía reservas o ya se hizo).
    """
    resultado = reservas.liberar_orden(uow, orden_id, usuario_id=usuario_id,
                                       clave_operacion=f"cierre-orden-{orden_id}")
    return 0 if resultado.repetido else sum(m.cantidad for m in resultado.movimientos)


# ---------------------------------------------------------------- escritura --

def crear_presupuesto(
    uow: UnidadDeTrabajo, *, orden_id: int, items: Sequence[ItemEntrada], creado_por_id: int,
) -> Presupuesto:
    return borradores.crear(RegistroBorradoresSQL(uow), orden_id, creado_por_id, _partidas(items))


def reemplazar_items(
    uow: UnidadDeTrabajo, *, presupuesto_id: int, numero: int, items: Sequence[ItemEntrada],
) -> VersionPresupuesto:
    return borradores.reemplazar(RegistroBorradoresSQL(uow), presupuesto_id, numero, _partidas(items))


def crear_version(
    uow: UnidadDeTrabajo, *, presupuesto_id: int, creado_por_id: int,
    items: Sequence[ItemEntrada] | None = None, copiar_de: int | None = None,
) -> VersionPresupuesto:
    return borradores.versionar(
        RegistroBorradoresSQL(uow), presupuesto_id, creado_por_id,
        _partidas(items) if items is not None else None, copiar_de,
    )


def crear_modificacion(
    uow: UnidadDeTrabajo, *, presupuesto_id: int, creado_por_id: int,
    items: Sequence[ItemEntrada] | None = None,
) -> VersionPresupuesto:
    return borradores.modificar(
        RegistroBorradoresSQL(uow), presupuesto_id, creado_por_id,
        _partidas(items) if items is not None else None,
    )


def _partidas(items: Sequence[ItemEntrada]) -> list[Partida]:
    return [
        Partida(item.tipo, item.descripcion, item.cantidad, item.precio_unitario, item.repuesto_id)
        for item in items
    ]


# ----------------------------------------------- operaciones transaccionales --

def enviar_version(uow: UnidadDeTrabajo, *, presupuesto_id: int, numero: int) -> ResultadoOperacion:
    """El administrador envía la versión al cliente: desde aquí queda congelada.

    Requisitos: es la última versión, sigue en borrador, tiene ítems y todos
    con precio (el administrador revisa y completa los importes, §4.3).
    Efecto: la primera vez (sin aprobación previa) la orden pasa a "Esperando
    aprobación de presupuesto"; una modificación posterior no cambia la orden.
    """
    registro = RegistroEnvioSQL(uow, presupuesto_id, numero, registrar_hecho)
    efecto = enviar(registro)
    return ResultadoOperacion(presupuesto=a_detalle(registro.presupuesto), efecto_en_orden=efecto)


def consultar_envio_inicial(
    uow: UnidadDeTrabajo, *, presupuesto_id: int,
) -> EnvioPresupuestoVerificado:
    """Devuelve a MS2 el hecho de envío inicial persistido por este servicio."""
    presupuesto = obtener_presupuesto(uow, presupuesto_id)
    if not any(v.numero == 1 and v.enviada for v in presupuesto.versiones):
        raise ConflictoDeDatos(
            "La primera versión del presupuesto aún no fue enviada"
        )
    return EnvioPresupuestoVerificado(
        presupuesto_id=presupuesto.presupuesto_id,
        orden_id=presupuesto.orden_id,
        envio_inicial_confirmado=True,
    )


def decidir_version(
    uow: UnidadDeTrabajo,
    *,
    presupuesto_id: int,
    numero: int,
    cliente_usuario_id: int,
    decision: str,
    motivo: str | None,
    confirmar_cancelacion: bool,
) -> ResultadoOperacion:
    """El cliente aprueba o rechaza la versión enviada (§4.3).

    - Solo la última versión, enviada y sin decisión previa.
    - Rechazar ANTES de la primera aprobación es rechazar el servicio: exige
      confirmar_cancelacion y el efecto es cancelar la orden.
    - Rechazar una modificación posterior conserva la aprobación vigente.
    - Aprobar bloquea la versión (trigger) y, según el stock de los repuestos,
      la orden pasa a "En reparación" o a "Esperando repuestos".
    - Con stock suficiente, aprobar RESERVA lo que falta usar (compromisos de
      la orden, services/reservas.py) en la misma transacción; sin stock no se
      reserva nada y la orden espera repuestos.
    """
    registro = RegistroDecisionSQL(uow, presupuesto_id, numero)
    resultado = decidir(
        registro, cliente_usuario_id=cliente_usuario_id, decision=decision,
        motivo=motivo, confirmar_cancelacion=confirmar_cancelacion,
    )
    return ResultadoOperacion(
        presupuesto=a_detalle(registro.presupuesto), efecto_en_orden=resultado.efecto,
        repuestos_faltantes=[
            RepuestoFaltante.model_validate(faltante, from_attributes=True)
            for faltante in resultado.faltantes
        ], repuestos_reservados=resultado.reservados,
        decision_id=resultado.decision_id,
    )


# ----------------------------------------------------------------- lectura --

def listar_presupuestos(
    uow: UnidadDeTrabajo, *, orden_id: int | None, desde: int, limite: int
) -> tuple[int, Sequence[Presupuesto]]:
    total = uow.presupuestos.contar_busqueda(orden_id=orden_id)
    return total, uow.presupuestos.buscar(orden_id=orden_id, desde=desde, limite=limite)


def obtener_presupuesto(uow: UnidadDeTrabajo, presupuesto_id: int) -> Presupuesto:
    return uow.presupuestos.obtener_o_error(presupuesto_id)


def consultar_decision(
    uow: UnidadDeTrabajo, decision_id: int, cliente_usuario_id: int,
) -> DecisionPresupuestoVerificada:
    """Lee el hecho inmutable; no consulta MS2 ni recalcula stock al reintentar."""
    registro = uow.sesion.scalar(select(DecisionPresupuesto).where(
        DecisionPresupuesto.decision_id == decision_id,
        DecisionPresupuesto.cliente_usuario_id == cliente_usuario_id,
    ))
    if registro is None:
        raise RecursoNoEncontrado("Decisión no encontrada")
    primera = not registro.version.es_modificacion
    if primera and registro.decision == "aprobado" and registro.repuestos_disponibles is None:
        raise ConflictoDeDatos(
            "La decisión histórica no conserva la disponibilidad al aprobar; "
            "no puede aplicarse automáticamente"
        )
    return DecisionPresupuestoVerificada(
        decision_id=registro.decision_id, orden_id=registro.version.presupuesto.orden_id,
        cliente_usuario_id=registro.cliente_usuario_id, decision=registro.decision,
        primera_decision=primera, repuestos_disponibles=registro.repuestos_disponibles,
        motivo=registro.motivo,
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


def obtener_version(
    uow: UnidadDeTrabajo, presupuesto_id: int, numero: int, *, solo_enviadas: bool = False
) -> VersionPresupuesto:
    uow.presupuestos.obtener_o_error(presupuesto_id)
    version = uow.presupuestos.version(presupuesto_id, numero)
    if solo_enviadas and not version.enviada:
        # El cliente no ve borradores: para él esa versión no existe todavía.
        raise RecursoNoEncontrado(f"El presupuesto {presupuesto_id} no tiene versión {numero}")
    return version


# ---------------------------------------------------- ORM → contrato HTTP --

def estado_version(version: VersionPresupuesto) -> str:
    if version.decision is not None:
        return "aprobada" if version.decision.decision == "aprobado" else "rechazada"
    return "enviada" if version.enviada else "borrador"


CENTAVOS = Decimal("0.01")


def _dos_decimales(valor: Decimal) -> Decimal:
    """Misma escala siempre (recién creado o leído de la base): 68990.00."""
    return Decimal(valor).quantize(CENTAVOS)


def total_version(version: VersionPresupuesto) -> Decimal:
    return _dos_decimales(sum((i.subtotal for i in version.items), Decimal("0")))


def a_version_detalle(version: VersionPresupuesto) -> VersionDetalle:
    return VersionDetalle(
        numero=version.numero,
        estado=estado_version(version),
        es_modificacion=version.es_modificacion,
        creado_por_id=version.creado_por_id,
        creado_en=version.creado_en,
        enviado_en=version.enviado_en,
        bloqueada_en=version.bloqueada_en,
        vigente=version.presupuesto.version_vigente is version,
        total=total_version(version),
        items=[_a_item(i) for i in sorted(version.items, key=lambda i: i.item_id)],
        decision=DecisionSalida.model_validate(version.decision) if version.decision else None,
    )


def _a_item(item: ItemPresupuesto) -> ItemSalida:
    repuesto = item.repuesto
    return ItemSalida(
        item_id=item.item_id, tipo=item.tipo, descripcion=item.descripcion,
        cantidad=_dos_decimales(item.cantidad),
        precio_unitario=_dos_decimales(item.precio_unitario),
        subtotal=_dos_decimales(item.subtotal), repuesto_id=item.repuesto_id,
        repuesto_nombre=repuesto.nombre if repuesto else None,
        proveedor_nombre=repuesto.proveedor.nombre if repuesto else None,
    )


def _datos_resumen(
    presupuesto: Presupuesto, versiones: Sequence[VersionPresupuesto] | None = None
) -> dict:
    versiones = presupuesto.versiones if versiones is None else versiones
    if not versiones:
        # Para el cliente, un presupuesto que solo tiene borradores no existe aún.
        raise RecursoNoEncontrado(f"Presupuesto {presupuesto.presupuesto_id} no existe")
    ultima = versiones[-1]
    vigente = presupuesto.version_vigente
    return {
        "presupuesto_id": presupuesto.presupuesto_id,
        "orden_id": presupuesto.orden_id,
        "creado_en": presupuesto.creado_en,
        "cantidad_versiones": len(versiones),
        "ultima_version": ultima.numero,
        "estado_ultima_version": estado_version(ultima),
        "total_ultima_version": total_version(ultima),
        "version_vigente": vigente.numero if vigente else None,
    }


def a_resumen(presupuesto: Presupuesto, *, solo_enviadas: bool = False) -> PresupuestoResumen:
    versiones = [v for v in presupuesto.versiones if v.enviada or not solo_enviadas]
    return PresupuestoResumen(**_datos_resumen(presupuesto, versiones))


def a_detalle(presupuesto: Presupuesto, *, solo_enviadas: bool = False) -> PresupuestoDetalle:
    versiones = [v for v in presupuesto.versiones if v.enviada or not solo_enviadas]
    datos = _datos_resumen(presupuesto, versiones)
    return PresupuestoDetalle(**datos, versiones=[a_version_detalle(v) for v in versiones])
