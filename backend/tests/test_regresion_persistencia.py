"""SCRUM-692 · Regresión final de persistencia y reglas de integridad.

Cada servicio se migra con SUS migraciones (`alembic upgrade head`) en una base
PostgreSQL descartable y se comprueba, con SQL directo (independiente del ORM),
que la BASE hace cumplir las reglas aunque la aplicación fallara:

- CRUD de las entidades principales de MS1-MS4.
- Claves foráneas (referencia inexistente), UNIQUE, NOT NULL y CHECK.
- Políticas ON DELETE: CASCADE, RESTRICT y SET NULL.
- Transacciones: rollback completo, atomicidad ante un error y savepoints.
- Triggers de MS3 que protegen versiones enviadas.
- Historial de migraciones (SCRUM-693): un solo head, cadenas sin
  down_revision rotos (también la de presupuestos-service) y
  `downgrade base` → `upgrade head` sin errores (regresión de MIG-1).

Requiere `INTEGRIDAD_PG_ADMIN_URL` (la define scripts/verificar_backend.py):
un PostgreSQL LOCAL donde se puedan crear bases. Crea y borra bases
`regresion_persistencia_<servicio>_<uuid>`; nunca toca otras.
Detalle y resultados: docs/persistencia/regresion_persistencia.md.
"""
from __future__ import annotations

import os
import subprocess
import sys
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import pytest
from alembic.script import ScriptDirectory
from psycopg import errors as pg
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Connection, Engine, make_url
from sqlalchemy.exc import DBAPIError

RAIZ_BACKEND = Path(__file__).resolve().parents[1]
RAIZ_REPO = RAIZ_BACKEND.parent
SERVICIOS = {"ms1_auth": "MS1", "ms2_taller": "MS2", "ms3_presupuestos": "MS3", "ms4_evidencias": "MS4"}


# ── Infraestructura ────────────────────────────────────────────────────────


def _alembic(servicio: str, url: str, *argumentos: str) -> subprocess.CompletedProcess:
    prefijo = SERVICIOS[servicio]
    entorno = {k: v for k, v in os.environ.items() if not k.startswith(("MS1_", "MS2_", "MS3_", "MS4_"))}
    entorno.update({
        f"{prefijo}_DATABASE_URL": url,
        f"{prefijo}_JWT_SECRET_KEY": "clave-local-de-regresion-de-persistencia-1234567890",
        "SGTM_ENV_FILE": os.devnull,
        "PYTHONIOENCODING": "utf-8",
    })
    return subprocess.run(
        [sys.executable, "-m", "alembic", "-c", f"services/{servicio}/alembic.ini", *argumentos],
        cwd=RAIZ_BACKEND, env=entorno, capture_output=True, encoding="utf-8", errors="replace",
        timeout=300,
    )


@pytest.fixture(scope="module")
def admin() -> Iterator[Engine]:
    url = os.environ.get("INTEGRIDAD_PG_ADMIN_URL")
    if not url:
        pytest.skip("Defina INTEGRIDAD_PG_ADMIN_URL (PostgreSQL local descartable)")
    assert make_url(url).host in {"127.0.0.1", "localhost", "::1"}, "Solo un PostgreSQL local"
    motor = create_engine(url, isolation_level="AUTOCOMMIT")
    yield motor
    motor.dispose()


@contextmanager
def _base_migrada(admin: Engine, servicio: str) -> Iterator[Engine]:
    nombre = f"regresion_persistencia_{servicio}_{uuid.uuid4().hex[:8]}"
    with admin.connect() as c:
        c.execute(text(f'create database "{nombre}"'))
    url = admin.url.set(database=nombre)
    motor = create_engine(url)
    try:
        resultado = _alembic(servicio, url.render_as_string(hide_password=False), "upgrade", "head")
        assert resultado.returncode == 0, resultado.stderr[-2000:]
        yield motor
    finally:
        motor.dispose()
        with admin.connect() as c:
            c.execute(text(f'drop database if exists "{nombre}" with (force)'))


def _fixture_servicio(servicio: str):
    @pytest.fixture(scope="module")
    def motor(admin: Engine) -> Iterator[Engine]:
        with _base_migrada(admin, servicio) as m:
            yield m
    return motor


