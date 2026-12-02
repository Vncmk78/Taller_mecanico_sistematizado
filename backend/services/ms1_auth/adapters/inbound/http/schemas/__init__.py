"""Contratos HTTP de MS1."""

from services.ms1_auth.adapters.inbound.http.schemas.auth import (
    LoginSolicitud,
    RegistroClienteSolicitud,
    TokenRespuesta,
    UsuarioRespuesta,
)

__all__ = [
    "LoginSolicitud",
    "RegistroClienteSolicitud",
    "TokenRespuesta",
    "UsuarioRespuesta",
]
