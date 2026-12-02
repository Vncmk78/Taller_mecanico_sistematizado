"""Pruebas HTTP de registro, ownership y actualización de vehículos."""

from __future__ import annotations

from collections.abc import Generator
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from jose import jwt
from sqlalchemy import UniqueConstraint, create_engine, event, func, select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from services.ms2_taller.infrastructure.config import settings
from services.ms2_taller.infrastructure.database import get_db
from services.ms2_taller.main import app
from services.ms2_taller.adapters.outbound.persistence.models import (
    Base,
    Cliente,
    EstadoOrden,
    IngresoVehiculo,
    OrdenTrabajo,
    Vehiculo,
)
from services.ms2_taller.adapters.outbound.persistence.models.estado_orden import CANCELADO, ESTADOS_ORDEN
from shared.auth import NombreRol, crear_token_acceso

DATOS_VEHICULO = {
    "patente": "ABCD12",
    "marca": "Toyota",
    "modelo": "Yaris",
    "anio": 2021,
    "kilometraje": 45000,
}


@pytest.fixture
def db_ms2() -> Generator[Session, None, None]:
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    # Base contiene todo MS2. Los historiales usan btrim() en CHECKs válidos
    # para PostgreSQL; se registra su equivalente solo en esta SQLite de prueba.
    @event.listens_for(engine, "connect")
    def registrar_funciones_sqlite(conexion, _registro) -> None:
        conexion.create_function(
            "btrim",
            1,
            lambda valor: valor.strip() if valor is not None else None,
        )

    Base.metadata.create_all(engine)
    fabrica = sessionmaker(bind=engine, expire_on_commit=False)
    sesion = fabrica()
    # El catálogo es referencia compartida; las órdenes hacen FK a él.
    sesion.add_all(
        [
            EstadoOrden(estado_codigo=codigo, nombre=nombre)
            for codigo, nombre in ESTADOS_ORDEN.items()
        ]
    )
    sesion.commit()
    try:
        yield sesion
    finally:
        sesion.close()
        Base.metadata.drop_all(engine)
        engine.dispose()


@pytest.fixture
def api_ms2(db_ms2: Session) -> Generator[TestClient, None, None]:
    def reemplazar_db():
        yield db_ms2

    app.dependency_overrides[get_db] = reemplazar_db
    with TestClient(app) as cliente_http:
        yield cliente_http
    app.dependency_overrides.clear()


def test_sin_token_devuelve_401(api_ms2: TestClient):
    respuesta = api_ms2.get("/vehiculos")

    assert respuesta.status_code == 401
    assert respuesta.headers["www-authenticate"] == "Bearer"


def test_token_invalido_devuelve_401(api_ms2: TestClient):
    respuesta = api_ms2.get(
        "/vehiculos",
        headers={"Authorization": "Bearer token-invalido"},
    )

    assert respuesta.status_code == 401
    assert respuesta.headers["www-authenticate"] == "Bearer"


def test_token_expirado_devuelve_401(api_ms2: TestClient):
    token = _firmar(
        {
            "sub": "1",
            "roles": [NombreRol.CLIENTE.value],
            "exp": datetime.now(timezone.utc) - timedelta(seconds=1),
        }
    )

    respuesta = api_ms2.get("/vehiculos", headers=_encabezado(token))

    assert respuesta.status_code == 401


def test_sub_no_entero_devuelve_401(api_ms2: TestClient):
    token = _firmar(
        {
            "sub": "usuario-uuid",
            "roles": [NombreRol.CLIENTE.value],
            "exp": datetime.now(timezone.utc) + timedelta(minutes=5),
        }
    )

    respuesta = api_ms2.get("/vehiculos", headers=_encabezado(token))

    assert respuesta.status_code == 401


def test_cliente_es_permitido(api_ms2: TestClient, db_ms2: Session):
    _crear_cliente(db_ms2, usuario_id=1)

    respuesta = api_ms2.get("/vehiculos", headers=_headers_para(1, NombreRol.CLIENTE))

    assert respuesta.status_code == 200


@pytest.mark.parametrize("rol", [NombreRol.MECANICO])
def test_mecanico_sin_rol_cliente_recibe_403(api_ms2: TestClient, rol: NombreRol):
    respuesta = api_ms2.get("/vehiculos", headers=_headers_para(1, rol))

    assert respuesta.status_code == 403


def test_administrador_ve_todos_los_vehiculos(
    api_ms2: TestClient,
    db_ms2: Session,
):
    cliente_a = _crear_cliente(db_ms2, usuario_id=1)
    cliente_b = _crear_cliente(db_ms2, usuario_id=2)
    vehiculo_a = _crear_vehiculo(db_ms2, cliente_a)
    vehiculo_b = _crear_vehiculo(db_ms2, cliente_b, patente="ZZZZ99")

    respuesta = api_ms2.get(
        "/vehiculos",
        headers=_headers_para(99, NombreRol.ADMINISTRADOR),
    )

    assert respuesta.status_code == 200
    assert [vehiculo["vehiculo_id"] for vehiculo in respuesta.json()] == [
        vehiculo_a.vehiculo_id,
        vehiculo_b.vehiculo_id,
    ]