ms1 = _fixture_servicio("ms1_auth")
ms2 = _fixture_servicio("ms2_taller")
ms3 = _fixture_servicio("ms3_presupuestos")
ms4 = _fixture_servicio("ms4_evidencias")


@contextmanager
def _transaccion(motor: Engine) -> Iterator[Connection]:
    """Cada prueba trabaja en una transacción que siempre se revierte."""
    with motor.connect() as c:
        t = c.begin()
        try:
            yield c
        finally:
            t.rollback()


def _rechaza(c: Connection, sql: str, error: type[Exception], /, **params) -> None:
    """La sentencia debe fallar con `error` (en un savepoint, para seguir usando c)."""
    punto = c.begin_nested()
    with pytest.raises(DBAPIError) as info:
        c.execute(text(sql), params)
    punto.rollback()
    assert isinstance(info.value.orig, error), f"{type(info.value.orig).__name__}: {info.value.orig}"


def _uno(c: Connection, sql: str, /, **params):
    return c.execute(text(sql), params).scalar_one()


# ── MS1 · Autenticación ────────────────────────────────────────────────────


def _usuario(c: Connection, correo: str) -> int:
    return _uno(c, "insert into usuario (correo, nombre, contrasena_hash, activo) "
                   "values (:correo, 'Usuario prueba', 'hash', true) returning usuario_id",
                correo=correo)


def test_ms1_crud_usuario(ms1: Engine) -> None:
    with _transaccion(ms1) as c:
        uid = _usuario(c, "crud@regresion.cl")
        assert _uno(c, "select nombre from usuario where usuario_id=:u", u=uid) == "Usuario prueba"
        c.execute(text("update usuario set nombre='Cambiado' where usuario_id=:u"), {"u": uid})
        assert _uno(c, "select nombre from usuario where usuario_id=:u", u=uid) == "Cambiado"
        c.execute(text("delete from usuario where usuario_id=:u"), {"u": uid})
        assert _uno(c, "select count(*) from usuario where usuario_id=:u", u=uid) == 0


def test_ms1_unique_not_null_check(ms1: Engine) -> None:
    with _transaccion(ms1) as c:
        _usuario(c, "unico@regresion.cl")
        _rechaza(c, "insert into usuario (correo, nombre, contrasena_hash, activo) "
                    "values ('unico@regresion.cl', 'x', 'h', true)", pg.UniqueViolation)
        _rechaza(c, "insert into rol (nombre) values ('cliente')", pg.UniqueViolation)
        _rechaza(c, "insert into usuario (correo, nombre, contrasena_hash, activo) "
                    "values (null, 'x', 'h', true)", pg.NotNullViolation)
        uid = _usuario(c, "check@regresion.cl")
        _rechaza(c, "insert into historial_rol (usuario_id, rol_id, accion) values (:u, 1, 'borrado')",
                 pg.CheckViolation, u=uid)


def test_ms1_fk_cascade_restrict_set_null(ms1: Engine) -> None:
    with _transaccion(ms1) as c:
        admin_id = _usuario(c, "admin@regresion.cl")
        uid = _usuario(c, "cliente@regresion.cl")
        _rechaza(c, "insert into usuario_rol (usuario_id, rol_id) values (:u, 999)",
                 pg.ForeignKeyViolation, u=uid)
        c.execute(text("insert into usuario_rol (usuario_id, rol_id, asignado_por_id) values (:u, 1, :a)"),
                  {"u": uid, "a": admin_id})
        # RESTRICT: un rol en uso no se borra.
        _rechaza(c, "delete from rol where rol_id = 1", pg.ForeignKeyViolation)
        # SET NULL: borrar a quien asignó deja la asignación sin responsable.
        c.execute(text("delete from usuario where usuario_id=:a"), {"a": admin_id})
        assert _uno(c, "select asignado_por_id from usuario_rol where usuario_id=:u", u=uid) is None
        # CASCADE: borrar al usuario borra sus roles.
        c.execute(text("delete from usuario where usuario_id=:u"), {"u": uid})
        assert _uno(c, "select count(*) from usuario_rol where usuario_id=:u", u=uid) == 0


# ── MS2 · Vehículos y órdenes ──────────────────────────────────────────────


