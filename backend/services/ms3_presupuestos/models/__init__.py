"""Modelos ORM del microservicio MS3: Presupuestos, Repuestos y Proveedores.

Se importan aquí TODOS los modelos del servicio para que `Base.metadata` (y por
lo tanto Alembic) los vea al generar y ejecutar las migraciones. Si un modelo no
aparece en este archivo, su tabla no entra en las migraciones.

Semana 3: Presupuesto, VersionPresupuesto, ItemPresupuesto, DecisionPresupuesto, Proveedor, Repuesto,
MovimientoInventario, ParametroInventario y HistorialUmbral (auditoría).
Referencia: lámina 04-mer-erd, recuadro "BD MS3".
"""
from __future__ import annotations

from services.ms3_presupuestos.db import Base
from services.ms3_presupuestos.models.proveedor import (
    HistorialProveedorRepuesto,
    Proveedor,
    Repuesto,
)
from services.ms3_presupuestos.models.inventario import (
    MovimientoInventario,
    ParametroInventario,
)
from services.ms3_presupuestos.models.historial_umbral import HistorialUmbral
from services.ms3_presupuestos.models.presupuesto import (
    DecisionPresupuesto,
    ItemPresupuesto,
    Presupuesto,
    VersionPresupuesto,
)

from services.ms3_presupuestos.models.evento_aviso_outbox import EventoAvisoOutbox
from services.ms3_presupuestos.models.orden_cancelada import OrdenCancelada

__all__ = [
    "EventoAvisoOutbox",
    "OrdenCancelada",
    "Base",
    "Proveedor",
    "Repuesto",
    "HistorialProveedorRepuesto",
    "MovimientoInventario",
    "ParametroInventario",
    "HistorialUmbral",
    "Presupuesto",
    "VersionPresupuesto",
    "ItemPresupuesto",
    "DecisionPresupuesto",
]