def test_administrador_pagina_vehiculos_con_total(
    api_ms2: TestClient,
    db_ms2: Session,
):
    cliente = _crear_cliente(db_ms2, usuario_id=1)
    vehiculos = [
        _crear_vehiculo(db_ms2, cliente, patente=f"PAG{i:04d}")
        for i in range(3)
    ]

    respuesta = api_ms2.get(
        "/vehiculos",
        params={"limite": 2, "desde": 1},
        headers=_headers_para(99, NombreRol.ADMINISTRADOR),
    )

    assert respuesta.status_code == 200
    assert respuesta.headers["x-total-count"] == "3"
    assert [vehiculo["vehiculo_id"] for vehiculo in respuesta.json()] == [
        vehiculos[1].vehiculo_id,
        vehiculos[2].vehiculo_id,
    ]


@pytest.mark.parametrize(
    "params",
    [{"limite": 0}, {"limite": 101}, {"desde": -1}],
)
def test_listado_rechaza_paginacion_invalida(
    api_ms2: TestClient,
    params: dict[str, int],
):
    respuesta = api_ms2.get(
        "/vehiculos",
        params=params,
        headers=_headers_para(99, NombreRol.ADMINISTRADOR),
    )

    assert respuesta.status_code == 422


def test_administrador_sin_vehiculos_devuelve_200(api_ms2: TestClient):
    respuesta = api_ms2.get(
        "/vehiculos",
        headers=_headers_para(99, NombreRol.ADMINISTRADOR),
    )

    assert respuesta.status_code == 200
    assert respuesta.json() == []
    assert respuesta.headers["x-total-count"] == "0"


def test_usuario_multirol_con_cliente_es_permitido(
    api_ms2: TestClient,
    db_ms2: Session,
):
    _crear_cliente(db_ms2, usuario_id=1)

    respuesta = api_ms2.get(
        "/vehiculos",
        headers=_headers_para(1, NombreRol.MECANICO, NombreRol.CLIENTE),
    )

    assert respuesta.status_code == 200


def test_post_administrador_puro_recibe_403(api_ms2: TestClient):
    """La visión administrativa es de solo lectura: sin rol `cliente` no escribe."""

    respuesta = api_ms2.post(
        "/vehiculos",
        json={"patente": "QQ1111", "marca": "Marca", "modelo": "Modelo"},
        headers=_headers_para(99, NombreRol.ADMINISTRADOR),
    )

    assert respuesta.status_code == 403


def test_patch_administrador_puro_recibe_403(
    api_ms2: TestClient,
    db_ms2: Session,
):
    cliente = _crear_cliente(db_ms2, usuario_id=1)
    vehiculo = _crear_vehiculo(db_ms2, cliente)

    respuesta = api_ms2.patch(
        f"/vehiculos/{vehiculo.vehiculo_id}",
        json={"marca": "Nueva"},
        headers=_headers_para(99, NombreRol.ADMINISTRADOR),
    )

    assert respuesta.status_code == 403
    assert db_ms2.get(Vehiculo, vehiculo.vehiculo_id).marca == DATOS_VEHICULO["marca"]


def test_post_valido_devuelve_201(api_ms2: TestClient, db_ms2: Session):
    cliente = _crear_cliente(db_ms2, usuario_id=1)

    respuesta = api_ms2.post(
        "/vehiculos",
        json=DATOS_VEHICULO,
        headers=_headers_para(1, NombreRol.CLIENTE),
    )

    assert respuesta.status_code == 201
    assert respuesta.json()["patente"] == DATOS_VEHICULO["patente"]
    vehiculo = db_ms2.scalar(select(Vehiculo))
    assert vehiculo is not None
    assert vehiculo.cliente_id == cliente.cliente_id


def test_get_devuelve_vehiculos_del_cliente(api_ms2: TestClient, db_ms2: Session):
    _crear_cliente(db_ms2, usuario_id=1)
    alta = api_ms2.post(
        "/vehiculos",
        json=DATOS_VEHICULO,
        headers=_headers_para(1, NombreRol.CLIENTE),
    )

    respuesta = api_ms2.get("/vehiculos", headers=_headers_para(1, NombreRol.CLIENTE))

    assert alta.status_code == 201
    assert respuesta.status_code == 200
    assert respuesta.json() == [alta.json()]


