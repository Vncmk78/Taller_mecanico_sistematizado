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

from services.ms3_presupuestos.services.avisos import registrar_hecho

from collections.abc import Iterable, Sequence
from decimal import Decimal

from sqlalchemy import func, select

from services.ms3_presupuestos.adapters.outbound.persistence.models import (
    DecisionPresupuesto,
    ItemPresupuesto,
    Presupuesto,
    VersionPresupuesto,
)
from services.ms3_presupuestos.adapters.outbound.persistence import (
    ConflictoDeDatos,
    RecursoNoEncontrado,
    ReglaDeDatosViolada,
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
from services.ms3_presupuestos.services import disponibilidad, reservas
from services.ms3_presupuestos.services.cancelaciones import exigir_orden_no_cancelada
from shared.contratos_decisiones import (
    DecisionPresupuestoVerificada,
    EnvioPresupuestoVerificado,
)


# ------------------------------------------------- conexión con la orden --
# El estado de la orden vive en MS2 (§8). MS3 lo lee al verificar la orden
# (GET /ordenes/{id}) y aplica estas reglas ANTES de escribir nada.

ESTADOS_ORDEN = {
    1: "Recibido", 2: "Esperando diagnóstico", 3: "Esperando aprobación de presupuesto",
    4: "Esperando repuestos", 5: "En reparación", 6: "Listo", 7: "Entregado", 8: "Cancelado",
}
ESPERANDO_APROBACION = 3
ESTADOS_CERRADOS = frozenset({7, 8})  # Entregado, Cancelado


def nombre_estado(estado: int | None) -> str:
    return ESTADOS_ORDEN.get(estado, "desconocido") if estado is not None else "desconocido"


def orden_cerrada(estado: int | None) -> bool:
    return estado in ESTADOS_CERRADOS


def exigir_orden_abierta(orden_id: int, estado: int | None) -> None:
    """Una orden Entregada o Cancelada ya no admite presupuestos, versiones ni decisiones."""
    if orden_cerrada(estado):
        raise ConflictoDeDatos(
            f"La orden {orden_id} está {nombre_estado(estado)}: su presupuesto ya no admite "
            "cambios ni decisiones"
        )


def exigir_estado_para_decidir(orden_id: int, estado: int | None, *, primera: bool) -> None:
    """La primera decisión solo cabe si la orden espera la aprobación (estado 3).

    Si MS2 no informó el estado (None) se deja pasar: MS2 valida al aplicar.
    """
    exigir_orden_abierta(orden_id, estado)
    if primera and estado is not None and estado != ESPERANDO_APROBACION:
        raise ConflictoDeDatos(
            f"La orden {orden_id} no está esperando la aprobación del presupuesto "
            f"(estado actual: {nombre_estado(estado)})"
        )


def liberar_reservas_de_orden_cerrada(uow: UnidadDeTrabajo, orden_id: int, *, usuario_id: int) -> int:
    """Libera lo que una orden cerrada aún tenía reservado. Idempotente.

    Devuelve cuántas unidades se liberaron (0 si no tenía reservas o ya se hizo).
    """
    resultado = reservas.liberar_orden(uow, orden_id, usuario_id=usuario_id,
                                       clave_operacion=f"cierre-orden-{orden_id}")
    return 0 if resultado.repetido else sum(m.cantidad for m in resultado.movimientos)


# ---------------------------------------------------------------- escritura --

def crear_presupuesto(
    uow: UnidadDeTrabajo, *, orden_id: int, items: Sequence[ItemEntrada], creado_por_id: int
) -> Presupuesto:
    """Crea el único presupuesto de la orden con su versión 1 (borrador)."""
    with uow.transaccion():
        if uow.presupuestos.de_orden(orden_id) is not None:
            raise ConflictoDeDatos(
                f"La orden {orden_id} ya tiene presupuesto; las correcciones se "
                "registran como una nueva versión"
            )
        version = VersionPresupuesto(numero=1, creado_por_id=creado_por_id)
        version.items = _construir_items(uow, items)
        presupuesto = Presupuesto(orden_id=orden_id)
        presupuesto.versiones.append(version)
        uow.presupuestos.agregar(presupuesto)
    return presupuesto


def reemplazar_items(
    uow: UnidadDeTrabajo, *, presupuesto_id: int, numero: int, items: Sequence[ItemEntrada]
) -> VersionPresupuesto:
    """Reemplaza todos los ítems de una versión que sigue en borrador."""
    with uow.transaccion():
        # Mismo bloqueo que enviar/decidir/crear_version: si alguien envía la
        # versión a la vez, esta edición espera y luego ve que ya no es editable.
        uow.presupuestos.obtener_para_actualizar(presupuesto_id)
        version = uow.presupuestos.version(presupuesto_id, numero)
        uow.sesion.refresh(version)
        if version.bloqueada:
            raise ConflictoDeDatos(
                f"La versión {numero} está aprobada y bloqueada; para modificarla cree una "
                f"nueva versión (POST /presupuestos/{presupuesto_id}/modificacion)"
            )
        if not version.editable:
            raise ConflictoDeDatos(
                f"La versión {numero} ya fue enviada y no se puede modificar; "
                "las correcciones se registran como una nueva versión"
            )
        version.items.clear()
        uow.sesion.flush()  # borra los ítems anteriores antes de insertar
        version.items.extend(_construir_items(uow, items))
        uow.sesion.flush()
    return version


def crear_version(
    uow: UnidadDeTrabajo,
    *,
    presupuesto_id: int,
    creado_por_id: int,
    items: Sequence[ItemEntrada] | None = None,
    copiar_de: int | None = None,
) -> VersionPresupuesto:
    """Agrega la versión `n + 1` en borrador. Las versiones previas no se tocan.

    Reglas (§4.3):
    - Solo puede haber UN borrador abierto: si la última versión sigue en
      borrador, se edita esa (409).
    - Si el primer presupuesto fue rechazado (servicio cancelado), no hay más
      versiones: una nueva atención inicia otra orden y otro presupuesto (409).
    - Una corrección de una versión enviada sin decisión la REEMPLAZA: el
      cliente ya no puede decidir sobre la anterior (queda en el historial).
    - Tras una aprobación, la nueva versión es una MODIFICACIÓN
      (es_modificacion = true): mientras no se apruebe, manda la vigente. La
      base lo exige (trigger 0009_ms3).
    - Sin `items` ni `copiar_de` se copia la última versión, salvo que el
      cliente haya rechazado esa modificación: entonces se copia la aprobada.
    - Los ítems se copian como filas nuevas; jamás se mueven ni se editan
      los de otra versión (además lo impiden los triggers de 0003_ms3).
    """
    with uow.transaccion():
        presupuesto = uow.presupuestos.obtener_para_actualizar(presupuesto_id)
        ultima = presupuesto.versiones[-1]
        if not ultima.enviada:
            raise ConflictoDeDatos(
                f"La versión {ultima.numero} sigue en borrador; modifique esa versión "
                "en lugar de crear otra"
            )
        vigente = presupuesto.version_vigente
        decision = ultima.decision
        if vigente is None and decision is not None and decision.decision == "rechazado":
            raise ConflictoDeDatos(
                "El cliente rechazó el presupuesto y el servicio quedó cancelado; "
                "una nueva atención genera una nueva orden con su propio presupuesto"
            )

        if items is not None:
            nuevos_items = _construir_items(uow, items)
        else:
            if copiar_de is not None:
                base = uow.presupuestos.version(presupuesto_id, copiar_de)
            elif vigente is not None and decision is not None and decision.decision == "rechazado":
                # El cliente rechazó la modificación: se parte de lo APROBADO,
                # no de la propuesta rechazada.
                base = vigente
            else:
                base = ultima
            nuevos_items = [_copiar_item(i) for i in sorted(base.items, key=lambda i: i.item_id)]

        nueva = VersionPresupuesto(
            numero=presupuesto.siguiente_numero,
            creado_por_id=creado_por_id,
            es_modificacion=vigente is not None,
        )
        nueva.items = nuevos_items
        presupuesto.versiones.append(nueva)
        uow.sesion.flush()
    return nueva


def crear_modificacion(
    uow: UnidadDeTrabajo,
    *,
    presupuesto_id: int,
    creado_por_id: int,
    items: Sequence[ItemEntrada] | None = None,
) -> VersionPresupuesto:
    """Modificar el presupuesto APROBADO: siempre una versión nueva (§4.3).

    La versión aprobada queda bloqueada y sigue mandando hasta que el cliente
    apruebe la modificación. Sin `items`, la nueva versión parte como copia
    de la aprobada vigente. Sin versión aprobada → 409 (se corrige con una
    nueva versión normal).
    """
    presupuesto = uow.presupuestos.obtener_o_error(presupuesto_id)
    vigente = presupuesto.version_vigente
    if vigente is None:
        raise ConflictoDeDatos(
            f"El presupuesto {presupuesto_id} no tiene una versión aprobada; las correcciones "
            f"se hacen con una nueva versión (POST /presupuestos/{presupuesto_id}/versiones)"
        )
    return crear_version(
        uow, presupuesto_id=presupuesto_id, creado_por_id=creado_por_id, items=items,
        copiar_de=None if items is not None else vigente.numero,
    )


def _copiar_item(item: ItemPresupuesto) -> ItemPresupuesto:
    """Fila NUEVA con los mismos datos (la original queda intacta en su versión)."""
    return ItemPresupuesto(
        tipo=item.tipo, descripcion=item.descripcion, cantidad=item.cantidad,
        precio_unitario=item.precio_unitario, repuesto_id=item.repuesto_id,
        repuesto=item.repuesto,
    )


def _construir_items(uow: UnidadDeTrabajo, items: Iterable[ItemEntrada]) -> list[ItemPresupuesto]:
    construidos = []
    for item in items:
        repuesto = None
        if item.repuesto_id is not None:
            repuesto = uow.repuestos.obtener(item.repuesto_id)
            if repuesto is None:
                raise ReglaDeDatosViolada(f"El repuesto {item.repuesto_id} no existe")
        construidos.append(ItemPresupuesto(
            tipo=item.tipo, descripcion=item.descripcion, cantidad=item.cantidad,
            precio_unitario=item.precio_unitario, repuesto=repuesto,
        ))
    return construidos


# ----------------------------------------------- operaciones transaccionales --

def enviar_version(uow: UnidadDeTrabajo, *, presupuesto_id: int, numero: int) -> ResultadoOperacion:
    """El administrador envía la versión al cliente: desde aquí queda congelada.

    Requisitos: es la última versión, sigue en borrador, tiene ítems y todos
    con precio (el administrador revisa y completa los importes, §4.3).
    Efecto: la primera vez (sin aprobación previa) la orden pasa a "Esperando
    aprobación de presupuesto"; una modificación posterior no cambia la orden.
    """
    with uow.transaccion():
        presupuesto = uow.presupuestos.obtener_para_actualizar(presupuesto_id)
        version = _version_de(presupuesto, numero)
        if version.enviada:
            raise ConflictoDeDatos(f"La versión {numero} ya fue enviada")
        _exigir_ultima(presupuesto, version)
        if not version.items:
            raise ReglaDeDatosViolada(f"La versión {numero} no tiene ítems; no se puede enviar")
        sin_precio = [i.descripcion for i in version.items if i.precio_unitario <= 0]
        if sin_precio:
            raise ReglaDeDatosViolada(
                "Complete el precio de estos ítems antes de enviar: " + ", ".join(sin_precio)
            )
        version.enviado_en = func.now()
        uow.sesion.flush()
        uow.sesion.refresh(version, attribute_names=["enviado_en"])  # hora real del servidor
        efecto = None if presupuesto.version_vigente else "esperando_aprobacion"
        registrar_hecho(uow,'presupuesto.enviado',presupuesto_id=presupuesto_id,orden_id=presupuesto.orden_id,version=numero)
    return ResultadoOperacion(presupuesto=a_detalle(presupuesto), efecto_en_orden=efecto)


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
    with uow.transaccion():
        presupuesto = uow.presupuestos.obtener_para_actualizar(presupuesto_id)
        # Las versiones ya vienen con el presupuesto (selectin): pedirla aparte
        # repetía la lectura de la versión, sus ítems, repuestos y proveedores.
        version = _version_de(presupuesto, numero)
        if not version.enviada:
            raise ConflictoDeDatos(f"La versión {numero} aún no se envía al cliente")
        if version.decision is not None:
            raise ConflictoDeDatos(f"La versión {numero} ya tiene una decisión registrada")
        _exigir_ultima(presupuesto, version)

        uow.bloquear_inventario_de_orden(presupuesto.orden_id)
        exigir_orden_no_cancelada(uow, presupuesto.orden_id)
        primera_decision = presupuesto.version_vigente is None
        if decision == "rechazado" and primera_decision and not confirmar_cancelacion:
            raise ReglaDeDatosViolada(
                "Rechazar el presupuesto antes de la primera aprobación cancela el "
                "servicio; confirme con confirmar_cancelacion=true"
            )

        # Lo que falta usar se calcula UNA vez y sirve para evaluar y reservar.
        pendientes = _pendientes(uow, version) if decision == "aprobado" else {}
        # Los repuestos se bloquean y lo comprometido se lee UNA vez: la
        # evaluación y la reserva usan el mismo resultado (antes cada una
        # repetía el FOR UPDATE y la lectura de lo comprometido).
        bloqueo = (disponibilidad.bloquear_y_leer_compromisos(uow, pendientes)
                   if pendientes else None)
        faltantes = (_repuestos_faltantes(uow, version, pendientes, bloqueo=bloqueo)
                     if decision == "aprobado" else [])
        reservados: dict[int, int] = {}
        if decision == "aprobado" and not faltantes:
            # Regla de reserva: con stock suficiente, las unidades quedan
            # comprometidas para la orden en esta misma transacción.
            reservas.ajustar_reserva(
                uow, presupuesto.orden_id, pendientes, usuario_id=cliente_usuario_id,
                bloqueo=bloqueo)
            reservados = {rid: n for rid, n in pendientes.items() if n}
        registro = DecisionPresupuesto(
            version=version, cliente_usuario_id=cliente_usuario_id,
            decision=decision, motivo=motivo or None,
            repuestos_disponibles=not faltantes if decision == "aprobado" else None,
        )
        uow.sesion.add(registro)
        uow.sesion.flush()
        # bloqueada_en lo completa el trigger al aprobar: basta releer esa
        # columna, no la versión con todas sus relaciones.
        uow.sesion.refresh(version, attribute_names=["bloqueada_en"])

        registrar_hecho(uow,'presupuesto.decidido',presupuesto_id=presupuesto_id,orden_id=presupuesto.orden_id,
            version=numero,decision_id=registro.decision_id,decision=decision)
        if decision == "aprobado":
            efecto = "esperando_repuestos" if faltantes else "en_reparacion"
        else:
            efecto = "cancelado" if primera_decision else None
    return ResultadoOperacion(
        presupuesto=a_detalle(presupuesto), efecto_en_orden=efecto,
        repuestos_faltantes=faltantes, repuestos_reservados=reservados,
        decision_id=registro.decision_id,
    )


def _exigir_ultima(presupuesto: Presupuesto, version: VersionPresupuesto) -> None:
    ultima = presupuesto.versiones[-1]
    if version.numero != ultima.numero:
        raise ConflictoDeDatos(
            f"La versión {version.numero} fue reemplazada por la versión {ultima.numero}"
        )


def _version_de(presupuesto: Presupuesto, numero: int) -> VersionPresupuesto:
    """Versión `numero` entre las ya cargadas; mismo 404 que el repositorio."""
    for version in presupuesto.versiones:
        if version.numero == numero:
            return version
    raise RecursoNoEncontrado(
        f"El presupuesto {presupuesto.presupuesto_id} no tiene versión {numero}")


def _pendientes(uow: UnidadDeTrabajo, version: VersionPresupuesto) -> dict[int, int]:
    """Unidades de cada repuesto que la orden todavía tiene que usar con esta versión."""
    consumido = disponibilidad.consumido_por_orden(uow, version.presupuesto.orden_id)
    return {rid: max(0, cantidad - consumido.get(rid, 0))
            for rid, cantidad in disponibilidad.requeridos_de_version(version).items()}


def _repuestos_faltantes(
    uow: UnidadDeTrabajo, version: VersionPresupuesto, pendientes: dict[int, int] | None = None,
    *, bloqueo: disponibilidad.Bloqueo | None = None,
) -> list[RepuestoFaltante]:
    """Repuestos de la versión cuya disponibilidad no cubre lo que falta usar.

    Usa la validación de disponibilidad (services/disponibilidad.py): para la
    orden cuenta su propia reserva, pero no lo comprometido por OTRAS órdenes
    (§4.6). Los repuestos quedan bloqueados (FOR UPDATE) hasta el commit de la
    decisión, así dos aprobaciones simultáneas no cuentan las mismas unidades.
    """
    if pendientes is None:
        pendientes = _pendientes(uow, version)
    if not pendientes:
        return []
    resultado = disponibilidad.evaluar(
        uow, pendientes, orden_id=version.presupuesto.orden_id, bloquear=True, bloqueo=bloqueo)
    return [
        RepuestoFaltante(repuesto_id=d.repuesto_id, nombre=d.nombre,
                         requerido=_dos_decimales(Decimal(d.requerido)), disponible=d.disponible)
        for d in resultado.repuestos if not d.alcanza
    ]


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