def _cliente_vehiculo(c: Connection, usuario_id: int, patente: str) -> tuple[int, int]:
    cliente = _uno(c, "insert into cliente (usuario_id) values (:u) returning cliente_id", u=usuario_id)
    vehiculo = _uno(c, "insert into vehiculo (cliente_id, patente, marca, modelo) "
                       "values (:c, :p, 'Toyota', 'Yaris') returning vehiculo_id", c=cliente, p=patente)
    return cliente, vehiculo


def _orden(c: Connection, vehiculo: int) -> int:
    ingreso = _uno(c, "insert into ingreso_vehiculo (vehiculo_id, registrado_por_id) "
                      "values (:v, 1) returning ingreso_id", v=vehiculo)
    return _uno(c, "insert into orden_trabajo (vehiculo_id, ingreso_id, creado_por_id) "
                   "values (:v, :i, 1) returning orden_id", v=vehiculo, i=ingreso)


def test_ms2_crud_cliente_vehiculo_orden(ms2: Engine) -> None:
    with _transaccion(ms2) as c:
        _, vehiculo = _cliente_vehiculo(c, 901, "RGPS01")
        c.execute(text("update vehiculo set modelo='Corolla' where vehiculo_id=:v"), {"v": vehiculo})
        assert _uno(c, "select modelo from vehiculo where vehiculo_id=:v", v=vehiculo) == "Corolla"
        orden = _orden(c, vehiculo)
        assert _uno(c, "select estado_codigo from orden_trabajo where orden_id=:o", o=orden) == 1
        c.execute(text("update orden_trabajo set estado_codigo=8 where orden_id=:o"), {"o": orden})
        assert _uno(c, "select estado_codigo from orden_trabajo where orden_id=:o", o=orden) == 8


def test_ms2_unique_not_null_check(ms2: Engine) -> None:
    with _transaccion(ms2) as c:
        _, vehiculo = _cliente_vehiculo(c, 902, "RGPS02")
        _rechaza(c, "insert into cliente (usuario_id) values (902)", pg.UniqueViolation)
        cliente = _uno(c, "insert into cliente (usuario_id) values (903) returning cliente_id")
        _rechaza(c, "insert into vehiculo (cliente_id, patente, marca, modelo) values (:c, 'RGPS02', 'a', 'b')",
                 pg.UniqueViolation, c=cliente)
        _rechaza(c, "insert into vehiculo (cliente_id, patente, marca, modelo) values (:c, 'RGPS03', null, 'b')",
                 pg.NotNullViolation, c=cliente)
        _rechaza(c, "insert into cliente (usuario_id) values (0)", pg.CheckViolation)
        _rechaza(c, "insert into vehiculo (cliente_id, patente, marca, modelo) values (:c, '   ', 'a', 'b')",
                 pg.CheckViolation, c=cliente)
        # Una sola orden activa por vehículo (índice único parcial, 0013_ms2).
        _orden(c, vehiculo)
        _rechaza(c, "insert into orden_trabajo (vehiculo_id, ingreso_id, creado_por_id) "
                    "select :v, ingreso_id, 1 from ingreso_vehiculo where vehiculo_id=:v limit 1",
                 pg.UniqueViolation, v=vehiculo)


def test_ms2_fk_cascade_restrict(ms2: Engine) -> None:
    with _transaccion(ms2) as c:
        _rechaza(c, "insert into vehiculo (cliente_id, patente, marca, modelo) values (999999, 'RGPS04', 'a', 'b')",
                 pg.ForeignKeyViolation)
        cliente, vehiculo = _cliente_vehiculo(c, 904, "RGPS05")
        _rechaza(c, "insert into orden_trabajo (vehiculo_id, ingreso_id, creado_por_id) "
                    "values (:v, 999999, 1)", pg.ForeignKeyViolation, v=vehiculo)
        orden = _orden(c, vehiculo)
        _rechaza(c, "update orden_trabajo set estado_codigo=99 where orden_id=:o", pg.ForeignKeyViolation, o=orden)
        # RESTRICT: un vehículo con ingresos/órdenes no se borra (ni por cascada desde cliente).
        _rechaza(c, "delete from vehiculo where vehiculo_id=:v", pg.ForeignKeyViolation, v=vehiculo)
        _rechaza(c, "delete from cliente where cliente_id=:c", pg.ForeignKeyViolation, c=cliente)
        # CASCADE: un cliente sin historial arrastra sus vehículos.
        otro, auto = _cliente_vehiculo(c, 905, "RGPS06")
        c.execute(text("delete from cliente where cliente_id=:c"), {"c": otro})
        assert _uno(c, "select count(*) from vehiculo where vehiculo_id=:v", v=auto) == 0


