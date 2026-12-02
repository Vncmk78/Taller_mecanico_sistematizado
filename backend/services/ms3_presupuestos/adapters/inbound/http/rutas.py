"""Routers HTTP del microservicio MS3 (Presupuestos, Repuestos y Proveedores).

Cada recurso tendrá su propio módulo y su APIRouter, y se agregará a `ROUTERS`
para que `main.py` lo registre sin tocar nada más:

    presupuestos.py  →  /presupuestos   (versiones, ítems, envío y decisión)
    repuestos.py     →  /repuestos      (catálogo, stock y umbral particular)
    proveedores.py   →  /proveedores
    inventario.py    →  /inventario     (movimientos y umbral general)

Las rutas coinciden con los prefijos que la Gateway ya envía a MS3
(gateway/proxy/rutas.py). Implementados (Semana 5): presupuestos.py, repuestos.py,
proveedores.py e inventario.py (movimientos, stock, alertas y umbral general).

Capas: router (HTTP) → services (reglas y transacción) → models (ORM).
Un router nunca abre sesiones ni escribe SQL: recibe `db` por `get_db` y
delega en services.
"""
from __future__ import annotations

from fastapi import APIRouter

from services.ms3_presupuestos.adapters.inbound.http.rutas_eventos_ordenes import router as router_eventos_ordenes
from services.ms3_presupuestos.adapters.inbound.http.rutas_inventario import router as router_inventario
from services.ms3_presupuestos.adapters.inbound.http.rutas_presupuestos import router as router_presupuestos
from services.ms3_presupuestos.adapters.inbound.http.rutas_proveedores import router as router_proveedores
from services.ms3_presupuestos.adapters.inbound.http.rutas_repuestos import router as router_repuestos

ROUTERS: list[APIRouter] = [
    router_presupuestos, router_repuestos, router_proveedores, router_inventario,
    router_eventos_ordenes,
]

__all__ = ["ROUTERS"]
