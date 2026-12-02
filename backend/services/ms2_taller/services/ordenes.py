"""Creación, consulta y asociación inicial de órdenes de trabajo.

INT-32 aporta el alta en estado ``Recibido`` y la visibilidad por recurso.
INT-33 agrega la asignación y reasignación auditada del mecánico. La primera
asignación de una orden recibida la deja esperando diagnóstico; las posteriores
no cambian automáticamente el estado. La asignación valida y audita la
capacidad configurable del mecánico en la base propia de MS2. La validación
remota del rol del destino continúa pendiente de contrato con MS1.
"""

from __future__ import annotations

from datetime import datetime, timezone
from uuid import uuid4

from sqlalchemy import false, func, or_, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from sqlalchemy.sql import Select
from sqlalchemy.sql.elements import ColumnElement

from services.ms2_taller.domain.transiciones_orden import (
    EstadoOrdenDesconocidoError,
    EventoOrden,
    TRANSICIONES_PERMITIDAS,
    TransicionOrdenNoPermitidaError,
    TransicionOrdenTerminalError,
    resolver_transicion,
    validar_estado_no_terminal,
    validar_transicion,
)
from services.ms2_taller.models.cliente import Cliente
from services.ms2_taller.integracion_ms3 import (
    DisponibilidadRepuestosNoAplicableError,
    DisponibilidadRepuestosNoVisibleError,
    DecisionNoAplicableError,
    DecisionNoVisibleError,
    EnvioPresupuestoNoVisibleError,
    EnvioPresupuestoNoAplicableError,
    ServicioPresupuestosNoDisponibleError,
    VerificadorAprobacionInicial,
    VerificadorDecisiones,
    VerificadorDisponibilidadRepuestos,
    VerificadorEnviosPresupuesto,
)
from services.ms2_taller.models.estado_orden import (
    CANCELADO,
    ENTREGADO,
    LISTO,
    RECIBIDO,
)
from services.ms2_taller.models.evento_outbox import EventoOutbox
from services.ms2_taller.models.historial_asignacion import HistorialAsignacion
from services.ms2_taller.models.historial_estado import HistorialEstado
from services.ms2_taller.models.ingreso_vehiculo import IngresoVehiculo
from services.ms2_taller.models.orden_trabajo import OrdenTrabajo
from services.ms2_taller.models.solicitud_cancelacion import SolicitudCancelacion
from services.ms2_taller.models.vehiculo import Vehiculo
from services.ms2_taller.services.capacidad_mecanicos import (
    validar_capacidad_para_asignacion,
)
from services.ms2_taller.services.cupo_ingresos import (
    CupoDiarioExcedidoError,
    CupoDiarioNoConfiguradoError,
    PersistenciaCupoIngresosError,
    registrar_rechazo_cupo,
    registrar_validacion_cupo_aceptada,
    validar_cupo_para_nuevo_ingreso,
)
from shared.auth import NombreRol, PrincipalAutenticado
from shared.contratos_decisiones import (
    AplicacionDisponibilidadRepuestosRespuesta,
    AplicacionDecisionRespuesta,
    AplicacionEnvioPresupuestoRespuesta,
)


# El PATCH solo permite las transiciones cuyo hecho de negocio puede comprobar
# por sí mismo. Los eventos sin operación coordinadora quedan bloqueados hasta
# que su flujo específico se implemente.
_OPERACIONES_ESPECIFICAS_POR_EVENTO = {
    EventoOrden.PRIMERA_ASIGNACION: "PUT /ordenes/{orden_id}/mecanico",
    EventoOrden.ENVIO_PRIMER_PRESUPUESTO:
        "POST /ordenes/{orden_id}/envios-presupuesto",
    EventoOrden.PRIMERA_APROBACION_CON_REPUESTOS:
        "POST /ordenes/{orden_id}/decisiones-presupuesto",
    EventoOrden.PRIMERA_APROBACION_SIN_REPUESTOS:
        "POST /ordenes/{orden_id}/decisiones-presupuesto",
    EventoOrden.ENTREGA_FISICA: "POST /ordenes/{orden_id}/entrega",
}

_EVENTOS_SIN_OPERACION_FUNCIONAL = {
    EventoOrden.DISPONIBILIDAD_REPUESTOS:
        "La disponibilidad de repuestos aún no tiene una operación verificada",
    EventoOrden.ENTREGA_FISICA:
        "La entrega requiere el registro válido de entrega, aún no disponible",
    EventoOrden.RECHAZO_PRIMER_PRESUPUESTO:
        "Usa la operación específica de decisión del presupuesto",
    EventoOrden.CANCELACION_SOLICITADA_CONFIRMADA:
        "La cancelación requiere su flujo de negocio específico, aún no disponible",
}


class VehiculoNoEncontradoError(Exception):
    """El vehículo indicado para la nueva orden no existe."""


class VehiculoConOrdenActivaError(Exception):
    """El vehículo ya tiene una atención no terminal."""

    def __init__(self, orden_id: int) -> None:
        self.orden_id = orden_id
        super().__init__(f"El vehículo ya tiene una orden activa (n° {orden_id})")


class OrdenNoEncontradaError(Exception):
    """La orden no existe o no es visible para la identidad autenticada."""


class OrdenTerminalError(Exception):
    """Una orden entregada o cancelada ya no admite cambios de responsable."""


class PersistenciaOrdenError(Exception):
    """La operación sobre órdenes no pudo completarse de forma segura."""


class OrdenEstadoInvalidoError(Exception):
    """El estado de destino no pertenece al catálogo oficial de estados."""


class OrdenTransicionNoPermitidaError(Exception):
    """La transición solicitada no está permitida o la orden es terminal."""


class OrdenEstadoNoAutorizadoError(Exception):
    """La identidad autenticada no puede cambiar el estado de la orden."""


class OrdenObservacionInvalidaError(Exception):
    """La observación está vacía o falta el motivo de una cancelación."""


class EntregaOrdenInconsistenteError(Exception):
    """La orden entregada no conserva sus datos de auditoría esperados."""


class SalidaVehiculoNoPermitidaError(Exception):
    """El ingreso físico no permite registrar la salida solicitada."""


