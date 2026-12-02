"""Validación de disponibilidad de stock antes de utilizar un repuesto (§4.6).

Antes de usar un repuesto en una orden (consumirlo, reservarlo o aprobar un
presupuesto que lo incluye) se responde una sola pregunta: ¿alcanza el stock
para esta orden sin tomar unidades reservadas por otra?

    disponible para la orden = stock − lo comprometido por OTRAS órdenes

Lo que la propia orden ya reservó cuenta como disponible para ella. Sin orden,
solo cuenta lo libre (stock − todo lo comprometido).

Las cantidades de un presupuesto son decimales (p. ej. 1,5 litros); el stock
se mide en unidades enteras, así que lo requerido se redondea hacia arriba
(1,5 litros → 2 unidades).

Con `bloquear=True` los repuestos se leen con SELECT ... FOR UPDATE, todos en
orden de id: la respuesta sigue siendo cierta hasta que termine la transacción
que la pidió (la usa la aprobación del presupuesto para no aprobar dos órdenes
contra las mismas unidades).
"""
from __future__ import annotations

from services.ms3_presupuestos.domain.rules.disponibilidad import evaluar_existencia, unidades
from services.ms3_presupuestos.application.use_cases.inventario.consultar_disponibilidad import (
    RepuestosInexistentes, consultar_disponibilidad,
)
from services.ms3_presupuestos.adapters.outbound.persistence.inventario_sql import (
    Bloqueo, ConsultaInventarioSQL, existencia_de,
)
from collections import defaultdict
from collections.abc import Iterable, Mapping
from decimal import Decimal

from sqlalchemy import func, select

from services.ms3_presupuestos.adapters.outbound.persistence.models import MovimientoInventario, Repuesto, VersionPresupuesto
from services.ms3_presupuestos.adapters.outbound.persistence import (
    ConflictoDeDatos,
    RecursoNoEncontrado,
    UnidadDeTrabajo,
)
from services.ms3_presupuestos.adapters.inbound.http.schemas.inventario import (
    DisponibilidadRepuesto,
    ItemRequerido,
    ResultadoDisponibilidad,
)


def bloquear_y_leer_compromisos(uow: UnidadDeTrabajo, repuesto_ids: Iterable[int]) -> Bloqueo:
    """Bloquea los repuestos y lee lo comprometido: UNA vez por transacción.

    Mientras la transacción siga abierta, otra no puede mover esos repuestos, así
    que el resultado sirve para evaluar la disponibilidad y después reservar
    (`evaluar(..., bloqueo=)` y `reservas.ajustar_reserva(..., bloqueo=)`) sin
    volver a leerlos (semana 11: eran lecturas repetidas al aprobar).
    """
    ids = list(repuesto_ids)
    return uow.repuestos.bloquear_varios(ids), uow.movimientos.comprometido_por_ordenes(ids)


def requeridos_de_items(items: Iterable[ItemRequerido]) -> dict[int, int]:
    """Suma las cantidades por repuesto (un repuesto repetido se acumula)."""
    total: dict[int, int] = defaultdict(int)
    for item in items:
        total[item.repuesto_id] += item.cantidad
    return dict(total)


def requeridos_de_version(version: VersionPresupuesto) -> dict[int, int]:
    """Unidades de cada repuesto que pide una versión del presupuesto."""
    total: dict[int, Decimal] = defaultdict(Decimal)
    for item in version.items:
        if item.repuesto_id is not None:
            total[item.repuesto_id] += item.cantidad
    return {rid: unidades(c) for rid, c in total.items()}


def evaluar_repuesto(
    uow: UnidadDeTrabajo, repuesto: Repuesto, requerido: int, orden_id: int | None,
    compromisos: dict[int, int] | None = None,
) -> DisponibilidadRepuesto:
    if compromisos is None:
        compromisos = uow.movimientos.comprometido_por_orden(repuesto.repuesto_id)
    resultado = evaluar_existencia(existencia_de(repuesto), requerido, orden_id, compromisos)
    return DisponibilidadRepuesto.model_validate(resultado, from_attributes=True)


def evaluar(
    uow: UnidadDeTrabajo,
    requeridos: Mapping[int, int],
    *,
    orden_id: int | None = None,
    bloquear: bool = False,
    bloqueo: Bloqueo | None = None,
) -> ResultadoDisponibilidad:
    """Disponibilidad de cada repuesto requerido (404 si alguno no existe).

    `bloqueo`: resultado de `bloquear_y_leer_compromisos` de esta transacción;
    si se entrega, no se vuelven a leer los repuestos ni lo comprometido.
    """
    try:
        resultado = consultar_disponibilidad(ConsultaInventarioSQL(uow, bloquear, bloqueo), requeridos, orden_id)
    except RepuestosInexistentes as exc:
        raise RecursoNoEncontrado(str(exc)) from exc
    detalle = [DisponibilidadRepuesto.model_validate(fila, from_attributes=True) for fila in resultado]
    return ResultadoDisponibilidad(
        orden_id=orden_id, disponible=all(d.alcanza for d in detalle), repuestos=detalle)


def consumido_por_orden(uow: UnidadDeTrabajo, orden_id: int) -> dict[int, int]:
    """Unidades ya consumidas por la orden, por repuesto."""
    filas = uow.sesion.execute(
        select(MovimientoInventario.repuesto_id, func.sum(MovimientoInventario.cantidad))
        .where(MovimientoInventario.orden_id == orden_id,
               MovimientoInventario.tipo == "consumo")
        .group_by(MovimientoInventario.repuesto_id)
    ).all()
    return {rid: int(total) for rid, total in filas}


def version_aprobada_de_orden(uow: UnidadDeTrabajo, orden_id: int) -> VersionPresupuesto:
    presupuesto = uow.presupuestos.de_orden(orden_id)
    if presupuesto is None:
        raise RecursoNoEncontrado(f"La orden {orden_id} no tiene presupuesto")
    vigente = presupuesto.version_vigente
    if vigente is None:
        raise ConflictoDeDatos(f"La orden {orden_id} no tiene un presupuesto aprobado")
    return vigente


def pendientes_de_orden(uow: UnidadDeTrabajo, orden_id: int) -> tuple[VersionPresupuesto, dict[int, int]]:
    """Lo que falta usar del presupuesto aprobado: requerido − ya consumido."""
    vigente = version_aprobada_de_orden(uow, orden_id)
    consumido = consumido_por_orden(uow, orden_id)
    pendientes = {
        rid: max(0, cantidad - consumido.get(rid, 0))
        for rid, cantidad in requeridos_de_version(vigente).items()
    }
    return vigente, pendientes


def evaluar_orden(uow: UnidadDeTrabajo, orden_id: int) -> ResultadoDisponibilidad:
    """¿Alcanza el stock para terminar el trabajo aprobado de la orden?"""
    vigente, pendientes = pendientes_de_orden(uow, orden_id)
    resultado = evaluar(uow, pendientes, orden_id=orden_id) if pendientes else \
        ResultadoDisponibilidad(orden_id=orden_id, disponible=True, repuestos=[])
    resultado.presupuesto_id = vigente.presupuesto_id
    resultado.version = vigente.numero
    return resultado
