"""Verifica la visibilidad de la orden y valida la entrada antes de persistir."""

from collections.abc import Iterable, Mapping

from services.ms2_taller.application.ports.repositorio_bitacora import (
    BitacoraEntradaInvalidaError, BitacoraNoAutorizadaError, BitacoraRepuestoInvalidoError, RegistroBitacora,
)
from shared.domain.identidad import NombreRol, PrincipalAutenticado


def consultar[Entrada](
    registro: RegistroBitacora[Entrada], principal: PrincipalAutenticado,
    orden_id: int, limite: int | None, desde: int,
) -> tuple[list[Entrada], int]:
    registro.consultar_orden_visible(orden_id, principal)
    return registro.listar(orden_id, limite, desde)


def registrar[Entrada](
    registro: RegistroBitacora[Entrada], orden_id: int, principal: PrincipalAutenticado,
    tipo: str, descripcion: str, repuestos: Iterable[Mapping[str, object]] | None,
) -> Entrada:
    mecanico_id = registro.consultar_orden_visible(orden_id, principal)
    es_administrador = NombreRol.ADMINISTRADOR in principal.roles
    es_responsable = NombreRol.MECANICO in principal.roles and mecanico_id == principal.usuario_id
    if not es_administrador and not es_responsable:
        raise BitacoraNoAutorizadaError(
            "Solo el mecánico asignado o un administrador pueden registrar la bitácora"
        )

    tipo, descripcion = tipo.strip(), descripcion.strip()
    if tipo not in {"observacion", "accion"}:
        raise BitacoraEntradaInvalidaError("El tipo de entrada debe ser 'observacion' o 'accion'")
    if not descripcion:
        raise BitacoraEntradaInvalidaError("La descripción no puede estar vacía ni contener solo espacios")
    items = list(repuestos or [])
    if items and tipo != "accion":
        raise BitacoraRepuestoInvalidoError("Solo una acción puede registrar repuestos utilizados")
    validados = []
    for item in items:
        nombre = str(item.get("nombre", "")).strip()
        cantidad = item.get("cantidad")
        if not nombre or not isinstance(cantidad, int) or cantidad <= 0:
            raise BitacoraRepuestoInvalidoError(
                "Cada repuesto requiere un nombre no vacío y una cantidad positiva"
            )
        validados.append((nombre, cantidad))
    return registro.registrar(orden_id, principal.usuario_id, tipo, descripcion, validados)