def test_body_con_cliente_id_devuelve_422(api_ms2: TestClient, db_ms2: Session):
    _crear_cliente(db_ms2, usuario_id=1)

    respuesta = api_ms2.post(
        "/vehiculos",
        json={**DATOS_VEHICULO, "cliente_id": 999},
        headers=_headers_para(1, NombreRol.CLIENTE),
    )

    assert respuesta.status_code == 422


def test_patente_duplicada_devuelve_409(api_ms2: TestClient, db_ms2: Session):
    _crear_cliente(db_ms2, usuario_id=1)
    headers = _headers_para(1, NombreRol.CLIENTE)
    assert api_ms2.post("/vehiculos", json=DATOS_VEHICULO, headers=headers).status_code == 201

    respuesta = api_ms2.post("/vehiculos", json=DATOS_VEHICULO, headers=headers)

    assert respuesta.status_code == 409
    assert db_ms2.scalar(select(func.count()).select_from(Vehiculo)) == 1


def test_patente_duplicada_se_evalua_despues_de_trim(
    api_ms2: TestClient,
    db_ms2: Session,
):
    _crear_cliente(db_ms2, usuario_id=1)
    headers = _headers_para(1, NombreRol.CLIENTE)
    assert api_ms2.post(
        "/vehiculos", json=DATOS_VEHICULO, headers=headers
    ).status_code == 201

    respuesta = api_ms2.post(
        "/vehiculos",
        json={**DATOS_VEHICULO, "patente": "  ABCD12  "},
        headers=headers,
    )

    assert respuesta.status_code == 409
    assert db_ms2.scalar(select(func.count()).select_from(Vehiculo)) == 1


def test_cliente_no_ve_vehiculos_de_otro_cliente(
    api_ms2: TestClient,
    db_ms2: Session,
):
    cliente_a = _crear_cliente(db_ms2, usuario_id=1)
    cliente_b = _crear_cliente(db_ms2, usuario_id=2)
    db_ms2.add_all(
        [
            Vehiculo(cliente_id=cliente_a.cliente_id, **DATOS_VEHICULO),
            Vehiculo(
                cliente_id=cliente_b.cliente_id,
                patente="ZZZZ99",
                marca="Nissan",
                modelo="Versa",
            ),
        ]
    )
    db_ms2.commit()

    respuesta = api_ms2.get("/vehiculos", headers=_headers_para(1, NombreRol.CLIENTE))

    assert respuesta.status_code == 200
    assert [vehiculo["patente"] for vehiculo in respuesta.json()] == ["ABCD12"]


def test_listado_vacio_devuelve_200(api_ms2: TestClient, db_ms2: Session):
    _crear_cliente(db_ms2, usuario_id=1)

    respuesta = api_ms2.get("/vehiculos", headers=_headers_para(1, NombreRol.CLIENTE))

    assert respuesta.status_code == 200
    assert respuesta.json() == []


def test_cliente_sin_perfil_recibe_404_y_no_se_crea(
    api_ms2: TestClient,
    db_ms2: Session,
):
    respuesta = api_ms2.post(
        "/vehiculos",
        json=DATOS_VEHICULO,
        headers=_headers_para(77, NombreRol.CLIENTE),
    )

    assert respuesta.status_code == 404
    assert db_ms2.scalar(select(func.count()).select_from(Cliente)) == 0


def test_error_de_persistencia_hace_rollback(
    api_ms2: TestClient,
    db_ms2: Session,
    monkeypatch: pytest.MonkeyPatch,
):
    _crear_cliente(db_ms2, usuario_id=1)
    rollback_real = db_ms2.rollback
    flush_real = db_ms2.flush
    rollbacks = 0

    def rollback_controlado() -> None:
        nonlocal rollbacks
        rollbacks += 1
        rollback_real()

    def fallar_flush(*args, **kwargs) -> None:
        raise SQLAlchemyError("fallo simulado")

    monkeypatch.setattr(db_ms2, "rollback", rollback_controlado)
    monkeypatch.setattr(db_ms2, "flush", fallar_flush)

    respuesta = api_ms2.post(
        "/vehiculos",
        json=DATOS_VEHICULO,
        headers=_headers_para(1, NombreRol.CLIENTE),
    )

    assert respuesta.status_code == 500
    assert rollbacks == 1
    monkeypatch.setattr(db_ms2, "flush", flush_real)
    assert db_ms2.scalar(select(func.count()).select_from(Vehiculo)) == 0


def test_openapi_declara_seguridad_bearer(api_ms2: TestClient):
    esquema = api_ms2.get("/openapi.json").json()

    assert esquema["components"]["securitySchemes"]["HTTPBearer"] == {
        "type": "http",
        "scheme": "bearer",
    }
    assert {"HTTPBearer": []} in esquema["paths"]["/vehiculos"]["post"]["security"]
    assert {"HTTPBearer": []} in esquema["paths"]["/vehiculos"]["get"]["security"]

    patente = esquema["components"]["schemas"]["VehiculoCrear"]["properties"][
        "patente"
    ]
    assert patente["minLength"] == 1
    assert "maxLength" not in patente
    assert "pattern" not in patente


