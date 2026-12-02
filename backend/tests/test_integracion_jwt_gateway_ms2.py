"""SCRUM-358: JWT emitido por MS1 y validado por MS2 vía Gateway real.

Solo se sustituyen las bases de datos y el transporte HTTP externo. Los
routers, la emisión, la validación y la autorización son código productivo.
"""

from __future__ import annotations

from collections.abc import Generator

import httpx
import pytest
import respx
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import create_engine, event, func, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from gateway.main import app as gateway_app
from gateway.proxy.rutas import RUTAS
from services.ms1_auth.infrastructure.config import settings as ms1_settings
from services.ms1_auth.infrastructure.database import get_db as get_db_ms1
from services.ms1_auth.main import app as ms1_app
from services.ms2_taller.infrastructure.config import settings as ms2_settings
from services.ms2_taller.infrastructure.database import get_db as get_db_ms2
from services.ms2_taller.main import app as ms2_app
from services.ms2_taller.adapters.outbound.persistence.models import (
    Base,
    Cliente,
    ConfiguracionCupoIngresos,
    EstadoOrden,
    HistorialEstado,
    OrdenTrabajo,
    Vehiculo,
)
from services.ms2_taller.adapters.outbound.persistence.models.estado_orden import ESTADOS_ORDEN
from shared.auth import NombreRol
from test_ordenes_api import _crear_orden
from test_usuarios_roles import _asignar_roles_bd


@pytest.fixture
def db_integracion_ms2() -> Generator[Session, None, None]:
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(engine, "connect")
    def registrar_funciones_sqlite(conexion, _registro) -> None:
        # Equivalentes de las funciones usadas en CHECKs de PostgreSQL.
        conexion.create_function(
            "btrim", 1, lambda valor: valor.strip() if valor is not None else None
        )
        conexion.create_function(
            "char_length", 1, lambda valor: len(valor) if valor is not None else None
        )

    Base.metadata.create_all(engine)
    with sessionmaker(bind=engine)() as sesion:
        sesion.add(
            ConfiguracionCupoIngresos(
                configuracion_id=1,
                max_ingresos_diarios=100,
                actualizado_por_id=99,
            )
        )
        sesion.commit()
    try:
        with sessionmaker(bind=engine, expire_on_commit=False)() as sesion:
            yield sesion
    finally:
        Base.metadata.drop_all(engine)
        engine.dispose()