# ── MS3 · Presupuestos e inventario ────────────────────────────────────────


def _proveedor_repuesto(c: Connection, nombre: str) -> tuple[int, int]:
    proveedor = _uno(c, "insert into proveedor (nombre, contacto) values (:n, 'contacto') "
                        "returning proveedor_id", n=nombre)
    repuesto = _uno(c, "insert into repuesto (proveedor_id, nombre) values (:p, 'Filtro') "
                       "returning repuesto_id", p=proveedor)
    return proveedor, repuesto


def _presupuesto_version(c: Connection, orden_id: int) -> tuple[int, int]:
    presupuesto = _uno(c, "insert into presupuesto (orden_id) values (:o) returning presupuesto_id", o=orden_id)
    version = _uno(c, "insert into version_presupuesto (presupuesto_id, numero, creado_por_id) "
                      "values (:p, 1, 1) returning version_id", p=presupuesto)
    return presupuesto, version


def test_ms3_crud_proveedor_repuesto_presupuesto(ms3: Engine) -> None:
    with _transaccion(ms3) as c:
        _, repuesto = _proveedor_repuesto(c, "Proveedor CRUD")
        c.execute(text("update repuesto set stock=7 where repuesto_id=:r"), {"r": repuesto})
        assert _uno(c, "select stock from repuesto where repuesto_id=:r", r=repuesto) == 7
        _, version = _presupuesto_version(c, 9101)
        item = _uno(c, "insert into item_presupuesto (version_id, tipo, repuesto_id, descripcion, cantidad, "
                       "precio_unitario) values (:v, 'repuesto', :r, 'Filtro', 2, 5000) returning item_id",
                    v=version, r=repuesto)
        c.execute(text("update item_presupuesto set cantidad=3 where item_id=:i"), {"i": item})
        c.execute(text("delete from item_presupuesto where item_id=:i"), {"i": item})
        assert _uno(c, "select count(*) from item_presupuesto where version_id=:v", v=version) == 0


def test_ms3_unique_not_null_check(ms3: Engine) -> None:
    with _transaccion(ms3) as c:
        _proveedor_repuesto(c, "Proveedor Único")
        _rechaza(c, "insert into proveedor (nombre, contacto) values ('Proveedor Único', 'x')", pg.UniqueViolation)
        _presupuesto_version(c, 9102)
        _rechaza(c, "insert into presupuesto (orden_id) values (9102)", pg.UniqueViolation)
        _rechaza(c, "insert into proveedor (nombre, contacto) values ('Sin contacto', null)", pg.NotNullViolation)
        _rechaza(c, "insert into presupuesto (orden_id) values (0)", pg.CheckViolation)
        _rechaza(c, "update repuesto set stock=-1", pg.CheckViolation)
        _, version = _presupuesto_version(c, 9103)
        # Mano de obra no lleva repuesto; cantidad positiva; tipo válido.
        _rechaza(c, "insert into item_presupuesto (version_id, tipo, descripcion, cantidad, precio_unitario) "
                    "values (:v, 'repuesto', 'Sin repuesto', 1, 10)", pg.CheckViolation, v=version)
        _rechaza(c, "insert into item_presupuesto (version_id, tipo, descripcion, cantidad, precio_unitario) "
                    "values (:v, 'mano_de_obra', 'Cero', 0, 10)", pg.CheckViolation, v=version)
        _rechaza(c, "insert into item_presupuesto (version_id, tipo, descripcion, cantidad, precio_unitario) "
                    "values (:v, 'regalo', 'Tipo', 1, 10)", pg.CheckViolation, v=version)


