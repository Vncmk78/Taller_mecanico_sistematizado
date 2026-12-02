"""Lógica de registro, consulta y actualización de vehículos.

Este módulo no conoce JWT, headers ni FastAPI. Recibe un ``Cliente`` que ya
fue resuelto internamente y concentra las operaciones de persistencia para que
la futura integración de autenticación no obligue a reescribirlas.
"""

from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from services.ms2_taller.adapters.outbound.persistence.models.cliente import Cliente
from services.ms2_taller.adapters.outbound.persistence.models.orden_trabajo import OrdenTrabajo
from services.ms2_taller.adapters.outbound.persistence.models.vehiculo import Vehiculo
from services.ms2_taller.adapters.inbound.http.schemas.vehiculo import VehiculoActualizar, VehiculoCrear

_RESTRICCION_PATENTE_UNICA = "uq_vehiculo_patente"


class PatenteDuplicadaError(Exception):
    """La patente exacta ya se encuentra registrada."""


class PersistenciaVehiculoError(Exception):
    """La operación de persistencia no pudo completarse de forma segura."""


class VehiculoNoEncontradoError(Exception):
    """No existe un vehículo propio que coincida con el identificador."""


def crear_vehiculo(
    db: Session,
    cliente: Cliente,
    datos: VehiculoCrear,
) -> Vehiculo:
    """Registra un vehículo para un ``Cliente`` ya resuelto internamente."""

    try:
        patente_existente = db.scalar(
            select(Vehiculo.vehiculo_id)
            .where(Vehiculo.patente == datos.patente)
            .limit(1)
        )
        if patente_existente is not None:
            raise PatenteDuplicadaError("La patente ya está registrada")

        vehiculo = Vehiculo(
            cliente_id=cliente.cliente_id,
            patente=datos.patente,
            marca=datos.marca,
            modelo=datos.modelo,
            anio=datos.anio,
            kilometraje=datos.kilometraje,
        )
        db.add(vehiculo)
        db.flush()
        db.refresh(vehiculo)
        db.commit()
        return vehiculo
    except PatenteDuplicadaError:
        db.rollback()
        raise
    except IntegrityError as exc:
        db.rollback()
        if _es_conflicto_patente(exc):
            raise PatenteDuplicadaError("La patente ya está registrada") from exc
        raise PersistenciaVehiculoError(
            "No fue posible registrar el vehículo"
        ) from exc
    except SQLAlchemyError as exc:
        db.rollback()
        raise PersistenciaVehiculoError(
            "No fue posible registrar el vehículo"
        ) from exc


def _paginar_consulta(
    db: Session, consulta, *, limite: int | None, desde: int
) -> tuple[list[Vehiculo], int]:
    """Devuelve una página de ``consulta`` y el total antes de paginar."""

    total = db.scalar(
        select(func.count()).select_from(consulta.order_by(None).subquery())
    ) or 0
    if limite is not None:
        consulta = consulta.limit(limite).offset(desde)
    return list(db.scalars(consulta).unique().all()), int(total)


def listar_vehiculos(
    db: Session,
    cliente: Cliente,
    *,
    limite: int | None = None,
    desde: int = 0,
) -> tuple[list[Vehiculo], int]:
    """Lista los vehículos del ``Cliente`` recibido, paginados si se pide."""

    try:
        consulta = (
            select(Vehiculo)
            .where(Vehiculo.cliente_id == cliente.cliente_id)
            .order_by(Vehiculo.vehiculo_id)
        )
        return _paginar_consulta(db, consulta, limite=limite, desde=desde)
    except SQLAlchemyError as exc:
        db.rollback()
        raise PersistenciaVehiculoError(
            "No fue posible consultar los vehículos"
        ) from exc


def listar_vehiculos_taller(
    db: Session, *, limite: int | None = None, desde: int = 0
) -> tuple[list[Vehiculo], int]:
    """Lista el parque vehicular global del Administrador, paginado."""

    try:
        consulta = select(Vehiculo).order_by(Vehiculo.vehiculo_id)
        return _paginar_consulta(db, consulta, limite=limite, desde=desde)
    except SQLAlchemyError as exc:
        db.rollback()
        raise PersistenciaVehiculoError(
            "No fue posible consultar los vehículos"
        ) from exc