def listar_solicitudes_cancelacion_pendientes(
    db: Session, *, limite: int | None = None, desde: int = 0
) -> tuple[list[SolicitudCancelacion], int]:
    """Solicitudes pendientes en orden de llegada, paginadas si se pide."""

    consulta = select(SolicitudCancelacion).where(
        SolicitudCancelacion.estado == "pendiente"
    )
    total = db.scalar(
        select(func.count()).select_from(consulta.order_by(None).subquery())
    ) or 0
    consulta = consulta.order_by(
        SolicitudCancelacion.solicitada_en, SolicitudCancelacion.solicitud_id
    )
    if limite is not None:
        consulta = consulta.limit(limite).offset(desde)
    return list(db.scalars(consulta)), int(total)


def solicitar_cancelacion_orden(
    db: Session, *, orden_id: int, principal: PrincipalAutenticado, token: str,
    motivo: str, verificador: VerificadorAprobacionInicial,
) -> tuple[SolicitudCancelacion, bool]:
    """Registra la solicitud del propietario sin cambiar el estado de la orden."""
    if NombreRol.CLIENTE not in principal.roles:
        raise OrdenEstadoNoAutorizadoError("Se requiere rol Cliente")
    motivo = motivo.strip()
    if not motivo:
        raise OrdenObservacionInvalidaError("El motivo de cancelación no puede estar vacío")
    try:
        orden = db.scalar(_consulta_orden_para_actualizacion(orden_id))
        if orden is None:
            raise OrdenNoEncontradaError("Orden no encontrada")
        propietario = db.scalar(
            select(Cliente.usuario_id)
            .join(Vehiculo, Vehiculo.cliente_id == Cliente.cliente_id)
            .where(Vehiculo.vehiculo_id == orden.vehiculo_id)
        )
        if propietario != principal.usuario_id:
            raise OrdenNoEncontradaError("Orden no encontrada")
        existente = db.scalar(select(SolicitudCancelacion).where(
            SolicitudCancelacion.orden_id == orden_id,
        ).with_for_update())
        if existente is not None:
            if (existente.cliente_usuario_id == principal.usuario_id
                    and existente.motivo == motivo):
                db.commit()
                return existente, False
            raise OrdenTransicionNoPermitidaError(
                "La orden ya tiene una solicitud de cancelación"
            )
        if orden.estado_codigo not in (1, 2, 3):
            raise OrdenTransicionNoPermitidaError(
                "La cancelación solo se puede solicitar antes de la primera aprobación"
            )
        aprobacion = verificador.consultar(orden_id, token)
        if aprobacion.aprobacion_registrada:
            raise OrdenTransicionNoPermitidaError(
                "No se puede cancelar: ya existe una aprobación inicial del presupuesto"
            )
        solicitud = SolicitudCancelacion(
            orden_id=orden_id,
            cliente_usuario_id=principal.usuario_id,
            estado_al_solicitar=orden.estado_codigo,
            motivo=motivo,
        )
        db.add(solicitud)
        db.flush()
        db.refresh(solicitud)
        db.commit()
        return solicitud, True
    except (OrdenNoEncontradaError, OrdenEstadoNoAutorizadoError,
            OrdenObservacionInvalidaError, OrdenTransicionNoPermitidaError,
            DecisionNoVisibleError, ServicioPresupuestosNoDisponibleError):
        db.rollback()
        raise
    except SQLAlchemyError as exc:
        db.rollback()
        raise PersistenciaOrdenError("No fue posible registrar la solicitud de cancelación") from exc


def confirmar_cancelacion_orden(
    db: Session, *, orden_id: int, principal: PrincipalAutenticado, token: str,
    verificador: VerificadorAprobacionInicial,
) -> OrdenTrabajo:
    """El Administrador confirma la solicitud y vuelve a verificar MS3 antes de cancelar."""
    if NombreRol.ADMINISTRADOR not in principal.roles:
        raise OrdenEstadoNoAutorizadoError("Se requiere rol Administrador")
    try:
        orden = db.scalar(_consulta_orden_para_actualizacion(orden_id))
        if orden is None:
            raise OrdenNoEncontradaError("Orden no encontrada")
        solicitud = db.scalar(select(SolicitudCancelacion).where(
            SolicitudCancelacion.orden_id == orden_id,
        ).with_for_update())
        if solicitud is None:
            raise OrdenTransicionNoPermitidaError(
                "No existe una solicitud de cancelación pendiente"
            )
        if solicitud.estado == "confirmada" and orden.estado_codigo == CANCELADO:
            db.commit()
            return orden
        if solicitud.estado != "pendiente" or orden.estado_codigo not in (1, 2, 3):
            raise OrdenTransicionNoPermitidaError(
                "La solicitud ya no se puede confirmar en el estado actual"
            )
        aprobacion = verificador.consultar(orden_id, token)
        if aprobacion.aprobacion_registrada:
            raise OrdenTransicionNoPermitidaError(
                "No se puede confirmar: existe una aprobación inicial del presupuesto"
            )
        try:
            destino = resolver_transicion(
                orden.estado_codigo, EventoOrden.CANCELACION_SOLICITADA_CONFIRMADA,
            )
        except (EstadoOrdenDesconocidoError, TransicionOrdenNoPermitidaError) as exc:
            raise OrdenTransicionNoPermitidaError(str(exc)) from exc
        anterior = orden.estado_codigo
        orden.estado_codigo = destino
        solicitud.estado = "confirmada"
        solicitud.administrador_id = principal.usuario_id
        solicitud.confirmada_en = func.now()
        registrar_historial_estado(
            db, orden_id=orden_id, estado_anterior=anterior, estado_nuevo=destino,
            actor_usuario_id=principal.usuario_id, origen="usuario",
            observacion=solicitud.motivo,
        )
        db.flush()
        db.refresh(orden)
        db.commit()
        return orden
    except (OrdenNoEncontradaError, OrdenEstadoNoAutorizadoError,
            OrdenTransicionNoPermitidaError, DecisionNoVisibleError,
            ServicioPresupuestosNoDisponibleError):
        db.rollback()
        raise
    except SQLAlchemyError as exc:
        db.rollback()
        raise PersistenciaOrdenError("No fue posible confirmar la cancelación") from exc