@pytest.fixture
def gateway_integracion(
    db: Session,
    db_integracion_ms2: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> Generator[tuple[TestClient, respx.Route], None, None]:
    secreto = SecretStr("secreto-compartido-solo-test-scrum-358-123456789")
    for configuracion in (ms1_settings, ms2_settings):
        monkeypatch.setattr(configuracion, "JWT_SECRET_KEY", secreto)

    def db_ms1():
        yield db

    def db_ms2():
        yield db_integracion_ms2

    monkeypatch.setitem(ms1_app.dependency_overrides, get_db_ms1, db_ms1)
    monkeypatch.setitem(ms2_app.dependency_overrides, get_db_ms2, db_ms2)
    monkeypatch.setitem(RUTAS, "auth", "http://ms1.test")
    for prefijo in ("vehiculos", "ordenes", "clientes"):
        monkeypatch.setitem(RUTAS, prefijo, "http://ms2.test")

    async def ejecutar_ms1(request: httpx.Request) -> httpx.Response:
        async with httpx.ASGITransport(app=ms1_app) as transporte:
            respuesta = await transporte.handle_async_request(request)
            await respuesta.aread()
            return respuesta

    async def ejecutar_ms2(request: httpx.Request) -> httpx.Response:
        async with httpx.ASGITransport(app=ms2_app) as transporte:
            respuesta = await transporte.handle_async_request(request)
            await respuesta.aread()
            return respuesta

    # Las respuestas vienen de las aplicaciones reales, no son prefabricadas.
    # Toda conexión HTTP sin una ruta local declarada provoca un fallo.
    with respx.mock(assert_all_mocked=True) as transporte_http:
        transporte_http.route(host="ms1.test").mock(side_effect=ejecutar_ms1)
        ruta_ms2 = transporte_http.route(host="ms2.test").mock(
            side_effect=ejecutar_ms2
        )
        with TestClient(gateway_app) as gateway:
            yield gateway, ruta_ms2


@pytest.mark.parametrize("estado,destino", [(1, 2), (3, 4), (3, 5)])
def test_gateway_con_jwt_real_multirrol_no_elude_operaciones_especificas(
    gateway_integracion, db_integracion_ms2: Session, db: Session, estado, destino,
):
    gateway, ruta_ms2 = gateway_integracion
    datos = {
        "email": "administrador.transiciones@example.com", "password": "ClaveSoloPruebas123!",
        "full_name": "Administrador de prueba",
    }
    registro = gateway.post("/api/auth/register", json=datos)
    assert registro.status_code == 201
    usuario_id = registro.json()["id"]
    _asignar_roles_bd(db, usuario_id, NombreRol.ADMINISTRADOR)
    login = gateway.post("/api/auth/login", json={"email": datos["email"], "password": datos["password"]})
    assert login.status_code == 200
    assert set(login.json()["user"]["roles"]) == {"cliente", "administrador"}
    db_integracion_ms2.add_all([
        EstadoOrden(estado_codigo=codigo, nombre=nombre) for codigo, nombre in ESTADOS_ORDEN.items()
    ])
    db_integracion_ms2.commit()
    orden = _crear_orden(db_integracion_ms2, usuario_cliente=usuario_id, estado_codigo=estado)
    respuesta = gateway.patch(
        f"/api/ordenes/{orden.orden_id}/estado", json={"estado_destino": destino},
        headers={"Authorization": f"Bearer {login.json()['access_token']}"},
    )
    assert respuesta.status_code == 409
    assert "operación específica" in respuesta.json()["detail"]
    assert ruta_ms2.calls.last.request.url.path == f"/ordenes/{orden.orden_id}/estado"
    db_integracion_ms2.refresh(orden)
    assert db_integracion_ms2.get(OrdenTrabajo, orden.orden_id).estado_codigo == estado
    assert db_integracion_ms2.scalar(select(func.count()).select_from(HistorialEstado)) == 0


@pytest.mark.parametrize("operacion", ["consulta_permitida", "creacion_prohibida"])
def test_jwt_real_ms1_llega_a_ms2_y_aplica_el_rol(
    gateway_integracion: tuple[TestClient, respx.Route],
    db_integracion_ms2: Session,
    operacion: str,
) -> None:
    gateway, ruta_ms2 = gateway_integracion
    datos = {
        "email": "cliente.integracion@example.com",
        "password": "ClaveSoloPruebas123!",
        "full_name": "Cliente Integración",
    }
    registro = gateway.post("/api/auth/register", json=datos)
    assert registro.status_code == 201
    usuario_id = registro.json()["id"]

    login = gateway.post(
        "/api/auth/login",
        json={"email": datos["email"], "password": datos["password"]},
    )
    assert login.status_code == 200
    assert login.json()["token_type"] == "bearer"
    assert login.json()["user"]["id"] == usuario_id
    assert login.json()["user"]["roles"] == ["cliente"]
    authorization = f"Bearer {login.json()['access_token']}"

    # El perfil local referencia el sub de MS1 sin compartir base de datos.
    cliente = Cliente(usuario_id=usuario_id)
    otro_cliente = Cliente(usuario_id=usuario_id + 1)
    propio = Vehiculo(cliente=cliente, patente="JWT358", marca="Toyota", modelo="Yaris")
    ajeno = Vehiculo(cliente=otro_cliente, patente="OTRO358", marca="Kia", modelo="Rio")
    db_integracion_ms2.add_all([propio, ajeno])
    db_integracion_ms2.commit()

    headers = {"Authorization": authorization}
    if operacion == "consulta_permitida":
        respuesta = gateway.get("/api/vehiculos", headers=headers)
        assert respuesta.status_code == 200
        assert [vehiculo["vehiculo_id"] for vehiculo in respuesta.json()] == [
            propio.vehiculo_id
        ]
        assert ruta_ms2.calls.last.request.url.path == "/vehiculos"
    else:
        respuesta = gateway.post(
            "/api/ordenes", headers=headers, json={"vehiculo_id": propio.vehiculo_id}
        )
        assert respuesta.status_code == 403
        assert respuesta.json() == {
            "detail": "No tienes permiso para realizar esta operación"
        }
        assert ruta_ms2.calls.last.request.url.path == "/ordenes"

    assert ruta_ms2.call_count == 1
    assert ruta_ms2.calls.last.request.headers["authorization"] == authorization


def test_visitante_registra_inicia_sesion_prepara_perfil_y_registra_vehiculo(
    gateway_integracion: tuple[TestClient, respx.Route],
    db_integracion_ms2: Session,
) -> None:
    """Recorrido completo del registro público solo con llamadas a la Gateway.

    Nada se inserta a mano en la base: MS1 crea la cuenta, MS1 emite el JWT,
    MS2 prepara el perfil Cliente con la identidad del token y luego acepta el
    vehículo. También se comprueba que el registro no eleva privilegios.
    """
    gateway, ruta_ms2 = gateway_integracion
    datos = {
        "email": "visitante.registro@example.com",
        "password": "ClaveSoloPruebas123!",
        "full_name": "Visitante Registrado",
    }
    elevado = gateway.post("/api/auth/register", json={**datos, "roles": ["administrador"]})
    assert elevado.status_code == 422

    registro = gateway.post("/api/auth/register", json=datos)
    assert registro.status_code == 201
    assert registro.json()["roles"] == ["cliente"]
    repetido = gateway.post("/api/auth/register", json=datos)
    assert repetido.status_code == 409

    login = gateway.post(
        "/api/auth/login", json={"email": datos["email"], "password": datos["password"]}
    )
    assert login.status_code == 200
    assert login.json()["user"]["roles"] == ["cliente"]
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    usuario_id = registro.json()["id"]

    assert gateway.get("/api/vehiculos", headers=headers).status_code == 404
    assert db_integracion_ms2.scalar(select(func.count()).select_from(Cliente)) == 0

    perfil = gateway.post("/api/clientes/perfil", json={}, headers=headers)
    assert perfil.status_code == 201
    assert perfil.json()["usuario_id"] == usuario_id
    assert ruta_ms2.calls.last.request.url.path == "/clientes/perfil"
    repetido = gateway.post("/api/clientes/perfil", json={}, headers=headers)
    assert repetido.status_code == 200
    assert repetido.json() == perfil.json()
    ajeno = gateway.post(
        "/api/clientes/perfil", json={"usuario_id": usuario_id + 1}, headers=headers
    )
    assert ajeno.status_code == 422

    vehiculo = gateway.post(
        "/api/vehiculos",
        json={"patente": "REG001", "marca": "Toyota", "modelo": "Yaris"},
        headers=headers,
    )
    assert vehiculo.status_code == 201
    assert vehiculo.json()["cliente_id"] == perfil.json()["cliente_id"]
    listado = gateway.get("/api/vehiculos", headers=headers)
    assert [v["patente"] for v in listado.json()] == ["REG001"]
    assert db_integracion_ms2.scalar(select(func.count()).select_from(Cliente)) == 1