def test_get_individual_devuelve_vehiculo_propio(
    api_ms2: TestClient,
    db_ms2: Session,
):
    cliente = _crear_cliente(db_ms2, usuario_id=1)
    vehiculo = _crear_vehiculo(db_ms2, cliente)

    respuesta = api_ms2.get(
        f"/vehiculos/{vehiculo.vehiculo_id}",
        headers=_headers_para(1, NombreRol.CLIENTE),
    )

    assert respuesta.status_code == 200
    assert respuesta.json()["vehiculo_id"] == vehiculo.vehiculo_id


def test_get_individual_inexistente_devuelve_404(
    api_ms2: TestClient,
    db_ms2: Session,
):
    _crear_cliente(db_ms2, usuario_id=1)

    respuesta = api_ms2.get(
        "/vehiculos/999",
        headers=_headers_para(1, NombreRol.CLIENTE),
    )

    assert respuesta.status_code == 404
    assert respuesta.json() == {"detail": "Vehículo no encontrado"}


def test_get_individual_ajeno_devuelve_el_mismo_404(
    api_ms2: TestClient,
    db_ms2: Session,
):
    _crear_cliente(db_ms2, usuario_id=1)
    cliente_b = _crear_cliente(db_ms2, usuario_id=2)
    vehiculo_b = _crear_vehiculo(db_ms2, cliente_b)

    respuesta = api_ms2.get(
        f"/vehiculos/{vehiculo_b.vehiculo_id}",
        headers=_headers_para(1, NombreRol.CLIENTE),
    )

    assert respuesta.status_code == 404
    assert respuesta.json() == {"detail": "Vehículo no encontrado"}


def test_get_individual_sin_token_devuelve_401(api_ms2: TestClient):
    respuesta = api_ms2.get("/vehiculos/1")

    assert respuesta.status_code == 401


def test_get_individual_mecanico_no_asignado_devuelve_404(
    api_ms2: TestClient,
    db_ms2: Session,
):
    cliente = _crear_cliente(db_ms2, usuario_id=1)
    _crear_vehiculo(db_ms2, cliente)

    respuesta = api_ms2.get(
        "/vehiculos/1",
        headers=_headers_para(50, NombreRol.MECANICO),
    )

    assert respuesta.status_code == 404
    assert respuesta.json() == {"detail": "Vehículo no encontrado"}


def test_get_individual_administrador_devuelve_cualquier_vehiculo(
    api_ms2: TestClient,
    db_ms2: Session,
):
    cliente_b = _crear_cliente(db_ms2, usuario_id=2)
    vehiculo_b = _crear_vehiculo(db_ms2, cliente_b)

    respuesta = api_ms2.get(
        f"/vehiculos/{vehiculo_b.vehiculo_id}",
        headers=_headers_para(99, NombreRol.ADMINISTRADOR),
    )

    assert respuesta.status_code == 200
    assert respuesta.json()["vehiculo_id"] == vehiculo_b.vehiculo_id


def test_get_individual_mecanico_asignado_devuelve_vehiculo(
    api_ms2: TestClient,
    db_ms2: Session,
):
    cliente = _crear_cliente(db_ms2, usuario_id=1)
    vehiculo = _crear_vehiculo(db_ms2, cliente)
    _asignar_vehiculo_a_mecanico(db_ms2, vehiculo, mecanico_usuario_id=50)

    respuesta = api_ms2.get(
        f"/vehiculos/{vehiculo.vehiculo_id}",
        headers=_headers_para(50, NombreRol.MECANICO),
    )

    assert respuesta.status_code == 200
    assert respuesta.json()["vehiculo_id"] == vehiculo.vehiculo_id


def test_asignados_devuelve_vehiculos_con_ordenes_del_mecanico(
    api_ms2: TestClient,
    db_ms2: Session,
):
    cliente_a = _crear_cliente(db_ms2, usuario_id=1)
    cliente_b = _crear_cliente(db_ms2, usuario_id=2)
    asignado = _crear_vehiculo(db_ms2, cliente_a)
    _crear_vehiculo(db_ms2, cliente_b, patente="ZZZZ99")
    _asignar_vehiculo_a_mecanico(db_ms2, asignado, mecanico_usuario_id=50)

    respuesta = api_ms2.get(
        "/vehiculos/asignados",
        headers=_headers_para(50, NombreRol.MECANICO),
    )

    assert respuesta.status_code == 200
    assert [vehiculo["vehiculo_id"] for vehiculo in respuesta.json()] == [
        asignado.vehiculo_id
    ]


