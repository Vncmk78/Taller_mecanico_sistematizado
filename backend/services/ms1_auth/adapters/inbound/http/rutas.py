"""Routers HTTP de MS1."""

from services.ms1_auth.adapters.inbound.http.rutas_autenticacion import router_auth
from services.ms1_auth.adapters.inbound.http.rutas_notificaciones import router_notificaciones

__all__ = ["router_auth", "router_notificaciones"]
