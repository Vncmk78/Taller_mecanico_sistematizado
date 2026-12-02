"""Pruebas HTTP de creación y visibilidad inicial de órdenes de trabajo."""

from __future__ import annotations

import logging
from collections.abc import Generator
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, func, select, text
from sqlalchemy.dialects import postgresql
from sqlalchemy.exc import DBAPIError, SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from services.ms2_taller.infrastructure.config import settings
from services.ms2_taller.infrastructure.database import get_db
from services.ms2_taller.main import app
from services.ms2_taller.adapters.outbound.persistence.models import (
    Base,
    Cliente,
    ConfiguracionCapacidadMecanico,
    ConfiguracionCupoIngresos,
    EstadoOrden,
    EventoOutbox,
    HistorialConfiguracionCupoIngresos,
    HistorialEstado,
    HistorialValidacionCupoIngreso,
    IngresoVehiculo,
    OrdenTrabajo,
    SolicitudCancelacion,
    Vehiculo,
)
from services.ms2_taller.adapters.outbound.persistence.models.estado_orden import (
    CANCELADO,
    EN_REPARACION,
    ENTREGADO,
    ESPERANDO_APROBACION_PRESUPUESTO,
    ESPERANDO_DIAGNOSTICO,
    ESPERANDO_REPUESTOS,
    ESTADOS_ORDEN,
    LISTO,
    RECIBIDO,
)
from services.ms2_taller.adapters.outbound.integrations.cliente_ms3 import obtener_verificador_aprobacion_inicial
from services.ms2_taller.adapters.outbound.persistence.models.bitacora_orden import BitacoraOrden, BitacoraRepuesto
from services.ms2_taller.services.ordenes import (
    OrdenObservacionInvalidaError,
    OrdenEstadoNoAutorizadoError,
    registrar_historial_estado,
    OrdenTransicionNoPermitidaError,
    _consulta_vehiculo_para_actualizacion,
    cambiar_estado_orden,
    registrar_historial_estado,
)
from services.ms2_taller.adapters.outbound.integrations.cliente_ms3 import obtener_verificador_disponibilidad_repuestos
from services.ms2_taller.services.cupo_ingresos import (
    _consulta_configuracion_para_actualizacion,
    _rango_jornada_utc,
)
from shared.auth import NombreRol, PrincipalAutenticado, crear_token_acceso
from shared.contratos_decisiones import DisponibilidadRepuestosVerificada
from shared.contratos_decisiones import AprobacionInicialOrdenVerificada


@pytest.fixture
def db_ordenes() -> Generator[Session, None, None]:
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(engine, "connect")
    def registrar_funciones_sqlite(conexion, _registro) -> None:
        conexion.create_function(
            "btrim",
            1,
            lambda valor: valor.strip() if valor is not None else None,
        )
        conexion.create_function(
            "char_length",
            1,
            lambda valor: len(valor) if valor is not None else None,
        )

    Base.metadata.create_all(engine)
    fabrica = sessionmaker(bind=engine, expire_on_commit=False)
    sesion = fabrica()
    sesion.add_all(
        [
            EstadoOrden(estado_codigo=codigo, nombre=nombre)
            for codigo, nombre in ESTADOS_ORDEN.items()
        ]
    )
    sesion.add(
        ConfiguracionCapacidadMecanico(
            configuracion_id=1,
            max_ordenes_activas=5,
            actualizado_por_id=99,
        )
    )
    sesion.add(
        ConfiguracionCupoIngresos(
            configuracion_id=1,
            max_ingresos_diarios=100,
            actualizado_por_id=99,
        )
    )
    sesion.commit()
    try:
        yield sesion
    finally:
        sesion.close()
        Base.metadata.drop_all(engine)
        engine.dispose()


@pytest.fixture
def api_ordenes(db_ordenes: Session, monkeypatch: pytest.MonkeyPatch, mecanicos_validos) -> Generator[TestClient, None, None]:
    # Alembic fileConfig deshabilita loggers existentes durante otras pruebas.
    # Restaurar solo este logger durante el caso, igual que la fixture de MS4.
    monkeypatch.setattr(logging.getLogger("services.ms2_taller.adapters.inbound.http.rutas_ordenes"), "disabled", False)
    class VerificadorPrueba:
        aprobacion_registrada = False
        error = False
        llamadas = 0

        def consultar(self, orden_id: int, _token: str):
            self.llamadas += 1
            if self.error:
                from services.ms2_taller.adapters.outbound.integrations.cliente_ms3 import ServicioPresupuestosNoDisponibleError
                raise ServicioPresupuestosNoDisponibleError("MS3 simulado")
            return AprobacionInicialOrdenVerificada(
                orden_id=orden_id,
                aprobacion_registrada=self.aprobacion_registrada,
            )

    verificador = VerificadorPrueba()
    def reemplazar_db():
        yield db_ordenes

    app.dependency_overrides[get_db] = reemplazar_db
    app.dependency_overrides[obtener_verificador_aprobacion_inicial] = lambda: verificador
    with TestClient(app) as cliente_http:
        cliente_http.verificador_aprobacion = verificador
        yield cliente_http
    app.dependency_overrides.clear()


def test_post_administrador_crea_orden_inicial_completa(
    api_ordenes: TestClient,
    db_ordenes: Session,
):
    vehiculo = _crear_vehiculo(db_ordenes, usuario_cliente=10)

    respuesta = api_ordenes.post(
        "/ordenes",
        json={"vehiculo_id": vehiculo.vehiculo_id},
        headers=_headers_para(99, NombreRol.ADMINISTRADOR),
    )

    assert respuesta.status_code == 201
    datos = respuesta.json()
    assert datos["vehiculo_id"] == vehiculo.vehiculo_id
    assert datos["estado_codigo"] == RECIBIDO
    assert datos["mecanico_actual_id"] is None
    assert datos["creado_por_id"] == 99

    orden = db_ordenes.scalar(select(OrdenTrabajo))
    ingreso = db_ordenes.scalar(select(IngresoVehiculo))
    historial = db_ordenes.scalar(select(HistorialEstado))
    assert orden is not None
    assert ingreso is not None
    assert historial is not None
    assert orden.ingreso_id == ingreso.ingreso_id
    assert ingreso.vehiculo_id == vehiculo.vehiculo_id
    assert ingreso.registrado_por_id == 99
    assert ingreso.fecha_hora is not None
    assert historial.orden_id == orden.orden_id
    assert historial.estado_anterior is None
    assert historial.estado_nuevo == RECIBIDO
    assert historial.actor_usuario_id == 99
    assert historial.origen == "usuario"


def test_post_reutiliza_ingreso_abierto(
    api_ordenes: TestClient,
    db_ordenes: Session,
):
    vehiculo = _crear_vehiculo(db_ordenes, usuario_cliente=10)
    ingreso = IngresoVehiculo(
        vehiculo_id=vehiculo.vehiculo_id,
        registrado_por_id=80,
    )
    db_ordenes.add(ingreso)
    db_ordenes.commit()

    respuesta = api_ordenes.post(
        "/ordenes",
        json={"vehiculo_id": vehiculo.vehiculo_id},
        headers=_headers_para(99, NombreRol.ADMINISTRADOR),
    )

    assert respuesta.status_code == 201
    assert respuesta.json()["ingreso_id"] == ingreso.ingreso_id
    assert db_ordenes.scalar(select(func.count()).select_from(IngresoVehiculo)) == 1


def test_post_no_reutiliza_ingreso_cerrado(
    api_ordenes: TestClient,
    db_ordenes: Session,
):
    vehiculo = _crear_vehiculo(db_ordenes, usuario_cliente=10)
    ahora = datetime.now(timezone.utc)
    ingreso_cerrado = IngresoVehiculo(
        vehiculo_id=vehiculo.vehiculo_id,
        fecha_hora=ahora - timedelta(hours=1),
        salida_en=ahora,
        registrado_por_id=80,
    )
    db_ordenes.add(ingreso_cerrado)
    db_ordenes.commit()

    respuesta = api_ordenes.post(
        "/ordenes",
        json={"vehiculo_id": vehiculo.vehiculo_id},
        headers=_headers_para(99, NombreRol.ADMINISTRADOR),
    )

    assert respuesta.status_code == 201
    assert respuesta.json()["ingreso_id"] != ingreso_cerrado.ingreso_id
    assert db_ordenes.scalar(select(func.count()).select_from(IngresoVehiculo)) == 2
    ingreso_abierto = db_ordenes.scalar(
        select(IngresoVehiculo).where(IngresoVehiculo.salida_en.is_(None))
    )
    assert ingreso_abierto is not None
    assert respuesta.json()["ingreso_id"] == ingreso_abierto.ingreso_id


def test_configurar_cupo_diario_audita_y_devuelve_uso_de_jornada(
    api_ordenes: TestClient,
    db_ordenes: Session,
):
    _crear_orden(db_ordenes, usuario_cliente=10)

    respuesta = api_ordenes.put(
        "/ordenes/configuracion/capacidad/ingresos-diarios",
        json={"max_ingresos_diarios": 1},
        headers=_headers_para(99, NombreRol.ADMINISTRADOR),
    )

    assert respuesta.status_code == 200
    assert respuesta.json()["max_ingresos_diarios"] == 1
    assert respuesta.json()["ingresos_registrados"] == 1
    assert respuesta.json()["sobre_limite"] is False
    assert respuesta.json()["jornada_local"]
    historial = db_ordenes.scalar(
        select(HistorialConfiguracionCupoIngresos)
    )
    assert historial is not None
    assert historial.valor_anterior == 100
    assert historial.valor_nuevo == 1
    assert historial.administrador_id == 99


def test_reducir_cupo_por_debajo_del_uso_informa_exceso_sin_borrar_ingresos(
    api_ordenes: TestClient,
    db_ordenes: Session,
):
    _crear_orden(db_ordenes, usuario_cliente=10)
    _crear_orden(db_ordenes, usuario_cliente=20)

    respuesta = api_ordenes.put(
        "/ordenes/configuracion/capacidad/ingresos-diarios",
        json={"max_ingresos_diarios": 1},
        headers=_headers_para(99, NombreRol.ADMINISTRADOR),
    )

    assert respuesta.status_code == 200
    assert respuesta.json()["ingresos_registrados"] == 2
    assert respuesta.json()["sobre_limite"] is True
    assert db_ordenes.scalar(select(func.count()).select_from(IngresoVehiculo)) == 2


def test_post_bloquea_nuevo_ingreso_al_alcanzar_cupo_y_audita_rechazo(
    api_ordenes: TestClient,
    db_ordenes: Session,
):
    primer_vehiculo = _crear_vehiculo(db_ordenes, usuario_cliente=10)
    segundo_vehiculo = _crear_vehiculo(db_ordenes, usuario_cliente=20)
    api_ordenes.put(
        "/ordenes/configuracion/capacidad/ingresos-diarios",
        json={"max_ingresos_diarios": 1},
        headers=_headers_para(99, NombreRol.ADMINISTRADOR),
    )

    primero = api_ordenes.post(
        "/ordenes",
        json={"vehiculo_id": primer_vehiculo.vehiculo_id},
        headers=_headers_para(99, NombreRol.ADMINISTRADOR),
    )
    segundo = api_ordenes.post(
        "/ordenes",
        json={"vehiculo_id": segundo_vehiculo.vehiculo_id},
        headers=_headers_para(99, NombreRol.ADMINISTRADOR),
    )

    assert primero.status_code == 201
    assert segundo.status_code == 409
    assert segundo.json() == {
        "detail": "El taller ya alcanzó el máximo diario de ingresos físicos"
    }
    assert db_ordenes.scalar(select(func.count()).select_from(IngresoVehiculo)) == 1
    assert db_ordenes.scalar(select(func.count()).select_from(OrdenTrabajo)) == 1
    validaciones = db_ordenes.scalars(
        select(HistorialValidacionCupoIngreso).order_by(
            HistorialValidacionCupoIngreso.validacion_id
        )
    ).all()
    assert [(v.aceptada, v.resultado, v.ingresos_registrados) for v in validaciones] == [
        (True, "cupo_disponible", 0),
        (False, "cupo_excedido", 1),
    ]
    assert validaciones[0].ingreso_id == primero.json()["ingreso_id"]
    assert validaciones[1].ingreso_id is None


def test_post_reutiliza_ingreso_abierto_sin_consumir_cupo_adicional(
    api_ordenes: TestClient,
    db_ordenes: Session,
):
    vehiculo = _crear_vehiculo(db_ordenes, usuario_cliente=10)
    ingreso = IngresoVehiculo(vehiculo_id=vehiculo.vehiculo_id, registrado_por_id=80)
    db_ordenes.add(ingreso)
    db_ordenes.commit()
    api_ordenes.put(
        "/ordenes/configuracion/capacidad/ingresos-diarios",
        json={"max_ingresos_diarios": 1},
        headers=_headers_para(99, NombreRol.ADMINISTRADOR),
    )

    respuesta = api_ordenes.post(
        "/ordenes",
        json={"vehiculo_id": vehiculo.vehiculo_id},
        headers=_headers_para(99, NombreRol.ADMINISTRADOR),
    )

    assert respuesta.status_code == 201
    assert respuesta.json()["ingreso_id"] == ingreso.ingreso_id
    assert db_ordenes.scalar(select(func.count()).select_from(IngresoVehiculo)) == 1
    assert db_ordenes.scalar(
        select(func.count()).select_from(HistorialValidacionCupoIngreso)
    ) == 0


def test_ingreso_de_orden_cancelada_sigue_ocupando_cupo_del_dia(
    api_ordenes: TestClient,
    db_ordenes: Session,
):
    orden_cancelada = _crear_orden(db_ordenes, usuario_cliente=10)
    orden_cancelada.estado_codigo = CANCELADO
    db_ordenes.commit()
    api_ordenes.put(
        "/ordenes/configuracion/capacidad/ingresos-diarios",
        json={"max_ingresos_diarios": 1},
        headers=_headers_para(99, NombreRol.ADMINISTRADOR),
    )
    otro_vehiculo = _crear_vehiculo(db_ordenes, usuario_cliente=20)

    respuesta = api_ordenes.post(
        "/ordenes",
        json={"vehiculo_id": otro_vehiculo.vehiculo_id},
        headers=_headers_para(99, NombreRol.ADMINISTRADOR),
    )

    assert respuesta.status_code == 409
    assert db_ordenes.scalar(select(func.count()).select_from(IngresoVehiculo)) == 1