def test_asignados_no_duplica_vehiculos_con_varias_ordenes(
    api_ms2: TestClient,
    db_ms2: Session,
):
    cliente = _crear_cliente(db_ms2, usuario_id=1)
    vehiculo = _crear_vehiculo(db_ms2, cliente)
    anterior = _asignar_vehiculo_a_mecanico(db_ms2, vehiculo, mecanico_usuario_id=50)
    anterior.estado_codigo = CANCELADO
    db_ms2.commit()
    _asignar_vehiculo_a_mecanico(db_ms2, vehiculo, mecanico_usuario_id=50)

    respuesta = api_ms2.get(
        "/vehiculos/asignados",
        headers=_headers_para(50, NombreRol.MECANICO),
    )

    assert respuesta.status_code == 200
    assert [vehiculo["vehiculo_id"] for vehiculo in respuesta.json()] == [
        vehiculo.vehiculo_id
    ]


def test_asignados_pagina_y_total_sin_duplicar_vehiculos(
    api_ms2: TestClient,
    db_ms2: Session,
):
    cliente = _crear_cliente(db_ms2, usuario_id=1)
    primero = _crear_vehiculo(db_ms2, cliente, patente="AAAA11")
    segundo = _crear_vehiculo(db_ms2, cliente, patente="BBBB22")
    anterior = _asignar_vehiculo_a_mecanico(
        db_ms2, primero, mecanico_usuario_id=50
    )
    anterior.estado_codigo = CANCELADO
    db_ms2.commit()
    # Una segunda orden del mismo vehículo no debe duplicarlo en el listado.
    _asignar_vehiculo_a_mecanico(db_ms2, primero, mecanico_usuario_id=50)
    _asignar_vehiculo_a_mecanico(db_ms2, segundo, mecanico_usuario_id=50)

    respuesta = api_ms2.get(
        "/vehiculos/asignados",
        params={"limite": 1, "desde": 1},
        headers=_headers_para(50, NombreRol.MECANICO),
    )

    assert respuesta.status_code == 200
    assert respuesta.headers["x-total-count"] == "2"
    assert [vehiculo["vehiculo_id"] for vehiculo in respuesta.json()] == [
        segundo.vehiculo_id
    ]


def test_asignados_sin_ordenes_devuelve_200_vacio(api_ms2: TestClient):
    respuesta = api_ms2.get(
        "/vehiculos/asignados",
        headers=_headers_para(50, NombreRol.MECANICO),
    )

    assert respuesta.status_code == 200
    assert respuesta.json() == []
    assert respuesta.headers["x-total-count"] == "0"


def test_listados_vehiculos_desde_fuera_de_rango_conservan_el_total(
    api_ms2: TestClient,
    db_ms2: Session,
):
    cliente = _crear_cliente(db_ms2, usuario_id=1)
    vehiculo = _crear_vehiculo(db_ms2, cliente, patente="FUERA1")
    _asignar_vehiculo_a_mecanico(db_ms2, vehiculo, mecanico_usuario_id=50)

    rutas = (
        ("/vehiculos", _headers_para(99, NombreRol.ADMINISTRADOR)),
        ("/vehiculos/asignados", _headers_para(50, NombreRol.MECANICO)),
    )
    for ruta, headers in rutas:
        total = api_ms2.get(ruta, headers=headers).headers["x-total-count"]
        respuesta = api_ms2.get(ruta, params={"desde": 999}, headers=headers)

        assert respuesta.status_code == 200
        assert respuesta.json() == []
        assert respuesta.headers["x-total-count"] == total
        assert total != "0"


@pytest.mark.parametrize("rol", [NombreRol.CLIENTE, NombreRol.ADMINISTRADOR])
def test_asignados_requiere_rol_mecanico(
    api_ms2: TestClient,
    rol: NombreRol,
):
    respuesta = api_ms2.get(
        "/vehiculos/asignados",
        headers=_headers_para(1, rol),
    )

    assert respuesta.status_code == 403
    assert respuesta.json() == {"detail": "Se requiere rol Mecánico"}


def test_asignados_sin_token_devuelve_401(api_ms2: TestClient):
    respuesta = api_ms2.get("/vehiculos/asignados")

    assert respuesta.status_code == 401
    assert respuesta.headers["www-authenticate"] == "Bearer"


def test_patch_actualiza_un_solo_campo(api_ms2: TestClient, db_ms2: Session):
    cliente = _crear_cliente(db_ms2, usuario_id=1)
    vehiculo = _crear_vehiculo(db_ms2, cliente)

    respuesta = api_ms2.patch(
        f"/vehiculos/{vehiculo.vehiculo_id}",
        json={"kilometraje": 65000},
        headers=_headers_para(1, NombreRol.CLIENTE),
    )

    assert respuesta.status_code == 200
    assert respuesta.json()["kilometraje"] == 65000
    assert db_ms2.get(Vehiculo, vehiculo.vehiculo_id).kilometraje == 65000