def registrar_historial_estado(
    db: Session,
    *,
    orden_id: int,
    estado_anterior: int | None,
    estado_nuevo: int,
    actor_usuario_id: int | None,
    origen: str,
    observacion: str | None = None,
    decision_presupuesto_id: int | None = None,
    envio_presupuesto_id: int | None = None,
    disponibilidad_repuestos_clave_operacion: str | None = None,
) -> HistorialEstado:
    """Agrega el cambio de estado a la sesión sin confirmar la transacción.

    La base genera la fecha/hora y aplica las restricciones del modelo. La
    operación que invoca esta función controla flush, commit y rollback para
    persistir el historial junto con el resto de sus cambios de forma atómica.
    """

    # Regla de negocio compartida por los cambios de estado, incluidos los
    # iniciados por el sistema. El campo sigue admitiendo None en otros destinos.
    if observacion is not None:
        observacion = observacion.strip()
        if not observacion:
            raise OrdenObservacionInvalidaError(
                "La observación no puede estar vacía ni contener solo espacios"
            )
    if estado_nuevo == CANCELADO and observacion is None:
        raise OrdenObservacionInvalidaError(
            "Toda transición a Cancelado requiere una observación o motivo no vacío"
        )
    if estado_anterior != estado_nuevo and estado_nuevo == CANCELADO:
        if actor_usuario_id is None:
            raise OrdenObservacionInvalidaError("La cancelación requiere un actor")
        evento_id = uuid4()
        db.add(EventoOutbox(
            evento_id=evento_id,
            tipo="orden.cancelada",
            payload={
                "evento_id": str(evento_id),
                "tipo": "orden.cancelada",
                "orden_id": orden_id,
                "actor_usuario_id": actor_usuario_id,
            },
        ))

    historial = HistorialEstado(
        orden_id=orden_id,
        estado_anterior=estado_anterior,
        estado_nuevo=estado_nuevo,
        actor_usuario_id=actor_usuario_id,
        origen=origen,
        observacion=observacion,
        decision_presupuesto_id=decision_presupuesto_id,
        envio_presupuesto_id=envio_presupuesto_id,
        disponibilidad_repuestos_clave_operacion=disponibilidad_repuestos_clave_operacion,
    )
    db.add(historial)
    if estado_anterior != estado_nuevo:
        fila = db.execute(
            select(OrdenTrabajo.vehiculo_id, Cliente.usuario_id)
            .join(Vehiculo, Vehiculo.vehiculo_id == OrdenTrabajo.vehiculo_id)
            .join(Cliente, Cliente.cliente_id == Vehiculo.cliente_id)
            .where(OrdenTrabajo.orden_id == orden_id)
        ).one()
        evento_id = uuid4()
        ocurrido_en = datetime.now(timezone.utc)
        db.add(
            EventoOutbox(
                evento_id=evento_id,
                tipo="orden.estado_cambiado",
                payload={
                    "evento_id": str(evento_id),
                    "tipo": "orden.estado_cambiado",
                    "ocurrido_en": ocurrido_en.isoformat(),
                    "orden_id": orden_id,
                    "vehiculo_id": fila.vehiculo_id,
                    "cliente_usuario_id": fila.usuario_id,
                    "estado_anterior": estado_anterior,
                    "estado_nuevo": estado_nuevo,
                },
            )
        )
    return historial


def _consulta_orden_para_actualizacion(
    orden_id: int,
) -> Select[tuple[OrdenTrabajo]]:
    """Selecciona y bloquea la orden cuyo responsable se modificará."""

    return (
        select(OrdenTrabajo)
        .where(OrdenTrabajo.orden_id == orden_id)
        # OrdenTrabajo carga EstadoOrden con un LEFT JOIN. Limitar el lock a la
        # tabla de órdenes evita que PostgreSQL intente bloquear el lado nullable
        # del join y expresa exactamente la fila que protege esta operación.
        .with_for_update(of=OrdenTrabajo)
    )


def _consulta_vehiculo_para_actualizacion(
    vehiculo_id: int,
) -> Select[tuple[Vehiculo]]:
    """Selecciona y bloquea solo el vehículo cuya estancia se decidirá."""

    return (
        select(Vehiculo)
        .where(Vehiculo.vehiculo_id == vehiculo_id)
        .with_for_update()
    )


def registrar_orden_sin_confirmar(
    db: Session,
    vehiculo_id: int,
    administrador_id: int,
) -> OrdenTrabajo:
    """Núcleo del registro de una orden, sin confirmar la transacción.

    Bloquea el vehículo y rechaza otra orden activa antes de escribir. Reutiliza
    su ingreso abierto o valida el cupo y crea un ingreso nuevo, y agrega la
    orden en `Recibido` con su historial inicial (y
    el evento de outbox que agrega `registrar_historial_estado`). Solo hace
    `flush`: quien lo llama confirma o deshace todo junto y puede sumar otros
    cambios a la misma transacción. No hace commit ni rollback.

    Los bloqueos de fila (vehículo y, si hay ingreso nuevo, la configuración
    del cupo) se mantienen hasta que el llamador confirme o deshaga.
    """

    # PostgreSQL conserva este bloqueo de fila hasta el commit/rollback. Así
    # dos altas del mismo vehículo no pueden decidir en paralelo que falta
    # un ingreso abierto; vehículos distintos usan filas y locks distintos.
    vehiculo = db.scalar(_consulta_vehiculo_para_actualizacion(vehiculo_id))
    if vehiculo is None:
        raise VehiculoNoEncontradoError("Vehículo no encontrado")

    # Se consulta después de bloquear el vehículo: dos altas concurrentes no
    # pueden comprobar a la vez que está libre. El índice parcial respalda la
    # regla también frente a escrituras que no pasen por este servicio.
    activa = db.scalar(
        select(OrdenTrabajo.orden_id)
        .where(
            OrdenTrabajo.vehiculo_id == vehiculo_id,
            OrdenTrabajo.estado_codigo.not_in((ENTREGADO, CANCELADO)),
        )
        .order_by(OrdenTrabajo.orden_id)
        .limit(1)
    )
    if activa is not None:
        raise VehiculoConOrdenActivaError(activa)

    ingreso = db.scalar(
        select(IngresoVehiculo)
        .where(
            IngresoVehiculo.vehiculo_id == vehiculo_id,
            IngresoVehiculo.salida_en.is_(None),
        )
        .order_by(
            IngresoVehiculo.fecha_hora.desc(),
            IngresoVehiculo.ingreso_id.desc(),
        )
        .limit(1)
    )
    if ingreso is None:
        validacion_cupo = validar_cupo_para_nuevo_ingreso(
            db,
            vehiculo_id=vehiculo_id,
            administrador_id=administrador_id,
        )
        ingreso = IngresoVehiculo(
            vehiculo_id=vehiculo_id,
            registrado_por_id=administrador_id,
        )
        db.add(ingreso)
        db.flush()
        registrar_validacion_cupo_aceptada(
            db,
            validacion=validacion_cupo,
            ingreso_id=ingreso.ingreso_id,
        )

    estado_inicial = resolver_transicion(None, EventoOrden.CREACION)
    orden = OrdenTrabajo(
        vehiculo_id=vehiculo_id,
        ingreso_id=ingreso.ingreso_id,
        estado_codigo=estado_inicial,
        mecanico_actual_id=None,
        creado_por_id=administrador_id,
    )
    db.add(orden)
    db.flush()
    registrar_historial_estado(
        db,
        orden_id=orden.orden_id,
        estado_anterior=None,
        estado_nuevo=estado_inicial,
        actor_usuario_id=administrador_id,
        origen="usuario",
    )
    db.flush()
    db.refresh(orden)
    return orden


