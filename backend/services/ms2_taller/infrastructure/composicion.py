"""Composición de los casos de uso de órdenes para los adaptadores de MS2."""
from sqlalchemy.orm import Session

from services.ms2_taller.adapters.outbound.persistence.asignaciones_orden import AsignacionesOrdenSQL
from services.ms2_taller.adapters.outbound.persistence.cancelaciones_orden import CancelacionesOrdenSQL
from services.ms2_taller.adapters.outbound.persistence.consultas_orden import ConsultasOrdenesSQL
from services.ms2_taller.adapters.outbound.persistence.registro_orden import RegistroOrdenSQL
from services.ms2_taller.adapters.outbound.persistence.salidas_vehiculo import SalidasVehiculoSQL
from services.ms2_taller.adapters.outbound.persistence.transiciones_orden import TransicionesOrdenSQL
from services.ms2_taller.application.use_cases.ordenes import (
    asignar_mecanico as asignaciones,
    cancelar_orden,
    confirmaciones_ms3,
    consultar_ordenes,
    registrar_orden,
    salida_vehiculo,
)
from services.ms2_taller.application.use_cases.ordenes.cambiar_estado import cambiar_estado
from services.ms2_taller.application.ports.ordenes import (
    VerificadorDecisiones,
    VerificadorDisponibilidadRepuestos,
    VerificadorEnviosPresupuesto,
)
from services.ms2_taller.adapters.outbound.persistence.models.historial_estado import HistorialEstado
from services.ms2_taller.adapters.outbound.persistence.models.orden_trabajo import OrdenTrabajo
from services.ms2_taller.adapters.outbound.persistence.models.solicitud_cancelacion import SolicitudCancelacion
from shared.contratos_decisiones import (
    AplicacionDecisionRespuesta,
    AplicacionDisponibilidadRepuestosRespuesta,
    AplicacionEnvioPresupuestoRespuesta,
)
from shared.domain.identidad import PrincipalAutenticado


def cambiar_estado_orden(
    db: Session,
    *,
    orden_id: int,
    estado_destino: int,
    principal: PrincipalAutenticado,
    observacion: str | None = None,
) -> OrdenTrabajo:
    persistencia = TransicionesOrdenSQL(db)
    cambiar_estado(
        persistencia, orden_id=orden_id, estado_destino=estado_destino,
        actor_id=principal.usuario_id, roles=principal.roles, observacion=observacion,
    )
    return persistencia.orden_persistida


def aplicar_decision_presupuesto(
    db: Session, *, orden_id: int, decision_id: int,
    principal: PrincipalAutenticado, token: str, verificador: VerificadorDecisiones,
) -> AplicacionDecisionRespuesta:
    resultado = confirmaciones_ms3.aplicar_decision_presupuesto(
        TransicionesOrdenSQL(db), verificador, orden_id=orden_id, decision_id=decision_id,
        actor_id=principal.usuario_id, roles=principal.roles, token=token,
    )
    return AplicacionDecisionRespuesta(
        decision_id=decision_id, orden_id=resultado.orden_id,
        estado_aplicado=resultado.estado_aplicado, historial_id=resultado.historial_id,
    )


def aplicar_envio_inicial_presupuesto(
    db: Session, *, orden_id: int, presupuesto_id: int,
    principal: PrincipalAutenticado, token: str, verificador: VerificadorEnviosPresupuesto,
) -> AplicacionEnvioPresupuestoRespuesta:
    resultado = confirmaciones_ms3.aplicar_envio_inicial_presupuesto(
        TransicionesOrdenSQL(db), verificador, orden_id=orden_id, presupuesto_id=presupuesto_id,
        actor_id=principal.usuario_id, roles=principal.roles, token=token,
    )
    return AplicacionEnvioPresupuestoRespuesta(
        presupuesto_id=presupuesto_id, orden_id=resultado.orden_id,
        estado_aplicado=resultado.estado_aplicado, historial_id=resultado.historial_id,
    )


def aplicar_disponibilidad_repuestos(
    db: Session, *, orden_id: int, clave_operacion: str,
    principal: PrincipalAutenticado, token: str, verificador: VerificadorDisponibilidadRepuestos,
) -> AplicacionDisponibilidadRepuestosRespuesta:
    resultado = confirmaciones_ms3.aplicar_disponibilidad_repuestos(
        TransicionesOrdenSQL(db), verificador, orden_id=orden_id, clave_operacion=clave_operacion,
        actor_id=principal.usuario_id, roles=principal.roles, token=token,
    )
    return AplicacionDisponibilidadRepuestosRespuesta(
        clave_operacion=clave_operacion, orden_id=resultado.orden_id,
        estado_aplicado=resultado.estado_aplicado, historial_id=resultado.historial_id,
    )