def test_patch_actualiza_varios_campos(api_ms2: TestClient, db_ms2: Session):
    cliente = _crear_cliente(db_ms2, usuario_id=1)
    vehiculo = _crear_vehiculo(db_ms2, cliente)

    respuesta = api_ms2.patch(
        f"/vehiculos/{vehiculo.vehiculo_id}",
        json={
            "marca": "  Honda  ",
            "modelo": "Civic",
            "anio": 2023,
            "kilometraje": 12000,
        },
        headers=_headers_para(1, NombreRol.CLIENTE),
    )

    assert respuesta.status_code == 200
    assert respuesta.json() == {
        "vehiculo_id": vehiculo.vehiculo_id,
        "cliente_id": vehiculo.cliente_id,
        "patente": DATOS_VEHICULO["patente"],
        "marca": "Honda",
        "modelo": "Civic",
        "anio": 2023,
        "kilometraje": 12000,
    }


def test_patch_conserva_campos_omitidos(api_ms2: TestClient, db_ms2: Session):
    cliente = _crear_cliente(db_ms2, usuario_id=1)
    vehiculo = _crear_vehiculo(db_ms2, cliente)

    respuesta = api_ms2.patch(
        f"/vehiculos/{vehiculo.vehiculo_id}",
        json={"kilometraje": 65000},
        headers=_headers_para(1, NombreRol.CLIENTE),
    )

    assert respuesta.status_code == 200
    assert respuesta.json()["marca"] == DATOS_VEHICULO["marca"]
    assert respuesta.json()["modelo"] == DATOS_VEHICULO["modelo"]
    assert respuesta.json()["anio"] == DATOS_VEHICULO["anio"]
    assert respuesta.json()["patente"] == DATOS_VEHICULO["patente"]


def test_patch_body_vacio_devuelve_422(api_ms2: TestClient, db_ms2: Session):
    cliente = _crear_cliente(db_ms2, usuario_id=1)
    vehiculo = _crear_vehiculo(db_ms2, cliente)

    respuesta = api_ms2.patch(
        f"/vehiculos/{vehiculo.vehiculo_id}",
        json={},
        headers=_headers_para(1, NombreRol.CLIENTE),
    )

    assert respuesta.status_code == 422


@pytest.mark.parametrize(
    "campo,valor",
    [
        ("patente", "OTRA99"),
        ("cliente_id", 2),
        ("vehiculo_id", 999),
        ("usuario_id", 2),
    ],
)
def test_patch_rechaza_campos_no_modificables(
    api_ms2: TestClient,
    db_ms2: Session,
    campo: str,
    valor: object,
):
    cliente = _crear_cliente(db_ms2, usuario_id=1)
    vehiculo = _crear_vehiculo(db_ms2, cliente)

    respuesta = api_ms2.patch(
        f"/vehiculos/{vehiculo.vehiculo_id}",
        json={campo: valor},
        headers=_headers_para(1, NombreRol.CLIENTE),
    )

    assert respuesta.status_code == 422


def test_patch_inexistente_devuelve_404(api_ms2: TestClient, db_ms2: Session):
    _crear_cliente(db_ms2, usuario_id=1)

    respuesta = api_ms2.patch(
        "/vehiculos/999",
        json={"kilometraje": 65000},
        headers=_headers_para(1, NombreRol.CLIENTE),
    )

    assert respuesta.status_code == 404
    assert respuesta.json() == {"detail": "Vehículo no encontrado"}


def test_patch_ajeno_devuelve_el_mismo_404(
    api_ms2: TestClient,
    db_ms2: Session,
):
    _crear_cliente(db_ms2, usuario_id=1)
    cliente_b = _crear_cliente(db_ms2, usuario_id=2)
    vehiculo_b = _crear_vehiculo(db_ms2, cliente_b)

    respuesta = api_ms2.patch(
        f"/vehiculos/{vehiculo_b.vehiculo_id}",
        json={"kilometraje": 65000},
        headers=_headers_para(1, NombreRol.CLIENTE),
    )

    assert respuesta.status_code == 404
    assert respuesta.json() == {"detail": "Vehículo no encontrado"}


def test_otro_cliente_no_puede_alterar_el_vehiculo(
    api_ms2: TestClient,
    db_ms2: Session,
):
    _crear_cliente(db_ms2, usuario_id=1)
    cliente_b = _crear_cliente(db_ms2, usuario_id=2)
    vehiculo_b = _crear_vehiculo(db_ms2, cliente_b)
    kilometraje_original = vehiculo_b.kilometraje

    respuesta = api_ms2.patch(
        f"/vehiculos/{vehiculo_b.vehiculo_id}",
        json={"kilometraje": 65000},
        headers=_headers_para(1, NombreRol.CLIENTE),
    )

    assert respuesta.status_code == 404
    db_ms2.refresh(vehiculo_b)
    assert vehiculo_b.kilometraje == kilometraje_original