def crear_orden(
    db: Session,
    vehiculo_id: int,
    administrador_id: int,
) -> OrdenTrabajo:
    """Crea ingreso, orden e historial inicial dentro de una transacción.

    Rechaza una atención activa existente sin efectos. Si ya existe una
    estancia abierta para el vehículo, se reutiliza sin
    consumir otro cupo diario. Un nuevo ingreso valida y audita el límite antes
    de registrarse. Un rechazo de cupo deshace todo y después guarda, en una
    transacción propia, la auditoría con los datos de la validación original.
    """

    try:
        orden = registrar_orden_sin_confirmar(db, vehiculo_id, administrador_id)
        db.commit()
        return orden
    except (VehiculoNoEncontradoError, VehiculoConOrdenActivaError):
        db.rollback()
        raise
    except (CupoDiarioNoConfiguradoError, CupoDiarioExcedidoError) as exc:
        db.rollback()
        if exc.rechazo is not None:
            try:
                registrar_rechazo_cupo(db, exc.rechazo)
            except PersistenciaCupoIngresosError as error_auditoria:
                raise PersistenciaOrdenError(
                    "No fue posible validar el cupo diario"
                ) from error_auditoria
        raise
    except PersistenciaCupoIngresosError as exc:
        db.rollback()
        raise PersistenciaOrdenError("No fue posible validar el cupo diario") from exc
    except SQLAlchemyError as exc:
        db.rollback()
        raise PersistenciaOrdenError("No fue posible crear la orden") from exc


def asignar_mecanico(
    db: Session,
    *,
    orden_id: int,
    mecanico_id: int,
    administrador_id: int,
    observacion: str | None = None,
) -> OrdenTrabajo:
    """Asigna o reasigna el mecánico y conserva el cambio en una transacción.

    El bloqueo de la orden se mantiene hasta el commit o rollback. De este modo,
    una operación concurrente sobre la misma orden observa el responsable que
    haya confirmado la operación anterior. En la primera asignación, una orden
    ``Recibida`` pasa a ``Esperando diagnóstico`` y se auditan ambos cambios.
    La operación valida la capacidad configurada del mecánico de destino y deja
    constancia del resultado. La verificación remota del rol del destino sigue
    pendiente del contrato correspondiente con MS1.
    """

    try:
        orden = db.scalar(_consulta_orden_para_actualizacion(orden_id))
        if orden is None:
            raise OrdenNoEncontradaError("Orden no encontrada")
        try:
            validar_estado_no_terminal(orden.estado_codigo)
        except TransicionOrdenTerminalError as exc:
            raise OrdenTerminalError(
                "No se puede cambiar el mecánico de una orden terminal"
            ) from exc

        mecanico_anterior_id = orden.mecanico_actual_id
        if mecanico_anterior_id == mecanico_id:
            # No hay cambio que auditar. El commit libera explícitamente el lock
            # sin emitir UPDATE ni insertar una fila de historial.
            db.commit()
            return orden

        validar_capacidad_para_asignacion(
            db,
            orden_id=orden.orden_id,
            mecanico_anterior_id=mecanico_anterior_id,
            mecanico_id=mecanico_id,
            administrador_id=administrador_id,
        )

        orden.mecanico_actual_id = mecanico_id
        db.add(
            HistorialAsignacion(
                orden_id=orden.orden_id,
                mecanico_anterior_id=mecanico_anterior_id,
                mecanico_nuevo_id=mecanico_id,
                administrador_id=administrador_id,
                observacion=observacion,
            )
        )

        if mecanico_anterior_id is None and orden.estado_codigo == RECIBIDO:
            estado_nuevo = resolver_transicion(
                orden.estado_codigo,
                EventoOrden.PRIMERA_ASIGNACION,
            )
            orden.estado_codigo = estado_nuevo
            registrar_historial_estado(
                db,
                orden_id=orden.orden_id,
                estado_anterior=RECIBIDO,
                estado_nuevo=estado_nuevo,
                actor_usuario_id=administrador_id,
                origen="usuario",
            )

        db.flush()
        db.refresh(orden)
        db.commit()
        return orden
    except OrdenNoEncontradaError:
        db.rollback()
        raise
    except OrdenTerminalError:
        db.rollback()
        raise
    except SQLAlchemyError as exc:
        db.rollback()
        raise PersistenciaOrdenError(
            "No fue posible asignar el mecánico"
        ) from exc


def listar_ordenes(
    db: Session,
    principal: PrincipalAutenticado,
    *,
    limite: int | None = None,
    desde: int = 0,
) -> tuple[list[OrdenTrabajo], int]:
    """Lista la unión de órdenes visibles para todos los roles del principal.

    Devuelve la página pedida (o todas si ``limite`` es ``None``) junto con el
    total visible antes de paginar.
    """

    try:
        consulta = select(OrdenTrabajo).order_by(OrdenTrabajo.orden_id)
        filtro = _filtro_visibilidad(principal)
        if filtro is not None:
            consulta = consulta.where(filtro)
        total = db.scalar(
            select(func.count()).select_from(consulta.order_by(None).subquery())
        ) or 0
        if limite is not None:
            consulta = consulta.limit(limite).offset(desde)
        return list(db.scalars(consulta).unique().all()), int(total)
    except SQLAlchemyError as exc:
        db.rollback()
        raise PersistenciaOrdenError("No fue posible consultar las órdenes") from exc


