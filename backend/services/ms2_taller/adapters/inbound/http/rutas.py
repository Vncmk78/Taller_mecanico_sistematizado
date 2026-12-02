"""Routers HTTP del microservicio MS2."""

from services.ms2_taller.adapters.inbound.http.rutas_clientes import router_clientes
from services.ms2_taller.adapters.inbound.http.rutas_ordenes import router_ordenes
from services.ms2_taller.adapters.inbound.http.rutas_vehiculos import crear_router_vehiculos

__all__ = ["crear_router_vehiculos", "router_clientes", "router_ordenes"]
