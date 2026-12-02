"""Endpoints de inventario y stock (MS3, §4.6).

    POST /inventario/movimientos                  registrar movimiento (idempotente por clave)
    GET  /inventario/movimientos?repuesto_id=&orden_id=&tipo=&proveedor_id=&desde=&limite=
    GET  /inventario/stock/{repuesto_id}          stock, comprometido, disponible y alerta
    GET  /inventario/alertas                      repuestos con stock < umbral efectivo
    GET  /inventario/umbral-general               umbral general vigente
    PUT  /inventario/umbral-general               cambiarlo (Administrador; queda en historial)
    GET  /inventario/historial-umbral?repuesto_id=&solo_general=
    POST /inventario/disponibilidad                ¿alcanza el stock para usar estos repuestos?
    GET  /inventario/ordenes/{orden_id}/disponibilidad  ¿alcanza para lo aprobado de la orden?
    POST /inventario/ordenes/{orden_id}/reserva    reservar lo pendiente del presupuesto aprobado
    POST /inventario/ordenes/{orden_id}/consumos   descontar varios repuestos (todo o nada)
    POST /inventario/ordenes/{orden_id}/liberacion liberar todo lo reservado (p. ej. al cancelar)

Stock insuficiente → 409 con `faltantes` (solicitado, disponible, faltan) y no
se aplica nada de la operación.

Acceso: Mecánico y Administrador leen. Ingresos, ajustes y umbral general:
solo Administrador. Compromisos, consumos y liberaciones (siempre de una
orden): Mecánico o Administrador; el mecánico solo sobre las órdenes que
tiene asignadas (MS3 lo confirma con MS2 reenviando su JWT, §4.4). El
cliente no accede (403).
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Response, status

from services.ms3_presupuestos.infrastructure.dependencies import (
    obtener_token_bearer,
    obtener_unidad_de_trabajo,
    requerir_roles,
)
from services.ms3_presupuestos.adapters.outbound.integrations.cliente_ms2 import (
    AplicacionDisponibilidadPendienteError,
    CoordinadorDisponibilidadRepuestos,
    OrdenNoVisible,
    ReservaRepuestosNoAplicableError,
    VerificadorOrdenes,
    obtener_coordinador_disponibilidad_repuestos,
    obtener_verificador_ordenes,
)
from services.ms3_presupuestos.adapters.outbound.persistence import (
    ConflictoDeDatos,
    RecursoNoEncontrado,
    UnidadDeTrabajo,
)
from services.ms3_presupuestos.adapters.outbound.persistence.disponibilidad_repuestos_sql import ReservaDisponibilidadSQL
from services.ms3_presupuestos.application.use_cases.inventario.disponibilidad_repuestos import aplicar_reserva_en_ms2
from services.ms3_presupuestos.adapters.outbound.persistence.repositorios import LIMITE_MAXIMO
from services.ms3_presupuestos.adapters.inbound.http.schemas.inventario import (
    CambioUmbral,
    ConsultaDisponibilidad,
    ConsumoOrden,
    DisponibilidadRepuestosRespuesta,
    DisponibilidadRepuestosVerificada,
    LiberacionOrden,
    MovimientoCrear,
    MovimientoSalida,
    PaginaAlertas,
    PaginaMovimientos,
    RechazoStock,
    ResultadoDisponibilidad,
    ResultadoMovimiento,
    ResultadoOperacionOrden,
    ResultadoReserva,
    StockSalida,
    TipoMovimiento,
    UmbralGeneralEntrada,
    UmbralGeneralSalida,
)
from services.ms3_presupuestos.adapters.inbound.http.presentar_inventario import (
    presentar_alertas, presentar_disponibilidad, presentar_stock,
)
from services.ms3_presupuestos.adapters.outbound.persistence.inventario_sql import ConsultaInventarioSQL, ConsultaStockSQL
from services.ms3_presupuestos.adapters.outbound.persistence.presupuesto_vigente_sql import ConsultaPresupuestoVigenteSQL
from services.ms3_presupuestos.application.use_cases.inventario.consultar_alertas import consultar_alertas
from services.ms3_presupuestos.application.use_cases.inventario.consultar_disponibilidad import (
    DisponibilidadConsultada, consultar_disponibilidad, consultar_disponibilidad_de_orden,
)
from services.ms3_presupuestos.application.use_cases.inventario.consultar_stock import consultar_stock
from services.ms3_presupuestos.domain.rules.disponibilidad import acumular_requeridos
from services.ms3_presupuestos.services import inventario as casos
from services.ms3_presupuestos.services import reservas
from services.ms3_presupuestos.services.disponibilidad_repuestos import (
    RepuestosInsuficientesError,
    reservar_repuestos_aprobados,
    verificar_reserva_confirmada,
)
from shared.auth import NombreRol, PrincipalAutenticado

router = APIRouter(prefix="/inventario", tags=["inventario"])

_personal = requerir_roles(NombreRol.MECANICO, NombreRol.ADMINISTRADOR)
_administrador = requerir_roles(NombreRol.ADMINISTRADOR)


def _exigir_orden_asignada_al_mecanico(
    orden_id: int,
    token: str,
    principal: PrincipalAutenticado,
    verificador: VerificadorOrdenes,
) -> None:
    """§4.4: Mecánico solo opera sobre su orden asignada; Administrador, sobre todas.

    Se llama antes de consultar o mover stock. Reutiliza el mismo verificador que
    `registrar_movimiento`: MS2 comprueba `mecanico_actual_id` y el JWT reenviado.
    """
    if NombreRol.ADMINISTRADOR in principal.roles:
        return
    try:
        verificador.verificar_creacion_presupuesto(orden_id, token, principal)
    except OrdenNoVisible as exc:
        raise RecursoNoEncontrado(f"Orden {orden_id} no existe") from exc
    # ServicioOrdenesNoDisponible viaja al manejador global de MS3 (503).


_401 = {status.HTTP_401_UNAUTHORIZED: {"description": "JWT ausente, inválido o expirado"}}
_403 = {status.HTTP_403_FORBIDDEN: {"description": "Rol no permitido"}}
_404 = {status.HTTP_404_NOT_FOUND: {"description": "Repuesto inexistente"}}
_404_REPUESTOS = status.HTTP_404_NOT_FOUND


@router.post(
    "/movimientos",
    response_model=ResultadoMovimiento,
    status_code=status.HTTP_201_CREATED,
    summary="Registrar un movimiento de stock",
    description=(
        "Ingreso y ajuste: Administrador. Compromiso, consumo y liberación: Mecánico o "
        "Administrador, siempre con `orden_id`; el mecánico solo sobre órdenes que tiene "
        "asignadas (§4.4). Reenviar la misma `clave_operacion` devuelve el movimiento "
        "original con 200 y `repetido: true` (no se aplica dos veces)."
    ),
    responses={
        **_401, **_403, **_404,
        status.HTTP_404_NOT_FOUND: {"description": "Repuesto u orden inexistente (o no asignada al mecánico)"},
        status.HTTP_200_OK: {"description": "Clave repetida: se devuelve el movimiento original"},
        status.HTTP_409_CONFLICT: {"model": RechazoStock,
                                   "description": "Stock insuficiente (con `faltantes`), liberación "
                                                  "mayor a lo comprometido o clave usada con otros datos"},
        status.HTTP_503_SERVICE_UNAVAILABLE: {
            "description": "MS2 no disponible para validar la orden del mecánico"
        },
        422: {"description": "Datos inválidos"},
    },
)
def registrar(
    body: MovimientoCrear,
    response: Response,
    uow: UnidadDeTrabajo = Depends(obtener_unidad_de_trabajo),
    principal: PrincipalAutenticado = Depends(_personal),
    token: str = Depends(obtener_token_bearer),
    verificador: VerificadorOrdenes = Depends(obtener_verificador_ordenes),
) -> ResultadoMovimiento:
    if body.tipo in casos.TIPOS_ADMINISTRADOR and NombreRol.ADMINISTRADOR not in principal.roles:
        raise HTTPException(status.HTTP_403_FORBIDDEN,
                            detail=f"Solo el administrador registra un {body.tipo}")
    # §4.4: el mecánico solo mueve stock de las órdenes que tiene asignadas.
    # La validación va antes de tocar stock: nada se registra sin acceso.
    if (
        body.orden_id is not None
        and NombreRol.ADMINISTRADOR not in principal.roles
    ):
        try:
            # Ser propietario con rol Cliente también da visibilidad en MS2;
            # esa lectura no sustituye la asignación como Mecánico.
            verificador.verificar_creacion_presupuesto(body.orden_id, token, principal)
        except OrdenNoVisible as exc:
            raise RecursoNoEncontrado(f"Orden {body.orden_id} no existe") from exc
        # ServicioOrdenesNoDisponible viaja al manejador global de MS3 (503).
    resultado = casos.registrar_movimiento(uow, body, usuario_id=principal.usuario_id)
    if resultado.repetido:
        response.status_code = status.HTTP_200_OK
    return resultado


@router.get("/movimientos", response_model=PaginaMovimientos,
            summary="Movimientos (más recientes primero)",
            responses={**_401, **_403}, dependencies=[Depends(_personal)])
def listar_movimientos(
    repuesto_id: int | None = Query(default=None, gt=0),
    orden_id: int | None = Query(default=None, gt=0),
    tipo: TipoMovimiento | None = Query(default=None),
    proveedor_id: int | None = Query(default=None, gt=0,
                                     description="Ingresos entregados por ese proveedor"),
    desde: int = Query(default=0, ge=0),
    limite: int = Query(default=50, ge=1, le=LIMITE_MAXIMO),
    uow: UnidadDeTrabajo = Depends(obtener_unidad_de_trabajo),
) -> PaginaMovimientos:
    total, movimientos = casos.listar_movimientos(
        uow, repuesto_id=repuesto_id, orden_id=orden_id, tipo=tipo, proveedor_id=proveedor_id,
        desde=desde, limite=limite)
    return PaginaMovimientos(total=total, desde=desde, limite=limite,
                             movimientos=[MovimientoSalida.model_validate(m) for m in movimientos])


@router.get("/stock/{repuesto_id}", response_model=StockSalida,
            summary="Stock físico, comprometido por orden y disponible",
            responses={**_401, **_403, **_404}, dependencies=[Depends(_personal)])
def stock(repuesto_id: int = Path(gt=0),
          uow: UnidadDeTrabajo = Depends(obtener_unidad_de_trabajo)) -> StockSalida:
    return presentar_stock(consultar_stock(ConsultaStockSQL(uow), repuesto_id))


@router.get("/alertas", response_model=PaginaAlertas,
            summary="Repuestos con stock bajo su umbral efectivo (los que más faltan primero)",
            responses={**_401, **_403}, dependencies=[Depends(_personal)])
def alertas(uow: UnidadDeTrabajo = Depends(obtener_unidad_de_trabajo)) -> PaginaAlertas:
    return presentar_alertas(*consultar_alertas(ConsultaStockSQL(uow)))


@router.get("/umbral-general", response_model=UmbralGeneralSalida,
            summary="Umbral general vigente (null si aún no se configura)",
            responses={**_401, **_403}, dependencies=[Depends(_personal)])
def ver_umbral_general(uow: UnidadDeTrabajo = Depends(obtener_unidad_de_trabajo)) -> UmbralGeneralSalida:
    return casos.obtener_umbral_general(uow)


@router.put("/umbral-general", response_model=UmbralGeneralSalida,
            summary="Configurar el umbral general (queda en el historial)",
            responses={**_401, status.HTTP_403_FORBIDDEN: {"description": "Solo Administrador"},
                       422: {"description": "Valor inválido"}})
def cambiar_umbral_general(
    body: UmbralGeneralEntrada,
    uow: UnidadDeTrabajo = Depends(obtener_unidad_de_trabajo),
    principal: PrincipalAutenticado = Depends(_administrador),
) -> UmbralGeneralSalida:
    return casos.cambiar_umbral_general(uow, valor=body.umbral_general,
                                        administrador_id=principal.usuario_id,
                                        observacion=body.observacion)


@router.get("/historial-umbral", response_model=list[CambioUmbral],
            summary="Cambios de umbral (general y/o de un repuesto), más recientes primero",
            responses={**_401, **_403, **_404}, dependencies=[Depends(_personal)])
def historial_umbral(
    repuesto_id: int | None = Query(default=None, gt=0),
    solo_general: bool = Query(default=False),
    limite: int = Query(default=50, ge=1, le=LIMITE_MAXIMO),
    uow: UnidadDeTrabajo = Depends(obtener_unidad_de_trabajo),
) -> list[CambioUmbral]:
    return casos.historial_umbral(uow, repuesto_id=repuesto_id, solo_general=solo_general,
                                  limite=limite)


@router.post(
    "/disponibilidad", response_model=ResultadoDisponibilidad,
    summary="Validar si alcanza el stock antes de usar repuestos",
    description=(
        "No mueve stock: responde si cada repuesto alcanza y cuántas unidades faltan. "
        "Con `orden_id` cuenta como disponible lo que esa orden ya reservó y descuenta "
        "lo reservado por otras órdenes."
    ),
    responses={**_401, **_403,
               _404_REPUESTOS: {"description": "Algún repuesto no existe; orden inexistente o no asignada al mecánico"},
               status.HTTP_503_SERVICE_UNAVAILABLE: {"description": "MS2 no disponible para validar la orden del mecánico"},
               422: {"description": "Datos inválidos"}},
)
def validar_disponibilidad(
    body: ConsultaDisponibilidad, uow: UnidadDeTrabajo = Depends(obtener_unidad_de_trabajo),
    principal: PrincipalAutenticado = Depends(_personal),
    token: str = Depends(obtener_token_bearer),
    verificador: VerificadorOrdenes = Depends(obtener_verificador_ordenes),
) -> ResultadoDisponibilidad:
    if body.orden_id is not None:
        _exigir_orden_asignada_al_mecanico(body.orden_id, token, principal, verificador)
    requeridos = acumular_requeridos((item.repuesto_id, item.cantidad) for item in body.items)
    inventario = ConsultaInventarioSQL(uow, False, None)
    repuestos = consultar_disponibilidad(inventario, requeridos, body.orden_id)
    return presentar_disponibilidad(DisponibilidadConsultada(body.orden_id, repuestos))


@router.get(
    "/ordenes/{orden_id}/disponibilidad", response_model=ResultadoDisponibilidad,
    summary="Validar el stock para lo que falta usar del presupuesto aprobado de una orden",
    description=(
        "Requerido = repuestos de la versión aprobada vigente − lo ya consumido por la orden. "
        "Sirve para saber si una orden en 'Esperando repuestos' ya puede continuar."
    ),
    responses={**_401, **_403,
               _404_REPUESTOS: {"description": "La orden no tiene presupuesto, no existe o no está asignada al mecánico"},
               status.HTTP_409_CONFLICT: {"description": "La orden no tiene un presupuesto aprobado"},
               status.HTTP_503_SERVICE_UNAVAILABLE: {"description": "MS2 no disponible para validar la orden del mecánico"}},
)
def disponibilidad_de_orden(
    orden_id: int = Path(gt=0), uow: UnidadDeTrabajo = Depends(obtener_unidad_de_trabajo),
    principal: PrincipalAutenticado = Depends(_personal),
    token: str = Depends(obtener_token_bearer),
    verificador: VerificadorOrdenes = Depends(obtener_verificador_ordenes),
) -> ResultadoDisponibilidad:
    _exigir_orden_asignada_al_mecanico(orden_id, token, principal, verificador)
    inventario = ConsultaInventarioSQL(uow, False, None)
    resultado = consultar_disponibilidad_de_orden(
        inventario, ConsultaPresupuestoVigenteSQL(uow), inventario, orden_id,
    )
    return presentar_disponibilidad(resultado)


_409_STOCK = {status.HTTP_409_CONFLICT: {
    "model": RechazoStock,
    "description": "Stock insuficiente: `faltantes` por repuesto; no se aplicó nada"}}


@router.post(
    "/ordenes/{orden_id}/reserva", response_model=ResultadoReserva,
    summary="Reservar lo que falta usar del presupuesto aprobado (todo o nada)",
    description=(
        "Ajusta la reserva de la orden a lo pendiente de su presupuesto aprobado: reserva lo que "
        "falta y libera lo que sobra. Si algún repuesto no alcanza no reserva nada y responde "
        "`reservado: false` con los faltantes (la orden sigue esperando repuestos)."
    ),
    responses={**_401, **_403,
               _404_REPUESTOS: {"description": "La orden no tiene presupuesto, no existe o no está asignada al mecánico"},
               status.HTTP_409_CONFLICT: {"description": "La orden no tiene un presupuesto aprobado"},
               status.HTTP_503_SERVICE_UNAVAILABLE: {"description": "MS2 no disponible para validar la orden del mecánico"}},
)
def reservar(
    orden_id: int = Path(gt=0), uow: UnidadDeTrabajo = Depends(obtener_unidad_de_trabajo),
    principal: PrincipalAutenticado = Depends(_personal),
    token: str = Depends(obtener_token_bearer),
    verificador: VerificadorOrdenes = Depends(obtener_verificador_ordenes),
) -> ResultadoReserva:
    _exigir_orden_asignada_al_mecanico(orden_id, token, principal, verificador)
    return reservas.reservar_presupuesto_aprobado(uow, orden_id, usuario_id=principal.usuario_id)


@router.post(
    "/ordenes/{orden_id}/consumos", response_model=ResultadoOperacionOrden,
    status_code=status.HTTP_201_CREATED,
    summary="Descontar varios repuestos usados en la orden (todo o nada)",
    description=(
        "Usa primero lo reservado por la orden y el resto debe estar libre; nunca toma lo "
        "reservado por otra orden. Reenviar la misma `clave_operacion` devuelve lo ya aplicado "
        "con 200 y `repetido: true`."
    ),
    responses={**_401, **_403, **_409_STOCK,
               _404_REPUESTOS: {"description": "Algún repuesto no existe; orden inexistente o no asignada al mecánico"},
               status.HTTP_200_OK: {"description": "Clave repetida: no se descontó de nuevo"},
               status.HTTP_503_SERVICE_UNAVAILABLE: {"description": "MS2 no disponible para validar la orden del mecánico"},
               422: {"description": "Datos inválidos"}},
)
def consumir(
    body: ConsumoOrden, response: Response, orden_id: int = Path(gt=0),
    uow: UnidadDeTrabajo = Depends(obtener_unidad_de_trabajo),
    principal: PrincipalAutenticado = Depends(_personal),
    token: str = Depends(obtener_token_bearer),
    verificador: VerificadorOrdenes = Depends(obtener_verificador_ordenes),
) -> ResultadoOperacionOrden:
    _exigir_orden_asignada_al_mecanico(orden_id, token, principal, verificador)
    resultado = reservas.consumir_para_orden(
        uow, orden_id, acumular_requeridos((item.repuesto_id, item.cantidad) for item in body.items),
        usuario_id=principal.usuario_id, clave_operacion=body.clave_operacion)
    if resultado.repetido:
        response.status_code = status.HTTP_200_OK
    return resultado


@router.post(
    "/ordenes/{orden_id}/liberacion", response_model=ResultadoOperacionOrden,
    summary="Liberar todo lo reservado por la orden (p. ej. al cancelarla)",
    responses={**_401, **_403,
               status.HTTP_404_NOT_FOUND: {"description": "Orden inexistente o no asignada al mecánico"},
               status.HTTP_503_SERVICE_UNAVAILABLE: {"description": "MS2 no disponible para validar la orden del mecánico"},
               422: {"description": "Datos inválidos"}},
)
def liberar(
    body: LiberacionOrden, orden_id: int = Path(gt=0),
    uow: UnidadDeTrabajo = Depends(obtener_unidad_de_trabajo),
    principal: PrincipalAutenticado = Depends(_personal),
    token: str = Depends(obtener_token_bearer),
    verificador: VerificadorOrdenes = Depends(obtener_verificador_ordenes),
) -> ResultadoOperacionOrden:
    _exigir_orden_asignada_al_mecanico(orden_id, token, principal, verificador)
    return reservas.liberar_orden(uow, orden_id, usuario_id=principal.usuario_id,
                                  clave_operacion=body.clave_operacion)


_solo_administrador = requerir_roles(NombreRol.ADMINISTRADOR)


@router.post(
    "/ordenes/{orden_id}/disponibilidad",
    response_model=DisponibilidadRepuestosRespuesta,
    summary="Reservar stock libre y continuar una orden",
    description=(
        "Solo Administrador. MS3 compara las cantidades enteras del alcance "
        "aprobado con el stock libre (stock físico menos compromisos de otras "
        "órdenes), registra los compromisos de forma idempotente y solicita a "
        "MS2 la transición auditada Esperando repuestos → En reparación."
    ),
    responses={
        401: {"description": "JWT ausente o inválido"},
        403: {"description": "Se requiere rol Administrador"},
        404: {"description": "Presupuesto u orden inexistente"},
        409: {"description": "Stock libre insuficiente o estado incompatible"},
        422: {"description": "Los repuestos deben estar expresados en unidades enteras"},
        503: {"description": "Reserva persistida; aplicación en MS2 pendiente de reintento"},
    },
)
def confirmar_disponibilidad(
    orden_id: int = Path(gt=0),
    uow: UnidadDeTrabajo = Depends(obtener_unidad_de_trabajo),
    principal: PrincipalAutenticado = Depends(_solo_administrador),
    token: str = Depends(obtener_token_bearer),
    coordinador: CoordinadorDisponibilidadRepuestos = Depends(
        obtener_coordinador_disponibilidad_repuestos
    ),
) -> DisponibilidadRepuestosRespuesta:
    try:
        reserva = reservar_repuestos_aprobados(
            uow, orden_id=orden_id, actor_usuario_id=principal.usuario_id,
        )
    except RepuestosInsuficientesError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={"mensaje": exc.mensaje, "faltantes": exc.faltantes},
        ) from exc
    except ConflictoDeDatos as exc:
        raise HTTPException(status_code=exc.codigo_http, detail=exc.mensaje) from exc

    try:
        aplicar_reserva_en_ms2(
            ReservaDisponibilidadSQL(uow), coordinador, orden_id=orden_id,
            clave_operacion=str(reserva["clave_operacion"]),
            actor_usuario_id=principal.usuario_id, token=token,
        )
    except ReservaRepuestosNoAplicableError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="MS2 rechazó el cambio de estado; la reserva se liberó con un movimiento compensatorio",
        ) from exc
    except AplicacionDisponibilidadPendienteError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={
                "mensaje": "La reserva quedó registrada, pero MS2 no confirmó el cambio de estado",
                "orden_id": exc.orden_id,
                "clave_operacion": exc.clave_operacion,
                "reintento": f"/api/inventario/ordenes/{orden_id}/disponibilidad",
            },
        ) from exc
    return DisponibilidadRepuestosRespuesta.model_validate(reserva)



@router.get(
    "/ordenes/{orden_id}/disponibilidad/{clave_operacion}",
    response_model=DisponibilidadRepuestosVerificada,
    summary="Verificar una reserva antes de iniciar reparación en MS2",
    include_in_schema=False,
)
def verificar_disponibilidad(
    orden_id: int = Path(gt=0),
    clave_operacion: str = Path(min_length=1, max_length=100),
    uow: UnidadDeTrabajo = Depends(obtener_unidad_de_trabajo),
    _: PrincipalAutenticado = Depends(_solo_administrador),
) -> dict[str, object]:
    try:
        return verificar_reserva_confirmada(
            uow, orden_id=orden_id, clave_operacion=clave_operacion,
        )
    except ConflictoDeDatos as exc:
        raise HTTPException(status_code=409, detail=exc.mensaje) from exc
