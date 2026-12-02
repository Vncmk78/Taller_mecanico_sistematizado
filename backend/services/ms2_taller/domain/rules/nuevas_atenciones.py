"""Condiciones para solicitar, revisar y generar una nueva atención."""
from shared.domain.estados_orden import CANCELADO
from shared.domain.identidad import NombreRol, PrincipalAutenticado


class NuevaAtencionNoAutorizadaError(Exception):
    """La identidad no tiene un rol permitido para esta operación."""


class NuevaAtencionNoEncontradaError(Exception):
    """El antecedente o la solicitud no existen o no son visibles."""


class NuevaAtencionConflictoError(Exception):
    """El antecedente o una solicitud vigente impiden una nueva solicitud."""


class NuevaAtencionInvalidaError(Exception):
    """La descripción no cumple las reglas del servicio."""


def normalizar_solicitud(principal: PrincipalAutenticado, descripcion: str) -> str:
    if NombreRol.CLIENTE not in principal.roles:
        raise NuevaAtencionNoAutorizadaError("Se requiere rol Cliente")
    descripcion = descripcion.strip()
    if not descripcion or len(descripcion) > 2000:
        raise NuevaAtencionInvalidaError("La descripción debe tener entre 1 y 2000 caracteres")
    return descripcion


def exigir_administrador(principal: PrincipalAutenticado) -> None:
    if NombreRol.ADMINISTRADOR not in principal.roles:
        raise NuevaAtencionNoAutorizadaError("Se requiere rol Administrador")


def normalizar_revision(decision: str, respuesta: str) -> str:
    respuesta = respuesta.strip()
    if decision not in {"aceptada", "rechazada"} or not respuesta:
        raise NuevaAtencionInvalidaError("La revisión requiere una decisión válida y una respuesta no vacía")
    return respuesta


def revision_repetida(situacion: str, anterior: str | None, decision: str, respuesta: str) -> bool:
    if situacion == "pendiente":
        return False
    if situacion == decision and anterior == respuesta:
        return True
    raise NuevaAtencionConflictoError("La solicitud ya tiene una revisión confirmada con otro contenido")


def exigir_orden_cancelada(estado: int) -> None:
    if estado != CANCELADO:
        raise NuevaAtencionConflictoError("La nueva atención solo se solicita sobre una orden Cancelada")


def validar_generacion(situacion: str, estado_antecedente: int) -> None:
    if situacion != "aceptada":
        raise NuevaAtencionConflictoError("La solicitud debe estar aceptada para generar una orden")
    if estado_antecedente != CANCELADO:
        raise NuevaAtencionConflictoError("La orden de referencia debe permanecer Cancelada")
