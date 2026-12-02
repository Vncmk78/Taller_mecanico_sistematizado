"""Endpoints de presupuestos (MS3).

    POST /presupuestos                                         crear (versión 1 en borrador)
    GET  /presupuestos?orden_id=&desde=&limite=                listar / buscar por orden
    GET  /presupuestos/{presupuesto_id}                        detalle con sus versiones
    GET  /presupuestos/{presupuesto_id}/versiones/{n}          una versión
    POST /presupuestos/{presupuesto_id}/versiones              nueva versión (sin sobrescribir)
    POST /presupuestos/{presupuesto_id}/modificacion           modificar lo aprobado (nueva versión)
    PUT  /presupuestos/{presupuesto_id}/versiones/{n}/items    reemplazar ítems (solo borrador)
    POST /presupuestos/{presupuesto_id}/versiones/{n}/envio    enviar al cliente (Administrador)
    POST /presupuestos/{presupuesto_id}/versiones/{n}/decision aprobar / rechazar (Cliente dueño)

Acceso (§4.3):
- Mecánico y Administrador: crean, consultan y editan borradores.
- Administrador: revisa precios y envía.
- Cliente: solo presupuestos de SUS órdenes (MS3 lo confirma con MS2
  reenviando su JWT) y solo versiones ya enviadas; decide sobre la última.

Conexión con la orden (MS2, §8): toda escritura verifica la orden en MS2 con
el JWT de quien llama (visibilidad por rol) y lee su estado:
- orden Entregada o Cancelada → 409 (y se liberan las unidades que aún tenía
  reservadas);
- la primera decisión solo cabe con la orden en "Esperando aprobación de
  presupuesto" (3) → si no, 409.

Errores: 404 recurso inexistente o ajeno, 409 conflicto de estado de la versión
o de la orden, 422 datos o regla inválida, 503 MS2 no disponible para validar la orden.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Path, Query, status

from services.ms3_presupuestos.infrastructure.dependencies import (
    obtener_principal_actual,
    obtener_token_bearer,
    obtener_unidad_de_trabajo,
    requerir_roles,
)
from services.ms3_presupuestos.adapters.outbound.integrations.cliente_ms2 import (
    CoordinadorOrdenes,
    CoordinadorEnviosPresupuesto,
    OrdenNoVisible,
    OrdenVisible,
    ServicioOrdenesNoDisponible,
    VerificadorOrdenes,
    obtener_verificador_ordenes,
    obtener_coordinador_ordenes,
    obtener_coordinador_envios_presupuesto,
)
from services.ms3_presupuestos.adapters.outbound.persistence import ConflictoDeDatos, RecursoNoEncontrado, UnidadDeTrabajo
from services.ms3_presupuestos.adapters.outbound.persistence.repositorios import LIMITE_MAXIMO
from services.ms3_presupuestos.adapters.inbound.http.schemas.presupuesto import (
    DecisionEntrada,
    ItemsVersion,
    Modificacion,
    NuevaVersion,
    PaginaPresupuestos,
    PresupuestoCrear,
    PresupuestoDetalle,
    ResultadoOperacion,
    VersionDetalle,
)
from services.ms3_presupuestos.services import presupuestos as casos
from shared.auth import NombreRol, PrincipalAutenticado
from shared.contratos_decisiones import (
    AprobacionInicialOrdenVerificada, AplicacionDecisionRespuesta, AplicacionEnvioPresupuestoRespuesta,
    DecisionAplicacionPendiente, DecisionPresupuestoVerificada,
    EnvioPresupuestoVerificado,
)

router = APIRouter(prefix="/presupuestos", tags=["presupuestos"])

_ROLES_PERSONAL = frozenset({NombreRol.MECANICO, NombreRol.ADMINISTRADOR})
_personal_del_taller = requerir_roles(NombreRol.MECANICO, NombreRol.ADMINISTRADOR)
_solo_administrador = requerir_roles(NombreRol.ADMINISTRADOR)
_solo_cliente = requerir_roles(NombreRol.CLIENTE)
_cualquier_rol = requerir_roles(NombreRol.CLIENTE, NombreRol.MECANICO, NombreRol.ADMINISTRADOR)

_401 = {status.HTTP_401_UNAUTHORIZED: {"description": "JWT ausente, inválido o expirado"}}
_403_PERSONAL = {status.HTTP_403_FORBIDDEN: {"description": "Se requiere rol Mecánico o Administrador"}}
_NO_EXISTE = {status.HTTP_404_NOT_FOUND: {"description": "Presupuesto o versión inexistente (o ajeno)"}}
_503 = {status.HTTP_503_SERVICE_UNAVAILABLE: {"description": "MS2 no disponible para validar la orden"}}
_ERRORES_COMUNES = {**_401, **_403_PERSONAL}

IdPresupuesto = Path(gt=0, description="presupuesto_id")
NumeroVersion = Path(ge=1, description="Número de versión (1, 2, 3...)")


def _es_personal(principal: PrincipalAutenticado) -> bool:
    return bool(_ROLES_PERSONAL & principal.roles)


def _exigir_orden_del_cliente(
    uow: UnidadDeTrabajo, orden_id: int, presupuesto_id: int | None, token: str,
    verificador: VerificadorOrdenes, *, solo_propietario: bool = False,
) -> OrdenVisible | None:
    """404 si la orden no es del cliente: no se revela si el presupuesto existe."""
    uow.liberar_conexion()  # sin transacción abierta mientras responde MS2
    try:
        if solo_propietario:
            return verificador.verificar_propiedad(orden_id, token)
        return verificador.verificar_acceso(orden_id, token)
    except OrdenNoVisible as exc:
        recurso = f"Presupuesto {presupuesto_id}" if presupuesto_id else f"Orden {orden_id}"
        raise RecursoNoEncontrado(f"{recurso} no existe") from exc


def _estado(orden: OrdenVisible | None) -> int | None:
    return orden.estado_codigo if orden is not None else None


def _exigir_orden_abierta(
    uow: UnidadDeTrabajo, orden: OrdenVisible | None, orden_id: int, usuario_id: int,
) -> None:
    """409 si la orden está Entregada o Cancelada; antes libera lo que tenía reservado."""
    if casos.orden_cerrada(_estado(orden)):
        casos.liberar_reservas_de_orden_cerrada(uow, orden_id, usuario_id=usuario_id)
    casos.exigir_orden_abierta(orden_id, _estado(orden))


def _orden_para_el_personal(
    uow: UnidadDeTrabajo, orden_id: int, presupuesto_id: int | None, token: str,
    verificador: VerificadorOrdenes, principal: PrincipalAutenticado,
) -> None:
    """Exige asignación al Mecánico (salvo Administrador) y orden abierta."""
    uow.liberar_conexion()
    try:
        orden = verificador.verificar_creacion_presupuesto(orden_id, token, principal)
    except OrdenNoVisible as exc:
        recurso = f"Presupuesto {presupuesto_id}" if presupuesto_id else f"Orden {orden_id}"
        raise RecursoNoEncontrado(f"{recurso} no existe") from exc
    _exigir_orden_abierta(uow, orden, orden_id, principal.usuario_id)


# ------------------------------------------------------------------ crear --

@router.post(
    "",
    response_model=PresupuestoDetalle,
    status_code=status.HTTP_201_CREATED,
    summary="Crear el presupuesto de una orden (versión 1 en borrador)",
    responses={
        **_ERRORES_COMUNES,
        **_503,
        404: {"description": "Orden inexistente o no asignada al mecánico"},
        status.HTTP_409_CONFLICT: {"description": "La orden ya tiene presupuesto o está "
                                                  "entregada/cancelada"},
        422: {"description": "Ítems inválidos o repuesto inexistente"},
    },
)
def crear(
    body: PresupuestoCrear,
    uow: UnidadDeTrabajo = Depends(obtener_unidad_de_trabajo),
    principal: PrincipalAutenticado = Depends(_personal_del_taller),
    token: str = Depends(obtener_token_bearer),
    verificador: VerificadorOrdenes = Depends(obtener_verificador_ordenes),
) -> PresupuestoDetalle:
    # La orden debe existir en MS2, estar asignada al mecánico (el
    # administrador presupuesta cualquiera) y no estar entregada ni cancelada.
    try:
        orden = verificador.verificar_creacion_presupuesto(body.orden_id, token, principal)
    except OrdenNoVisible as exc:
        raise RecursoNoEncontrado(f"Orden {body.orden_id} no existe") from exc
    _exigir_orden_abierta(uow, orden, body.orden_id, principal.usuario_id)
    presupuesto = casos.crear_presupuesto(
        uow, orden_id=body.orden_id, items=body.items, creado_por_id=principal.usuario_id
    )
    return casos.a_detalle(presupuesto)


# -------------------------------------------------------------- consultas --

@router.get(
    "",
    response_model=PaginaPresupuestos,
    summary="Listar presupuestos (más recientes primero) o buscar el de una orden",
    description="El cliente debe indicar `orden_id` de una orden suya y solo ve versiones enviadas.",
    responses={**_401, **_503, status.HTTP_403_FORBIDDEN: {"description": "Rol no permitido"}},
)
def listar(
    orden_id: int | None = Query(default=None, gt=0, description="Filtra por orden (MS2)"),
    desde: int = Query(default=0, ge=0),
    limite: int = Query(default=50, ge=1, le=LIMITE_MAXIMO),
    uow: UnidadDeTrabajo = Depends(obtener_unidad_de_trabajo),
    principal: PrincipalAutenticado = Depends(_cualquier_rol),
    token: str = Depends(obtener_token_bearer),
    verificador: VerificadorOrdenes = Depends(obtener_verificador_ordenes),
) -> PaginaPresupuestos:
    if _es_personal(principal):
        total, encontrados = casos.listar_presupuestos(
            uow, orden_id=orden_id, desde=desde, limite=limite
        )
        resumenes = [casos.a_resumen(p) for p in encontrados]
        return PaginaPresupuestos(total=total, desde=desde, limite=limite, presupuestos=resumenes)

    if orden_id is None:
        raise HTTPException(
            status_code=422,
            detail="Indique orden_id para consultar el presupuesto de su orden",
        )
    _exigir_orden_del_cliente(uow, orden_id, None, token, verificador)
    _, encontrados = casos.listar_presupuestos(uow, orden_id=orden_id, desde=0, limite=1)
    visibles = [casos.a_resumen(p, solo_enviadas=True)
                for p in encontrados if any(v.enviada for v in p.versiones)]
    return PaginaPresupuestos(total=len(visibles), desde=0, limite=limite, presupuestos=visibles)


@router.get(
    "/ordenes/{orden_id}/primera-aprobacion",
    response_model=AprobacionInicialOrdenVerificada,
    summary="Comprobar si una orden tiene una aprobación inicial persistida",
    description=(
        "Solo Administrador o Cliente propietario. Consulta el registro persistido "
        "en MS3, incluso si MS2 aún no alcanzó a aplicar la transición."
    ),
    responses={**_401, **_NO_EXISTE, **_503,
               403: {"description": "Se requiere Administrador o Cliente propietario"}},
)
def consultar_aprobacion_inicial_orden(
    orden_id: int = Path(gt=0),
    uow: UnidadDeTrabajo = Depends(obtener_unidad_de_trabajo),
    principal: PrincipalAutenticado = Depends(requerir_roles(NombreRol.CLIENTE, NombreRol.ADMINISTRADOR)),
    token: str = Depends(obtener_token_bearer),
    verificador: VerificadorOrdenes = Depends(obtener_verificador_ordenes),
) -> AprobacionInicialOrdenVerificada:
    try:
        if NombreRol.ADMINISTRADOR in principal.roles:
            verificador.verificar_acceso(orden_id, token)
        else:
            verificador.verificar_propiedad(orden_id, token)
    except OrdenNoVisible as exc:
        raise HTTPException(status_code=404, detail="Orden no encontrada") from exc
    except ServicioOrdenesNoDisponible as exc:
        raise HTTPException(status_code=503, detail="No fue posible verificar la orden") from exc
    return AprobacionInicialOrdenVerificada(
        orden_id=orden_id,
        aprobacion_registrada=casos.existe_aprobacion_inicial(uow, orden_id=orden_id),
    )


@router.get(
    "/{presupuesto_id}",
    response_model=PresupuestoDetalle,
    summary="Detalle de un presupuesto con sus versiones",
    description="El cliente solo ve presupuestos de sus órdenes y solo las versiones enviadas.",
    responses={**_401, **_NO_EXISTE, **_503},
)
def detalle(
    presupuesto_id: int = IdPresupuesto,
    uow: UnidadDeTrabajo = Depends(obtener_unidad_de_trabajo),
    principal: PrincipalAutenticado = Depends(_cualquier_rol),
    token: str = Depends(obtener_token_bearer),
    verificador: VerificadorOrdenes = Depends(obtener_verificador_ordenes),
) -> PresupuestoDetalle:
    presupuesto = casos.obtener_presupuesto(uow, presupuesto_id)
    if _es_personal(principal):
        return casos.a_detalle(presupuesto)
    _exigir_orden_del_cliente(uow, presupuesto.orden_id, presupuesto_id, token, verificador)
    return casos.a_detalle(presupuesto, solo_enviadas=True)


@router.get(
    "/{presupuesto_id}/versiones/{numero}",
    response_model=VersionDetalle,
    summary="Una versión del presupuesto con sus ítems y decisión",
    responses={**_401, **_NO_EXISTE, **_503},
)
def version(
    presupuesto_id: int = IdPresupuesto,
    numero: int = NumeroVersion,
    uow: UnidadDeTrabajo = Depends(obtener_unidad_de_trabajo),
    principal: PrincipalAutenticado = Depends(_cualquier_rol),
    token: str = Depends(obtener_token_bearer),
    verificador: VerificadorOrdenes = Depends(obtener_verificador_ordenes),
) -> VersionDetalle:
    if _es_personal(principal):
        return casos.a_version_detalle(casos.obtener_version(uow, presupuesto_id, numero))
    presupuesto = casos.obtener_presupuesto(uow, presupuesto_id)
    _exigir_orden_del_cliente(uow, presupuesto.orden_id, presupuesto_id, token, verificador)
    return casos.a_version_detalle(
        casos.obtener_version(uow, presupuesto_id, numero, solo_enviadas=True)
    )


# ---------------------------------------------------------- nueva versión --

@router.post(
    "/{presupuesto_id}/versiones",
    response_model=PresupuestoDetalle,
    status_code=status.HTTP_201_CREATED,
    summary="Crear la versión siguiente sin sobrescribir las anteriores",
    description=(
        "Corrige una versión enviada o propone una modificación tras una aprobación. "
        "Copia los ítems de la última versión (o de `copiar_de`) salvo que se envíen "
        "`items`. Las versiones previas quedan intactas en el historial."
    ),
    responses={
        **_ERRORES_COMUNES,
        **_NO_EXISTE,
        status.HTTP_409_CONFLICT: {
            "description": "Ya hay un borrador abierto o el servicio fue cancelado"
        },
        422: {"description": "Ítems inválidos o repuesto inexistente"},
    },
)
def crear_version(
    body: NuevaVersion | None = None,
    presupuesto_id: int = IdPresupuesto,
    uow: UnidadDeTrabajo = Depends(obtener_unidad_de_trabajo),
    principal: PrincipalAutenticado = Depends(_personal_del_taller),
    token: str = Depends(obtener_token_bearer),
    verificador: VerificadorOrdenes = Depends(obtener_verificador_ordenes),
) -> PresupuestoDetalle:
    body = body or NuevaVersion()
    presupuesto = casos.obtener_presupuesto(uow, presupuesto_id)
    _orden_para_el_personal(uow, presupuesto.orden_id, presupuesto_id, token, verificador, principal)
    casos.crear_version(
        uow, presupuesto_id=presupuesto_id, creado_por_id=principal.usuario_id,
        items=body.items, copiar_de=body.copiar_de,
    )
    return casos.a_detalle(casos.obtener_presupuesto(uow, presupuesto_id))


@router.post(
    "/{presupuesto_id}/modificacion",
    response_model=PresupuestoDetalle,
    status_code=status.HTTP_201_CREATED,
    summary="Modificar el presupuesto aprobado (crea obligatoriamente una nueva versión)",
    description=(
        "La versión aprobada queda bloqueada y sigue vigente hasta que el cliente apruebe "
        "la modificación. Sin `items`, la nueva versión es una copia editable de la "
        "aprobada; se ajusta con `PUT .../versiones/{n}/items` y se envía como siempre."
    ),
    responses={
        **_ERRORES_COMUNES,
        **_NO_EXISTE,
        **_503,
        status.HTTP_409_CONFLICT: {
            "description": "No hay versión aprobada, ya hay un borrador abierto o la orden está "
                           "entregada/cancelada"
        },
        422: {"description": "Ítems inválidos o repuesto inexistente"},
    },
)
def crear_modificacion(
    body: Modificacion | None = None,
    presupuesto_id: int = IdPresupuesto,
    uow: UnidadDeTrabajo = Depends(obtener_unidad_de_trabajo),
    principal: PrincipalAutenticado = Depends(_personal_del_taller),
    token: str = Depends(obtener_token_bearer),
    verificador: VerificadorOrdenes = Depends(obtener_verificador_ordenes),
) -> PresupuestoDetalle:
    body = body or Modificacion()
    presupuesto = casos.obtener_presupuesto(uow, presupuesto_id)
    _orden_para_el_personal(uow, presupuesto.orden_id, presupuesto_id, token, verificador, principal)
    casos.crear_modificacion(uow, presupuesto_id=presupuesto_id,
                             creado_por_id=principal.usuario_id, items=body.items)
    return casos.a_detalle(casos.obtener_presupuesto(uow, presupuesto_id))


# --------------------------------------------------------- editar borrador --

@router.put(
    "/{presupuesto_id}/versiones/{numero}/items",
    response_model=VersionDetalle,
    summary="Reemplazar los ítems de una versión en borrador",
    responses={
        **_ERRORES_COMUNES,
        **_NO_EXISTE,
        status.HTTP_409_CONFLICT: {"description": "La versión ya fue enviada (congelada)"},
        422: {"description": "Ítems inválidos o repuesto inexistente"},
    },
)
def reemplazar_items(
    body: ItemsVersion,
    presupuesto_id: int = IdPresupuesto,
    numero: int = NumeroVersion,
    uow: UnidadDeTrabajo = Depends(obtener_unidad_de_trabajo),
    principal: PrincipalAutenticado = Depends(_personal_del_taller),
    token: str = Depends(obtener_token_bearer),
    verificador: VerificadorOrdenes = Depends(obtener_verificador_ordenes),
) -> VersionDetalle:
    presupuesto = casos.obtener_presupuesto(uow, presupuesto_id)
    _orden_para_el_personal(uow, presupuesto.orden_id, presupuesto_id, token, verificador, principal)
    version_editada = casos.reemplazar_items(
        uow, presupuesto_id=presupuesto_id, numero=numero, items=body.items
    )
    return casos.a_version_detalle(version_editada)


# ----------------------------------------------- operaciones transaccionales --

@router.post(
    "/{presupuesto_id}/versiones/{numero}/envio",
    response_model=ResultadoOperacion,
    summary="Enviar la versión al cliente (queda congelada)",
    description=(
        "Solo Administrador. La versión debe ser la última, estar en borrador y tener "
        "ítems con precio. El primer envío coordina la transición de la orden con MS2; "
        "`efecto_en_orden` es `esperando_aprobacion` y `aplicacion_en_orden` confirma "
        "el estado e historial. Si falla la coordinación, el envío queda guardado y "
        "se responde 503 con una ruta de reintento idempotente. `null` si es una "
        "modificación posterior a una aprobación; esa modificación no cancela ni "
        "invalida el alcance previamente autorizado."
    ),
    responses={
        **_401,
        **_NO_EXISTE,
        status.HTTP_403_FORBIDDEN: {"description": "Se requiere rol Administrador"},
        status.HTTP_409_CONFLICT: {"description": "Ya enviada o no es la última versión"},
        422: {"description": "Sin ítems o con ítems sin precio"},
        503: {"description": "El envío se guardó, pero falta confirmar el efecto en MS2"},
    },
)
def enviar(
    presupuesto_id: int = IdPresupuesto,
    numero: int = NumeroVersion,
    uow: UnidadDeTrabajo = Depends(obtener_unidad_de_trabajo),
    principal: PrincipalAutenticado = Depends(_solo_administrador),
    token: str = Depends(obtener_token_bearer),
    verificador: VerificadorOrdenes = Depends(obtener_verificador_ordenes),
    coordinador: CoordinadorEnviosPresupuesto = Depends(obtener_coordinador_envios_presupuesto),
) -> ResultadoOperacion:
    presupuesto = casos.obtener_presupuesto(uow, presupuesto_id)
    _orden_para_el_personal(uow, presupuesto.orden_id, presupuesto_id, token, verificador, principal)
    resultado = casos.enviar_version(uow, presupuesto_id=presupuesto_id, numero=numero)
    if resultado.efecto_en_orden == "esperando_aprobacion":
        uow.liberar_conexion()  # MS2 consulta de vuelta a MS3
        resultado.aplicacion_en_orden = coordinador.aplicar(
            resultado.presupuesto.orden_id, presupuesto_id, token,
        )
    return resultado


@router.get(
    "/{presupuesto_id}/envio-inicial",
    response_model=EnvioPresupuestoVerificado,
    summary="Verificar el envío inicial para la coordinación con MS2",
    responses={**_401, **_NO_EXISTE, 409: {"description": "No hay envío inicial pendiente"}},
    dependencies=[Depends(_solo_administrador)],
)
def verificar_envio_inicial(
    presupuesto_id: int = IdPresupuesto,
    uow: UnidadDeTrabajo = Depends(obtener_unidad_de_trabajo),
) -> EnvioPresupuestoVerificado:
    return casos.consultar_envio_inicial(uow, presupuesto_id=presupuesto_id)


@router.post(
    "/{presupuesto_id}/envio-inicial/aplicacion",
    response_model=AplicacionEnvioPresupuestoRespuesta,
    summary="Reintentar la aplicación del envío inicial en MS2",
    description=(
        "Solo Administrador. Reintenta aplicar en MS2 el envío inicial ya guardado; "
        "no vuelve a enviar la versión ni crea otro evento. Si MS2 ya confirmó, "
        "devuelve la aplicación e historial existentes. Si la verificación todavía "
        "falla, responde 503 y conserva el envío para un nuevo reintento."
    ),
    responses={
        **_401, **_NO_EXISTE,
        403: {"description": "Se requiere rol Administrador"},
        409: {"description": "El envío no está pendiente de aplicación"},
        503: {"description": "El envío está guardado; falta confirmar su efecto en MS2"},
    },
    dependencies=[Depends(_solo_administrador)],
)
def reintentar_aplicacion_envio(
    presupuesto_id: int = IdPresupuesto,
    uow: UnidadDeTrabajo = Depends(obtener_unidad_de_trabajo),
    token: str = Depends(obtener_token_bearer),
    coordinador: CoordinadorEnviosPresupuesto = Depends(obtener_coordinador_envios_presupuesto),
) -> AplicacionEnvioPresupuestoRespuesta:
    envio = casos.consultar_envio_inicial(uow, presupuesto_id=presupuesto_id)
    uow.liberar_conexion()  # MS2 consulta de vuelta a MS3
    return coordinador.aplicar(envio.orden_id, presupuesto_id, token)


@router.post(
    "/{presupuesto_id}/versiones/{numero}/decision",
    response_model=ResultadoOperacion,
    status_code=status.HTTP_201_CREATED,
    summary="Aprobar o rechazar la versión enviada (cliente dueño de la orden)",
    description=(
        "Todo rechazo exige `motivo`. Rechazar antes de la primera aprobación cancela el "
        "servicio y exige `confirmar_cancelacion: true` (efecto `cancelado`). Aprobar da "
        "`en_reparacion` o `esperando_repuestos` según el stock. Rechazar una modificación "
        "posterior conserva la aprobación vigente (efecto `null`). MS3 confirma primero "
        "la decisión; en la primera decisión solicita a MS2 su aplicación idempotente. "
        "Un 503 con decision_id permite reintentar la aplicación sin volver a decidir."
    ),
    responses={
        **_401,
        **_NO_EXISTE,
        **_503,
        status.HTTP_403_FORBIDDEN: {"description": "Se requiere rol Cliente"},
        status.HTTP_409_CONFLICT: {"description": "No enviada, ya decidida o reemplazada"},
        422: {"description": "Rechazo sin motivo o sin confirmar la cancelación"},
        503: {"description": "MS2 no disponible o decisión guardada con aplicación pendiente"},
    },
)
def decidir(
    body: DecisionEntrada,
    presupuesto_id: int = IdPresupuesto,
    numero: int = NumeroVersion,
    uow: UnidadDeTrabajo = Depends(obtener_unidad_de_trabajo),
    principal: PrincipalAutenticado = Depends(_solo_cliente),
    token: str = Depends(obtener_token_bearer),
    verificador: VerificadorOrdenes = Depends(obtener_verificador_ordenes),
    coordinador: CoordinadorOrdenes = Depends(obtener_coordinador_ordenes),
) -> ResultadoOperacion:
    presupuesto = casos.obtener_presupuesto(uow, presupuesto_id)
    orden = _exigir_orden_del_cliente(
        uow, presupuesto.orden_id, presupuesto_id, token, verificador, solo_propietario=True,
    )
    # Una versión en borrador no existe para el cliente.
    casos.obtener_version(uow, presupuesto_id, numero, solo_enviadas=True)
    # Conexión con la orden: cerrada → 409 (liberando reservas); la primera
    # decisión exige que la orden esté esperando la aprobación.
    _exigir_orden_abierta(uow, orden, presupuesto.orden_id, principal.usuario_id)
    casos.exigir_estado_para_decidir(presupuesto.orden_id, _estado(orden),
                                     primera=presupuesto.version_vigente is None)
    # decidir_version vuelve a leer con FOR UPDATE (populate_existing): decide
    # sobre el estado confirmado más reciente, no sobre esta lectura previa.
    resultado = casos.decidir_version(
        uow, presupuesto_id=presupuesto_id, numero=numero,
        cliente_usuario_id=principal.usuario_id, decision=body.decision,
        motivo=body.motivo, confirmar_cancelacion=body.confirmar_cancelacion,
    )
    decision = casos.consultar_decision(uow, resultado.decision_id, principal.usuario_id)
    if decision.primera_decision:
        uow.liberar_conexion()  # MS2 consulta de vuelta a MS3
        resultado.aplicacion_en_orden = coordinador.aplicar(
            decision.orden_id, decision.decision_id, token,
        )
    return resultado


@router.get(
    "/decisiones/{decision_id}", response_model=DecisionPresupuestoVerificada,
    summary="Consultar el hecho persistido de una decisión (cliente responsable)",
    responses={**_401, **_NO_EXISTE, 403: {"description": "Se requiere rol Cliente"},
               409: {"description": "Decisión histórica sin evaluación de stock"}},
)
def consultar_decision(
    decision_id: int = Path(gt=0),
    uow: UnidadDeTrabajo = Depends(obtener_unidad_de_trabajo),
    principal: PrincipalAutenticado = Depends(_solo_cliente),
) -> DecisionPresupuestoVerificada:
    # No llama a MS2: evita una consulta circular durante la verificación.
    return casos.consultar_decision(uow, decision_id, principal.usuario_id)


@router.post(
    "/decisiones/{decision_id}/aplicacion", response_model=AplicacionDecisionRespuesta,
    summary="Reintentar la aplicación de una decisión inicial, sin crear otra",
    responses={**_401, **_NO_EXISTE, 403: {"description": "Se requiere rol Cliente"},
               409: {"description": "No es una decisión inicial aplicable"},
               503: {"description": "La decisión existe; aplicación no confirmada en MS2",
                     "model": DecisionAplicacionPendiente}},
)
def reintentar_aplicacion(
    decision_id: int = Path(gt=0),
    uow: UnidadDeTrabajo = Depends(obtener_unidad_de_trabajo),
    principal: PrincipalAutenticado = Depends(_solo_cliente),
    token: str = Depends(obtener_token_bearer),
    coordinador: CoordinadorOrdenes = Depends(obtener_coordinador_ordenes),
) -> AplicacionDecisionRespuesta:
    decision = casos.consultar_decision(uow, decision_id, principal.usuario_id)
    if not decision.primera_decision:
        raise ConflictoDeDatos("Una modificación no produce la transición inicial")
    uow.liberar_conexion()  # MS2 consulta de vuelta a MS3
    return coordinador.aplicar(decision.orden_id, decision.decision_id, token)