def listar_vehiculos_para_mecanico(
    db: Session,
    mecanico_usuario_id: int,
    *,
    limite: int | None = None,
    desde: int = 0,
) -> tuple[list[Vehiculo], int]:
    """Lista los vehículos con órdenes asignadas al mecánico, sin duplicados.

    Un vehículo puede aparecer en más de una orden activa del mismo mecánico;
    el join devuelve una fila por orden, por eso se eliminan los duplicados con
    ``unique()`` conservando el orden por identificador. El total se calcula
    sobre la misma consulta, de modo que no cuenta duplicados.
    """

    try:
        consulta = (
            select(Vehiculo)
            .join(OrdenTrabajo, OrdenTrabajo.vehiculo_id == Vehiculo.vehiculo_id)
            .where(OrdenTrabajo.mecanico_actual_id == mecanico_usuario_id)
            .order_by(Vehiculo.vehiculo_id)
            .distinct()
        )
        return _paginar_consulta(db, consulta, limite=limite, desde=desde)
    except SQLAlchemyError as exc:
        db.rollback()
        raise PersistenciaVehiculoError(
            "No fue posible consultar los vehículos"
        ) from exc


def obtener_vehiculo_propio(
    db: Session,
    cliente: Cliente,
    vehiculo_id: int,
) -> Vehiculo:
    """Obtiene un vehículo solo si pertenece al Cliente recibido."""

    try:
        vehiculo = db.scalar(
            select(Vehiculo).where(
                Vehiculo.vehiculo_id == vehiculo_id,
                Vehiculo.cliente_id == cliente.cliente_id,
            )
        )
    except SQLAlchemyError as exc:
        db.rollback()
        raise PersistenciaVehiculoError(
            "No fue posible consultar el vehículo"
        ) from exc

    if vehiculo is None:
        raise VehiculoNoEncontradoError("Vehículo no encontrado")
    return vehiculo


def obtener_vehiculo_por_id(
    db: Session,
    vehiculo_id: int,
) -> Vehiculo:
    """Obtiene cualquier vehículo por su identificador (visión administrativa)."""

    try:
        vehiculo = db.get(Vehiculo, vehiculo_id)
    except SQLAlchemyError as exc:
        db.rollback()
        raise PersistenciaVehiculoError(
            "No fue posible consultar el vehículo"
        ) from exc

    if vehiculo is None:
        raise VehiculoNoEncontradoError("Vehículo no encontrado")
    return vehiculo


def obtener_vehiculo_para_mecanico(
    db: Session,
    mecanico_usuario_id: int,
    vehiculo_id: int,
) -> Vehiculo:
    """Obtiene un vehículo solo si tiene órdenes asignadas al mecánico.

    Un vehículo inexistente y uno sin órdenes de este mecánico devuelven el
    mismo error de recurso ausente para no revelar recursos ajenos.
    """

    try:
        vehiculo = db.scalar(
            select(Vehiculo)
            .join(OrdenTrabajo, OrdenTrabajo.vehiculo_id == Vehiculo.vehiculo_id)
            .where(
                Vehiculo.vehiculo_id == vehiculo_id,
                OrdenTrabajo.mecanico_actual_id == mecanico_usuario_id,
            )
            .limit(1)
        )
    except SQLAlchemyError as exc:
        db.rollback()
        raise PersistenciaVehiculoError(
            "No fue posible consultar el vehículo"
        ) from exc

    if vehiculo is None:
        raise VehiculoNoEncontradoError("Vehículo no encontrado")
    return vehiculo


def actualizar_vehiculo_propio(
    db: Session,
    cliente: Cliente,
    vehiculo_id: int,
    datos: VehiculoActualizar,
) -> Vehiculo:
    """Actualiza únicamente los campos enviados de un vehículo propio."""

    vehiculo = obtener_vehiculo_propio(db, cliente, vehiculo_id)
    try:
        for campo, valor in datos.model_dump(exclude_unset=True).items():
            setattr(vehiculo, campo, valor)

        db.flush()
        db.refresh(vehiculo)
        db.commit()
        return vehiculo
    except SQLAlchemyError as exc:
        db.rollback()
        raise PersistenciaVehiculoError(
            "No fue posible actualizar el vehículo"
        ) from exc


def _es_conflicto_patente(exc: IntegrityError) -> bool:
    """Reconoce la restricción de patente sin clasificar otras fallas como 409."""

    error_original = exc.orig
    diagnostico = getattr(error_original, "diag", None)
    nombre_restriccion = getattr(diagnostico, "constraint_name", None)
    return (
        nombre_restriccion == _RESTRICCION_PATENTE_UNICA
        or _RESTRICCION_PATENTE_UNICA in str(error_original)
    )
