"""SCRUM-691 · El script de respaldo/restauración se niega a tocar destinos que no son de prueba.

Estas comprobaciones no necesitan base de datos: el rechazo ocurre antes de conectar.
El ensayo real (respaldo → alteración → restauración) está documentado en
docs/persistencia/prueba_respaldo_restauracion.md.
"""
from __future__ import annotations

import pytest
from sqlalchemy.engine import make_url

from scripts import respaldo_restauracion as rr


def test_rechaza_puerto_local_que_no_es_del_ambiente_de_pruebas() -> None:
    url = make_url("postgresql+psycopg://u:p@127.0.0.1:5434/taller_ms2")
    with pytest.raises(rr.DestinoNoPermitido, match="puerto 5434"):
        rr.exigir_destino_de_prueba("MS2", url, None)


def test_rechaza_host_remoto_sin_confirmar_la_rama_de_prueba() -> None:
    url = make_url("postgresql+psycopg://u:p@ep-ejemplo.neon.tech/neondb")
    with pytest.raises(rr.DestinoNoPermitido, match="--rama-neon-prueba"):
        rr.exigir_destino_de_prueba("MS2", url, None)
    with pytest.raises(rr.DestinoNoPermitido, match="--rama-neon-prueba"):
        rr.exigir_destino_de_prueba("MS2", url, "otra_base")


def test_rechaza_host_remoto_igual_al_de_backend_env(monkeypatch) -> None:
    dsn = "postgresql+psycopg://u:p@ep-trabajo.neon.tech/rama_prueba"
    monkeypatch.setattr(rr, "dotenv_values", lambda _ruta: {"MS2_DATABASE_URL": dsn})
    with pytest.raises(rr.DestinoNoPermitido, match="backend/.env"):
        rr.exigir_destino_de_prueba("MS2", make_url(dsn), "rama_prueba")


def test_la_clave_va_por_pgpassword_y_no_en_la_linea_de_comandos() -> None:
    url = make_url("postgresql+psycopg://sgtm:clave-secreta@127.0.0.1:5444/taller_ms2_pruebas")
    for herramientas in (rr.Herramientas(local=False), rr.Herramientas(local=True)):
        comando, entorno = herramientas._comando("MS2", url, "pg_dump", ["-Fc"])
        assert "clave-secreta" not in " ".join(comando)
        assert entorno["PGPASSWORD"] == "clave-secreta"
    comando, _ = rr.Herramientas(local=False)._comando("MS2", url, "pg_dump", [])
    assert comando[:2] == ["docker", "exec"] and "sgtm_pruebas_db_ms2" in comando
