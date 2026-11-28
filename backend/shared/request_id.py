"""Identificador de correlación HTTP compartido por la Gateway y los servicios."""
from __future__ import annotations

import re
import uuid
from collections.abc import Iterable

_ID_VALIDO = re.compile(r"[A-Za-z0-9-]{1,128}")


def extraer_o_generar_request_id(cabeceras: Iterable[tuple[bytes, bytes]]) -> str:
    for nombre, valor in cabeceras:
        if nombre.lower() == b"x-request-id":
            texto = valor.decode("latin-1")
            if _ID_VALIDO.fullmatch(texto):
                return texto
            break
    return str(uuid.uuid4())
