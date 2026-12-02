"""Inventario y stock de MS3 (§4.6).

    stock        físico (repuesto.stock). Solo lo cambian ingreso, ajuste y consumo.
    comprometido reservado para órdenes: Σ compromiso − liberación − consumo (por orden).
    disponible   stock − comprometido.

Reglas de cada movimiento (todas en UNA transacción, con el repuesto
bloqueado con SELECT ... FOR UPDATE para que dos órdenes no tomen las mismas
unidades ni el stock quede negativo):

    ingreso     stock += n                                  (Administrador)
    ajuste      stock += n (n puede ser negativo); stock ≥ 0  (Administrador)
    compromiso  reserva n para la orden; exige n ≤ disponible
    consumo     stock −= n; usa primero lo reservado por la orden y el resto
                debe estar disponible (no toma lo reservado por otras órdenes)
    liberacion  devuelve n reservadas; exige n ≤ comprometido de la orden

`clave_operacion` es única: si la misma operación llega dos veces se devuelve
el movimiento original sin aplicarlo otra vez; si la clave se reutiliza con
otros datos → 409.

Alerta: stock < umbral efectivo (particular o, si no hay, el general vigente).
El resultado indica si el movimiento la ACTIVÓ (pasó de no-alerta a alerta),
para avisar una sola vez mientras persista (el envío lo hará MS1).
"""
from __future__ import annotations

from services.ms3_presupuestos.adapters.outbound.persistence.inventario_sql import RegistroMovimientosSQL
from services.ms3_presupuestos.adapters.outbound.persistence.umbral_inventario_sql import (
    RegistroUmbralSQL, consultar_historial,
)
from services.ms3_presupuestos.application.use_cases.inventario import configurar_umbral
from services.ms3_presupuestos.application.ports.movimientos import MovimientoSolicitado
from services.ms3_presupuestos.application.use_cases.inventario.registrar_movimiento import (
    MovimientoSinStock, registrar,
)
from services.ms3_presupuestos.domain.rules.inventario import (
    esta_bajo_umbral, resolver_umbral,
)
from services.ms3_presupuestos.adapters.outbound.persistence.models import Repuesto
from services.ms3_presupuestos.adapters.outbound.persistence import (
    ConflictoDeDatos,
    UnidadDeTrabajo,
)
from services.ms3_presupuestos.adapters.outbound.persistence.repositorios import FiltroRepuestos
from services.ms3_presupuestos.adapters.inbound.http.schemas.inventario import (
    AlertaRepuesto,
    AlertaStock,
    CambioUmbral,
    FaltanteStock,
    CompromisoOrden,
    MovimientoCrear,
    MovimientoSalida,
    ResultadoMovimiento,
    StockSalida,
    UmbralGeneralSalida,
)

TIPOS_ADMINISTRADOR = frozenset({"ingreso", "ajuste"})


class StockInsuficiente(ConflictoDeDatos):
    """La operación pide más unidades de las que hay disponibles (409).

    Lleva el detalle por repuesto (`faltantes`) para que el cliente sepa qué
    falta; la respuesta es un RechazoStock y no se aplica nada.
    """

    def __init__(self, mensaje: str, faltantes: list[FaltanteStock] | None = None) -> None:
        super().__init__(mensaje)
        self.faltantes = faltantes or []


# ------------------------------------------------------------------ consultas --


def umbral_general(uow: UnidadDeTrabajo) -> int | None:
    vigente = uow.parametros.vigente()
    return vigente.umbral_general if vigente else None


def umbral_efectivo(repuesto: Repuesto, general: int | None) -> int | None:
    return resolver_umbral(repuesto.umbral_particular, general)