def test_post_sin_cupo_configurado_registra_rechazo(
    api_ordenes: TestClient,
    db_ordenes: Session,
):
    configuracion = db_ordenes.get(ConfiguracionCupoIngresos, 1)
    configuracion.max_ingresos_diarios = None
    db_ordenes.commit()
    vehiculo = _crear_vehiculo(db_ordenes, usuario_cliente=10)

    respuesta = api_ordenes.post(
        "/ordenes",
        json={"vehiculo_id": vehiculo.vehiculo_id},
        headers=_headers_para(99, NombreRol.ADMINISTRADOR),
    )

    assert respuesta.status_code == 409
    validacion = db_ordenes.scalar(select(HistorialValidacionCupoIngreso))
    assert validacion is not None
    assert validacion.aceptada is False
    assert validacion.resultado == "cupo_no_configurado"
    assert validacion.max_ingresos_diarios is None
    assert db_ordenes.scalar(select(func.count()).select_from(IngresoVehiculo)) == 0


def test_bloqueo_del_cupo_diario_usa_for_update_en_postgresql():
    consulta = _consulta_configuracion_para_actualizacion()
    sql = " ".join(
        str(
            consulta.compile(
                dialect=postgresql.dialect(),
                compile_kwargs={"literal_binds": True},
            )
        ).split()
    )

    assert "configuracion_cupo_ingresos.configuracion_id = 1" in sql
    assert sql.endswith("FOR UPDATE")


