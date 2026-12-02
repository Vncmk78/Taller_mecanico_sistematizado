"""Publica el evento reclamado y registra el resultado observado."""

from collections.abc import Awaitable, Callable

from services.ms2_taller.application.ports.publicacion_eventos import EventoReclamado, FalloPublicacion


def segundos_espera_reintento(intento: int, maximo: int) -> int:
    """Espera exponencial acotada: 1, 2, 4… hasta el máximo configurado."""

    return min(2 ** min(max(0, intento - 1), maximo.bit_length()), maximo)


async def publicar(
    reclamar: Callable[[], Awaitable[EventoReclamado | None]],
    entregar: Callable[[EventoReclamado], Awaitable[None]],
    marcar_publicado: Callable[[int], Awaitable[None]],
    programar_reintento: Callable[[EventoReclamado, str], Awaitable[None]],
) -> bool:
    evento = await reclamar()
    if evento is None:
        return False
    try:
        await entregar(evento)
    except FalloPublicacion as exc:
        await programar_reintento(evento, str(exc))
    else:
        await marcar_publicado(evento.outbox_id)
    return True
