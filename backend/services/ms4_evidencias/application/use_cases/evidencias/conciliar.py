"""Clasifica y, si se solicita, elimina objetos huérfanos de evidencias."""

import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

from services.ms4_evidencias.application.ports.conciliacion import MetadatosConciliables, ObjetosConciliables
from services.ms4_evidencias.domain.rules.clave_objeto import es_clave_valida

ANTIGUEDAD_MINIMA_POR_DEFECTO = timedelta(minutes=60)


@dataclass
class ResultadoConciliacion:
    """Lo que encontró (y, si se pidió, limpió) una pasada de conciliación."""

    revisados: int = 0
    huerfanos: list[str] = field(default_factory=list)
    eliminados: list[str] = field(default_factory=list)
    no_eliminados: list[str] = field(default_factory=list)
    recientes: int = 0
    claves_ajenas: list[str] = field(default_factory=list)
    filas_sin_objeto: list[uuid.UUID] = field(default_factory=list)
    # False = simulación: solo se reporta, no se borra nada.
    eliminar: bool = False


def _como_utc(momento: datetime) -> datetime:
    return momento if momento.tzinfo else momento.replace(tzinfo=timezone.utc)


def conciliar(
    metadatos: MetadatosConciliables,
    objetos: ObjetosConciliables,
    *,
    antiguedad_minima: timedelta = ANTIGUEDAD_MINIMA_POR_DEFECTO,
    eliminar: bool = False,
    ahora: datetime | None = None,
) -> ResultadoConciliacion:
    """Compara bucket y base; con `eliminar=True` borra los objetos huérfanos.

    Nunca borra claves fuera de la convención ni objetos más recientes que
    `antiguedad_minima`. Un fallo al borrar un objeto no detiene la pasada:
    queda en `no_eliminados` para reintentar en la siguiente.
    """
    ahora = ahora or datetime.now(timezone.utc)
    limite = ahora - antiguedad_minima
    resultado = ResultadoConciliacion(eliminar=eliminar)
    candidatas: list[str] = []
    claves_en_bucket: set[str] = set()

    for objeto in objetos.listar():
        resultado.revisados += 1
        clave = objeto.clave
        if not es_clave_valida(clave):
            resultado.claves_ajenas.append(clave)
            continue
        claves_en_bucket.add(clave)
        if _como_utc(objeto.actualizado) > limite:
            resultado.recientes += 1
            continue
        candidatas.append(clave)

    con_fila = metadatos.claves_con_fila(candidatas)
    resultado.huerfanos = sorted(set(candidatas) - con_fila)

    if eliminar:
        for clave in resultado.huerfanos:
            try:
                objetos.eliminar(clave)
            except Exception:  # noqa: BLE001  (se reintenta en la próxima pasada)
                resultado.no_eliminados.append(clave)
            else:
                resultado.eliminados.append(clave)

    resultado.filas_sin_objeto = sorted(
        fila.evidencia_id
        for fila in metadatos.filas_confirmadas()
        if fila.clave not in claves_en_bucket
        and (fila.creada_en is None or _como_utc(fila.creada_en) <= limite)
    )
    return resultado
