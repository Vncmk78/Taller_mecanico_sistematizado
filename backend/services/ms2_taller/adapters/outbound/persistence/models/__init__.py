"""Modelos ORM del microservicio MS2: Vehículos y Órdenes de Trabajo.

Se importan aquí TODOS los modelos del servicio para que `Base.metadata` (y por
lo tanto Alembic) los vea al generar y ejecutar las migraciones. Si un modelo no
aparece en este archivo, su tabla no entra en las migraciones.

Modelos iniciales (INT-13, Semana 1): Cliente, Vehiculo.
Semana 3: EstadoOrden (catálogo), IngresoVehiculo, OrdenTrabajo, HistorialEstado,
HistorialAsignacion (auditoría de responsables).
Bitácora del mecánico: BitacoraOrden y BitacoraRepuesto (observaciones, acciones
y repuestos utilizados sin cambiar el estado de la orden).
Referencia: lámina 04-mer-erd, recuadro "BD MS2 | Vehículos, órdenes y capacidad".
"""
from __future__ import annotations

from services.ms2_taller.infrastructure.database import Base
from services.ms2_taller.adapters.outbound.persistence.models.cliente import Cliente
from services.ms2_taller.adapters.outbound.persistence.models.vehiculo import Vehiculo
from services.ms2_taller.adapters.outbound.persistence.models.estado_orden import EstadoOrden
from services.ms2_taller.adapters.outbound.persistence.models.ingreso_vehiculo import IngresoVehiculo
from services.ms2_taller.adapters.outbound.persistence.models.orden_trabajo import OrdenTrabajo
from services.ms2_taller.adapters.outbound.persistence.models.historial_estado import HistorialEstado
from services.ms2_taller.adapters.outbound.persistence.models.historial_asignacion import HistorialAsignacion
from services.ms2_taller.adapters.outbound.persistence.models.solicitud_cancelacion import SolicitudCancelacion
from services.ms2_taller.adapters.outbound.persistence.models.solicitud_nueva_atencion import SolicitudNuevaAtencion
from services.ms2_taller.adapters.outbound.persistence.models.bitacora_orden import BitacoraOrden, BitacoraRepuesto
from services.ms2_taller.adapters.outbound.persistence.models.configuracion_capacidad_mecanico import (
    ConfiguracionCapacidadMecanico,
    HistorialConfiguracionCapacidadMecanico,
    HistorialValidacionCapacidadMecanico,
)
from services.ms2_taller.adapters.outbound.persistence.models.configuracion_cupo_ingresos import (
    ConfiguracionCupoIngresos,
    HistorialConfiguracionCupoIngresos,
    HistorialValidacionCupoIngreso,
)
from services.ms2_taller.adapters.outbound.persistence.models.evento_outbox import EventoOutbox

__all__ = [
    "Base",
    "Cliente",
    "Vehiculo",
    "EstadoOrden",
    "IngresoVehiculo",
    "OrdenTrabajo",
    "HistorialEstado",
    "HistorialAsignacion",
    "SolicitudCancelacion",
    "SolicitudNuevaAtencion",
    "BitacoraOrden",
    "BitacoraRepuesto",
    "ConfiguracionCapacidadMecanico",
    "HistorialConfiguracionCapacidadMecanico",
    "HistorialValidacionCapacidadMecanico",
    "ConfiguracionCupoIngresos",
    "HistorialConfiguracionCupoIngresos",
    "HistorialValidacionCupoIngreso",
    "EventoOutbox",
]
