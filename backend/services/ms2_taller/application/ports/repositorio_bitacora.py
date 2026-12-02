"""Lectura autorizada y escritura de observaciones y acciones del taller."""

from collections.abc import Sequence
from typing import Protocol

from shared.domain.identidad import PrincipalAutenticado


class BitacoraNoAutorizadaError(Exception):
    """La identidad autenticada no puede registrar entradas en esta orden."""


class BitacoraEntradaInvalidaError(Exception):
    """El tipo o la descripción de la entrada no son válidos."""


class BitacoraRepuestoInvalidoError(Exception):
    """Los repuestos declarados no son coherentes con la entrada."""


class RegistroBitacora[Entrada](Protocol):
    def consultar_orden_visible(self, orden_id: int, principal: PrincipalAutenticado) -> int | None: ...
    def listar(self, orden_id: int, limite: int | None, desde: int) -> tuple[list[Entrada], int]: ...
    def registrar(
        self, orden_id: int, autor_id: int, tipo: str, descripcion: str, repuestos: Sequence[tuple[str, int]],
    ) -> Entrada: ...