def listar_historial_ordenes_vehiculo(
    db: Session,
    principal: PrincipalAutenticado,
    vehiculo_id: int,
    *,
    limit: int,
    offset: int,
) -> tuple[list[OrdenTrabajo], int]:
    """Lista una página de órdenes del vehículo dentro del alcance del principal."""

    try:
        visible = select(Vehiculo.vehiculo_id).where(
            Vehiculo.vehiculo_id == vehiculo_id
        )
        if NombreRol.ADMINISTRADOR not in principal.roles:
            alcances_vehiculo = []
            if NombreRol.CLIENTE in principal.roles:
                alcances_vehiculo.append(
                    Vehiculo.cliente.has(
                        Cliente.usuario_id == principal.usuario_id
                    )
                )
            if NombreRol.MECANICO in principal.roles:
                orden_asignada = (
                    select(OrdenTrabajo.orden_id)
                    .where(
                        OrdenTrabajo.vehiculo_id == Vehiculo.vehiculo_id,
                        OrdenTrabajo.mecanico_actual_id == principal.usuario_id,
                    )
                    .exists()
                )
                alcances_vehiculo.append(orden_asignada)
            visible = visible.where(
                or_(*alcances_vehiculo) if alcances_vehiculo else false()
            )

        if db.scalar(visible) is None:
            raise VehiculoNoEncontradoError("Vehículo no encontrado")

        consulta = select(OrdenTrabajo).where(
            OrdenTrabajo.vehiculo_id == vehiculo_id
        )
        filtro = _filtro_visibilidad(principal)
        if filtro is not None:
            consulta = consulta.where(filtro)

        total = db.scalar(
            select(func.count()).select_from(consulta.order_by(None).subquery())
        ) or 0
        pagina = (
            consulta.order_by(
                OrdenTrabajo.creado_en.desc(),
                OrdenTrabajo.orden_id.desc(),
            )
            .limit(limit)
            .offset(offset)
        )
        return list(db.scalars(pagina).unique().all()), total
    except VehiculoNoEncontradoError:
        raise
    except SQLAlchemyError as exc:
        db.rollback()
        raise PersistenciaOrdenError(
            "No fue posible consultar el historial del vehículo"
        ) from exc


def obtener_orden_visible(
    db: Session,
    principal: PrincipalAutenticado,
    orden_id: int,
) -> OrdenTrabajo:
    """Obtiene una orden sin revelar si una orden no visible realmente existe."""

    try:
        consulta = select(OrdenTrabajo).where(OrdenTrabajo.orden_id == orden_id)
        filtro = _filtro_visibilidad(principal)
        if filtro is not None:
            consulta = consulta.where(filtro)
        orden = db.scalar(consulta)
    except SQLAlchemyError as exc:
        db.rollback()
        raise PersistenciaOrdenError("No fue posible consultar la orden") from exc

    if orden is None:
        raise OrdenNoEncontradaError("Orden no encontrada")
    return orden


def obtener_historial_orden(
    db: Session,
    principal: PrincipalAutenticado,
    orden_id: int,
    *,
    limite: int | None = None,
    desde: int = 0,
) -> tuple[list[HistorialEstado], int]:
    """Devuelve el historial cronológico de una orden visible al principal.

    Aplica la misma autorización por recurso del detalle: una orden inexistente
    o ajena responde el mismo error de recurso ausente. Devuelve la página
    pedida y el total de cambios de estado.
    """

    obtener_orden_visible(db, principal, orden_id)
    try:
        base = select(HistorialEstado).where(HistorialEstado.orden_id == orden_id)
        total = db.scalar(
            select(func.count()).select_from(base.order_by(None).subquery())
        ) or 0
        consulta = base.order_by(
            # El orden por id desempata filas con la misma fecha_hora.
            HistorialEstado.fecha_hora,
            HistorialEstado.historial_id,
        )
        if limite is not None:
            consulta = consulta.limit(limite).offset(desde)
        return list(db.scalars(consulta).all()), int(total)
    except SQLAlchemyError as exc:
        db.rollback()
        raise PersistenciaOrdenError(
            "No fue posible consultar el historial de la orden"
        ) from exc


def cambiar_estado_orden(
    db: Session,
    *,
    orden_id: int,
    estado_destino: int,
    principal: PrincipalAutenticado,
    observacion: str | None = None,
) -> OrdenTrabajo:
    """Valida rol, estructura y operaciones específicas antes del cambio directo.

    El lock de la orden se conserva hasta el commit o rollback, de modo que una
    operación concurrente observa el estado confirmado por la anterior. Dentro
    de la misma transacción se actualiza ``estado_codigo`` y se registra el
    historial con el actor autenticado y ``origen="usuario"``.
    """

    try:
        orden = db.scalar(_consulta_orden_para_actualizacion(orden_id))
        if orden is None:
            raise OrdenNoEncontradaError("Orden no encontrada")
        if not _puede_cambiar_estado(orden, principal):
            raise OrdenEstadoNoAutorizadoError(
                "No tienes permiso para cambiar el estado de esta orden"
            )

        try:
            validar_transicion(orden.estado_codigo, estado_destino)
        except EstadoOrdenDesconocidoError as exc:
            raise OrdenEstadoInvalidoError(str(exc)) from exc
        except TransicionOrdenNoPermitidaError as exc:
            raise OrdenTransicionNoPermitidaError(str(exc)) from exc

        # El contrato existente exige motivo para Cancelado. Mantener primero
        # ese error de validación (422); un motivo válido no sustituye el flujo
        # de negocio de rechazo/cancelación, que se bloquea más abajo.
        if estado_destino == CANCELADO:
            if observacion is None:
                raise OrdenObservacionInvalidaError(
                    "Toda transición a Cancelado requiere una observación o motivo no vacío"
                )
            if not observacion.strip():
                raise OrdenObservacionInvalidaError(
                    "La observación no puede estar vacía ni contener solo espacios"
                )

        for (origen, evento), destino in TRANSICIONES_PERMITIDAS.items():
            if origen == orden.estado_codigo and destino == estado_destino:
                operacion = _OPERACIONES_ESPECIFICAS_POR_EVENTO.get(evento)
                if operacion is not None:
                    raise OrdenTransicionNoPermitidaError(
                        f"Esta transición requiere la operación específica {operacion}"
                    )
                motivo_bloqueo = _EVENTOS_SIN_OPERACION_FUNCIONAL.get(evento)
                if motivo_bloqueo is not None:
                    raise OrdenTransicionNoPermitidaError(motivo_bloqueo)

                if evento == EventoOrden.FINALIZACION_TRABAJO and not (
                    NombreRol.MECANICO in principal.roles
                    and orden.mecanico_actual_id == principal.usuario_id
                ):
                    raise OrdenEstadoNoAutorizadoError(
                        "Solo el mecánico asignado puede finalizar el trabajo"
                    )

        estado_anterior = orden.estado_codigo
        orden.estado_codigo = estado_destino
        registrar_historial_estado(
            db,
            orden_id=orden.orden_id,
            estado_anterior=estado_anterior,
            estado_nuevo=estado_destino,
            actor_usuario_id=principal.usuario_id,
            origen="usuario",
            observacion=observacion,
        )
        db.flush()
        db.refresh(orden)
        db.commit()
        return orden
    except (
        OrdenNoEncontradaError,
        OrdenEstadoNoAutorizadoError,
        OrdenEstadoInvalidoError,
        OrdenTransicionNoPermitidaError,
        OrdenObservacionInvalidaError,
    ):
        db.rollback()
        raise
    except SQLAlchemyError as exc:
        db.rollback()
        raise PersistenciaOrdenError(
            "No fue posible cambiar el estado de la orden"
        ) from exc