def test_ms3_fk_cascade_restrict_y_trigger(ms3: Engine) -> None:
    with _transaccion(ms3) as c:
        _rechaza(c, "insert into repuesto (proveedor_id, nombre) values (999999, 'Huérfano')",
                 pg.ForeignKeyViolation)
        proveedor, repuesto = _proveedor_repuesto(c, "Proveedor FK")
        # RESTRICT: no se borra un proveedor con repuestos.
        _rechaza(c, "delete from proveedor where proveedor_id=:p", pg.ForeignKeyViolation, p=proveedor)
        presupuesto, version = _presupuesto_version(c, 9104)
        c.execute(text("insert into item_presupuesto (version_id, tipo, repuesto_id, descripcion, cantidad, "
                       "precio_unitario) values (:v, 'repuesto', :r, 'Filtro', 1, 100)"),
                  {"v": version, "r": repuesto})
        # RESTRICT: un repuesto usado en un presupuesto no se borra.
        _rechaza(c, "delete from repuesto where repuesto_id=:r", pg.ForeignKeyViolation, r=repuesto)
        # RESTRICT: un presupuesto con versiones no se borra.
        _rechaza(c, "delete from presupuesto where presupuesto_id=:p", pg.ForeignKeyViolation, p=presupuesto)
        # CASCADE: el historial de proveedor se va con el repuesto.
        otro = _uno(c, "insert into proveedor (nombre, contacto) values ('Proveedor 2', 'c') returning proveedor_id")
        libre = _uno(c, "insert into repuesto (proveedor_id, nombre) values (:p, 'Libre') returning repuesto_id",
                     p=proveedor)
        c.execute(text("insert into historial_proveedor_repuesto (repuesto_id, proveedor_anterior_id, "
                       "proveedor_nuevo_id, registrado_por_id) values (:r, :a, :n, 1)"),
                  {"r": libre, "a": proveedor, "n": otro})
        c.execute(text("delete from repuesto where repuesto_id=:r"), {"r": libre})
        assert _uno(c, "select count(*) from historial_proveedor_repuesto where repuesto_id=:r", r=libre) == 0
        # Trigger: una versión enviada ya no se modifica (fn_version_proteger).
        c.execute(text("update version_presupuesto set enviado_en=now() where version_id=:v"), {"v": version})
        _rechaza(c, "update version_presupuesto set enviado_en=null where version_id=:v",
                 pg.CheckViolation, v=version)


# ── MS4 · Evidencias ───────────────────────────────────────────────────────


_EVIDENCIA = ("insert into evidencia (evidencia_id, orden_id, autor_usuario_id, contexto, tipo_archivo, "
              "visible_cliente, estado, clave_objeto, nombre_original, content_type, tamano_bytes) "
              "values (gen_random_uuid(), :orden, 2, :contexto, 'foto', true, :estado, :clave, 'f.jpg', "
              "'image/jpeg', :tamano) returning evidencia_id")


def test_ms4_crud_y_reglas_evidencia(ms4: Engine) -> None:
    base = {"orden": 1, "contexto": "diagnostico", "estado": "pendiente", "tamano": 10}
    with _transaccion(ms4) as c:
        evidencia = _uno(c, _EVIDENCIA, **base, clave="regresion/a.jpg")
        c.execute(text("update evidencia set estado='confirmada', confirmada_en=now(), sha256=repeat('a', 64) "
                       "where evidencia_id=:e"), {"e": evidencia})
        assert _uno(c, "select estado from evidencia where evidencia_id=:e", e=evidencia) == "confirmada"
        _rechaza(c, _EVIDENCIA, pg.UniqueViolation, **base, clave="regresion/a.jpg")
        _rechaza(c, _EVIDENCIA, pg.CheckViolation, **{**base, "tamano": 0}, clave="regresion/b.jpg")
        _rechaza(c, _EVIDENCIA, pg.CheckViolation, **{**base, "orden": 0}, clave="regresion/c.jpg")
        _rechaza(c, _EVIDENCIA, pg.CheckViolation, **{**base, "contexto": "otro"}, clave="regresion/d.jpg")
        _rechaza(c, _EVIDENCIA, pg.CheckViolation, **{**base, "contexto": "presupuesto"}, clave="regresion/e.jpg")
        _rechaza(c, _EVIDENCIA, pg.NotNullViolation, **base, clave=None)
        # Confirmada exige sha256 y fecha.
        _rechaza(c, "update evidencia set sha256=null where evidencia_id=:e", pg.CheckViolation, e=evidencia)
        c.execute(text("delete from evidencia where evidencia_id=:e"), {"e": evidencia})
        assert _uno(c, "select count(*) from evidencia where evidencia_id=:e", e=evidencia) == 0


# ── Transacciones ──────────────────────────────────────────────────────────


