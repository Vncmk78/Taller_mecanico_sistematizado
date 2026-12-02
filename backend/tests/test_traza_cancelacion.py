"""Diagnóstico de los dos saltos de cancelación con aplicaciones y bases aisladas."""
from __future__ import annotations

import json

import httpx
import pytest
import respx
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import func, select

from gateway.main import app as gateway_app
from gateway.proxy.rutas import RUTAS
from services.ms2_taller.infrastructure.config import settings as settings_ms2
from services.ms3_presupuestos.infrastructure.config import settings as settings_ms3
from services.ms2_taller.main import app as ms2_app
from services.ms2_taller.adapters.outbound.persistence.models import SolicitudCancelacion
from shared.auth import NombreRol
from shared.traza_cancelacion import logger
from test_decisiones_presupuesto_integracion import _headers, flujo  # noqa: F401
from test_ordenes_api import _crear_orden

REQUEST_ID = "cancelacion-traza-42"
MOTIVO = "motivo-privado-que-no-debe-aparecer"


@pytest.fixture
def registros(caplog, monkeypatch):
    # Alembic configura logging durante la suite y deshabilita loggers ya importados.
    monkeypatch.setattr(logger, "disabled", False)
    logger.addHandler(caplog.handler)
    try:
        yield lambda: [
            json.loads(registro.getMessage())
            for registro in caplog.records if registro.name == logger.name
        ]
    finally:
        logger.removeHandler(caplog.handler)


def _llamadas(registros):
    return [r for r in registros() if r["evento"] == "cancelacion_llamada_interna"]


def test_gateway_correlaciona_ambos_saltos_sin_presupuesto_y_reintento_idempotente(
    flujo, registros, monkeypatch,
):
    with flujo.db2() as db:
        orden_id = _crear_orden(db, usuario_cliente=42).orden_id
    cliente = _headers()
    admin = _headers(99, NombreRol.ADMINISTRADOR)
    inventario = flujo.ms3.get(f"/inventario/ordenes/{orden_id}/disponibilidad", headers=admin)
    assert inventario.status_code == 404
    assert inventario.json()["detail"] == f"La orden {orden_id} no tiene presupuesto"
    assert not registros()

    destino_ms2 = "http://gateway-a-ms2.test"
    monkeypatch.setitem(RUTAS, "ordenes", destino_ms2)
    ruta = f"/ordenes/{orden_id}/cancelacion"

    async def servir_ms2(request):
        async with httpx.ASGITransport(app=ms2_app) as transporte:
            respuesta = await transporte.handle_async_request(request)
            await respuesta.aread()
            return respuesta

    with respx.mock(assert_all_mocked=True) as red:
        red.post(destino_ms2 + ruta).mock(side_effect=servir_ms2)
        gateway = TestClient(gateway_app)
        headers = {**cliente, "X-Request-ID": REQUEST_ID, "Cookie": "cookie-privada"}
        alta = gateway.post("/api" + ruta, headers=headers, json={"motivo": MOTIVO})
        repeticion = gateway.post("/api" + ruta, headers=headers, json={"motivo": MOTIVO})

    assert alta.status_code == 201 and repeticion.status_code == 200
    assert alta.headers["x-request-id"] == repeticion.headers["x-request-id"] == REQUEST_ID
    assert alta.json()["solicitud_id"] == repeticion.json()["solicitud_id"]
    assert len(flujo.llamadas) == 2  # La repetición idempotente no consulta MS3.
    for _, _, cabeceras in flujo.llamadas:
        assert cabeceras["X-Request-ID"] == REQUEST_ID
        assert cabeceras["Authorization"] == cliente["Authorization"]

    iniciadas = [r for r in registros() if r["evento"] == "cancelacion_llamada_iniciada"]
    assert [(r["origen"], r["destino"]) for r in iniciadas] == [("ms2", "ms3"), ("ms3", "ms2")]
    regreso, salida = _llamadas(registros)
    assert (regreso["origen"], regreso["destino"], regreso["operacion"], regreso["categoria"]) == (
        "ms3", "ms2", "verificar_propiedad", "propiedad_verificada",
    )
    assert regreso["propiedad_confirmada"] is True
    assert (salida["origen"], salida["destino"], salida["categoria"]) == ("ms2", "ms3", "sin_aprobacion")
    assert salida["ruta"] == f"/presupuestos/ordenes/{orden_id}/primera-aprobacion"
    assert regreso["ruta"] == f"/ordenes/{orden_id}"
    assert {r["request_id"] for r in registros()} == {REQUEST_ID}
    for llamada in (regreso, salida):
        assert llamada["estado_http"] == 200
        assert llamada["duracion_ms"] >= 0
        assert llamada["tipo_contenido"] == "application/json"
        assert llamada["destino_confirmado"] is True
        assert llamada["autorizacion_enviada"] is True

    texto = json.dumps(registros())
    for dato in (cliente["Authorization"], MOTIVO, "cookie-privada", "solo_propietario"):
        assert dato not in texto