def test_patch_error_de_persistencia_hace_rollback(
    api_ms2: TestClient,
    db_ms2: Session,
    monkeypatch: pytest.MonkeyPatch,
):
    cliente = _crear_cliente(db_ms2, usuario_id=1)
    vehiculo = _crear_vehiculo(db_ms2, cliente)
    marca_original = vehiculo.marca
    rollback_real = db_ms2.rollback
    commit_real = db_ms2.commit
    rollbacks = 0

    def rollback_controlado() -> None:
        nonlocal rollbacks
        rollbacks += 1
        rollback_real()

    def fallar_commit() -> None:
        raise SQLAlchemyError("fallo simulado")

    monkeypatch.setattr(db_ms2, "rollback", rollback_controlado)
    monkeypatch.setattr(db_ms2, "commit", fallar_commit)

    respuesta = api_ms2.patch(
        f"/vehiculos/{vehiculo.vehiculo_id}",
        json={"marca": "Honda"},
        headers=_headers_para(1, NombreRol.CLIENTE),
    )

    assert respuesta.status_code == 500
    assert respuesta.json() == {"detail": "No fue posible actualizar el vehículo"}
    assert rollbacks == 1
    monkeypatch.setattr(db_ms2, "commit", commit_real)
    db_ms2.expire_all()
    assert db_ms2.get(Vehiculo, vehiculo.vehiculo_id).marca == marca_original


def test_patch_multirol_con_cliente_es_permitido(
    api_ms2: TestClient,
    db_ms2: Session,
):
    cliente = _crear_cliente(db_ms2, usuario_id=1)
    vehiculo = _crear_vehiculo(db_ms2, cliente)

    respuesta = api_ms2.patch(
        f"/vehiculos/{vehiculo.vehiculo_id}",
        json={"kilometraje": 65000},
        headers=_headers_para(1, NombreRol.ADMINISTRADOR, NombreRol.CLIENTE),
    )

    assert respuesta.status_code == 200
    assert respuesta.json()["kilometraje"] == 65000


def test_modelo_garantiza_asociacion_y_patente_unica():
    columnas = Vehiculo.__table__.c
    restricciones_unicas = {
        tuple(columna.name for columna in restriccion.columns)
        for restriccion in Vehiculo.__table__.constraints
        if isinstance(restriccion, UniqueConstraint)
    }
    destinos_fk = {
        llave.target_fullname for llave in columnas.cliente_id.foreign_keys
    }

    assert columnas.cliente_id.nullable is False
    assert destinos_fk == {"cliente.cliente_id"}
    assert columnas.patente.nullable is False
    assert ("patente",) in restricciones_unicas
    assert columnas.marca.nullable is False
    assert columnas.modelo.nullable is False
    assert columnas.anio.nullable is True
    assert columnas.kilometraje.nullable is True


def test_cliente_no_puede_crear_vehiculo_para_otro_cliente(
    api_ms2: TestClient,
    db_ms2: Session,
):
    _crear_cliente(db_ms2, usuario_id=1)
    cliente_b = _crear_cliente(db_ms2, usuario_id=2)

    respuesta = api_ms2.post(
        "/vehiculos",
        json={**DATOS_VEHICULO, "cliente_id": cliente_b.cliente_id},
        headers=_headers_para(1, NombreRol.CLIENTE),
    )

    assert respuesta.status_code == 422
    assert db_ms2.scalar(select(func.count()).select_from(Vehiculo)) == 0


@pytest.mark.parametrize("campo", ["patente", "marca", "modelo"])
def test_post_rechaza_campo_obligatorio_ausente(
    api_ms2: TestClient,
    db_ms2: Session,
    campo: str,
):
    _crear_cliente(db_ms2, usuario_id=1)
    body = DATOS_VEHICULO.copy()
    body.pop(campo)

    respuesta = api_ms2.post(
        "/vehiculos",
        json=body,
        headers=_headers_para(1, NombreRol.CLIENTE),
    )

    assert respuesta.status_code == 422


@pytest.mark.parametrize(
    "campo,valor",
    [
        ("patente", ""),
        ("marca", "   "),
        ("modelo", ""),
    ],
)
def test_post_rechaza_campo_obligatorio_vacio(
    api_ms2: TestClient,
    db_ms2: Session,
    campo: str,
    valor: str,
):
    _crear_cliente(db_ms2, usuario_id=1)

    respuesta = api_ms2.post(
        "/vehiculos",
        json={**DATOS_VEHICULO, campo: valor},
        headers=_headers_para(1, NombreRol.CLIENTE),
    )

    assert respuesta.status_code == 422