def test_rollback_descarta_todo(ms2: Engine) -> None:
    with ms2.connect() as c:
        with c.begin() as t:
            _cliente_vehiculo(c, 921, "RGTX01")
            t.rollback()
        assert _uno(c, "select count(*) from cliente where usuario_id=921") == 0
        assert _uno(c, "select count(*) from vehiculo where patente='RGTX01'") == 0


def test_error_a_mitad_de_transaccion_no_deja_nada(ms2: Engine) -> None:
    with ms2.connect() as c:
        t = c.begin()
        _cliente_vehiculo(c, 922, "RGTX02")
        with pytest.raises(DBAPIError) as info:
            c.execute(text("insert into cliente (usuario_id) values (-5)"))
        assert isinstance(info.value.orig, pg.CheckViolation)
        # La transacción quedó abortada: nada más se acepta y solo cabe revertir.
        with pytest.raises(DBAPIError) as abortada:
            c.execute(text("select 1"))
        assert isinstance(abortada.value.orig, pg.InFailedSqlTransaction)
        t.rollback()
        assert _uno(c, "select count(*) from cliente where usuario_id=922") == 0


def test_savepoint_revierte_solo_lo_suyo(ms2: Engine) -> None:
    with _transaccion(ms2) as c:
        _cliente_vehiculo(c, 923, "RGTX03")
        punto = c.begin_nested()
        _cliente_vehiculo(c, 924, "RGTX04")
        punto.rollback()
        assert _uno(c, "select count(*) from cliente where usuario_id=923") == 1
        assert _uno(c, "select count(*) from cliente where usuario_id=924") == 0


def test_commit_es_visible_desde_otra_conexion(ms1: Engine) -> None:
    correo = f"commit-{uuid.uuid4().hex[:6]}@regresion.cl"
    with ms1.begin() as c:
        _usuario(c, correo)
    try:
        with ms1.connect() as otra:
            assert _uno(otra, "select count(*) from usuario where correo=:c", c=correo) == 1
    finally:
        with ms1.begin() as c:
            c.execute(text("delete from usuario where correo=:c"), {"c": correo})


# ── Historial de migraciones (SCRUM-693) ──────────────────────────────────


@pytest.mark.parametrize("carpeta", [
    *(f"backend/services/{s}/alembic" for s in SERVICIOS),
    "presupuestos-service/alembic",
])
def test_cadena_de_migraciones_sin_heads_multiples_ni_revisiones_rotas(carpeta: str) -> None:
    scripts = ScriptDirectory(str(RAIZ_REPO / carpeta))
    revisiones = list(scripts.walk_revisions())  # KeyError si un down_revision no existe
    assert revisiones, carpeta
    assert len(scripts.get_heads()) == 1, f"{carpeta}: heads {scripts.get_heads()}"
    assert len(scripts.get_bases()) == 1, f"{carpeta}: bases {scripts.get_bases()}"


@pytest.mark.parametrize("servicio", list(SERVICIOS))
def test_migraciones_bajan_a_base_y_vuelven_a_head(admin: Engine, servicio: str) -> None:
    """Regresión de MIG-1: el downgrade de 0002_ms2 fallaba por doble prefijo."""
    with _base_migrada(admin, servicio) as motor:
        url = motor.url.render_as_string(hide_password=False)
        bajada = _alembic(servicio, url, "downgrade", "base")
        assert bajada.returncode == 0, bajada.stderr[-2000:]
        with motor.connect() as c:
            tablas = c.execute(text("select tablename from pg_tables where schemaname='public' "
                                    "and tablename <> 'alembic_version'")).scalars().all()
        assert tablas == [], f"quedaron tablas tras downgrade base: {tablas}"
        subida = _alembic(servicio, url, "upgrade", "head")
        assert subida.returncode == 0, subida.stderr[-2000:]
        cabeza = ScriptDirectory.from_config(_config(servicio)).get_current_head()
        with motor.connect() as c:
            assert _uno(c, "select version_num from alembic_version") == cabeza


def _config(servicio: str):
    from alembic.config import Config

    config = Config(str(RAIZ_BACKEND / f"services/{servicio}/alembic.ini"))
    config.set_main_option("script_location", str(RAIZ_BACKEND / f"services/{servicio}/alembic"))
    return config