def crear_orden(db: Session, vehiculo_id: int, administrador_id: int) -> OrdenTrabajo:
    persistencia = RegistroOrdenSQL(db)
    registrar_orden.crear_orden(persistencia, vehiculo_id, administrador_id)
    return persistencia.orden_persistida


def registrar_orden_sin_confirmar(
    db: Session, vehiculo_id: int, administrador_id: int,
) -> OrdenTrabajo:
    persistencia = RegistroOrdenSQL(db)
    registrar_orden.registrar_orden_sin_confirmar(persistencia, vehiculo_id, administrador_id)
    return persistencia.orden_persistida


def asignar_mecanico(
    db: Session, *, orden_id: int, mecanico_id: int, administrador_id: int,
    observacion: str | None = None,
) -> OrdenTrabajo:
    persistencia = AsignacionesOrdenSQL(db)
    asignaciones.asignar_mecanico(
        persistencia, orden_id=orden_id, mecanico_id=mecanico_id,
        administrador_id=administrador_id, observacion=observacion,
    )
    return persistencia.orden_persistida


def verificar_y_asignar_mecanico(
    db: Session, *, orden_id: int, mecanico_id: int, principal: PrincipalAutenticado,
    token: str, verificador: asignaciones.VerificadorMecanicos, observacion: str | None,
) -> OrdenTrabajo:
    persistencia = AsignacionesOrdenSQL(db)
    asignaciones.verificar_y_asignar_mecanico(
        persistencia, verificador, orden_id=orden_id, mecanico_id=mecanico_id,
        principal=principal, token=token, observacion=observacion,
    )
    return persistencia.orden_persistida


def solicitar_cancelacion_orden(
    db: Session, *, orden_id: int, principal: PrincipalAutenticado, token: str,
    motivo: str, verificador: cancelar_orden.VerificadorAprobacionInicial,
) -> tuple[SolicitudCancelacion, bool]:
    persistencia = CancelacionesOrdenSQL(db)
    creada = cancelar_orden.solicitar_cancelacion(
        persistencia, verificador, orden_id=orden_id, principal=principal, token=token, motivo=motivo,
    )
    return persistencia.solicitud_persistida, creada


def confirmar_cancelacion_orden(
    db: Session, *, orden_id: int, principal: PrincipalAutenticado, token: str,
    verificador: cancelar_orden.VerificadorAprobacionInicial,
) -> OrdenTrabajo:
    persistencia = CancelacionesOrdenSQL(db)
    cancelar_orden.confirmar_cancelacion(
        persistencia, verificador, orden_id=orden_id, principal=principal, token=token,
    )
    return persistencia.orden_persistida


def registrar_devolucion_fisica(
    db: Session, *, orden_id: int, administrador_id: int,
) -> OrdenTrabajo:
    persistencia = SalidasVehiculoSQL(db)
    salida_vehiculo.registrar_devolucion(
        persistencia, orden_id=orden_id, administrador_id=administrador_id,
    )
    return persistencia.orden_persistida


def registrar_entrega_fisica(
    db: Session, *, orden_id: int, administrador_id: int, observacion: str | None = None,
) -> tuple[OrdenTrabajo, HistorialEstado]:
    persistencia = SalidasVehiculoSQL(db)
    salida_vehiculo.registrar_entrega(
        persistencia, orden_id=orden_id, administrador_id=administrador_id, observacion=observacion,
    )
    return persistencia.orden_persistida, persistencia.historial_entrega


def listar_ordenes(
    db: Session, principal: PrincipalAutenticado, *, limite: int | None = None, desde: int = 0,
) -> tuple[list[OrdenTrabajo], int]:
    return consultar_ordenes.listar_ordenes(
        ConsultasOrdenesSQL(db), principal, limite=limite, desde=desde,
    )


def listar_historial_ordenes_vehiculo(
    db: Session, principal: PrincipalAutenticado, vehiculo_id: int, *, limit: int, offset: int,
) -> tuple[list[OrdenTrabajo], int]:
    return consultar_ordenes.listar_historial_ordenes_vehiculo(
        ConsultasOrdenesSQL(db), principal, vehiculo_id, limit=limit, offset=offset,
    )


def obtener_orden_visible(db: Session, principal: PrincipalAutenticado, orden_id: int) -> OrdenTrabajo:
    return consultar_ordenes.obtener_orden_visible(ConsultasOrdenesSQL(db), principal, orden_id)


def obtener_historial_orden(
    db: Session, principal: PrincipalAutenticado, orden_id: int, *,
    limite: int | None = None, desde: int = 0,
) -> tuple[list[HistorialEstado], int]:
    return consultar_ordenes.obtener_historial_orden(
        ConsultasOrdenesSQL(db), principal, orden_id, limite=limite, desde=desde,
    )
