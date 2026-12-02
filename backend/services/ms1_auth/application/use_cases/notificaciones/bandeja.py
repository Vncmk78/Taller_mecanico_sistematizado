"""Consulta y actualiza la bandeja de la identidad autenticada."""

from dataclasses import dataclass
from typing import Protocol


class Bandeja[Notificacion](Protocol):
    def contar(self, destinatario_id: int) -> tuple[int, int]: ...
    def listar(
        self, destinatario_id: int, limite: int, offset: int, solo_no_leidas: bool,
    ) -> list[Notificacion]: ...
    def marcar_leidas(self, destinatario_id: int, notificacion_id: int | None) -> bool: ...


@dataclass(frozen=True)
class PaginaAvisos[Notificacion]:
    avisos: list[Notificacion]
    total: int
    no_leidas: int


def consultar[Notificacion](
    bandeja: Bandeja[Notificacion], destinatario_id: int,
    *, limite: int, offset: int, solo_no_leidas: bool,
) -> PaginaAvisos[Notificacion]:
    total, no_leidas = bandeja.contar(destinatario_id)
    avisos = bandeja.listar(destinatario_id, limite, offset, solo_no_leidas)
    return PaginaAvisos(avisos, no_leidas if solo_no_leidas else total, no_leidas)


class AvisoNoEncontrado(Exception):
    """El identificador no corresponde a un aviso propio."""


def marcar_leidas(
    bandeja: Bandeja[object], destinatario_id: int, notificacion_id: int | None = None,
) -> None:
    if not bandeja.marcar_leidas(destinatario_id, notificacion_id):
        raise AvisoNoEncontrado("Notificación no encontrada")