def test_rango_de_jornada_local_respeta_la_zona_del_taller(
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setattr(settings, "TIMEZONE", "America/Santiago")
    inicio, fin = _rango_jornada_utc(datetime(2026, 1, 15).date())

    assert inicio.tzinfo == timezone.utc
    assert fin.tzinfo == timezone.utc
    assert fin - inicio == timedelta(hours=24)


def test_post_multirol_con_administrador_puede_crear(
    api_ordenes: TestClient,
    db_ordenes: Session,
):
    vehiculo = _crear_vehiculo(db_ordenes, usuario_cliente=10)

    respuesta = api_ordenes.post(
        "/ordenes",
        json={"vehiculo_id": vehiculo.vehiculo_id},
        headers=_headers_para(
            99,
            NombreRol.CLIENTE,
            NombreRol.ADMINISTRADOR,
        ),
    )

    assert respuesta.status_code == 201
    assert respuesta.json()["creado_por_id"] == 99


@pytest.mark.parametrize("rol", [NombreRol.CLIENTE, NombreRol.MECANICO])
def test_post_usuario_no_administrador_recibe_403(
    api_ordenes: TestClient,
    db_ordenes: Session,
    rol: NombreRol,
):
    vehiculo = _crear_vehiculo(db_ordenes, usuario_cliente=10)

    respuesta = api_ordenes.post(
        "/ordenes",
        json={"vehiculo_id": vehiculo.vehiculo_id},
        headers=_headers_para(10, rol),
    )

    assert respuesta.status_code == 403
    assert db_ordenes.scalar(select(func.count()).select_from(OrdenTrabajo)) == 0


def test_post_sin_token_devuelve_401(api_ordenes: TestClient):
    respuesta = api_ordenes.post("/ordenes", json={"vehiculo_id": 1})

    assert respuesta.status_code == 401
    assert respuesta.headers["www-authenticate"] == "Bearer"


@pytest.mark.parametrize("vehiculo_id", [0, -1])
def test_post_vehiculo_id_invalido_devuelve_422_sin_escrituras(
    api_ordenes: TestClient,
    db_ordenes: Session,
    vehiculo_id: int,
):
    respuesta = api_ordenes.post(
        "/ordenes",
        json={"vehiculo_id": vehiculo_id},
        headers=_headers_para(99, NombreRol.ADMINISTRADOR),
    )

    assert respuesta.status_code == 422
    assert db_ordenes.scalar(select(func.count()).select_from(IngresoVehiculo)) == 0
    assert db_ordenes.scalar(select(func.count()).select_from(OrdenTrabajo)) == 0
    assert (
        db_ordenes.scalar(select(func.count()).select_from(HistorialEstado))
        == 0
    )


def test_post_vehiculo_inexistente_devuelve_404(
    api_ordenes: TestClient,
    db_ordenes: Session,
):
    respuesta = api_ordenes.post(
        "/ordenes",
        json={"vehiculo_id": 999},
        headers=_headers_para(99, NombreRol.ADMINISTRADOR),
    )

    assert respuesta.status_code == 404
    assert respuesta.json() == {"detail": "Vehículo no encontrado"}
    assert db_ordenes.scalar(select(func.count()).select_from(IngresoVehiculo)) == 0


@pytest.mark.parametrize(
    "campo,valor",
    [
        ("estado_codigo", 2),
        ("creado_por_id", 7),
        ("mecanico_actual_id", 8),
        ("historial", []),
        ("ingreso_id", 123),
    ],
)
def test_post_rechaza_campos_controlados_por_el_servidor(
    api_ordenes: TestClient,
    db_ordenes: Session,
    campo: str,
    valor: object,
):
    vehiculo = _crear_vehiculo(db_ordenes, usuario_cliente=10)

    respuesta = api_ordenes.post(
        "/ordenes",
        json={"vehiculo_id": vehiculo.vehiculo_id, campo: valor},
        headers=_headers_para(99, NombreRol.ADMINISTRADOR),
    )

    assert respuesta.status_code == 422
    assert db_ordenes.scalar(select(func.count()).select_from(OrdenTrabajo)) == 0


def test_post_fallo_en_historial_hace_rollback_completo(
    api_ordenes: TestClient,
    db_ordenes: Session,
    monkeypatch: pytest.MonkeyPatch,
):
    vehiculo = _crear_vehiculo(db_ordenes, usuario_cliente=10)
    flush_real = db_ordenes.flush
    llamadas = 0

    def fallar_tercer_flush(*args, **kwargs) -> None:
        nonlocal llamadas
        llamadas += 1
        if llamadas == 3:
            raise SQLAlchemyError("fallo simulado al crear historial")
        flush_real(*args, **kwargs)

    monkeypatch.setattr(db_ordenes, "flush", fallar_tercer_flush)

    respuesta = api_ordenes.post(
        "/ordenes",
        json={"vehiculo_id": vehiculo.vehiculo_id},
        headers=_headers_para(99, NombreRol.ADMINISTRADOR),
    )

    assert respuesta.status_code == 500
    monkeypatch.setattr(db_ordenes, "flush", flush_real)
    assert db_ordenes.scalar(select(func.count()).select_from(IngresoVehiculo)) == 0
    assert db_ordenes.scalar(select(func.count()).select_from(OrdenTrabajo)) == 0
    assert db_ordenes.scalar(select(func.count()).select_from(HistorialEstado)) == 0


def test_consulta_de_vehiculo_usa_for_update_en_postgresql():
    consulta = _consulta_vehiculo_para_actualizacion(123)

    sql = " ".join(
        str(
            consulta.compile(
                dialect=postgresql.dialect(),
                compile_kwargs={"literal_binds": True},
            )
        ).split()
    )

    assert "WHERE vehiculo.vehiculo_id = 123" in sql
    assert sql.endswith("FOR UPDATE")


@pytest.mark.parametrize("sqlstate", ["42703", "42P01", None, "secreto-invalido"])
def test_listado_fallido_registra_codigo_sin_filtrar_sql_ni_credenciales(
    api_ordenes: TestClient, db_ordenes: Session,
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture,
    sqlstate: str | None,
):
    class ErrorDriver(Exception):
        pass

    original = ErrorDriver("postgresql://usuario:clave-privada@servidor/base")
    original.sqlstate = sqlstate
    fallo = DBAPIError(
        "SELECT dato_privado FROM tabla_privada",
        {"password": "password-privado"}, original,
    )
    rollbacks = []
    rollback_real = db_ordenes.rollback

    def fallar_consulta(*args, **kwargs):
        raise fallo

    def registrar_rollback():
        rollbacks.append(True)
        rollback_real()

    monkeypatch.setattr(db_ordenes, "scalars", fallar_consulta)
    monkeypatch.setattr(db_ordenes, "rollback", registrar_rollback)
    respuesta = api_ordenes.get(
        "/ordenes",
        headers={**_headers_para(99, NombreRol.ADMINISTRADOR), "X-Request-ID": "integra4-500"},
    )
    assert respuesta.status_code == 500
    assert respuesta.json() == {"detail": "No fue posible consultar las órdenes"}
    assert rollbacks == [True]
    registros = [r for r in caplog.records if "ms2_consulta_ordenes_fallida" in r.message]
    assert len(registros) == 1
    assert "request_id=integra4-500 tipo=DBAPIError" in registros[0].message
    esperado = sqlstate if sqlstate in {"42703", "42P01"} else "no-disponible"
    assert f"sqlstate={esperado}" in registros[0].message
    assert registros[0].exc_info is None
    for privado in (
        "usuario", "clave-privada", "dato_privado", "tabla_privada",
        "password-privado", "secreto-invalido", "Bearer",
    ):
        assert privado not in caplog.text + respuesta.text


@pytest.mark.parametrize("request_id", [None, "id con espacios", "x" * 129])
def test_listado_fallido_descarta_request_id_invalido(
    api_ordenes: TestClient, db_ordenes: Session,
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture,
    request_id: str | None,
):
    def fallar_consulta(*args, **kwargs):
        raise SQLAlchemyError("detalle privado")

    monkeypatch.setattr(db_ordenes, "scalars", fallar_consulta)
    headers = _headers_para(99, NombreRol.ADMINISTRADOR)
    if request_id is not None:
        headers["X-Request-ID"] = request_id
    respuesta = api_ordenes.get("/ordenes", headers=headers)
    assert respuesta.status_code == 500
    assert "request_id=no-disponible tipo=SQLAlchemyError sqlstate=no-disponible" in caplog.text
    assert "detalle privado" not in caplog.text
    if request_id is not None:
        assert request_id not in caplog.text


@pytest.mark.parametrize("rol,usuario", [
    (NombreRol.CLIENTE, 10), (NombreRol.MECANICO, 50), (NombreRol.ADMINISTRADOR, 99),
])
def test_columna_historial_ausente_rompe_listado_y_recupera_al_restaurarla(
    api_ordenes: TestClient, db_ordenes: Session,
    caplog: pytest.LogCaptureFixture, rol: NombreRol, usuario: int,
):
    _crear_orden(db_ordenes, usuario_cliente=10, mecanico_id=50)
    headers = {**_headers_para(usuario, rol), "X-Request-ID": "prueba-esquema-ms2"}
    assert api_ordenes.get("/ordenes", headers=headers).status_code == 200
    db_ordenes.execute(text(
        "ALTER TABLE historial_estado RENAME COLUMN envio_presupuesto_id TO columna_temporal"
    ))
    db_ordenes.commit()
    try:
        respuesta = api_ordenes.get("/ordenes", headers=headers)
        assert respuesta.status_code == 500
        assert respuesta.json() == {"detail": "No fue posible consultar las órdenes"}
        assert "request_id=prueba-esquema-ms2 tipo=OperationalError" in caplog.text
        assert "envio_presupuesto_id" not in caplog.text + respuesta.text
    finally:
        db_ordenes.execute(text(
            "ALTER TABLE historial_estado RENAME COLUMN columna_temporal TO envio_presupuesto_id"
        ))
        db_ordenes.commit()
    assert api_ordenes.get("/ordenes", headers=headers).status_code == 200


def test_get_administrador_ve_todas_las_ordenes(
    api_ordenes: TestClient,
    db_ordenes: Session,
):
    orden_a = _crear_orden(db_ordenes, usuario_cliente=10)
    orden_b = _crear_orden(db_ordenes, usuario_cliente=20)

    respuesta = api_ordenes.get(
        "/ordenes",
        headers=_headers_para(99, NombreRol.ADMINISTRADOR),
    )

    assert respuesta.status_code == 200
    assert _ids(respuesta.json()) == [orden_a.orden_id, orden_b.orden_id]


def test_get_cliente_ve_solo_ordenes_de_sus_vehiculos(
    api_ordenes: TestClient,
    db_ordenes: Session,
):
    propia = _crear_orden(db_ordenes, usuario_cliente=10)
    _crear_orden(db_ordenes, usuario_cliente=20)

    respuesta = api_ordenes.get(
        "/ordenes",
        headers=_headers_para(10, NombreRol.CLIENTE),
    )

    assert respuesta.status_code == 200
    assert _ids(respuesta.json()) == [propia.orden_id]


def test_get_mecanico_ve_solo_ordenes_asignadas(
    api_ordenes: TestClient,
    db_ordenes: Session,
):
    asignada = _crear_orden(db_ordenes, usuario_cliente=10, mecanico_id=50)
    _crear_orden(db_ordenes, usuario_cliente=20, mecanico_id=60)
    _crear_orden(db_ordenes, usuario_cliente=30)

    respuesta = api_ordenes.get(
        "/ordenes",
        headers=_headers_para(50, NombreRol.MECANICO),
    )

    assert respuesta.status_code == 200
    assert _ids(respuesta.json()) == [asignada.orden_id]


def test_get_administrador_pagina_ordenes_con_total(
    api_ordenes: TestClient,
    db_ordenes: Session,
):
    ordenes = [_crear_orden(db_ordenes, usuario_cliente=10) for _ in range(3)]

    respuesta = api_ordenes.get(
        "/ordenes",
        params={"limite": 2, "desde": 1},
        headers=_headers_para(99, NombreRol.ADMINISTRADOR),
    )

    assert respuesta.status_code == 200
    assert respuesta.headers["x-total-count"] == "3"
    assert _ids(respuesta.json()) == [ordenes[1].orden_id, ordenes[2].orden_id]


@pytest.mark.parametrize(
    "params",
    [{"limite": 0}, {"limite": 101}, {"desde": -1}],
)
def test_get_ordenes_rechaza_paginacion_invalida(
    api_ordenes: TestClient,
    params: dict[str, int],
):
    respuesta = api_ordenes.get(
        "/ordenes",
        params=params,
        headers=_headers_para(99, NombreRol.ADMINISTRADOR),
    )

    assert respuesta.status_code == 422


def test_historial_orden_pagina_con_total(
    api_ordenes: TestClient,
    db_ordenes: Session,
):
    orden = _crear_orden(db_ordenes, usuario_cliente=10)
    base = datetime.now(timezone.utc)
    entradas = [
        HistorialEstado(
            orden_id=orden.orden_id,
            estado_anterior=anterior,
            estado_nuevo=nuevo,
            actor_usuario_id=99,
            origen="usuario",
            fecha_hora=base + timedelta(seconds=indice),
        )
        for indice, (anterior, nuevo) in enumerate(
            [
                (None, RECIBIDO),
                (RECIBIDO, ESPERANDO_DIAGNOSTICO),
                (ESPERANDO_DIAGNOSTICO, EN_REPARACION),
            ]
        )
    ]
    db_ordenes.add_all(entradas)
    db_ordenes.commit()

    respuesta = api_ordenes.get(
        f"/ordenes/{orden.orden_id}/historial",
        params={"limite": 2, "desde": 1},
        headers=_headers_para(99, NombreRol.ADMINISTRADOR),
    )

    assert respuesta.status_code == 200
    assert respuesta.headers["x-total-count"] == "3"
    assert [fila["historial_id"] for fila in respuesta.json()] == [
        entradas[1].historial_id,
        entradas[2].historial_id,
    ]


def test_bitacora_pagina_con_total(
    api_ordenes: TestClient,
    db_ordenes: Session,
):
    orden = _crear_orden(db_ordenes, usuario_cliente=10)
    base = datetime.now(timezone.utc)
    entradas = [
        BitacoraOrden(
            orden_id=orden.orden_id,
            autor_usuario_id=99,
            tipo="observacion",
            descripcion=f"Entrada {indice}",
            creado_en=base + timedelta(seconds=indice),
        )
        for indice in range(3)
    ]
    db_ordenes.add_all(entradas)
    db_ordenes.commit()

    respuesta = api_ordenes.get(
        f"/ordenes/{orden.orden_id}/bitacora",
        params={"limite": 2, "desde": 1},
        headers=_headers_para(99, NombreRol.ADMINISTRADOR),
    )

    assert respuesta.status_code == 200
    assert respuesta.headers["x-total-count"] == "3"
    assert [fila["bitacora_id"] for fila in respuesta.json()] == [
        entradas[1].bitacora_id,
        entradas[2].bitacora_id,
    ]


@pytest.mark.parametrize(
    "sufijo",
    ["historial", "bitacora"],
)
def test_historial_y_bitacora_rechazan_paginacion_invalida(
    api_ordenes: TestClient,
    db_ordenes: Session,
    sufijo: str,
):
    orden = _crear_orden(db_ordenes, usuario_cliente=10)
    headers = _headers_para(99, NombreRol.ADMINISTRADOR)

    for params in ({"limite": 0}, {"limite": 101}, {"desde": -1}):
        respuesta = api_ordenes.get(
            f"/ordenes/{orden.orden_id}/{sufijo}", params=params, headers=headers
        )
        assert respuesta.status_code == 422


def test_cancelaciones_pendientes_pagina_con_total(
    api_ordenes: TestClient,
    db_ordenes: Session,
):
    solicitudes = []
    for cliente in (10, 20, 30):
        orden = _crear_orden(
            db_ordenes,
            usuario_cliente=cliente,
            estado_codigo=ESPERANDO_APROBACION_PRESUPUESTO,
        )
        respuesta = api_ordenes.post(
            f"/ordenes/{orden.orden_id}/cancelacion",
            json={"motivo": f"Cancelación del cliente {cliente}"},
            headers=_headers_para(cliente, NombreRol.CLIENTE),
        )
        assert respuesta.status_code == 201, respuesta.text
        solicitudes.append(respuesta.json()["solicitud_id"])

    pendientes = api_ordenes.get(
        "/ordenes/cancelaciones/pendientes",
        params={"limite": 2, "desde": 1},
        headers=_headers_para(99, NombreRol.ADMINISTRADOR),
    )

    assert pendientes.status_code == 200
    assert pendientes.headers["x-total-count"] == "3"
    assert [item["solicitud_id"] for item in pendientes.json()] == solicitudes[1:]


def test_cancelaciones_pendientes_rechaza_paginacion_invalida(
    api_ordenes: TestClient,
):
    for params in ({"limite": 0}, {"limite": 101}, {"desde": -1}):
        respuesta = api_ordenes.get(
            "/ordenes/cancelaciones/pendientes",
            params=params,
            headers=_headers_para(99, NombreRol.ADMINISTRADOR),
        )
        assert respuesta.status_code == 422


def test_listados_ordenes_desde_fuera_de_rango_devuelven_vacio_y_conservan_el_total(
    api_ordenes: TestClient,
    db_ordenes: Session,
):
    """Los cuatro listados operativos devuelven [] sin perder X-Total-Count."""

    orden = _crear_orden(
        db_ordenes,
        usuario_cliente=10,
        estado_codigo=ESPERANDO_APROBACION_PRESUPUESTO,
    )
    db_ordenes.add_all(
        [
            HistorialEstado(
                orden_id=orden.orden_id,
                estado_anterior=None,
                estado_nuevo=RECIBIDO,
                actor_usuario_id=99,
                origen="usuario",
                fecha_hora=datetime.now(timezone.utc),
            ),
            BitacoraOrden(
                orden_id=orden.orden_id,
                autor_usuario_id=99,
                tipo="observacion",
                descripcion="Entrada de prueba",
                creado_en=datetime.now(timezone.utc),
            ),
        ]
    )
    db_ordenes.commit()
    solicitud = api_ordenes.post(
        f"/ordenes/{orden.orden_id}/cancelacion",
        json={"motivo": "Prueba de lista vacía"},
        headers=_headers_para(10, NombreRol.CLIENTE),
    )
    assert solicitud.status_code == 201, solicitud.text

    headers = _headers_para(99, NombreRol.ADMINISTRADOR)
    rutas = (
        "/ordenes",
        f"/ordenes/{orden.orden_id}/historial",
        f"/ordenes/{orden.orden_id}/bitacora",
        "/ordenes/cancelaciones/pendientes",
    )
    for ruta in rutas:
        total = api_ordenes.get(ruta, headers=headers).headers["x-total-count"]
        respuesta = api_ordenes.get(
            ruta, params={"limite": 2, "desde": 999}, headers=headers
        )

        assert respuesta.status_code == 200, ruta
        assert respuesta.json() == [], ruta
        assert respuesta.headers["x-total-count"] == total, ruta
        assert total != "0", ruta


def test_historial_vehiculo_admin_pagina_y_ordena_de_forma_estable(
    api_ordenes: TestClient,
    db_ordenes: Session,
):
    vehiculo = _crear_vehiculo(db_ordenes, usuario_cliente=10)
    ordenes = []
    for estado in (CANCELADO, CANCELADO, RECIBIDO):
        ingreso = IngresoVehiculo(
            vehiculo_id=vehiculo.vehiculo_id,
            registrado_por_id=99,
        )
        db_ordenes.add(ingreso)
        db_ordenes.flush()
        orden = OrdenTrabajo(
            vehiculo_id=vehiculo.vehiculo_id,
            ingreso_id=ingreso.ingreso_id,
            estado_codigo=estado,
            creado_por_id=99,
        )
        db_ordenes.add(orden)
        db_ordenes.flush()
        ordenes.append(orden)
    db_ordenes.commit()

    primera = api_ordenes.get(
        f"/ordenes/vehiculo/{vehiculo.vehiculo_id}/historial?limit=2",
        headers=_headers_para(99, NombreRol.ADMINISTRADOR),
    )
    segunda = api_ordenes.get(
        f"/ordenes/vehiculo/{vehiculo.vehiculo_id}/historial?limit=2&offset=2",
        headers=_headers_para(99, NombreRol.ADMINISTRADOR),
    )

    assert primera.status_code == segunda.status_code == 200
    assert _ids(primera.json()["items"]) == [
        ordenes[2].orden_id,
        ordenes[1].orden_id,
    ]
    assert primera.json()["total"] == 3
    assert primera.json()["limit"] == 2
    assert primera.json()["offset"] == 0
    assert [item["orden_id"] for item in segunda.json()["items"]] == [
        ordenes[0].orden_id
    ]
    assert segunda.json()["total"] == 3


def test_historial_vehiculo_respeta_propiedad_y_devuelve_vacio_si_no_hay_ordenes(
    api_ordenes: TestClient,
    db_ordenes: Session,
):
    propio = _crear_vehiculo(db_ordenes, usuario_cliente=10)
    ajeno = _crear_vehiculo(db_ordenes, usuario_cliente=20)

    vacio = api_ordenes.get(
        f"/ordenes/vehiculo/{propio.vehiculo_id}/historial",
        headers=_headers_para(10, NombreRol.CLIENTE),
    )
    no_visible = api_ordenes.get(
        f"/ordenes/vehiculo/{ajeno.vehiculo_id}/historial",
        headers=_headers_para(10, NombreRol.CLIENTE),
    )

    assert vacio.status_code == 200
    assert vacio.json() == {"items": [], "total": 0, "limit": 20, "offset": 0}
    assert no_visible.status_code == 404
    assert no_visible.json() == {"detail": "Vehículo no encontrado"}


def test_historial_vehiculo_mecanico_solo_recibe_ordenes_asignadas(
    api_ordenes: TestClient,
    db_ordenes: Session,
):
    vehiculo = _crear_vehiculo(db_ordenes, usuario_cliente=10)
    ingreso = IngresoVehiculo(
        vehiculo_id=vehiculo.vehiculo_id,
        registrado_por_id=99,
    )
    db_ordenes.add(ingreso)
    db_ordenes.flush()
    asignada = OrdenTrabajo(
        vehiculo_id=vehiculo.vehiculo_id,
        ingreso_id=ingreso.ingreso_id,
        estado_codigo=CANCELADO,
        mecanico_actual_id=50,
        creado_por_id=99,
    )
    db_ordenes.add(asignada)
    otro_ingreso = IngresoVehiculo(
        vehiculo_id=vehiculo.vehiculo_id,
        registrado_por_id=99,
    )
    db_ordenes.add(otro_ingreso)
    db_ordenes.flush()
    db_ordenes.add(
        OrdenTrabajo(
            vehiculo_id=vehiculo.vehiculo_id,
            ingreso_id=otro_ingreso.ingreso_id,
            estado_codigo=RECIBIDO,
            mecanico_actual_id=60,
            creado_por_id=99,
        )
    )
    db_ordenes.commit()

    respuesta = api_ordenes.get(
        f"/ordenes/vehiculo/{vehiculo.vehiculo_id}/historial",
        headers=_headers_para(50, NombreRol.MECANICO),
    )

    assert respuesta.status_code == 200
    assert _ids(respuesta.json()["items"]) == [asignada.orden_id]
    assert respuesta.json()["total"] == 1


@pytest.mark.parametrize("query", ["limit=0", "limit=101", "offset=-1"])
def test_historial_vehiculo_rechaza_parametros_paginacion_invalidos(
    api_ordenes: TestClient,
    db_ordenes: Session,
    query: str,
):
    vehiculo = _crear_vehiculo(db_ordenes, usuario_cliente=10)

    respuesta = api_ordenes.get(
        f"/ordenes/vehiculo/{vehiculo.vehiculo_id}/historial?{query}",
        headers=_headers_para(99, NombreRol.ADMINISTRADOR),
    )

    assert respuesta.status_code == 422


def test_get_multirol_une_alcances_sin_duplicados(
    api_ordenes: TestClient,
    db_ordenes: Session,
):
    propia = _crear_orden(db_ordenes, usuario_cliente=10)
    asignada = _crear_orden(db_ordenes, usuario_cliente=20, mecanico_id=10)
    ambos = _crear_orden(db_ordenes, usuario_cliente=10, mecanico_id=10)
    _crear_orden(db_ordenes, usuario_cliente=30, mecanico_id=30)

    respuesta = api_ordenes.get(
        "/ordenes",
        headers=_headers_para(10, NombreRol.CLIENTE, NombreRol.MECANICO),
    )

    assert respuesta.status_code == 200
    ids = _ids(respuesta.json())
    assert ids == [propia.orden_id, asignada.orden_id, ambos.orden_id]
    assert len(ids) == len(set(ids))


def test_get_administrador_multirol_mantiene_acceso_global(
    api_ordenes: TestClient,
    db_ordenes: Session,
):
    ordenes = [
        _crear_orden(db_ordenes, usuario_cliente=10),
        _crear_orden(db_ordenes, usuario_cliente=20),
        _crear_orden(db_ordenes, usuario_cliente=30),
    ]

    respuesta = api_ordenes.get(
        "/ordenes",
        headers=_headers_para(
            10,
            NombreRol.CLIENTE,
            NombreRol.MECANICO,
            NombreRol.ADMINISTRADOR,
        ),
    )

    assert respuesta.status_code == 200
    assert _ids(respuesta.json()) == [orden.orden_id for orden in ordenes]


def test_get_detalle_administrador_accede(
    api_ordenes: TestClient,
    db_ordenes: Session,
):
    orden = _crear_orden(db_ordenes, usuario_cliente=10)

    respuesta = api_ordenes.get(
        f"/ordenes/{orden.orden_id}",
        headers=_headers_para(99, NombreRol.ADMINISTRADOR),
    )

    assert respuesta.status_code == 200
    assert respuesta.json()["orden_id"] == orden.orden_id


def test_get_detalle_cliente_propietario_accede(
    api_ordenes: TestClient,
    db_ordenes: Session,
):
    orden = _crear_orden(db_ordenes, usuario_cliente=10)

    respuesta = api_ordenes.get(
        f"/ordenes/{orden.orden_id}",
        headers=_headers_para(10, NombreRol.CLIENTE),
    )

    assert respuesta.status_code == 200


def test_get_detalle_cliente_ajeno_recibe_404(
    api_ordenes: TestClient,
    db_ordenes: Session,
):
    orden = _crear_orden(db_ordenes, usuario_cliente=20)

    respuesta = api_ordenes.get(
        f"/ordenes/{orden.orden_id}",
        headers=_headers_para(10, NombreRol.CLIENTE),
    )

    assert respuesta.status_code == 404
    assert respuesta.json() == {"detail": "Orden no encontrada"}


def test_get_detalle_mecanico_asignado_accede(
    api_ordenes: TestClient,
    db_ordenes: Session,
):
    orden = _crear_orden(db_ordenes, usuario_cliente=10, mecanico_id=50)

    respuesta = api_ordenes.get(
        f"/ordenes/{orden.orden_id}",
        headers=_headers_para(50, NombreRol.MECANICO),
    )

    assert respuesta.status_code == 200


def test_get_detalle_mecanico_no_asignado_recibe_404(
    api_ordenes: TestClient,
    db_ordenes: Session,
):
    orden = _crear_orden(db_ordenes, usuario_cliente=10, mecanico_id=60)

    respuesta = api_ordenes.get(
        f"/ordenes/{orden.orden_id}",
        headers=_headers_para(50, NombreRol.MECANICO),
    )

    assert respuesta.status_code == 404
    assert respuesta.json() == {"detail": "Orden no encontrada"}


def test_get_detalle_inexistente_devuelve_el_mismo_404(
    api_ordenes: TestClient,
):
    respuesta = api_ordenes.get(
        "/ordenes/999",
        headers=_headers_para(99, NombreRol.ADMINISTRADOR),
    )

    assert respuesta.status_code == 404
    assert respuesta.json() == {"detail": "Orden no encontrada"}


def test_historial_vacio_para_orden_sin_cambios(
    api_ordenes: TestClient,
    db_ordenes: Session,
):
    orden = _crear_orden(db_ordenes, usuario_cliente=10)

    respuesta = api_ordenes.get(
        f"/ordenes/{orden.orden_id}/historial",
        headers=_headers_para(10, NombreRol.CLIENTE),
    )

    assert respuesta.status_code == 200
    assert respuesta.json() == []


def test_historial_devuelve_entradas_en_orden_cronologico(
    api_ordenes: TestClient,
    db_ordenes: Session,
):
    vehiculo = _crear_vehiculo(db_ordenes, usuario_cliente=10)
    admin_headers = _headers_para(99, NombreRol.ADMINISTRADOR)
    creada = api_ordenes.post(
        "/ordenes", json={"vehiculo_id": vehiculo.vehiculo_id}, headers=admin_headers,
    )
    assert creada.status_code == 201
    orden_id = creada.json()["orden_id"]
    headers = _headers_para(50, NombreRol.MECANICO)
    assert (
        api_ordenes.put(
            f"/ordenes/{orden_id}/mecanico",
            json={"mecanico_id": 50},
            headers=admin_headers,
        ).status_code
        == 200
    )
    respuesta = api_ordenes.get(
        f"/ordenes/{orden_id}/historial",
        headers=headers,
    )

    assert respuesta.status_code == 200
    entradas = respuesta.json()
    assert [entrada["estado_nuevo"] for entrada in entradas] == [
        RECIBIDO,
        ESPERANDO_DIAGNOSTICO,
    ]
    assert entradas[0]["estado_anterior"] is None
    assert entradas[0]["actor_usuario_id"] == 99
    assert entradas[0]["origen"] == "usuario"
    assert entradas[0]["fecha_hora"] is not None
    assert [entrada["fecha_hora"] for entrada in entradas] == sorted(
        entrada["fecha_hora"] for entrada in entradas
    )


def test_historial_administrador_y_propietario_acceden_y_mecanico_ajeno_no(
    api_ordenes: TestClient,
    db_ordenes: Session,
):
    orden = _crear_orden(db_ordenes, usuario_cliente=10, mecanico_id=50)

    administrador = api_ordenes.get(
        f"/ordenes/{orden.orden_id}/historial",
        headers=_headers_para(99, NombreRol.ADMINISTRADOR),
    )
    propietario = api_ordenes.get(
        f"/ordenes/{orden.orden_id}/historial",
        headers=_headers_para(10, NombreRol.CLIENTE),
    )
    ajeno = api_ordenes.get(
        f"/ordenes/{orden.orden_id}/historial",
        headers=_headers_para(60, NombreRol.MECANICO),
    )

    assert administrador.status_code == 200
    assert propietario.status_code == 200
    assert ajeno.status_code == 404
    assert ajeno.json() == {"detail": "Orden no encontrada"}


def test_historial_orden_inexistente_devuelve_404(api_ordenes: TestClient):
    respuesta = api_ordenes.get(
        "/ordenes/999/historial",
        headers=_headers_para(99, NombreRol.ADMINISTRADOR),
    )

    assert respuesta.status_code == 404
    assert respuesta.json() == {"detail": "Orden no encontrada"}


def test_historial_sin_token_devuelve_401(
    api_ordenes: TestClient,
    db_ordenes: Session,
):
    orden = _crear_orden(db_ordenes, usuario_cliente=10)

    respuesta = api_ordenes.get(f"/ordenes/{orden.orden_id}/historial")

    assert respuesta.status_code == 401
    assert respuesta.headers["www-authenticate"] == "Bearer"


def test_patch_estado_mecanico_asignado_actualiza_y_registra_historial(
    api_ordenes: TestClient,
    db_ordenes: Session,
):
    orden = _crear_orden(
        db_ordenes, usuario_cliente=10, mecanico_id=50, estado_codigo=EN_REPARACION,
    )

    respuesta = api_ordenes.patch(
        f"/ordenes/{orden.orden_id}/estado",
        json={
            "estado_destino": LISTO,
            "observacion": "  Trabajo autorizado finalizado  ",
        },
        headers=_headers_para(50, NombreRol.MECANICO),
    )

    assert respuesta.status_code == 200
    assert respuesta.json()["estado_codigo"] == LISTO

    orden_actual = db_ordenes.get(OrdenTrabajo, orden.orden_id)
    assert orden_actual.estado_codigo == LISTO
    historial = db_ordenes.scalar(select(HistorialEstado))
    assert historial is not None
    assert historial.estado_anterior == EN_REPARACION
    assert historial.estado_nuevo == LISTO
    assert historial.actor_usuario_id == 50
    assert historial.origen == "usuario"
    assert historial.observacion == "Trabajo autorizado finalizado"
    assert historial.orden_id == orden.orden_id
    assert historial.fecha_hora is not None


@pytest.mark.parametrize("estado_actual,destino,motivo", [
    (RECIBIDO, ESPERANDO_DIAGNOSTICO, "operación específica"),
    (ESPERANDO_DIAGNOSTICO, ESPERANDO_APROBACION_PRESUPUESTO, "operación específica"),
    (ESPERANDO_APROBACION_PRESUPUESTO, ESPERANDO_REPUESTOS, "operación específica"),
    (ESPERANDO_APROBACION_PRESUPUESTO, EN_REPARACION, "operación específica"),
    (ESPERANDO_REPUESTOS, EN_REPARACION, "disponibilidad de repuestos"),
])
@pytest.mark.parametrize("usuario,roles", [
    (99, (NombreRol.ADMINISTRADOR,)),
    (50, (NombreRol.MECANICO,)),
    (50, (NombreRol.CLIENTE, NombreRol.MECANICO)),
    (99, (NombreRol.CLIENTE, NombreRol.MECANICO, NombreRol.ADMINISTRADOR)),
])
def test_patch_estado_no_elude_operaciones_especificas_ni_con_varios_roles(
    api_ordenes: TestClient,
    db_ordenes: Session,
    estado_actual: int, destino: int, motivo: str,
    usuario: int, roles: tuple[NombreRol, ...],
):
    orden = _crear_orden(
        db_ordenes, usuario_cliente=10, mecanico_id=50, estado_codigo=estado_actual,
    )

    respuesta = api_ordenes.patch(
        f"/ordenes/{orden.orden_id}/estado",
        json={"estado_destino": destino},
        headers=_headers_para(usuario, *roles),
    )

    # El primer 1→2 debe pasar por PUT /mecanico, que también verifica el cupo
    # del mecánico; PATCH no puede eludir esa precondición.
    assert respuesta.status_code == 409
    assert motivo in respuesta.json()["detail"]
    db_ordenes.refresh(orden)
    assert orden.estado_codigo == estado_actual
    assert db_ordenes.scalar(select(func.count()).select_from(HistorialEstado)) == 0


def test_patch_estado_no_elude_asignacion_inicial_cuando_orden_no_esta_asignada(
    api_ordenes: TestClient,
    db_ordenes: Session,
):
    # Sin mecánico asignado, la transición 1->2 sigue reservada a la operación
    # específica de asignación: ni el administrador puede avanzarla por PATCH.
    orden = _crear_orden(
        db_ordenes, usuario_cliente=10, mecanico_id=None, estado_codigo=RECIBIDO,
    )

    respuesta = api_ordenes.patch(
        f"/ordenes/{orden.orden_id}/estado",
        json={"estado_destino": ESPERANDO_DIAGNOSTICO},
        headers=_headers_para(99, NombreRol.ADMINISTRADOR),
    )

    assert respuesta.status_code == 409
    assert "operación específica" in respuesta.json()["detail"]
    db_ordenes.refresh(orden)
    assert orden.estado_codigo == RECIBIDO
    assert db_ordenes.scalar(select(func.count()).select_from(HistorialEstado)) == 0


def test_servicio_no_permite_aprobacion_directa_sin_decision_verificada(db_ordenes: Session):
    orden = _crear_orden(
        db_ordenes, usuario_cliente=10, estado_codigo=ESPERANDO_APROBACION_PRESUPUESTO,
    )
    with pytest.raises(OrdenTransicionNoPermitidaError):
        cambiar_estado_orden(
            db_ordenes, orden_id=orden.orden_id, estado_destino=EN_REPARACION,
            principal=PrincipalAutenticado(99, frozenset({NombreRol.ADMINISTRADOR})),
        )
    db_ordenes.refresh(orden)
    assert orden.estado_codigo == ESPERANDO_APROBACION_PRESUPUESTO
    assert db_ordenes.scalar(select(func.count()).select_from(HistorialEstado)) == 0


def test_servicio_usuario_sin_roles_no_modifica_estado_ni_historial(db_ordenes: Session):
    orden = _crear_orden(db_ordenes, usuario_cliente=10, estado_codigo=EN_REPARACION)
    with pytest.raises(OrdenEstadoNoAutorizadoError):
        cambiar_estado_orden(
            db_ordenes, orden_id=orden.orden_id, estado_destino=LISTO,
            principal=PrincipalAutenticado(99, frozenset()),
        )
    db_ordenes.refresh(orden)
    assert orden.estado_codigo == EN_REPARACION
    assert db_ordenes.scalar(select(func.count()).select_from(HistorialEstado)) == 0


@pytest.mark.parametrize("datos_observacion", [
    {}, {"observacion": None}, {"observacion": ""}, {"observacion": " \t\n "},
])
def test_cancelacion_sin_motivo_valido_no_modifica_orden_ni_historial(
    api_ordenes: TestClient, db_ordenes: Session, datos_observacion: dict,
):
    orden = _crear_orden(db_ordenes, usuario_cliente=10)
    orden_id = orden.orden_id
    respuesta = api_ordenes.patch(
        f"/ordenes/{orden_id}/estado",
        json={"estado_destino": CANCELADO, **datos_observacion},
        headers=_headers_para(99, NombreRol.ADMINISTRADOR),
    )

    assert respuesta.status_code == 422
    db_ordenes.expire_all()
    assert db_ordenes.get(OrdenTrabajo, orden_id).estado_codigo == RECIBIDO
    assert db_ordenes.scalar(select(func.count()).select_from(HistorialEstado)) == 0


@pytest.mark.parametrize("estado_anterior", [
    RECIBIDO, ESPERANDO_DIAGNOSTICO, ESPERANDO_APROBACION_PRESUPUESTO,
])
@pytest.mark.parametrize("usuario,rol", [
    (99, NombreRol.ADMINISTRADOR),
    (50, NombreRol.MECANICO),
])
def test_cancelacion_generica_se_bloquea_aunque_tenga_motivo(
    api_ordenes: TestClient, db_ordenes: Session, estado_anterior: int,
    usuario: int, rol: NombreRol,
):
    orden = _crear_orden(
        db_ordenes, usuario_cliente=10, mecanico_id=50,
        estado_codigo=estado_anterior,
    )
    orden_id = orden.orden_id
    datos = {"estado_destino": CANCELADO, "observacion": "  Cliente solicita cancelar  "}
    headers = _headers_para(usuario, rol)
    respuesta = api_ordenes.patch(f"/ordenes/{orden_id}/estado", json=datos, headers=headers)

    assert respuesta.status_code == 409
    assert "flujo de negocio específico" in respuesta.json()["detail"] or (
        "operación específica" in respuesta.json()["detail"]
    )
    db_ordenes.expire_all()
    assert db_ordenes.get(OrdenTrabajo, orden_id).estado_codigo == estado_anterior
    assert db_ordenes.scalar(select(func.count()).select_from(HistorialEstado)) == 0


def test_cancelacion_requiere_solicitud_y_confirmacion_administrativa(
    api_ordenes: TestClient, db_ordenes: Session,
):
    orden = _crear_orden(
        db_ordenes, usuario_cliente=10, estado_codigo=ESPERANDO_APROBACION_PRESUPUESTO,
    )
    orden_id = orden.orden_id
    motivo = "El cliente no continuará con el servicio"
    solicitud = api_ordenes.post(
        f"/ordenes/{orden_id}/cancelacion", json={"motivo": motivo},
        headers=_headers_para(10, NombreRol.CLIENTE),
    )
    assert solicitud.status_code == 201, solicitud.text
    assert solicitud.json()["estado"] == "pendiente"
    assert solicitud.json()["cliente_usuario_id"] == 10
    db_ordenes.expire_all()
    assert db_ordenes.get(OrdenTrabajo, orden_id).estado_codigo == ESPERANDO_APROBACION_PRESUPUESTO
    assert db_ordenes.scalar(select(func.count()).select_from(HistorialEstado)) == 0

    repetida = api_ordenes.post(
        f"/ordenes/{orden_id}/cancelacion", json={"motivo": motivo},
        headers=_headers_para(10, NombreRol.CLIENTE),
    )
    assert repetida.status_code == 200
    assert repetida.json()["solicitud_id"] == solicitud.json()["solicitud_id"]

    pendientes = api_ordenes.get(
        "/ordenes/cancelaciones/pendientes", headers=_headers_para(99, NombreRol.ADMINISTRADOR),
    )
    assert pendientes.status_code == 200
    assert [item["solicitud_id"] for item in pendientes.json()] == [solicitud.json()["solicitud_id"]]

    confirmada = api_ordenes.post(
        f"/ordenes/{orden_id}/cancelacion/confirmacion",
        headers=_headers_para(99, NombreRol.ADMINISTRADOR),
    )
    assert confirmada.status_code == 200, confirmada.text
    assert confirmada.json()["estado_codigo"] == CANCELADO
    db_ordenes.expire_all()
    registro = db_ordenes.scalar(select(SolicitudCancelacion))
    historial = db_ordenes.scalar(select(HistorialEstado))
    assert registro.estado == "confirmada" and registro.administrador_id == 99
    assert registro.confirmada_en is not None
    assert historial.actor_usuario_id == 99
    assert historial.observacion == motivo

    # Si se pierde la respuesta de confirmación, repetirla no duplica historial.
    retry = api_ordenes.post(
        f"/ordenes/{orden_id}/cancelacion/confirmacion",
        headers=_headers_para(99, NombreRol.ADMINISTRADOR),
    )
    assert retry.status_code == 200
    assert db_ordenes.scalar(select(func.count()).select_from(HistorialEstado)) == 1


def test_cancelacion_vuelve_a_verificar_que_no_haya_aprobacion(
    api_ordenes: TestClient, db_ordenes: Session,
):
    orden = _crear_orden(
        db_ordenes, usuario_cliente=10,
        estado_codigo=ESPERANDO_APROBACION_PRESUPUESTO,
    )
    solicitud = api_ordenes.post(
        f"/ordenes/{orden.orden_id}/cancelacion",
        json={"motivo": "No continuar"},
        headers=_headers_para(10, NombreRol.CLIENTE),
    )
    assert solicitud.status_code == 201
    api_ordenes.verificador_aprobacion.aprobacion_registrada = True
    respuesta = api_ordenes.post(
        f"/ordenes/{orden.orden_id}/cancelacion/confirmacion",
        headers=_headers_para(99, NombreRol.ADMINISTRADOR),
    )
    assert respuesta.status_code == 409
    assert "aprobación inicial" in respuesta.json()["detail"]
    db_ordenes.expire_all()
    assert db_ordenes.get(OrdenTrabajo, orden.orden_id).estado_codigo == ESPERANDO_APROBACION_PRESUPUESTO
    assert db_ordenes.scalar(select(func.count()).select_from(HistorialEstado)) == 0
    assert db_ordenes.scalar(select(SolicitudCancelacion)).estado == "pendiente"


def test_solicitar_cancelacion_devuelve_503_si_ms3_no_se_puede_verificar(
    api_ordenes: TestClient, db_ordenes: Session,
):
    orden = _crear_orden(db_ordenes, usuario_cliente=10)
    api_ordenes.verificador_aprobacion.error = True
    respuesta = api_ordenes.post(
        f"/ordenes/{orden.orden_id}/cancelacion",
        json={"motivo": "No continuar"},
        headers=_headers_para(10, NombreRol.CLIENTE),
    )
    assert respuesta.status_code == 503
    assert db_ordenes.scalar(select(func.count()).select_from(SolicitudCancelacion)) == 0


@pytest.mark.parametrize("usuario,roles", [
    (99, (NombreRol.ADMINISTRADOR,)),
    (50, (NombreRol.ADMINISTRADOR,)),
    (60, (NombreRol.MECANICO,)),
])
def test_solo_mecanico_asignado_puede_finalizar_trabajo(
    api_ordenes: TestClient, db_ordenes: Session,
    usuario: int, roles: tuple[NombreRol, ...],
):
    orden = _crear_orden(
        db_ordenes, usuario_cliente=10, mecanico_id=50, estado_codigo=EN_REPARACION,
    )
    respuesta = api_ordenes.patch(
        f"/ordenes/{orden.orden_id}/estado",
        json={"estado_destino": LISTO},
        headers=_headers_para(usuario, *roles),
    )

    assert respuesta.status_code == 403
    db_ordenes.expire_all()
    assert db_ordenes.get(OrdenTrabajo, orden.orden_id).estado_codigo == EN_REPARACION
    assert db_ordenes.scalar(select(func.count()).select_from(HistorialEstado)) == 0


def test_patch_no_entrega_sin_operacion_ni_registro_de_entrega(
    api_ordenes: TestClient, db_ordenes: Session,
):
    orden = _crear_orden(
        db_ordenes, usuario_cliente=10, mecanico_id=50, estado_codigo=LISTO,
    )
    orden_id = orden.orden_id
    respuesta = api_ordenes.patch(
        f"/ordenes/{orden_id}/estado",
        json={"estado_destino": ENTREGADO},
        headers=_headers_para(99, NombreRol.ADMINISTRADOR),
    )

    assert respuesta.status_code == 409
    db_ordenes.expire_all()
    orden_actual = db_ordenes.get(OrdenTrabajo, orden_id)
    assert orden_actual.estado_codigo == LISTO
    assert orden_actual.entregado_en is None
    assert orden_actual.entregado_por_id is None
    assert db_ordenes.scalar(select(func.count()).select_from(HistorialEstado)) == 0


def test_cambio_de_estado_y_evento_outbox_se_guardan_en_la_misma_transaccion(
    db_ordenes: Session,
):
    orden = _crear_orden(
        db_ordenes,
        usuario_cliente=10,
        mecanico_id=50,
        estado_codigo=ESPERANDO_REPUESTOS,
    )

    historial = registrar_historial_estado(
        db_ordenes,
        orden_id=orden.orden_id,
        estado_anterior=ESPERANDO_REPUESTOS,
        estado_nuevo=EN_REPARACION,
        actor_usuario_id=99,
        origen="usuario",
    )
    db_ordenes.flush()

    evento = db_ordenes.scalar(select(EventoOutbox))
    assert evento is not None
    assert evento.tipo == "orden.estado_cambiado"
    assert evento.payload["evento_id"] == str(evento.evento_id)
    assert evento.payload["orden_id"] == orden.orden_id
    assert evento.payload["vehiculo_id"] == orden.vehiculo_id
    assert evento.payload["cliente_usuario_id"] == 10
    assert evento.payload["estado_anterior"] == ESPERANDO_REPUESTOS
    assert evento.payload["estado_nuevo"] == EN_REPARACION
    assert db_ordenes.get(HistorialEstado, historial.historial_id) is not None

    db_ordenes.rollback()

    assert db_ordenes.scalar(select(func.count()).select_from(EventoOutbox)) == 0
    assert db_ordenes.scalar(select(func.count()).select_from(HistorialEstado)) == 0


def test_admin_registra_entrega_desde_listo_con_historial_atomico(
    api_ordenes: TestClient, db_ordenes: Session,
):
    orden = _crear_orden(
        db_ordenes, usuario_cliente=10, mecanico_id=50, estado_codigo=LISTO,
    )

    respuesta = api_ordenes.post(
        f"/ordenes/{orden.orden_id}/entrega",
        headers=_headers_para(99, NombreRol.ADMINISTRADOR),
    )

    assert respuesta.status_code == 200
    datos = respuesta.json()
    assert datos["orden_id"] == orden.orden_id
    assert datos["estado_codigo"] == ENTREGADO
    assert datos["entregado_por_id"] == 99
    assert datos["entregado_en"]
    db_ordenes.expire_all()
    actual = db_ordenes.get(OrdenTrabajo, orden.orden_id)
    historial = list(db_ordenes.scalars(select(HistorialEstado)))
    assert actual.estado_codigo == ENTREGADO
    assert actual.entregado_por_id == 99
    assert actual.entregado_en is not None
    assert len(historial) == 1
    assert historial[0].historial_id == datos["historial_id"]
    assert (historial[0].estado_anterior, historial[0].estado_nuevo) == (LISTO, ENTREGADO)
    assert historial[0].actor_usuario_id == 99
    assert historial[0].origen == "usuario"


def test_entrega_requiere_administrador_y_no_modifica_la_orden_si_no_autoriza(
    api_ordenes: TestClient, db_ordenes: Session,
):
    orden = _crear_orden(
        db_ordenes, usuario_cliente=10, mecanico_id=50, estado_codigo=LISTO,
    )

    respuesta = api_ordenes.post(
        f"/ordenes/{orden.orden_id}/entrega",
        headers=_headers_para(50, NombreRol.MECANICO),
    )

    assert respuesta.status_code == 403
    db_ordenes.expire_all()
    actual = db_ordenes.get(OrdenTrabajo, orden.orden_id)
    assert actual.estado_codigo == LISTO
    assert actual.entregado_en is None
    assert actual.entregado_por_id is None
    assert db_ordenes.scalar(select(func.count()).select_from(HistorialEstado)) == 0


def test_entrega_solo_desde_listo_y_rechazo_no_escribe_historial(
    api_ordenes: TestClient, db_ordenes: Session,
):
    orden = _crear_orden(
        db_ordenes, usuario_cliente=10, mecanico_id=50, estado_codigo=EN_REPARACION,
    )

    respuesta = api_ordenes.post(
        f"/ordenes/{orden.orden_id}/entrega",
        headers=_headers_para(99, NombreRol.ADMINISTRADOR),
    )

    assert respuesta.status_code == 409
    db_ordenes.expire_all()
    actual = db_ordenes.get(OrdenTrabajo, orden.orden_id)
    assert actual.estado_codigo == EN_REPARACION
    assert actual.entregado_en is None
    assert actual.entregado_por_id is None
    assert db_ordenes.scalar(select(func.count()).select_from(HistorialEstado)) == 0


def test_repetir_entrega_devuelve_registro_original_sin_duplicar_historial(
    api_ordenes: TestClient, db_ordenes: Session,
):
    orden = _crear_orden(
        db_ordenes, usuario_cliente=10, mecanico_id=50, estado_codigo=LISTO,
    )
    headers = _headers_para(99, NombreRol.ADMINISTRADOR)

    primera = api_ordenes.post(f"/ordenes/{orden.orden_id}/entrega", headers=headers)
    segunda = api_ordenes.post(f"/ordenes/{orden.orden_id}/entrega", headers=headers)

    assert primera.status_code == segunda.status_code == 200
    assert segunda.json() == primera.json()
    assert db_ordenes.scalar(select(func.count()).select_from(HistorialEstado)) == 1


def test_finalizacion_y_entrega_conservan_actores_historial_y_eventos(
    api_ordenes: TestClient, db_ordenes: Session,
):
    orden = _crear_orden(
        db_ordenes, usuario_cliente=10, mecanico_id=50, estado_codigo=EN_REPARACION,
    )
    orden_id = orden.orden_id

    finalizacion = api_ordenes.patch(
        f"/ordenes/{orden_id}/estado",
        json={"estado_destino": LISTO, "observacion": "Trabajo autorizado terminado"},
        headers=_headers_para(50, NombreRol.MECANICO),
    )
    entrega = api_ordenes.post(
        f"/ordenes/{orden_id}/entrega",
        headers=_headers_para(99, NombreRol.ADMINISTRADOR),
    )
    consulta = api_ordenes.get(
        f"/ordenes/{orden_id}/historial",
        headers=_headers_para(10, NombreRol.CLIENTE),
    )

    assert finalizacion.status_code == entrega.status_code == consulta.status_code == 200
    assert finalizacion.json()["estado_codigo"] == LISTO
    assert entrega.json()["estado_codigo"] == ENTREGADO
    assert entrega.json()["entregado_por_id"] == 99
    cambios = consulta.json()
    assert [
        (c["estado_anterior"], c["estado_nuevo"], c["actor_usuario_id"], c["origen"])
        for c in cambios
    ] == [
        (EN_REPARACION, LISTO, 50, "usuario"),
        (LISTO, ENTREGADO, 99, "usuario"),
    ]
    assert cambios[-1]["historial_id"] == entrega.json()["historial_id"]
    assert all(c["fecha_hora"] for c in cambios)
    eventos = db_ordenes.scalars(
        select(EventoOutbox).order_by(EventoOutbox.outbox_id)
    ).all()
    assert [
        (e.payload["estado_anterior"], e.payload["estado_nuevo"])
        for e in eventos
    ] == [(EN_REPARACION, LISTO), (LISTO, ENTREGADO)]
    assert all(e.payload["cliente_usuario_id"] == 10 for e in eventos)
    db_ordenes.expire_all()
    persistida = db_ordenes.get(OrdenTrabajo, orden_id)
    assert persistida.estado_codigo == ENTREGADO
    assert persistida.entregado_por_id == 99
    assert persistida.entregado_en is not None


def test_fallo_al_confirmar_entrega_revierte_estado_fechas_historial_y_outbox(
    api_ordenes: TestClient, db_ordenes: Session, monkeypatch: pytest.MonkeyPatch,
):
    orden = _crear_orden(
        db_ordenes, usuario_cliente=10, mecanico_id=50, estado_codigo=LISTO,
    )
    orden_id = orden.orden_id

    def fallar_commit() -> None:
        raise SQLAlchemyError("Fallo de persistencia después de escribir la entrega")

    monkeypatch.setattr(db_ordenes, "commit", fallar_commit)
    respuesta = api_ordenes.post(
        f"/ordenes/{orden_id}/entrega",
        headers=_headers_para(99, NombreRol.ADMINISTRADOR),
    )

    assert respuesta.status_code == 500
    db_ordenes.expire_all()
    persistida = db_ordenes.get(OrdenTrabajo, orden_id)
    assert persistida.estado_codigo == LISTO
    assert persistida.entregado_en is None
    assert persistida.entregado_por_id is None
    assert db_ordenes.scalar(select(func.count()).select_from(HistorialEstado)) == 0
    assert db_ordenes.scalar(select(func.count()).select_from(EventoOutbox)) == 0


@pytest.mark.parametrize("observacion", [None, "", " \t\n "])
def test_service_cancelacion_invalida_hace_rollback_sin_depender_del_schema(
    db_ordenes: Session, observacion: str | None,
):
    orden = _crear_orden(db_ordenes, usuario_cliente=10)
    orden_id = orden.orden_id
    principal = PrincipalAutenticado(99, frozenset({NombreRol.ADMINISTRADOR}))
    with pytest.raises(OrdenObservacionInvalidaError):
        cambiar_estado_orden(
            db_ordenes, orden_id=orden_id, estado_destino=CANCELADO,
            principal=principal, observacion=observacion,
        )

    assert db_ordenes.get(OrdenTrabajo, orden_id).estado_codigo == RECIBIDO
    assert db_ordenes.scalar(select(func.count()).select_from(HistorialEstado)) == 0


def test_historial_cancelacion_del_sistema_tambien_exige_motivo(db_ordenes: Session):
    orden = _crear_orden(db_ordenes, usuario_cliente=10)
    with pytest.raises(OrdenObservacionInvalidaError):
        registrar_historial_estado(
            db_ordenes, orden_id=orden.orden_id, estado_anterior=RECIBIDO,
            estado_nuevo=CANCELADO, actor_usuario_id=None, origen="sistema",
        )
    assert db_ordenes.scalar(select(func.count()).select_from(HistorialEstado)) == 0


def test_motivo_valido_no_habilita_cancelacion_desde_estado_no_permitido(
    api_ordenes: TestClient, db_ordenes: Session,
):
    orden = _crear_orden(db_ordenes, usuario_cliente=10, estado_codigo=EN_REPARACION)
    respuesta = api_ordenes.patch(
        f"/ordenes/{orden.orden_id}/estado",
        json={"estado_destino": CANCELADO, "observacion": "Cliente solicita cancelar"},
        headers=_headers_para(99, NombreRol.ADMINISTRADOR),
    )
    assert respuesta.status_code == 409
    assert db_ordenes.get(OrdenTrabajo, orden.orden_id).estado_codigo == EN_REPARACION
    assert db_ordenes.scalar(select(func.count()).select_from(HistorialEstado)) == 0


def test_post_entrega_administrador_registra_fecha_usuario_e_historial(
    api_ordenes: TestClient, db_ordenes: Session,
):
    orden = _crear_orden(
        db_ordenes, usuario_cliente=10, mecanico_id=50, estado_codigo=LISTO,
    )
    orden_id = orden.orden_id

    respuesta = api_ordenes.post(
        f"/ordenes/{orden_id}/entrega",
        json={"observacion": "  Entregado al cliente  "},
        headers=_headers_para(99, NombreRol.ADMINISTRADOR),
    )

    assert respuesta.status_code == 200
    datos = respuesta.json()
    assert datos["estado_codigo"] == ENTREGADO

    orden = db_ordenes.get(OrdenTrabajo, orden_id)
    db_ordenes.refresh(orden)
    assert orden.estado_codigo == ENTREGADO
    assert orden.entregado_en is not None
    assert orden.entregado_por_id == 99
    historial = db_ordenes.scalar(select(HistorialEstado))
    assert historial.estado_anterior == LISTO
    assert historial.estado_nuevo == ENTREGADO
    assert historial.actor_usuario_id == 99
    assert historial.origen == "usuario"
    assert historial.observacion == "Entregado al cliente"


def test_post_entrega_sin_observacion_es_valida(api_ordenes: TestClient, db_ordenes: Session):
    orden = _crear_orden(
        db_ordenes, usuario_cliente=10, mecanico_id=50, estado_codigo=LISTO,
    )
    respuesta = api_ordenes.post(
        f"/ordenes/{orden.orden_id}/entrega",
        json={},
        headers=_headers_para(99, NombreRol.ADMINISTRADOR),
    )
    assert respuesta.status_code == 200
    assert db_ordenes.get(OrdenTrabajo, orden.orden_id).estado_codigo == ENTREGADO


@pytest.mark.parametrize("usuario,roles", [
    (50, (NombreRol.MECANICO,)),
    (10, (NombreRol.CLIENTE,)),
    (99, (NombreRol.CLIENTE, NombreRol.MECANICO)),
])
def test_post_entrega_no_administrador_recibe_403(
    api_ordenes: TestClient, db_ordenes: Session,
    usuario: int, roles: tuple[NombreRol, ...],
):
    orden = _crear_orden(
        db_ordenes, usuario_cliente=10, mecanico_id=50, estado_codigo=LISTO,
    )
    respuesta = api_ordenes.post(
        f"/ordenes/{orden.orden_id}/entrega",
        json={},
        headers=_headers_para(usuario, *roles),
    )
    assert respuesta.status_code == 403
    assert db_ordenes.get(OrdenTrabajo, orden.orden_id).estado_codigo == LISTO
    assert db_ordenes.scalar(select(func.count()).select_from(HistorialEstado)) == 0


@pytest.mark.parametrize("estado_actual", [RECIBIDO, EN_REPARACION, CANCELADO])
def test_post_entrega_desde_estado_no_listo_devuelve_409(
    api_ordenes: TestClient, db_ordenes: Session, estado_actual: int,
):
    orden = _crear_orden(
        db_ordenes, usuario_cliente=10, mecanico_id=50, estado_codigo=estado_actual,
    )
    respuesta = api_ordenes.post(
        f"/ordenes/{orden.orden_id}/entrega",
        json={},
        headers=_headers_para(99, NombreRol.ADMINISTRADOR),
    )
    assert respuesta.status_code == 409
    assert db_ordenes.get(OrdenTrabajo, orden.orden_id).estado_codigo == estado_actual
    assert db_ordenes.scalar(select(func.count()).select_from(HistorialEstado)) == 0


def test_post_entrega_terminal_sin_auditoria_informa_inconsistencia(
    api_ordenes: TestClient, db_ordenes: Session,
):
    orden = _crear_orden(db_ordenes, usuario_cliente=10, estado_codigo=ENTREGADO)
    respuesta = api_ordenes.post(
        f"/ordenes/{orden.orden_id}/entrega",
        json={},
        headers=_headers_para(99, NombreRol.ADMINISTRADOR),
    )
    assert respuesta.status_code == 500
    assert respuesta.json()["detail"] == "La orden no conserva un registro de entrega completo"
    db_ordenes.refresh(orden)
    assert orden.estado_codigo == ENTREGADO
    assert orden.entregado_en is None
    assert db_ordenes.scalar(select(func.count()).select_from(HistorialEstado)) == 0


def test_post_entrega_orden_inexistente_devuelve_404(api_ordenes: TestClient):
    respuesta = api_ordenes.post(
        "/ordenes/999/entrega",
        json={},
        headers=_headers_para(99, NombreRol.ADMINISTRADOR),
    )
    assert respuesta.status_code == 404
    assert respuesta.json() == {"detail": "Orden no encontrada"}


def test_post_entrega_sin_token_devuelve_401(api_ordenes: TestClient):
    respuesta = api_ordenes.post("/ordenes/1/entrega", json={})
    assert respuesta.status_code == 401
    assert respuesta.headers["www-authenticate"] == "Bearer"


@pytest.mark.parametrize("observacion", ["", " ", "\t\n"])
def test_post_entrega_observacion_vacia_devuelve_422(
    api_ordenes: TestClient, observacion: str,
):
    respuesta = api_ordenes.post(
        "/ordenes/1/entrega",
        json={"observacion": observacion},
        headers=_headers_para(99, NombreRol.ADMINISTRADOR),
    )
    assert respuesta.status_code == 422


def test_patch_estado_entrega_6_a_7_reservado_a_operacion_especifica(
    api_ordenes: TestClient, db_ordenes: Session,
):
    orden = _crear_orden(
        db_ordenes, usuario_cliente=10, mecanico_id=50, estado_codigo=LISTO,
    )
    respuesta = api_ordenes.patch(
        f"/ordenes/{orden.orden_id}/estado",
        json={"estado_destino": ENTREGADO},
        headers=_headers_para(99, NombreRol.ADMINISTRADOR),
    )
    assert respuesta.status_code == 409
    assert "operación específica" in respuesta.json()["detail"]
    assert db_ordenes.get(OrdenTrabajo, orden.orden_id).estado_codigo == LISTO
    assert db_ordenes.scalar(select(func.count()).select_from(HistorialEstado)) == 0


def test_post_entrega_fallo_persistencia_revierte(
    api_ordenes: TestClient, db_ordenes: Session, monkeypatch: pytest.MonkeyPatch,
):
    orden = _crear_orden(
        db_ordenes, usuario_cliente=10, mecanico_id=50, estado_codigo=LISTO,
    )

    def fallar_commit() -> None:
        raise SQLAlchemyError("commit fallido")

    monkeypatch.setattr(db_ordenes, "commit", fallar_commit)
    respuesta = api_ordenes.post(
        f"/ordenes/{orden.orden_id}/entrega",
        json={},
        headers=_headers_para(99, NombreRol.ADMINISTRADOR),
    )
    assert respuesta.status_code == 500
    assert db_ordenes.get(OrdenTrabajo, orden.orden_id).estado_codigo == LISTO
    assert db_ordenes.scalar(select(func.count()).select_from(HistorialEstado)) == 0


@pytest.mark.parametrize("estado_actual", [
    RECIBIDO, ESPERANDO_DIAGNOSTICO, ESPERANDO_APROBACION_PRESUPUESTO,
])
def test_post_cancelacion_cliente_propietario_cancela(
    api_ordenes: TestClient, db_ordenes: Session, estado_actual: int,
):
    orden = _crear_orden(
        db_ordenes, usuario_cliente=10, estado_codigo=estado_actual,
    )
    orden_id = orden.orden_id
    respuesta = api_ordenes.post(
        f"/ordenes/{orden_id}/cancelacion",
        json={"motivo": "  Ya no deseo el servicio  "},
        headers=_headers_para(10, NombreRol.CLIENTE),
    )
    assert respuesta.status_code == 201
    assert respuesta.json()["estado"] == "pendiente"
    assert respuesta.json()["estado_al_solicitar"] == estado_actual
    assert db_ordenes.get(OrdenTrabajo, orden_id).estado_codigo == estado_actual
    assert db_ordenes.scalar(select(func.count()).select_from(HistorialEstado)) == 0
    solicitud = db_ordenes.scalar(select(SolicitudCancelacion))
    assert solicitud.cliente_usuario_id == 10
    assert solicitud.motivo == "Ya no deseo el servicio"

    repetida = api_ordenes.post(
        f"/ordenes/{orden_id}/cancelacion",
        json={"motivo": "Otra vez"},
        headers=_headers_para(10, NombreRol.CLIENTE),
    )
    assert repetida.status_code == 409
    assert db_ordenes.scalar(select(func.count()).select_from(HistorialEstado)) == 0


def test_post_cancelacion_cliente_ajeno_devuelve_404(
    api_ordenes: TestClient, db_ordenes: Session,
):
    orden = _crear_orden(db_ordenes, usuario_cliente=10)
    respuesta = api_ordenes.post(
        f"/ordenes/{orden.orden_id}/cancelacion",
        json={"motivo": "No es mi orden"},
        headers=_headers_para(20, NombreRol.CLIENTE),
    )
    assert respuesta.status_code == 404
    assert db_ordenes.get(OrdenTrabajo, orden.orden_id).estado_codigo == RECIBIDO
    assert db_ordenes.scalar(select(func.count()).select_from(HistorialEstado)) == 0


def test_post_cancelacion_persona_no_cliente_recibe_403(
    api_ordenes: TestClient, db_ordenes: Session,
):
    orden = _crear_orden(db_ordenes, usuario_cliente=10)
    for usuario, roles in ((99, (NombreRol.ADMINISTRADOR,)), (50, (NombreRol.MECANICO,))):
        respuesta = api_ordenes.post(
            f"/ordenes/{orden.orden_id}/cancelacion",
            json={"motivo": "Intento"},
            headers=_headers_para(usuario, *roles),
        )
        assert respuesta.status_code == 403
    assert db_ordenes.get(OrdenTrabajo, orden.orden_id).estado_codigo == RECIBIDO
    assert db_ordenes.scalar(select(func.count()).select_from(HistorialEstado)) == 0


def test_post_cancelacion_cliente_multirrol_propietario_cancela(
    api_ordenes: TestClient, db_ordenes: Session,
):
    orden = _crear_orden(db_ordenes, usuario_cliente=10, mecanico_id=60)
    respuesta = api_ordenes.post(
        f"/ordenes/{orden.orden_id}/cancelacion",
        json={"motivo": "Cambié de opinión"},
        headers=_headers_para(10, NombreRol.CLIENTE, NombreRol.MECANICO),
    )
    assert respuesta.status_code == 201
    assert db_ordenes.get(OrdenTrabajo, orden.orden_id).estado_codigo == RECIBIDO
    assert db_ordenes.scalar(select(SolicitudCancelacion)).cliente_usuario_id == 10


@pytest.mark.parametrize("motivo", ["", " ", "\t\n"])
def test_post_cancelacion_motivo_vacio_devuelve_422(
    api_ordenes: TestClient, db_ordenes: Session, motivo: str,
):
    orden = _crear_orden(db_ordenes, usuario_cliente=10)
    respuesta = api_ordenes.post(
        f"/ordenes/{orden.orden_id}/cancelacion",
        json={"motivo": motivo},
        headers=_headers_para(10, NombreRol.CLIENTE),
    )
    assert respuesta.status_code == 422
    assert db_ordenes.get(OrdenTrabajo, orden.orden_id).estado_codigo == RECIBIDO
    assert db_ordenes.scalar(select(func.count()).select_from(HistorialEstado)) == 0


def test_post_cancelacion_motivo_ausente_devuelve_422(
    api_ordenes: TestClient, db_ordenes: Session,
):
    orden = _crear_orden(db_ordenes, usuario_cliente=10)
    respuesta = api_ordenes.post(
        f"/ordenes/{orden.orden_id}/cancelacion",
        json={},
        headers=_headers_para(10, NombreRol.CLIENTE),
    )
    assert respuesta.status_code == 422


def test_post_cancelacion_estado_no_permitido_devuelve_409(
    api_ordenes: TestClient, db_ordenes: Session,
):
    orden = _crear_orden(db_ordenes, usuario_cliente=10, estado_codigo=EN_REPARACION)
    respuesta = api_ordenes.post(
        f"/ordenes/{orden.orden_id}/cancelacion",
        json={"motivo": "Fuera de plazo"},
        headers=_headers_para(10, NombreRol.CLIENTE),
    )
    assert respuesta.status_code == 409
    assert db_ordenes.get(OrdenTrabajo, orden.orden_id).estado_codigo == EN_REPARACION
    assert db_ordenes.scalar(select(func.count()).select_from(HistorialEstado)) == 0


def test_post_cancelacion_orden_inexistente_devuelve_404(api_ordenes: TestClient):
    respuesta = api_ordenes.post(
        "/ordenes/999/cancelacion",
        json={"motivo": "No existe"},
        headers=_headers_para(10, NombreRol.CLIENTE),
    )
    assert respuesta.status_code == 404
    assert respuesta.json() == {"detail": "Orden no encontrada"}


def test_post_cancelacion_sin_token_devuelve_401(api_ordenes: TestClient):
    respuesta = api_ordenes.post("/ordenes/1/cancelacion", json={"motivo": "x"})
    assert respuesta.status_code == 401
    assert respuesta.headers["www-authenticate"] == "Bearer"


def test_post_cancelacion_rechaza_campos_controlados(
    api_ordenes: TestClient, db_ordenes: Session,
):
    orden = _crear_orden(db_ordenes, usuario_cliente=10)
    respuesta = api_ordenes.post(
        f"/ordenes/{orden.orden_id}/cancelacion",
        json={"motivo": "Válido", "estado_codigo": CANCELADO, "actor_usuario_id": 1},
        headers=_headers_para(10, NombreRol.CLIENTE),
    )
    assert respuesta.status_code == 422
    assert db_ordenes.get(OrdenTrabajo, orden.orden_id).estado_codigo == RECIBIDO


def test_patch_estado_mecanico_no_asignado_recibe_403(
    api_ordenes: TestClient,
    db_ordenes: Session,
):
    orden = _crear_orden(db_ordenes, usuario_cliente=10, mecanico_id=60)

    respuesta = api_ordenes.patch(
        f"/ordenes/{orden.orden_id}/estado",
        json={"estado_destino": ESPERANDO_DIAGNOSTICO},
        headers=_headers_para(50, NombreRol.MECANICO),
    )

    assert respuesta.status_code == 403
    assert respuesta.json() == {
        "detail": "No tienes permiso para cambiar el estado de esta orden"
    }
    db_ordenes.refresh(orden)
    assert orden.estado_codigo == RECIBIDO
    assert db_ordenes.scalar(select(func.count()).select_from(HistorialEstado)) == 0


@pytest.mark.parametrize("usuario", [10, 20])
def test_patch_estado_cliente_recibe_403(
    api_ordenes: TestClient,
    db_ordenes: Session,
    usuario: int,
):
    orden = _crear_orden(db_ordenes, usuario_cliente=10)

    respuesta = api_ordenes.patch(
        f"/ordenes/{orden.orden_id}/estado",
        json={"estado_destino": ESPERANDO_DIAGNOSTICO},
        headers=_headers_para(usuario, NombreRol.CLIENTE),
    )

    assert respuesta.status_code == 403
    db_ordenes.refresh(orden)
    assert orden.estado_codigo == RECIBIDO
    assert db_ordenes.scalar(select(func.count()).select_from(HistorialEstado)) == 0


def test_patch_estado_cliente_mecanico_propietario_no_asignado_no_elude_responsabilidad(
    api_ordenes: TestClient,
    db_ordenes: Session,
):
    orden = _crear_orden(db_ordenes, usuario_cliente=10, mecanico_id=60)

    respuesta = api_ordenes.patch(
        f"/ordenes/{orden.orden_id}/estado",
        json={"estado_destino": ESPERANDO_DIAGNOSTICO},
        headers=_headers_para(10, NombreRol.CLIENTE, NombreRol.MECANICO),
    )

    assert respuesta.status_code == 403
    db_ordenes.refresh(orden)
    assert orden.estado_codigo == RECIBIDO
    assert db_ordenes.scalar(select(func.count()).select_from(HistorialEstado)) == 0


def test_patch_estado_destino_desconocido_devuelve_422(
    api_ordenes: TestClient,
    db_ordenes: Session,
):
    orden = _crear_orden(db_ordenes, usuario_cliente=10)

    respuesta = api_ordenes.patch(
        f"/ordenes/{orden.orden_id}/estado",
        json={"estado_destino": 999},
        headers=_headers_para(99, NombreRol.ADMINISTRADOR),
    )

    assert respuesta.status_code == 422
    assert respuesta.json()["detail"] == "Estado de destino desconocido: 999"


def test_patch_estado_transicion_no_permitida_devuelve_409(
    api_ordenes: TestClient,
    db_ordenes: Session,
):
    orden = _crear_orden(db_ordenes, usuario_cliente=10)

    respuesta = api_ordenes.patch(
        f"/ordenes/{orden.orden_id}/estado",
        json={"estado_destino": ESPERANDO_APROBACION_PRESUPUESTO},
        headers=_headers_para(99, NombreRol.ADMINISTRADOR),
    )

    assert respuesta.status_code == 409
    assert db_ordenes.get(OrdenTrabajo, orden.orden_id).estado_codigo == RECIBIDO
    assert db_ordenes.scalar(select(func.count()).select_from(HistorialEstado)) == 0


def test_patch_estado_terminal_rechaza_cualquier_cambio(
    api_ordenes: TestClient,
    db_ordenes: Session,
):
    orden = _crear_orden(db_ordenes, usuario_cliente=10, estado_codigo=ENTREGADO)

    respuesta = api_ordenes.patch(
        f"/ordenes/{orden.orden_id}/estado",
        json={"estado_destino": RECIBIDO},
        headers=_headers_para(99, NombreRol.ADMINISTRADOR),
    )

    assert respuesta.status_code == 409
    assert db_ordenes.get(OrdenTrabajo, orden.orden_id).estado_codigo == ENTREGADO


def test_patch_estado_orden_inexistente_devuelve_404(api_ordenes: TestClient):
    respuesta = api_ordenes.patch(
        "/ordenes/999/estado",
        json={"estado_destino": ESPERANDO_DIAGNOSTICO},
        headers=_headers_para(99, NombreRol.ADMINISTRADOR),
    )

    assert respuesta.status_code == 404
    assert respuesta.json() == {"detail": "Orden no encontrada"}


def test_patch_estado_sin_token_devuelve_401(
    api_ordenes: TestClient,
    db_ordenes: Session,
):
    orden = _crear_orden(db_ordenes, usuario_cliente=10)

    respuesta = api_ordenes.patch(
        f"/ordenes/{orden.orden_id}/estado",
        json={"estado_destino": ESPERANDO_DIAGNOSTICO},
    )

    assert respuesta.status_code == 401
    assert respuesta.headers["www-authenticate"] == "Bearer"


def test_patch_estado_destino_no_positivo_devuelve_422(
    api_ordenes: TestClient,
    db_ordenes: Session,
):
    orden = _crear_orden(db_ordenes, usuario_cliente=10)
    headers = _headers_para(99, NombreRol.ADMINISTRADOR)

    for destino in (0, -1):
        respuesta = api_ordenes.patch(
            f"/ordenes/{orden.orden_id}/estado",
            json={"estado_destino": destino},
            headers=headers,
        )
        assert respuesta.status_code == 422


def test_patch_estado_rechaza_observacion_vacia(api_ordenes: TestClient):
    respuesta = api_ordenes.patch(
        "/ordenes/1/estado",
        json={"estado_destino": 2, "observacion": " "},
        headers=_headers_para(99, NombreRol.ADMINISTRADOR),
    )

    assert respuesta.status_code == 422


def test_patch_estado_rechaza_campos_controlados_por_servidor(
    api_ordenes: TestClient,
    db_ordenes: Session,
):
    orden = _crear_orden(db_ordenes, usuario_cliente=10)

    respuesta = api_ordenes.patch(
        f"/ordenes/{orden.orden_id}/estado",
        json={
            "estado_destino": ESPERANDO_DIAGNOSTICO,
            "orden_id": 999,
            "actor_usuario_id": 1,
        },
        headers=_headers_para(99, NombreRol.ADMINISTRADOR),
    )

    assert respuesta.status_code == 422
    assert db_ordenes.get(OrdenTrabajo, orden.orden_id).estado_codigo == RECIBIDO


def test_patch_estado_fallo_en_persistencia_revierte_estado_e_historial(
    api_ordenes: TestClient,
    db_ordenes: Session,
    monkeypatch: pytest.MonkeyPatch,
):
    orden = _crear_orden(
        db_ordenes, usuario_cliente=10, mecanico_id=50, estado_codigo=EN_REPARACION,
    )

    def fallar_commit() -> None:
        raise SQLAlchemyError("commit fallido")

    monkeypatch.setattr(db_ordenes, "commit", fallar_commit)

    respuesta = api_ordenes.patch(
        f"/ordenes/{orden.orden_id}/estado",
        json={"estado_destino": LISTO},
        headers=_headers_para(50, NombreRol.MECANICO),
    )

    assert respuesta.status_code == 500
    assert db_ordenes.get(OrdenTrabajo, orden.orden_id).estado_codigo == EN_REPARACION
    assert db_ordenes.scalar(select(func.count()).select_from(HistorialEstado)) == 0


def test_historial_completo_campos_cronologia_y_aislamiento(
    api_ordenes: TestClient, db_ordenes: Session, monkeypatch: pytest.MonkeyPatch,
):
    orden = _crear_orden(db_ordenes, usuario_cliente=10)
    otra = _crear_orden(db_ordenes, usuario_cliente=20)
    fecha = datetime(2030, 1, 1, tzinfo=timezone.utc)
    db_ordenes.add_all([
        HistorialEstado(
            historial_id=5, orden_id=orden.orden_id,
            estado_anterior=2, estado_nuevo=3, actor_usuario_id=99,
            origen="usuario", fecha_hora=fecha + timedelta(hours=1),
            observacion="Presupuesto enviado",
        ),
        HistorialEstado(
            historial_id=20, orden_id=orden.orden_id,
            estado_anterior=1, estado_nuevo=2, actor_usuario_id=None,
            origen="sistema", fecha_hora=fecha, observacion=None,
        ),
        HistorialEstado(
            historial_id=10, orden_id=orden.orden_id,
            estado_anterior=None, estado_nuevo=RECIBIDO, actor_usuario_id=99,
            origen="usuario", fecha_hora=fecha, observacion=None,
        ),
        HistorialEstado(
            historial_id=40, orden_id=otra.orden_id,
            estado_anterior=None, estado_nuevo=RECIBIDO, actor_usuario_id=99,
            origen="usuario", fecha_hora=fecha, observacion=None,
        ),
    ])
    db_ordenes.commit()

    def impedir_commit():
        pytest.fail("La consulta no debe hacer commit")

    monkeypatch.setattr(db_ordenes, "commit", impedir_commit)
    respuesta = api_ordenes.get(
        f"/ordenes/{orden.orden_id}/historial",
        headers=_headers_para(99, NombreRol.ADMINISTRADOR),
    )
    assert respuesta.status_code == 200
    registros = respuesta.json()
    assert [r["historial_id"] for r in registros] == [10, 20, 5]
    campos = {
        "historial_id", "orden_id", "estado_anterior", "estado_nuevo",
        "actor_usuario_id", "fecha_hora", "origen", "observacion",
    }
    for registro in registros:
        assert set(registro) == campos
        assert registro["orden_id"] == orden.orden_id
        datetime.fromisoformat(registro["fecha_hora"])
    assert registros[0]["estado_anterior"] is None
    assert registros[0]["estado_nuevo"] == RECIBIDO
    assert registros[0]["actor_usuario_id"] == 99
    assert registros[0]["origen"] == "usuario"
    assert registros[0]["observacion"] is None
    assert registros[1]["actor_usuario_id"] is None
    assert registros[1]["origen"] == "sistema"
    assert registros[1]["observacion"] is None
    assert registros[2]["estado_anterior"] == 2
    assert registros[2]["estado_nuevo"] == 3
    assert registros[2]["observacion"] == "Presupuesto enviado"
    assert db_ordenes.scalar(select(func.count()).select_from(HistorialEstado)) == 4
    assert not db_ordenes.new and not db_ordenes.dirty and not db_ordenes.deleted



def test_historial_incluye_creacion_y_primera_asignacion(
    api_ordenes: TestClient, db_ordenes: Session,
):
    vehiculo = _crear_vehiculo(db_ordenes, usuario_cliente=10)
    headers = _headers_para(99, NombreRol.ADMINISTRADOR)
    creada = api_ordenes.post(
        "/ordenes", json={"vehiculo_id": vehiculo.vehiculo_id}, headers=headers,
    )
    assert creada.status_code == 201
    orden_id = creada.json()["orden_id"]
    asignada = api_ordenes.put(
        f"/ordenes/{orden_id}/mecanico", json={"mecanico_id": 50}, headers=headers,
    )
    assert asignada.status_code == 200
    respuesta = api_ordenes.get(f"/ordenes/{orden_id}/historial", headers=headers)
    assert respuesta.status_code == 200
    assert [(r["estado_anterior"], r["estado_nuevo"]) for r in respuesta.json()] == [
        (None, 1), (1, 2),
    ]
    assert all(r["actor_usuario_id"] == 99 for r in respuesta.json())



@pytest.mark.parametrize(
    "usuario_id,roles",
    [
        (99, (NombreRol.ADMINISTRADOR,)),
        (10, (NombreRol.CLIENTE,)),
        (50, (NombreRol.MECANICO,)),
        (10, (NombreRol.CLIENTE, NombreRol.MECANICO)),
        (50, (NombreRol.CLIENTE, NombreRol.MECANICO)),
        (99, (NombreRol.ADMINISTRADOR, NombreRol.MECANICO)),
    ],
)
def test_historial_visible_por_rol_y_multirol(
    api_ordenes: TestClient, db_ordenes: Session,
    usuario_id: int, roles: tuple[NombreRol, ...],
):
    orden = _crear_orden(db_ordenes, usuario_cliente=10, mecanico_id=50)
    db_ordenes.add(HistorialEstado(
        orden_id=orden.orden_id, estado_anterior=None, estado_nuevo=RECIBIDO,
        actor_usuario_id=99, origen="usuario",
    ))
    db_ordenes.commit()
    respuesta = api_ordenes.get(
        f"/ordenes/{orden.orden_id}/historial",
        headers=_headers_para(usuario_id, *roles),
    )
    assert respuesta.status_code == 200
    assert len(respuesta.json()) == 1
    assert respuesta.json()[0]["orden_id"] == orden.orden_id



@pytest.mark.parametrize("rol", [NombreRol.CLIENTE, NombreRol.MECANICO])
def test_historial_ajeno_e_inexistente_devuelven_mismo_404(
    api_ordenes: TestClient, db_ordenes: Session, rol: NombreRol,
):
    orden = _crear_orden(db_ordenes, usuario_cliente=10, mecanico_id=50)
    headers = _headers_para(20, rol)
    ajena = api_ordenes.get(f"/ordenes/{orden.orden_id}/historial", headers=headers)
    inexistente = api_ordenes.get("/ordenes/99999/historial", headers=headers)
    assert ajena.status_code == inexistente.status_code == 404
    assert ajena.json() == inexistente.json() == {"detail": "Orden no encontrada"}



def test_historial_token_invalido_devuelve_401(api_ordenes: TestClient):
    respuesta = api_ordenes.get(
        "/ordenes/1/historial", headers={"Authorization": "Bearer token-invalido"},
    )
    assert respuesta.status_code == 401



def test_historial_identificador_invalido_devuelve_422(api_ordenes: TestClient):
    respuesta = api_ordenes.get(
        "/ordenes/no-es-entero/historial",
        headers=_headers_para(99, NombreRol.ADMINISTRADOR),
    )
    assert respuesta.status_code == 422



@pytest.mark.parametrize("fallar_visibilidad", [False, True])
def test_historial_error_consulta_devuelve_500_y_rollback(
    api_ordenes: TestClient, db_ordenes: Session,
    monkeypatch: pytest.MonkeyPatch, fallar_visibilidad: bool,
):
    orden = _crear_orden(db_ordenes, usuario_cliente=10)
    rollbacks = []
    rollback_real = db_ordenes.rollback

    def registrar_rollback():
        rollbacks.append(True)
        rollback_real()

    def fallar_consulta(*args, **kwargs):
        raise SQLAlchemyError("fallo simulado de consulta")

    monkeypatch.setattr(db_ordenes, "rollback", registrar_rollback)
    monkeypatch.setattr(
        db_ordenes, "scalar" if fallar_visibilidad else "scalars", fallar_consulta,
    )
    respuesta = api_ordenes.get(
        f"/ordenes/{orden.orden_id}/historial",
        headers=_headers_para(99, NombreRol.ADMINISTRADOR),
    )
    assert respuesta.status_code == 500
    assert respuesta.json() == {
        "detail": "No fue posible consultar el historial de la orden",
    }
    assert len(rollbacks) == 1



def test_post_bitacora_mecanico_asignado_registra_observacion(
    api_ordenes: TestClient, db_ordenes: Session,
):
    orden = _crear_orden(db_ordenes, usuario_cliente=10, mecanico_id=50)

    respuesta = api_ordenes.post(
        f"/ordenes/{orden.orden_id}/bitacora",
        json={"tipo": "observacion", "descripcion": "  Se revisó la batería  "},
        headers=_headers_para(50, NombreRol.MECANICO),
    )

    assert respuesta.status_code == 201
    datos = respuesta.json()
    assert datos["orden_id"] == orden.orden_id
    assert datos["tipo"] == "observacion"
    assert datos["descripcion"] == "Se revisó la batería"
    assert datos["autor_usuario_id"] == 50
    assert datos["repuestos"] == []
    assert datos["creado_en"] is not None
    entrada = db_ordenes.scalar(select(BitacoraOrden))
    assert entrada is not None
    assert entrada.descripcion == "Se revisó la batería"
    assert entrada.autor_usuario_id == 50
    assert db_ordenes.scalar(select(func.count()).select_from(BitacoraRepuesto)) == 0


def test_post_bitacora_accion_registra_repuestos_utilizados(
    api_ordenes: TestClient, db_ordenes: Session,
):
    orden = _crear_orden(db_ordenes, usuario_cliente=10, mecanico_id=50)

    respuesta = api_ordenes.post(
        f"/ordenes/{orden.orden_id}/bitacora",
        json={
            "tipo": "accion",
            "descripcion": "Cambio de pastillas de freno",
            "repuestos": [
                {"nombre": "Pastilla de freno", "cantidad": 2},
                {"nombre": "Líquido de frenos", "cantidad": 1},
            ],
        },
        headers=_headers_para(50, NombreRol.MECANICO),
    )

    assert respuesta.status_code == 201
    datos = respuesta.json()
    assert datos["tipo"] == "accion"
    assert datos["repuestos"] == [
        {"nombre": "Pastilla de freno", "cantidad": 2},
        {"nombre": "Líquido de frenos", "cantidad": 1},
    ]
    assert db_ordenes.scalar(select(func.count()).select_from(BitacoraOrden)) == 1
    assert db_ordenes.scalar(select(func.count()).select_from(BitacoraRepuesto)) == 2


def test_post_bitacora_administrador_puede_registrar(
    api_ordenes: TestClient, db_ordenes: Session,
):
    orden = _crear_orden(db_ordenes, usuario_cliente=10, mecanico_id=60)

    respuesta = api_ordenes.post(
        f"/ordenes/{orden.orden_id}/bitacora",
        json={"tipo": "accion", "descripcion": "Supervisión de reparación"},
        headers=_headers_para(99, NombreRol.ADMINISTRADOR),
    )

    assert respuesta.status_code == 201
    assert respuesta.json()["autor_usuario_id"] == 99


def test_post_bitacora_mecanico_no_asignado_recibe_404(
    api_ordenes: TestClient, db_ordenes: Session,
):
    orden = _crear_orden(db_ordenes, usuario_cliente=10, mecanico_id=60)

    respuesta = api_ordenes.post(
        f"/ordenes/{orden.orden_id}/bitacora",
        json={"tipo": "observacion", "descripcion": "No es mi orden"},
        headers=_headers_para(50, NombreRol.MECANICO),
    )

    assert respuesta.status_code == 404
    assert respuesta.json() == {"detail": "Orden no encontrada"}
    assert db_ordenes.scalar(select(func.count()).select_from(BitacoraOrden)) == 0


def test_post_bitacora_cliente_propietario_recibe_403(
    api_ordenes: TestClient, db_ordenes: Session,
):
    orden = _crear_orden(db_ordenes, usuario_cliente=10)

    respuesta = api_ordenes.post(
        f"/ordenes/{orden.orden_id}/bitacora",
        json={"tipo": "observacion", "descripcion": "Intento del cliente"},
        headers=_headers_para(10, NombreRol.CLIENTE),
    )

    assert respuesta.status_code == 403
    assert db_ordenes.scalar(select(func.count()).select_from(BitacoraOrden)) == 0


def test_post_bitacora_observacion_con_repuestos_devuelve_422(
    api_ordenes: TestClient, db_ordenes: Session,
):
    orden = _crear_orden(db_ordenes, usuario_cliente=10, mecanico_id=50)

    respuesta = api_ordenes.post(
        f"/ordenes/{orden.orden_id}/bitacora",
        json={
            "tipo": "observacion",
            "descripcion": "Nota con repuestos inválidos",
            "repuestos": [{"nombre": "Filtro", "cantidad": 1}],
        },
        headers=_headers_para(50, NombreRol.MECANICO),
    )

    assert respuesta.status_code == 422
    assert db_ordenes.scalar(select(func.count()).select_from(BitacoraOrden)) == 0


@pytest.mark.parametrize("descripcion", ["", " ", "\t\n"])
def test_post_bitacora_descripcion_vacia_devuelve_422(
    api_ordenes: TestClient, descripcion: str,
):
    respuesta = api_ordenes.post(
        "/ordenes/1/bitacora",
        json={"tipo": "observacion", "descripcion": descripcion},
        headers=_headers_para(50, NombreRol.MECANICO),
    )

    assert respuesta.status_code == 422


@pytest.mark.parametrize("repuestos", [
    [{"nombre": "", "cantidad": 1}],
    [{"nombre": "Filtro", "cantidad": 0}],
    [{"nombre": "Filtro", "cantidad": -1}],
])
def test_post_bitacora_repuesto_invalido_devuelve_422(
    api_ordenes: TestClient, repuestos: list[dict],
):
    respuesta = api_ordenes.post(
        "/ordenes/1/bitacora",
        json={"tipo": "accion", "descripcion": "Acción", "repuestos": repuestos},
        headers=_headers_para(50, NombreRol.MECANICO),
    )

    assert respuesta.status_code == 422


def test_post_bitacora_rechaza_campos_controlados_por_el_servidor(
    api_ordenes: TestClient, db_ordenes: Session,
):
    orden = _crear_orden(db_ordenes, usuario_cliente=10, mecanico_id=50)

    respuesta = api_ordenes.post(
        f"/ordenes/{orden.orden_id}/bitacora",
        json={
            "tipo": "observacion",
            "descripcion": "Válida",
            "autor_usuario_id": 1,
            "creado_en": "2030-01-01T00:00:00Z",
        },
        headers=_headers_para(50, NombreRol.MECANICO),
    )

    assert respuesta.status_code == 422
    assert db_ordenes.scalar(select(func.count()).select_from(BitacoraOrden)) == 0


def test_post_bitacora_orden_inexistente_devuelve_404(api_ordenes: TestClient):
    respuesta = api_ordenes.post(
        "/ordenes/999/bitacora",
        json={"tipo": "observacion", "descripcion": "No existe"},
        headers=_headers_para(99, NombreRol.ADMINISTRADOR),
    )

    assert respuesta.status_code == 404
    assert respuesta.json() == {"detail": "Orden no encontrada"}


def test_post_bitacora_sin_token_devuelve_401(api_ordenes: TestClient):
    respuesta = api_ordenes.post(
        "/ordenes/1/bitacora",
        json={"tipo": "observacion", "descripcion": "Sin token"},
    )

    assert respuesta.status_code == 401
    assert respuesta.headers["www-authenticate"] == "Bearer"


def test_post_bitacora_fallo_persistencia_revierte(
    api_ordenes: TestClient, db_ordenes: Session, monkeypatch: pytest.MonkeyPatch,
):
    orden = _crear_orden(db_ordenes, usuario_cliente=10, mecanico_id=50)

    def fallar_commit() -> None:
        raise SQLAlchemyError("commit fallido")

    monkeypatch.setattr(db_ordenes, "commit", fallar_commit)

    respuesta = api_ordenes.post(
        f"/ordenes/{orden.orden_id}/bitacora",
        json={"tipo": "observacion", "descripcion": "Fallará"},
        headers=_headers_para(50, NombreRol.MECANICO),
    )

    assert respuesta.status_code == 500
    assert db_ordenes.scalar(select(func.count()).select_from(BitacoraOrden)) == 0


def test_get_bitacora_orden_cronologica_con_repuestos_y_aislamiento(
    api_ordenes: TestClient, db_ordenes: Session,
):
    orden = _crear_orden(db_ordenes, usuario_cliente=10, mecanico_id=50)
    otra = _crear_orden(db_ordenes, usuario_cliente=20, mecanico_id=60)
    db_ordenes.add_all([
        BitacoraOrden(
            bitacora_id=5, orden_id=orden.orden_id, autor_usuario_id=50,
            tipo="accion", descripcion="Reemplazo de bomba",
        ),
        BitacoraOrden(
            bitacora_id=2, orden_id=orden.orden_id, autor_usuario_id=50,
            tipo="observacion", descripcion="Revisión inicial",
        ),
        BitacoraOrden(
            bitacora_id=9, orden_id=otra.orden_id, autor_usuario_id=60,
            tipo="observacion", descripcion="Otra orden",
        ),
    ])
    db_ordenes.commit()

    respuesta = api_ordenes.get(
        f"/ordenes/{orden.orden_id}/bitacora",
        headers=_headers_para(99, NombreRol.ADMINISTRADOR),
    )

    assert respuesta.status_code == 200
    registros = respuesta.json()
    assert [r["bitacora_id"] for r in registros] == [2, 5]
    campos = {
        "bitacora_id", "orden_id", "autor_usuario_id", "tipo",
        "descripcion", "creado_en", "repuestos",
    }
    for registro in registros:
        assert set(registro) == campos
        assert registro["orden_id"] == orden.orden_id
        assert registro["repuestos"] == []


def test_get_bitacora_sin_entradas_devuelve_lista_vacia(
    api_ordenes: TestClient, db_ordenes: Session,
):
    orden = _crear_orden(db_ordenes, usuario_cliente=10, mecanico_id=50)

    respuesta = api_ordenes.get(
        f"/ordenes/{orden.orden_id}/bitacora",
        headers=_headers_para(50, NombreRol.MECANICO),
    )

    assert respuesta.status_code == 200
    assert respuesta.json() == []


@pytest.mark.parametrize("usuario_id,roles", [
    (99, (NombreRol.ADMINISTRADOR,)),
    (10, (NombreRol.CLIENTE,)),
    (50, (NombreRol.MECANICO,)),
])
def test_get_bitacora_visible_por_rol(
    api_ordenes: TestClient, db_ordenes: Session,
    usuario_id: int, roles: tuple[NombreRol, ...],
):
    orden = _crear_orden(db_ordenes, usuario_cliente=10, mecanico_id=50)
    db_ordenes.add(BitacoraOrden(
        orden_id=orden.orden_id, autor_usuario_id=50,
        tipo="observacion", descripcion="Nota",
    ))
    db_ordenes.commit()

    respuesta = api_ordenes.get(
        f"/ordenes/{orden.orden_id}/bitacora",
        headers=_headers_para(usuario_id, *roles),
    )

    assert respuesta.status_code == 200
    assert len(respuesta.json()) == 1


def test_get_bitacora_mecanico_ajeno_recibe_404(
    api_ordenes: TestClient, db_ordenes: Session,
):
    orden = _crear_orden(db_ordenes, usuario_cliente=10, mecanico_id=60)

    respuesta = api_ordenes.get(
        f"/ordenes/{orden.orden_id}/bitacora",
        headers=_headers_para(50, NombreRol.MECANICO),
    )

    assert respuesta.status_code == 404
    assert respuesta.json() == {"detail": "Orden no encontrada"}


def test_get_bitacora_orden_inexistente_devuelve_404(api_ordenes: TestClient):
    respuesta = api_ordenes.get(
        "/ordenes/999/bitacora",
        headers=_headers_para(99, NombreRol.ADMINISTRADOR),
    )

    assert respuesta.status_code == 404
    assert respuesta.json() == {"detail": "Orden no encontrada"}


def test_get_bitacora_sin_token_devuelve_401(api_ordenes: TestClient):
    respuesta = api_ordenes.get("/ordenes/1/bitacora")

    assert respuesta.status_code == 401
    assert respuesta.headers["www-authenticate"] == "Bearer"


def _crear_vehiculo(db: Session, usuario_cliente: int) -> Vehiculo:
    cliente = db.scalar(select(Cliente).where(Cliente.usuario_id == usuario_cliente))
    if cliente is None:
        cliente = Cliente(usuario_id=usuario_cliente)
        db.add(cliente)
        db.flush()

    siguiente = db.scalar(select(func.count()).select_from(Vehiculo)) + 1
    vehiculo = Vehiculo(
        cliente_id=cliente.cliente_id,
        patente=f"AA{int(siguiente):04d}",
        marca="Toyota",
        modelo="Yaris",
    )
    db.add(vehiculo)
    db.commit()
    db.refresh(vehiculo)
    return vehiculo


def _crear_orden(
    db: Session,
    usuario_cliente: int,
    mecanico_id: int | None = None,
    estado_codigo: int = RECIBIDO,
) -> OrdenTrabajo:
    vehiculo = _crear_vehiculo(db, usuario_cliente)
    ingreso = IngresoVehiculo(
        vehiculo_id=vehiculo.vehiculo_id,
        registrado_por_id=99,
    )
    db.add(ingreso)
    db.flush()
    orden = OrdenTrabajo(
        vehiculo_id=vehiculo.vehiculo_id,
        ingreso_id=ingreso.ingreso_id,
        estado_codigo=estado_codigo,
        mecanico_actual_id=mecanico_id,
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
    return {"Authorization": f"Bearer {token}"}


def _ids(ordenes: list[dict]) -> list[int]:
    return [orden["orden_id"] for orden in ordenes]


def test_disponibilidad_repuestos_admin_verifica_y_aplica_idempotente(
    api_ordenes: TestClient, db_ordenes: Session,
) -> None:
    orden = _crear_orden(
        db_ordenes, usuario_cliente=10, estado_codigo=ESPERANDO_REPUESTOS,
    )
    clave = f"disp:{orden.orden_id}:42"

    class VerificadorFalso:
        def consultar(self, orden_id: int, clave_operacion: str, token: str):
            assert orden_id == orden.orden_id
            assert clave_operacion == clave
            assert token
            return DisponibilidadRepuestosVerificada(
                clave_operacion=clave, orden_id=orden_id, reserva_confirmada=True,
            )

    app.dependency_overrides[
        obtener_verificador_disponibilidad_repuestos
    ] = lambda: VerificadorFalso()

    primera = api_ordenes.post(
        f"/ordenes/{orden.orden_id}/disponibilidad-repuestos",
        json={"clave_operacion": clave},
        headers=_headers_para(99, NombreRol.ADMINISTRADOR),
    )
    segunda = api_ordenes.post(
        f"/ordenes/{orden.orden_id}/disponibilidad-repuestos",
        json={"clave_operacion": clave},
        headers=_headers_para(99, NombreRol.ADMINISTRADOR),
    )

    assert primera.status_code == 200
    assert primera.json()["estado_aplicado"] == EN_REPARACION
    assert segunda.status_code == 200
    assert segunda.json()["historial_id"] == primera.json()["historial_id"]
    db_ordenes.expire_all()
    actual = db_ordenes.get(OrdenTrabajo, orden.orden_id)
    assert actual.estado_codigo == EN_REPARACION
    historial = db_ordenes.scalar(
        select(HistorialEstado).where(
            HistorialEstado.disponibilidad_repuestos_clave_operacion == clave
        )
    )
    assert historial is not None
    assert historial.actor_usuario_id == 99
    assert historial.estado_anterior == ESPERANDO_REPUESTOS
    assert historial.estado_nuevo == EN_REPARACION


def test_disponibilidad_repuestos_rechaza_cliente(
    api_ordenes: TestClient, db_ordenes: Session,
) -> None:
    orden = _crear_orden(
        db_ordenes, usuario_cliente=10, estado_codigo=ESPERANDO_REPUESTOS,
    )
    respuesta = api_ordenes.post(
        f"/ordenes/{orden.orden_id}/disponibilidad-repuestos",
        json={"clave_operacion": "disp:1:1"},
        headers=_headers_para(10, NombreRol.CLIENTE),
    )
    assert respuesta.status_code == 403
    assert db_ordenes.scalar(select(func.count()).select_from(HistorialEstado)) == 0