def _bloquear_orden_e_ingreso_para_salida(
    db: Session, orden_id: int,
) -> tuple[OrdenTrabajo, IngresoVehiculo]:
    """Comparte el orden de bloqueos del alta: vehículo antes que orden.

    El alta y la salida de un mismo vehículo deben decidir sobre la misma
    estancia en serie. populate_existing evita usar una orden/ingreso que la
    sesión hubiera leído antes de esperar el bloqueo.
    """
    vehiculo_id = db.scalar(
        select(OrdenTrabajo.vehiculo_id).where(OrdenTrabajo.orden_id == orden_id)
    )
    if vehiculo_id is None:
        raise OrdenNoEncontradaError("Orden no encontrada")
    db.scalar(_consulta_vehiculo_para_actualizacion(vehiculo_id))
    orden = db.scalar(
        _consulta_orden_para_actualizacion(orden_id)
        .execution_options(populate_existing=True)
    )
    if orden is None:
        raise OrdenNoEncontradaError("Orden no encontrada")
    ingreso = db.scalar(
        select(IngresoVehiculo)
        .where(IngresoVehiculo.ingreso_id == orden.ingreso_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if ingreso is None or ingreso.vehiculo_id != orden.vehiculo_id:
        raise SalidaVehiculoNoPermitidaError(
            "El ingreso de la orden no corresponde al vehículo; requiere revisión"
        )
    return orden, ingreso


def _validar_ingreso_para_salida(
    db: Session, orden: OrdenTrabajo, ingreso: IngresoVehiculo,
) -> None:
    if ingreso.salida_en is not None:
        raise SalidaVehiculoNoPermitidaError(
            "El ingreso ya tiene una salida física registrada"
        )
    otra_activa = db.scalar(
        select(OrdenTrabajo.orden_id).where(
            OrdenTrabajo.ingreso_id == ingreso.ingreso_id,
            OrdenTrabajo.orden_id != orden.orden_id,
            OrdenTrabajo.estado_codigo.not_in((ENTREGADO, CANCELADO)),
        ).order_by(OrdenTrabajo.orden_id).limit(1)
    )
    if otra_activa is not None:
        raise SalidaVehiculoNoPermitidaError(
            f"El vehículo no puede salir: la orden n° {otra_activa} "
            "sigue activa en el mismo ingreso"
        )


def registrar_devolucion_fisica(
    db: Session, *, orden_id: int, administrador_id: int,
) -> OrdenTrabajo:
    """Devuelve una atención cancelada sin cambiar su estado ni su historial."""
    try:
        orden, ingreso = _bloquear_orden_e_ingreso_para_salida(db, orden_id)
        if orden.estado_codigo != CANCELADO:
            raise SalidaVehiculoNoPermitidaError(
                "La devolución física solo se puede registrar de una orden Cancelada"
            )
        if orden.devuelto_en is not None or orden.devuelto_por_id is not None:
            if (orden.devuelto_en is None or orden.devuelto_por_id is None
                    or ingreso.salida_en is None):
                raise SalidaVehiculoNoPermitidaError(
                    "La devolución histórica está incompleta; requiere revisión"
                )
            # Puede haber una atención posterior en otro ingreso. Este reintento
            # solo confirma la devolución original, sin tocar la nueva estancia.
            db.commit()
            return orden
        _validar_ingreso_para_salida(db, orden, ingreso)
        fecha = db.scalar(select(func.now()))
        orden.devuelto_en = fecha
        orden.devuelto_por_id = administrador_id
        ingreso.salida_en = fecha
        db.flush()
        db.refresh(orden)
        db.commit()
        return orden
    except (OrdenNoEncontradaError, SalidaVehiculoNoPermitidaError):
        db.rollback()
        raise
    except SQLAlchemyError as exc:
        db.rollback()
        raise PersistenciaOrdenError(
            "No fue posible registrar la devolución física"
        ) from exc


def registrar_entrega_fisica(
    db: Session,
    *,
    orden_id: int,
    administrador_id: int,
    observacion: str | None = None,
) -> tuple[OrdenTrabajo, HistorialEstado]:
    """Registra la entrega física y `Listo → Entregado` de forma atómica.

    El vehículo, la orden y el ingreso quedan bloqueados hasta confirmar. Repetir
    la operación después de una respuesta perdida devuelve la entrega y el
    historial originales, sin reemplazar la fecha ni agregar otro historial.
    """

    try:
        orden, ingreso = _bloquear_orden_e_ingreso_para_salida(db, orden_id)
        if orden.estado_codigo == ENTREGADO:
            historial = db.scalar(
                select(HistorialEstado)
                .where(
                    HistorialEstado.orden_id == orden_id,
                    HistorialEstado.estado_nuevo == ENTREGADO,
                )
                .order_by(HistorialEstado.historial_id)
                .limit(1)
            )
            if historial is None or orden.entregado_en is None or orden.entregado_por_id is None:
                raise EntregaOrdenInconsistenteError(
                    "La orden entregada no conserva el registro de entrega completo"
                )
            # Un registro histórico puede carecer de salida_en. No inventar
            # su fecha ni corregirlo al repetir una entrega anterior.
            db.commit()
            return orden, historial

        if orden.estado_codigo != LISTO:
            raise OrdenTransicionNoPermitidaError(
                "La entrega física solo se puede registrar desde Listo"
            )

        _validar_ingreso_para_salida(db, orden, ingreso)
        estado_nuevo = resolver_transicion(
            orden.estado_codigo, EventoOrden.ENTREGA_FISICA
        )
        estado_anterior = orden.estado_codigo
        orden.estado_codigo = estado_nuevo
        fecha = db.scalar(select(func.now()))
        orden.entregado_en = fecha
        orden.entregado_por_id = administrador_id
        ingreso.salida_en = fecha
        historial = registrar_historial_estado(
            db,
            orden_id=orden.orden_id,
            estado_anterior=estado_anterior,
            estado_nuevo=estado_nuevo,
            actor_usuario_id=administrador_id,
            origen="usuario",
            observacion=observacion,
        )
        db.flush()
        db.refresh(orden)
        db.commit()
        return orden, historial
    except (
        OrdenNoEncontradaError,
        OrdenTransicionNoPermitidaError,
        EntregaOrdenInconsistenteError,
        SalidaVehiculoNoPermitidaError,
        OrdenObservacionInvalidaError,
    ):
        db.rollback()
        raise
    except SQLAlchemyError as exc:
        db.rollback()
        raise PersistenciaOrdenError(
            "No fue posible registrar la entrega física"
        ) from exc


def aplicar_decision_presupuesto(
    db: Session, *, orden_id: int, decision_id: int,
    principal: PrincipalAutenticado, token: str, verificador: VerificadorDecisiones,
) -> AplicacionDecisionRespuesta:
    """Verifica el hecho en MS3 y aplica una sola transición local auditada.

    El bloqueo serializa decisiones sobre la misma orden. La referencia única
    del historial hace durable el reintento incluso tras avanzar a otro estado.
    MS3 ya confirmó su decisión antes de llamar a esta operación.
    """
    try:
        if NombreRol.CLIENTE not in principal.roles:
            raise OrdenEstadoNoAutorizadoError("Se requiere rol Cliente")
        orden = db.scalar(_consulta_orden_para_actualizacion(orden_id))
        if orden is None:
            raise OrdenNoEncontradaError("Orden no encontrada")
        propietario = db.scalar(
            select(Cliente.usuario_id).join(Vehiculo, Vehiculo.cliente_id == Cliente.cliente_id)
            .where(Vehiculo.vehiculo_id == orden.vehiculo_id)
        )
        if propietario != principal.usuario_id:
            raise OrdenNoEncontradaError("Orden no encontrada")

        historial = db.scalar(select(HistorialEstado).where(
            HistorialEstado.decision_presupuesto_id == decision_id,
        ))
        if historial is not None:
            if historial.orden_id != orden_id or historial.actor_usuario_id != principal.usuario_id:
                raise DecisionNoVisibleError("Decisión no encontrada")
            respuesta = _aplicacion_de_historial(historial)
            db.commit()  # Libera el lock sin modificar estado ni historial.
            return respuesta

        decision = verificador.consultar(decision_id, token)
        if (decision.decision_id != decision_id or decision.orden_id != orden_id
                or decision.cliente_usuario_id != principal.usuario_id):
            raise DecisionNoVisibleError("Decisión no encontrada")
        if not decision.primera_decision:
            raise DecisionNoAplicableError("Una modificación no produce esta transición inicial")

        if decision.decision == "rechazado":
            evento = EventoOrden.RECHAZO_PRIMER_PRESUPUESTO
        elif decision.repuestos_disponibles is True:
            evento = EventoOrden.PRIMERA_APROBACION_CON_REPUESTOS
        elif decision.repuestos_disponibles is False:
            evento = EventoOrden.PRIMERA_APROBACION_SIN_REPUESTOS
        else:
            raise DecisionNoAplicableError("La aprobación no conserva una evaluación de stock")
        try:
            destino = resolver_transicion(orden.estado_codigo, evento)
        except (EstadoOrdenDesconocidoError, TransicionOrdenNoPermitidaError) as exc:
            raise OrdenTransicionNoPermitidaError(str(exc)) from exc

        historial = registrar_historial_estado(
            db, orden_id=orden_id, estado_anterior=orden.estado_codigo, estado_nuevo=destino,
            actor_usuario_id=principal.usuario_id, origen="usuario",
            observacion=decision.motivo if decision.decision == "rechazado" else None,
            decision_presupuesto_id=decision_id,
        )
        orden.estado_codigo = destino
        db.flush()
        respuesta = _aplicacion_de_historial(historial)
        db.commit()
        return respuesta
    except (OrdenEstadoNoAutorizadoError, OrdenNoEncontradaError,
            OrdenTransicionNoPermitidaError, OrdenObservacionInvalidaError,
            DecisionNoVisibleError, DecisionNoAplicableError,
            ServicioPresupuestosNoDisponibleError):
        db.rollback()
        raise
    except SQLAlchemyError as exc:
        db.rollback()
        raise PersistenciaOrdenError("No fue posible aplicar la decisión") from exc


def aplicar_envio_inicial_presupuesto(
    db: Session, *, orden_id: int, presupuesto_id: int,
    principal: PrincipalAutenticado, token: str,
    verificador: VerificadorEnviosPresupuesto,
) -> AplicacionEnvioPresupuestoRespuesta:
    """Aplica el primer envío confirmado por MS3 con estado e historial atómicos."""
    try:
        if NombreRol.ADMINISTRADOR not in principal.roles:
            raise OrdenEstadoNoAutorizadoError("Se requiere rol Administrador")
        orden = db.scalar(_consulta_orden_para_actualizacion(orden_id))
        if orden is None:
            raise OrdenNoEncontradaError("Orden no encontrada")

        historial = db.scalar(select(HistorialEstado).where(
            HistorialEstado.envio_presupuesto_id == presupuesto_id,
        ))
        if historial is not None:
            if historial.orden_id != orden_id:
                raise EnvioPresupuestoNoVisibleError("Envío inicial no encontrado")
            respuesta = _aplicacion_de_envio(historial)
            db.commit()
            return respuesta

        envio = verificador.consultar(presupuesto_id, token)
        if envio.orden_id != orden_id or envio.presupuesto_id != presupuesto_id:
            raise EnvioPresupuestoNoVisibleError("Envío inicial no encontrado")
        try:
            destino = resolver_transicion(
                orden.estado_codigo, EventoOrden.ENVIO_PRIMER_PRESUPUESTO,
            )
        except (EstadoOrdenDesconocidoError, TransicionOrdenNoPermitidaError) as exc:
            raise OrdenTransicionNoPermitidaError(str(exc)) from exc

        historial = registrar_historial_estado(
            db, orden_id=orden_id, estado_anterior=orden.estado_codigo,
            estado_nuevo=destino, actor_usuario_id=principal.usuario_id,
            origen="usuario", envio_presupuesto_id=presupuesto_id,
        )
        orden.estado_codigo = destino
        db.flush()
        respuesta = _aplicacion_de_envio(historial)
        db.commit()
        return respuesta
    except (OrdenEstadoNoAutorizadoError, OrdenNoEncontradaError,
            OrdenTransicionNoPermitidaError, EnvioPresupuestoNoVisibleError,
            EnvioPresupuestoNoAplicableError,
            ServicioPresupuestosNoDisponibleError):
        db.rollback()
        raise
    except SQLAlchemyError as exc:
        db.rollback()
        raise PersistenciaOrdenError("No fue posible aplicar el envío del presupuesto") from exc


def aplicar_disponibilidad_repuestos(
    db: Session,
    *,
    orden_id: int,
    clave_operacion: str,
    principal: PrincipalAutenticado,
    token: str,
    verificador: VerificadorDisponibilidadRepuestos,
) -> AplicacionDisponibilidadRepuestosRespuesta:
    """Aplica 4 → 5 solo con reserva confirmada por MS3 y clave idempotente."""
    try:
        if NombreRol.ADMINISTRADOR not in principal.roles:
            raise OrdenEstadoNoAutorizadoError("Se requiere rol Administrador")
        orden = db.scalar(_consulta_orden_para_actualizacion(orden_id))
        if orden is None:
            raise OrdenNoEncontradaError("Orden no encontrada")

        historial = db.scalar(
            select(HistorialEstado).where(
                HistorialEstado.disponibilidad_repuestos_clave_operacion
                == clave_operacion
            )
        )
        if historial is not None:
            if historial.orden_id != orden_id:
                raise DisponibilidadRepuestosNoVisibleError(
                    "Reserva de repuestos no encontrada"
                )
            respuesta = _aplicacion_de_disponibilidad(historial, clave_operacion)
            db.commit()
            return respuesta

        hecho = verificador.consultar(orden_id, clave_operacion, token)
        if hecho.orden_id != orden_id or hecho.clave_operacion != clave_operacion:
            raise DisponibilidadRepuestosNoVisibleError(
                "Reserva de repuestos no encontrada"
            )
        try:
            destino = resolver_transicion(
                orden.estado_codigo, EventoOrden.DISPONIBILIDAD_REPUESTOS,
            )
        except (EstadoOrdenDesconocidoError, TransicionOrdenNoPermitidaError) as exc:
            raise OrdenTransicionNoPermitidaError(str(exc)) from exc

        historial = registrar_historial_estado(
            db,
            orden_id=orden_id,
            estado_anterior=orden.estado_codigo,
            estado_nuevo=destino,
            actor_usuario_id=principal.usuario_id,
            origen="usuario",
            observacion="Disponibilidad de repuestos confirmada por MS3",
            disponibilidad_repuestos_clave_operacion=clave_operacion,
        )
        orden.estado_codigo = destino
        db.flush()
        respuesta = _aplicacion_de_disponibilidad(historial, clave_operacion)
        db.commit()
        return respuesta
    except (
        OrdenEstadoNoAutorizadoError,
        OrdenNoEncontradaError,
        OrdenTransicionNoPermitidaError,
        DisponibilidadRepuestosNoVisibleError,
        DisponibilidadRepuestosNoAplicableError,
        ServicioPresupuestosNoDisponibleError,
    ):
        db.rollback()
        raise
    except SQLAlchemyError as exc:
        db.rollback()
        raise PersistenciaOrdenError(
            "No fue posible aplicar la disponibilidad de repuestos"
        ) from exc


def _aplicacion_de_historial(historial: HistorialEstado) -> AplicacionDecisionRespuesta:
    return AplicacionDecisionRespuesta(
        decision_id=historial.decision_presupuesto_id, orden_id=historial.orden_id,
        estado_aplicado=historial.estado_nuevo, historial_id=historial.historial_id,
    )


def _aplicacion_de_envio(historial: HistorialEstado) -> AplicacionEnvioPresupuestoRespuesta:
    return AplicacionEnvioPresupuestoRespuesta(
        presupuesto_id=historial.envio_presupuesto_id, orden_id=historial.orden_id,
        estado_aplicado=historial.estado_nuevo, historial_id=historial.historial_id,
    )


def _aplicacion_de_disponibilidad(
    historial: HistorialEstado, clave_operacion: str,
) -> AplicacionDisponibilidadRepuestosRespuesta:
    return AplicacionDisponibilidadRepuestosRespuesta(
        clave_operacion=clave_operacion,
        orden_id=historial.orden_id,
        estado_aplicado=historial.estado_nuevo,
        historial_id=historial.historial_id,
    )


def _puede_cambiar_estado(
    orden: OrdenTrabajo,
    principal: PrincipalAutenticado,
) -> bool:
    """El Administrador o el Mecánico asignado pueden mover el estado."""

    if NombreRol.ADMINISTRADOR in principal.roles:
        return True
    return (
        NombreRol.MECANICO in principal.roles
        and orden.mecanico_actual_id == principal.usuario_id
    )


def _filtro_visibilidad(
    principal: PrincipalAutenticado,
) -> ColumnElement[bool] | None:
    """Construye la autorización por recurso específica del dominio órdenes."""

    if NombreRol.ADMINISTRADOR in principal.roles:
        return None

    alcances = []
    if NombreRol.CLIENTE in principal.roles:
        alcances.append(
            OrdenTrabajo.vehiculo.has(
                Vehiculo.cliente.has(Cliente.usuario_id == principal.usuario_id)
            )
        )
    if NombreRol.MECANICO in principal.roles:
        alcances.append(OrdenTrabajo.mecanico_actual_id == principal.usuario_id)

    return or_(*alcances) if alcances else false()