@pytest.mark.parametrize(("respuesta", "categoria", "codigo"), [
    (httpx.Response(401, json={"detail": "No autenticado"}), "error_autorizacion", 503),
    (httpx.Response(403, json={"detail": "Sin permiso"}), "error_autorizacion", 404),
    (httpx.Response(404, json={"detail": "Orden no encontrada"}), "orden_no_visible", 404),
    (httpx.Response(500, json={"detail": "Error interno"}), "error_servicio", 503),
])
def test_conserva_errores_publicos_si_ms3_confirma_recepcion(
    flujo, registros, monkeypatch, respuesta, categoria, codigo,
):
    def get(_url, *, headers, timeout):
        return httpx.Response(
            respuesta.status_code, json=respuesta.json(),
            headers={"x-sgtm-traza-servicio": "ms3", "x-request-id": headers["X-Request-ID"]},
        )

    monkeypatch.setattr(httpx, "get", get)
    resultado = flujo.ms2.post(
        f"/ordenes/{flujo.orden_id}/cancelacion", json={"motivo": MOTIVO},
        headers={**_headers(), "X-Request-ID": REQUEST_ID},
    )
    assert resultado.status_code == codigo
    llamada, = _llamadas(registros)
    assert llamada["categoria"] == categoria
    assert llamada["destino_confirmado"] is True
    with flujo.db2() as db:
        assert db.scalar(select(func.count()).select_from(SolicitudCancelacion)) == 0


@pytest.mark.parametrize(("respuesta", "categoria", "codigo"), [
    (httpx.Response(302, headers={"Location": "https://otro.test/?token=secreto"}), "redireccion_inesperada", 503),
    (httpx.Response(404, json={"detail": "Not Found"}), "ruta_no_encontrada", 404),
    (httpx.Response(404, text="recurso ausente"), "ruta_o_recurso_no_visible", 404),
    (httpx.Response(403, headers={"Content-Type": "text/html"}, text=MOTIVO), "posible_proteccion_plataforma", 404),
    (httpx.Response(504), "error_servidor_sin_confirmar", 503),
    (httpx.Response(200, headers={"Content-Type": "text/html"}, text=MOTIVO), "html_inesperado", 503),
    (httpx.Response(200, headers={"Content-Type": "application/json"}, text=MOTIVO), "json_invalido", 503),
    (httpx.Response(200, json={"orden_id": 1, "aprobacion_registrada": "false"}), "contrato_invalido", 503),
    (httpx.Response(200, json={"orden_id": 123456, "aprobacion_registrada": False}), "orden_discordante", 503),
    (httpx.ReadTimeout("timeout con " + MOTIVO), "timeout", 503),
    (httpx.ConnectError("conexión con " + MOTIVO), "error_conexion", 503),
])
def test_diagnostica_fallos_sin_convertirlos_en_ausencia_de_aprobacion(
    flujo, registros, monkeypatch, respuesta, categoria, codigo,
):
    def get(url, *, headers, timeout):
        assert url.startswith("https://usuario:clave@ms3.test/")
        assert headers["X-Request-ID"] == REQUEST_ID
        if isinstance(respuesta, Exception):
            raise respuesta
        return respuesta

    monkeypatch.setattr(settings_ms2, "MS3_URL", "https://usuario:clave@ms3.test/prefijo-privado")
    monkeypatch.setattr(httpx, "get", get)
    resultado = flujo.ms2.post(
        f"/ordenes/{flujo.orden_id}/cancelacion", json={"motivo": MOTIVO},
        headers={**_headers(), "X-Request-ID": REQUEST_ID},
    )
    assert resultado.status_code == codigo
    llamada, = _llamadas(registros)
    assert llamada["categoria"] == categoria
    assert llamada["destino_confirmado"] is None
    assert llamada["host"] == "ms3.test"
    assert llamada["ruta"].startswith("/[prefijo-omitido]/presupuestos/")
    texto = json.dumps(registros())
    for dato in (MOTIVO, "usuario:clave", "prefijo-privado", "token=secreto"):
        assert dato not in texto
    with flujo.db2() as db:
        assert db.scalar(select(func.count()).select_from(SolicitudCancelacion)) == 0


