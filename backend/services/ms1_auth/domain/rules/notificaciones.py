"""Estados de entrega que admiten un reintento solicitado por el usuario."""


def canal_reintentable(estado: str) -> bool:
    return estado in {"fallida", "sin_configuracion"}