def test_post_no_impone_largo_ni_formato_no_documentado_a_patente(
    api_ms2: TestClient,
    db_ms2: Session,
):
    _crear_cliente(db_ms2, usuario_id=1)
    patente_sin_formato_prescrito = "identificador-de-patente-sin-regex"

    respuesta = api_ms2.post(
        "/vehiculos",
        json={**DATOS_VEHICULO, "patente": patente_sin_formato_prescrito},
        headers=_headers_para(1, NombreRol.CLIENTE),
    )

    assert respuesta.status_code == 201
    assert respuesta.json()["patente"] == patente_sin_formato_prescrito


def test_post_normaliza_solo_espacios_exteriores_de_patente(
    api_ms2: TestClient,
    db_ms2: Session,
):
    _crear_cliente(db_ms2, usuario_id=1)

    respuesta = api_ms2.post(
        "/vehiculos",
        json={**DATOS_VEHICULO, "patente": "  abc-12  "},
        headers=_headers_para(1, NombreRol.CLIENTE),
    )

    assert respuesta.status_code == 201
    assert respuesta.json()["patente"] == "abc-12"


def test_post_no_impone_rangos_no_documentados_a_anio_y_kilometraje(
    api_ms2: TestClient,
    db_ms2: Session,
):
    _crear_cliente(db_ms2, usuario_id=1)

    respuesta = api_ms2.post(
        "/vehiculos",
        json={**DATOS_VEHICULO, "anio": 1200, "kilometraje": -5},
        headers=_headers_para(1, NombreRol.CLIENTE),
    )

    assert respuesta.status_code == 201
    assert respuesta.json()["anio"] == 1200
    assert respuesta.json()["kilometraje"] == -5


def test_post_permite_omitir_anio_y_kilometraje(
    api_ms2: TestClient,
    db_ms2: Session,
):
    _crear_cliente(db_ms2, usuario_id=1)
    body = {
        "patente": DATOS_VEHICULO["patente"],
        "marca": DATOS_VEHICULO["marca"],
        "modelo": DATOS_VEHICULO["modelo"],
    }

    respuesta = api_ms2.post(
        "/vehiculos",
        json=body,
        headers=_headers_para(1, NombreRol.CLIENTE),
    )

    assert respuesta.status_code == 201
    assert respuesta.json()["anio"] is None
    assert respuesta.json()["kilometraje"] is None


def test_base_de_datos_rechaza_patente_duplicada_entre_clientes(db_ms2: Session):
    cliente_a = _crear_cliente(db_ms2, usuario_id=1)
    cliente_b = _crear_cliente(db_ms2, usuario_id=2)
    _crear_vehiculo(db_ms2, cliente_a)
    db_ms2.add(Vehiculo(cliente_id=cliente_b.cliente_id, **DATOS_VEHICULO))

    with pytest.raises(IntegrityError):
        db_ms2.commit()
    db_ms2.rollback()


def _crear_cliente(db: Session, usuario_id: int) -> Cliente:
    cliente = Cliente(usuario_id=usuario_id)
    db.add(cliente)
    db.commit()
    db.refresh(cliente)
    return cliente


def _crear_vehiculo(db: Session, cliente: Cliente, **cambios: object) -> Vehiculo:
    datos = {**DATOS_VEHICULO, **cambios}
    vehiculo = Vehiculo(cliente_id=cliente.cliente_id, **datos)
    db.add(vehiculo)
    db.commit()
    db.refresh(vehiculo)
    return vehiculo


def _asignar_vehiculo_a_mecanico(
    db: Session,
    vehiculo: Vehiculo,
    *,
    mecanico_usuario_id: int,
) -> OrdenTrabajo:
    ingreso = IngresoVehiculo(vehiculo_id=vehiculo.vehiculo_id, registrado_por_id=99)
    db.add(ingreso)
    db.flush()
    orden = OrdenTrabajo(
        vehiculo_id=vehiculo.vehiculo_id,
        ingreso_id=ingreso.ingreso_id,
        mecanico_actual_id=mecanico_usuario_id,
        creado_por_id=99,
    )
    db.add(orden)
    db.commit()
    db.refresh(orden)
    return orden


def _headers_para(usuario_id: int, *roles: NombreRol) -> dict[str, str]:
    token = crear_token_acceso(
        usuario_id,
        roles,
        clave_secreta=settings.JWT_SECRET_KEY.get_secret_value(),
        algoritmo=settings.JWT_ALGORITHM,
    )
    return _encabezado(token)


def _firmar(payload: dict) -> str:
    return jwt.encode(
        payload,
        settings.JWT_SECRET_KEY.get_secret_value(),
        algorithm=settings.JWT_ALGORITHM,
    )


def _encabezado(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}