def test_timeout_de_regreso_desde_ms3_conserva_pendiente_y_distingue_el_salto(
    flujo, registros, monkeypatch,
):
    ruta = f"/ordenes/{flujo.orden_id}/cancelacion"
    assert flujo.ms2.post(ruta, json={"motivo": MOTIVO}, headers=_headers()).status_code == 201
    get_original = httpx.get

    def get(url, *, headers, timeout):
        if url.startswith("http://ms2-prueba/"):
            raise httpx.ReadTimeout("Fallo de regreso")
        return get_original(url, headers=headers, timeout=timeout)

    monkeypatch.setattr(httpx, "get", get)
    respuesta = flujo.ms2.post(
        ruta + "/confirmacion",
        headers={**_headers(99, NombreRol.ADMINISTRADOR), "X-Request-ID": REQUEST_ID},
    )
    assert respuesta.status_code == 503
    regreso, salida = [r for r in _llamadas(registros) if r["request_id"] == REQUEST_ID]
    assert regreso["operacion"] == "verificar_acceso"
    assert regreso["categoria"] == "timeout"
    assert regreso["destino_confirmado"] is None
    assert salida["estado_http"] == 503
    assert salida["categoria"] == "fallo_verificacion_en_ms2"
    assert salida["destino_confirmado"] is True
    with flujo.db2() as db:
        pendiente = db.scalar(select(SolicitudCancelacion))
        assert pendiente.estado == "pendiente" and pendiente.confirmada_en is None


def test_id_invalido_se_reemplaza_y_se_propaga_a_ms3(
    flujo, registros, monkeypatch,
):
    monkeypatch.setattr(settings_ms2, "MS3_URL", "http://ms3.test/ms3")
    ids_enviados = []

    def get(url, *, headers, timeout):
        ids_enviados.append(headers["X-Request-ID"])
        return httpx.Response(
            200, json={"orden_id": flujo.orden_id, "aprobacion_registrada": True},
        )

    monkeypatch.setattr(httpx, "get", get)
    respuesta = flujo.ms2.post(
        f"/ordenes/{flujo.orden_id}/cancelacion", json={"motivo": MOTIVO},
        headers={**_headers(), "X-Request-ID": "id con espacios"},
    )
    assert respuesta.status_code == 409
    llamada, = _llamadas(registros)
    assert llamada["categoria"] == "aprobacion_registrada"
    assert ids_enviados == [respuesta.headers["x-request-id"]]
    assert llamada["request_id"] == ids_enviados[0] != "id con espacios"
    assert llamada["ruta"] == f"/ms3/presupuestos/ordenes/{flujo.orden_id}/primera-aprobacion"


def test_ms3_rechaza_jwt_antes_de_consultar_ms2_y_queda_correlacionado(
    flujo, registros, monkeypatch,
):
    monkeypatch.setattr(
        settings_ms3, "JWT_SECRET_KEY", SecretStr("clave-diferente-exclusiva-de-pruebas-para-ms3"),
    )
    respuesta = flujo.ms2.post(
        f"/ordenes/{flujo.orden_id}/cancelacion", json={"motivo": MOTIVO},
        headers={**_headers(), "X-Request-ID": REQUEST_ID},
    )

    assert respuesta.status_code == 503
    llamada, = _llamadas(registros)
    assert llamada["estado_http"] == 401
    assert llamada["categoria"] == "error_autorizacion"
    assert llamada["destino_confirmado"] is True
    assert any(
        r["evento"] == "cancelacion_respuesta_servicio" and r["servicio"] == "ms3"
        and r["estado_http"] == 401 and r["request_id"] == REQUEST_ID
        for r in registros()
    )


def test_cabecera_de_propiedad_ausente_se_distingue_de_un_404(
    flujo, registros, monkeypatch,
):
    get_original = httpx.get

    def get(url, *, headers, timeout):
        respuesta = get_original(url, headers=headers, timeout=timeout)
        if url.startswith("http://ms2-prueba/"):
            del respuesta.headers["X-Orden-Propiedad-Verificada"]
        return respuesta

    monkeypatch.setattr(httpx, "get", get)
    respuesta = flujo.ms2.post(
        f"/ordenes/{flujo.orden_id}/cancelacion", json={"motivo": MOTIVO},
        headers={**_headers(), "X-Request-ID": REQUEST_ID},
    )

    assert respuesta.status_code == 503
    regreso, salida = _llamadas(registros)
    assert regreso["estado_http"] == 200
    assert regreso["categoria"] == "propiedad_no_confirmada"
    assert regreso["propiedad_confirmada"] is False
    assert salida["categoria"] == "fallo_verificacion_en_ms2"
    with flujo.db2() as db:
        assert db.scalar(select(func.count()).select_from(SolicitudCancelacion)) == 0
