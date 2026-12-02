"""Publica un aviso y confirma o reprograma el intento reclamado."""

from collections.abc import Awaitable, Callable

from services.ms3_presupuestos.application.ports.publicacion_avisos import AvisoReclamado, FalloPublicacionAviso


async def publicar(
    reclamar: Callable[[], Awaitable[AvisoReclamado | None]],
    entregar: Callable[[AvisoReclamado], Awaitable[None]],
    confirmar: Callable[[AvisoReclamado, str | None, int | None], Awaitable[None]],
) -> bool:
    evento = await reclamar()
    if evento is None:
        return False
    try:
        await entregar(evento)
    except FalloPublicacionAviso as exc:
        espera = min(300, 2 ** min(evento.intentos, 9))
        await confirmar(evento, str(exc), espera)
    else:
        await confirmar(evento, None, None)
    return True