def estado_stock(uow: UnidadDeTrabajo, repuesto: Repuesto, general: int | None = None) -> StockSalida:
    if general is None:
        general = umbral_general(uow)
    compromisos = uow.movimientos.comprometido_por_orden(repuesto.repuesto_id)
    comprometido = sum(compromisos.values())
    efectivo = umbral_efectivo(repuesto, general)
    return StockSalida(
        repuesto_id=repuesto.repuesto_id, nombre=repuesto.nombre,
        proveedor_nombre=repuesto.proveedor.nombre, stock=repuesto.stock,
        comprometido=comprometido, disponible=repuesto.stock - comprometido,
        umbral_efectivo=efectivo, bajo_umbral=esta_bajo_umbral(repuesto.stock, efectivo),
        compromisos=[CompromisoOrden(orden_id=o, comprometido=c) for o, c in sorted(compromisos.items())],
    )


def alertas(uow: UnidadDeTrabajo) -> tuple[int | None, list[AlertaRepuesto]]:
    general = umbral_general(uow)
    bajo = uow.repuestos.buscar(
        FiltroRepuestos(solo_bajo_umbral=True, umbral_general=general), limite=200)
    lista = []
    for r in bajo:
        efectivo = umbral_efectivo(r, general)
        lista.append(AlertaRepuesto(repuesto_id=r.repuesto_id, nombre=r.nombre,
                                    proveedor_nombre=r.proveedor.nombre, stock=r.stock,
                                    umbral_efectivo=efectivo, faltan=efectivo - r.stock))
    lista.sort(key=lambda a: (-a.faltan, a.nombre.lower()))
    return general, lista


# -------------------------------------------------------------- movimientos --


def registrar_movimiento(
    uow: UnidadDeTrabajo, datos: MovimientoCrear, *, usuario_id: int,
) -> ResultadoMovimiento:
    solicitud = MovimientoSolicitado(
        datos.clave_operacion, datos.repuesto_id, datos.tipo, datos.cantidad,
        datos.orden_id, datos.proveedor_id,
    )
    registro = RegistroMovimientosSQL(uow)

    def presentar(movimiento, general, alerta, nueva, repetido):
        return ResultadoMovimiento(
            movimiento=MovimientoSalida.model_validate(movimiento),
            stock=estado_stock(uow, registro.repuesto, general),
            alerta=AlertaStock(activa=alerta, nueva=nueva), repetido=repetido,
        )

    try:
        return registrar(registro, solicitud, usuario_id, presentar)
    except MovimientoSinStock as exc:
        faltante = FaltanteStock.model_validate(exc.faltante, from_attributes=True)
        raise StockInsuficiente(str(exc), [faltante]) from exc


def listar_movimientos(uow: UnidadDeTrabajo, *, repuesto_id: int | None, orden_id: int | None,
                       tipo: str | None, desde: int, limite: int, proveedor_id: int | None = None):
    filtros = dict(repuesto_id=repuesto_id, orden_id=orden_id, tipo=tipo, proveedor_id=proveedor_id)
    return (uow.movimientos.contar_busqueda(**filtros),
            uow.movimientos.buscar(**filtros, desde=desde, limite=limite))


# ------------------------------------------------------------ umbral general --


def obtener_umbral_general(uow: UnidadDeTrabajo) -> UmbralGeneralSalida:
    return UmbralGeneralSalida.model_validate(RegistroUmbralSQL(uow).vigente(), from_attributes=True)


def cambiar_umbral_general(
    uow: UnidadDeTrabajo, *, valor: int, administrador_id: int, observacion: str | None,
) -> UmbralGeneralSalida:
    resultado = configurar_umbral.cambiar(
        RegistroUmbralSQL(uow), valor=valor, administrador_id=administrador_id, observacion=observacion,
    )
    return UmbralGeneralSalida.model_validate(resultado, from_attributes=True)


def historial_umbral(uow: UnidadDeTrabajo, *, repuesto_id: int | None, solo_general: bool,
                     limite: int) -> list[CambioUmbral]:
    filas = consultar_historial(uow, repuesto_id=repuesto_id, solo_general=solo_general, limite=limite)
    return [CambioUmbral.model_validate(fila) for fila in filas]
