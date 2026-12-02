"""Flujo HTTP MS3–MS2 real con bases separadas, sin servidores externos.

SQLite comprueba contratos, autorización y commits/rollbacks; los triggers y
locks PostgreSQL se verifican en las pruebas ORM de MS3, no se simulan aquí.
"""
from __future__ import annotations

import asyncio
import json
from datetime import datetime, timezone
from decimal import Decimal
from types import SimpleNamespace

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import create_engine, event, func, select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from services.ms2_taller.infrastructure.config import settings as settings_ms2
from services.ms2_taller.infrastructure.database import get_db as get_db_ms2
from services.ms2_taller.main import app as app_ms2
from services.ms2_taller.adapters.outbound.persistence.models import (
    Base as BaseMS2, Cliente, ConfiguracionCapacidadMecanico,
    ConfiguracionCupoIngresos, EstadoOrden,
    EventoOutbox, HistorialEstado, IngresoVehiculo, OrdenTrabajo,
    SolicitudCancelacion, Vehiculo,
)
from services.ms2_taller.adapters.outbound.persistence.models.estado_orden import (
    CANCELADO, EN_REPARACION, ESPERANDO_APROBACION_PRESUPUESTO, ESPERANDO_REPUESTOS,
    ESTADOS_ORDEN, LISTO, RECIBIDO,
)
from services.ms2_taller.adapters.outbound.persistence import historial_ordenes
from services.ms2_taller.services import publicador_eventos
from services.ms3_presupuestos.infrastructure.config import settings as settings_ms3
from services.ms3_presupuestos.infrastructure.database import get_db as get_db_ms3
from services.ms3_presupuestos.main import app as app_ms3
from services.ms3_presupuestos.adapters.outbound.persistence.models import (
    Base as BaseMS3, DecisionPresupuesto, ItemPresupuesto, OrdenCancelada, Presupuesto, Proveedor,
    Repuesto, VersionPresupuesto,
)
from shared.auth import NombreRol, crear_token_acceso


def _base_aislada(base):
    engine = create_engine("sqlite+pysqlite:///:memory:", poolclass=StaticPool,
                           connect_args={"check_same_thread": False})

    @event.listens_for(engine, "connect")
    def funciones(conexion, _registro):
        conexion.create_function("btrim", 1, lambda x: x.strip() if x is not None else None)
        conexion.create_function("char_length", 1, lambda x: len(x) if x is not None else None)
        conexion.execute("PRAGMA foreign_keys=ON")

    base.metadata.create_all(engine)
    return engine, sessionmaker(engine, expire_on_commit=False)


def _sesion_por_peticion(fabrica):
    def dependencia():
        with fabrica() as db:
            yield db
    return dependencia


@pytest.fixture
def flujo(monkeypatch, mecanicos_validos):
    yield from preparar_flujo(
        monkeypatch, _base_aislada(BaseMS2), _base_aislada(BaseMS3),
    )


def preparar_flujo(monkeypatch, base2, base3):
    """Comparte el transporte HTTP y los datos entre SQLite y PostgreSQL."""
    engine2, fabrica2 = base2
    engine3, fabrica3 = base3
    with fabrica2() as db:
        if not db.scalar(select(func.count()).select_from(EstadoOrden)):
            db.add_all([EstadoOrden(estado_codigo=c, nombre=n) for c, n in ESTADOS_ORDEN.items()])
        capacidad = db.get(ConfiguracionCapacidadMecanico, 1)
        if capacidad is None:
            capacidad = ConfiguracionCapacidadMecanico(configuracion_id=1)
            db.add(capacidad)
        capacidad.max_ordenes_activas = 5
        capacidad.actualizado_por_id = 99
        cupo = db.get(ConfiguracionCupoIngresos, 1)
        if cupo is None:
            cupo = ConfiguracionCupoIngresos(configuracion_id=1)
            db.add(cupo)
        cupo.max_ingresos_diarios = 100
        cupo.actualizado_por_id = 99
        cliente = Cliente(usuario_id=42)
        vehiculo = Vehiculo(cliente=cliente, patente="TEST438", marca="Marca", modelo="Modelo")
        db.add(vehiculo)
        db.flush()
        ingreso = IngresoVehiculo(vehiculo_id=vehiculo.vehiculo_id, registrado_por_id=99)
        db.add(ingreso)
        db.flush()
        orden = OrdenTrabajo(vehiculo_id=vehiculo.vehiculo_id, ingreso_id=ingreso.ingreso_id,
                             estado_codigo=ESPERANDO_APROBACION_PRESUPUESTO, creado_por_id=99)
        db.add(orden)
        db.commit()
        orden_id = orden.orden_id
    with fabrica3() as db:
        proveedor = Proveedor(nombre="Proveedor", contacto="Pruebas")
        repuesto = Repuesto(proveedor=proveedor, nombre="Repuesto", stock=10)
        presupuesto = Presupuesto(orden_id=orden_id)
        version = VersionPresupuesto(presupuesto=presupuesto, numero=1, creado_por_id=50)
        version.items = [ItemPresupuesto(tipo="repuesto", descripcion="Repuesto",
                                         cantidad=Decimal("2"), precio_unitario=Decimal("10"),
                                         repuesto=repuesto)]
        db.add_all([proveedor, presupuesto])
        db.flush()  # Primero los ítems en borrador; después se congela el envío.
        version.enviado_en = func.now()
        db.commit()
        presupuesto_id, repuesto_id = presupuesto.presupuesto_id, repuesto.repuesto_id

    monkeypatch.setattr(settings_ms3, "JWT_SECRET_KEY", settings_ms2.JWT_SECRET_KEY)
    monkeypatch.setattr(settings_ms2, "MS3_URL", "http://ms3-prueba")
    monkeypatch.setattr(settings_ms3, "MS2_URL", "http://ms2-prueba")
    app_ms2.dependency_overrides[get_db_ms2] = _sesion_por_peticion(fabrica2)
    app_ms3.dependency_overrides[get_db_ms3] = _sesion_por_peticion(fabrica3)
    fallo = {"modo": None}
    llamadas = []
    with TestClient(app_ms2) as ms2, TestClient(app_ms3) as ms3:
        def get(url, *, headers, timeout):
            llamadas.append(("GET", url, headers))
            if url.startswith("http://ms3-prueba"):
                if fallo["modo"] == "verificacion":
                    raise httpx.ConnectError("MS3 no disponible")
                return ms3.get(url.removeprefix("http://ms3-prueba"), headers=headers)
            return ms2.get(url.removeprefix("http://ms2-prueba"), headers=headers)

        def post(url, *, json, headers, timeout):
            llamadas.append(("POST", url, headers))
            if fallo["modo"] == "antes":
                return httpx.Response(503, request=httpx.Request("POST", url))
            respuesta = ms2.post(url.removeprefix("http://ms2-prueba"), json=json, headers=headers)
            if fallo["modo"] == "despues" and respuesta.status_code == 200:
                raise httpx.ReadTimeout("Se perdió la respuesta después del commit")
            return respuesta

        monkeypatch.setattr(httpx, "get", get)
        monkeypatch.setattr(httpx, "post", post)
        yield SimpleNamespace(ms2=ms2, ms3=ms3, db2=fabrica2, db3=fabrica3,
                              orden_id=orden_id, presupuesto_id=presupuesto_id,
                              repuesto_id=repuesto_id, fallo=fallo, llamadas=llamadas)
    app_ms2.dependency_overrides.pop(get_db_ms2, None)
    app_ms3.dependency_overrides.pop(get_db_ms3, None)
    engine2.dispose()
    engine3.dispose()


def _headers(usuario=42, rol=NombreRol.CLIENTE):
    token = crear_token_acceso(usuario, [rol], clave_secreta=settings_ms2.JWT_SECRET_KEY.get_secret_value())
    return {"Authorization": f"Bearer {token}"}


def _decidir(flujo, decision="aprobado", stock=10):
    with flujo.db3() as db:
        db.get(Repuesto, flujo.repuesto_id).stock = stock
        db.commit()
    body = {"decision": decision}
    if decision == "rechazado":
        body.update(motivo="  No autorizo el servicio  ", confirmar_cancelacion=True)
    return flujo.ms3.post(f"/presupuestos/{flujo.presupuesto_id}/versiones/1/decision",
                          json=body, headers=_headers())


def _aplicar(flujo, decision_id, *, orden_id=None, headers=None, **extras):
    return flujo.ms2.post(f"/ordenes/{orden_id or flujo.orden_id}/decisiones-presupuesto",
                          json={"decision_id": decision_id, **extras},
                          headers=_headers() if headers is None else headers)


def _enviar_presupuesto_inicial(flujo, *, headers=None):
    """Devuelve la fixture a la etapa documentada antes del primer envío."""
    with flujo.db2() as db:
        db.get(OrdenTrabajo, flujo.orden_id).estado_codigo = 2
        db.commit()
    with flujo.db3() as db:
        db.scalar(select(VersionPresupuesto)).enviado_en = None
        db.commit()
    return flujo.ms3.post(
        f"/presupuestos/{flujo.presupuesto_id}/versiones/1/envio",
        headers=_headers(99, NombreRol.ADMINISTRADOR) if headers is None else headers,
    )


def _estado_y_historial(flujo):
    with flujo.db2() as db:
        return db.get(OrdenTrabajo, flujo.orden_id).estado_codigo, list(db.scalars(select(HistorialEstado)))


def _firma_historial(registros):
    return tuple(
        (registro.historial_id, registro.estado_anterior, registro.estado_nuevo,
         registro.actor_usuario_id, registro.origen, registro.observacion,
         registro.decision_presupuesto_id, registro.envio_presupuesto_id,
         registro.fecha_hora)
        for registro in registros
    )


def test_ms3_informa_aprobacion_inicial_persistida_a_ms2(flujo):
    ruta = f"/presupuestos/ordenes/{flujo.orden_id}/primera-aprobacion"
    sin_aprobacion = flujo.ms3.get(ruta, headers=_headers())
    assert sin_aprobacion.status_code == 200, sin_aprobacion.text
    assert sin_aprobacion.json() == {
        "orden_id": flujo.orden_id,
        "aprobacion_registrada": False,
    }

    with flujo.db3() as db:
        version = db.scalar(select(VersionPresupuesto))
        db.add(DecisionPresupuesto(
            version=version, cliente_usuario_id=42,
            decision="aprobado", repuestos_disponibles=True,
        ))
        db.commit()

    aprobada = flujo.ms3.get(ruta, headers=_headers(99, NombreRol.ADMINISTRADOR))
    assert aprobada.status_code == 200, aprobada.text
    assert aprobada.json()["aprobacion_registrada"] is True
    assert flujo.ms3.get(ruta, headers=_headers(88)).status_code == 404


def test_envio_inicial_coordina_estado_historial_y_actor_administrador(flujo):
    # El mismo token que usa la petición: generar otro después podía cambiar
    # de segundo (iat/exp) y la comparación fallaba de forma intermitente.
    cabecera = _headers(99, NombreRol.ADMINISTRADOR)
    respuesta = _enviar_presupuesto_inicial(flujo, headers=cabecera)
    assert respuesta.status_code == 200, respuesta.text
    body = respuesta.json()
    aplicacion = body["aplicacion_en_orden"]
    assert body["efecto_en_orden"] == "esperando_aprobacion"
    assert aplicacion["estado_aplicado"] == ESPERANDO_APROBACION_PRESUPUESTO
    assert aplicacion["presupuesto_id"] == flujo.presupuesto_id
    estado, historial = _estado_y_historial(flujo)
    assert estado == ESPERANDO_APROBACION_PRESUPUESTO and len(historial) == 1
    registro = historial[0]
    assert (registro.estado_anterior, registro.estado_nuevo) == (2, 3)
    assert registro.envio_presupuesto_id == flujo.presupuesto_id
    assert registro.actor_usuario_id == 99 and registro.origen == "usuario"
    assert registro.decision_presupuesto_id is None
    assert registro.fecha_hora is not None
    assert all(headers["Authorization"] == cabecera["Authorization"]
               for _, _, headers in flujo.llamadas)


@pytest.mark.parametrize("fallo,historias_antes", [("antes", 0), ("verificacion", 0), ("despues", 1)])
def test_fallo_de_ms2_deja_envio_guardado_y_reintento_idempotente(flujo, fallo, historias_antes):
    flujo.fallo["modo"] = fallo
    respuesta = _enviar_presupuesto_inicial(flujo)
    assert respuesta.status_code == 503, respuesta.text
    body = respuesta.json()
    assert body["envio_confirmado"] is True and body["aplicacion_confirmada"] is False
    assert body["presupuesto_id"] == flujo.presupuesto_id
    assert body["reintento"] == (
        f"/api/presupuestos/{flujo.presupuesto_id}/envio-inicial/aplicacion"
    )
    with flujo.db3() as db:
        assert db.scalar(select(VersionPresupuesto)).enviado_en is not None
    assert len(_estado_y_historial(flujo)[1]) == historias_antes
    flujo.fallo["modo"] = None
    reintento = flujo.ms3.post(
        f"/presupuestos/{flujo.presupuesto_id}/envio-inicial/aplicacion",
        headers=_headers(99, NombreRol.ADMINISTRADOR),
    )
    assert reintento.status_code == 200, reintento.text
    assert reintento.json()["estado_aplicado"] == ESPERANDO_APROBACION_PRESUPUESTO
    assert _estado_y_historial(flujo)[0] == ESPERANDO_APROBACION_PRESUPUESTO
    assert len(_estado_y_historial(flujo)[1]) == 1


@pytest.mark.parametrize("decision,stock,esperado,motivo", [
    ("rechazado", 10, CANCELADO, "No autorizo el servicio"),
    ("aprobado", 10, EN_REPARACION, None),
    ("aprobado", 1, ESPERANDO_REPUESTOS, None),
])
def test_decision_coordina_estado_historial_actor_y_motivo(flujo, decision, stock, esperado, motivo):
    respuesta = _decidir(flujo, decision, stock)
    assert respuesta.status_code == 201, respuesta.text
    decision_id = respuesta.json()["decision_id"]
    estado, historial = _estado_y_historial(flujo)
    assert estado == esperado and len(historial) == 1
    assert historial[0].estado_anterior == ESPERANDO_APROBACION_PRESUPUESTO
    assert historial[0].estado_nuevo == esperado
    assert historial[0].decision_presupuesto_id == decision_id
    assert historial[0].actor_usuario_id == 42 and historial[0].origen == "usuario"
    assert historial[0].fecha_hora is not None
    assert historial[0].observacion == motivo
    with flujo.db3() as db:
        registro = db.get(DecisionPresupuesto, decision_id)
        assert registro.motivo == motivo
        assert registro.repuestos_disponibles == (None if decision == "rechazado" else stock >= 2)
    assert all(headers == flujo.llamadas[0][2] for _, _, headers in flujo.llamadas)
    hecho = flujo.ms3.get(f"/presupuestos/decisiones/{decision_id}", headers=_headers())
    assert set(hecho.json()) == {"decision_id", "orden_id", "cliente_usuario_id", "decision",
                                "primera_decision", "repuestos_disponibles", "motivo"}


def test_repetir_decision_aplicacion_y_retry_no_duplica_historial(flujo):
    primera = _decidir(flujo)
    decision_id = primera.json()["decision_id"]
    aplicada = primera.json()["aplicacion_en_orden"]
    assert _aplicar(flujo, decision_id).json() == aplicada
    reintento = flujo.ms3.post(f"/presupuestos/decisiones/{decision_id}/aplicacion", headers=_headers())
    assert reintento.status_code == 200 and reintento.json() == aplicada
    assert _decidir(flujo).status_code == 409
    assert len(_estado_y_historial(flujo)[1]) == 1
    with flujo.db3() as db:
        assert db.scalar(select(func.count()).select_from(DecisionPresupuesto)) == 1


@pytest.mark.parametrize("fallo,historias_antes", [("antes", 0), ("verificacion", 0), ("despues", 1)])
def test_fallo_ms2_conserva_decision_y_retry_aplica_una_sola_vez(flujo, fallo, historias_antes):
    flujo.fallo["modo"] = fallo
    respuesta = _decidir(flujo, "rechazado")
    assert respuesta.status_code == 503, respuesta.text
    body = respuesta.json()
    assert body["decision_registrada"] is True and body["aplicacion_confirmada"] is False
    decision_id = body["decision_id"]
    assert body["reintento"] == f"/api/presupuestos/decisiones/{decision_id}/aplicacion"
    with flujo.db3() as db:
        assert db.get(DecisionPresupuesto, decision_id).motivo == "No autorizo el servicio"
    assert len(_estado_y_historial(flujo)[1]) == historias_antes
    flujo.fallo["modo"] = None
    reintento = flujo.ms3.post(f"/presupuestos/decisiones/{decision_id}/aplicacion", headers=_headers())
    assert reintento.status_code == 200, reintento.text
    estado, historial = _estado_y_historial(flujo)
    assert estado == CANCELADO and len(historial) == 1
    assert _aplicar(flujo, decision_id).json() == reintento.json()
    with flujo.db3() as db:
        assert db.scalar(select(func.count()).select_from(DecisionPresupuesto)) == 1


def test_fallo_de_persistencia_ms2_hace_rollback_y_se_reintenta(flujo, monkeypatch):
    registrar = historial_ordenes.registrar_historial_estado
    def fallo(*args, **kwargs):
        raise SQLAlchemyError("Fallo simulado de persistencia")
    monkeypatch.setattr(historial_ordenes, "registrar_historial_estado", fallo)
    respuesta = _decidir(flujo)
    assert respuesta.status_code == 503
    assert _estado_y_historial(flujo) == (ESPERANDO_APROBACION_PRESUPUESTO, [])
    decision_id = respuesta.json()["decision_id"]
    monkeypatch.setattr(historial_ordenes, "registrar_historial_estado", registrar)
    assert _aplicar(flujo, decision_id).status_code == 200
    assert len(_estado_y_historial(flujo)[1]) == 1


def test_fallo_despues_del_flush_revierte_estado_e_historial_juntos(flujo):
    def fallar_despues_de_escribir(db, _contexto):
        if any(isinstance(objeto, HistorialEstado) for objeto in db.new):
            raise SQLAlchemyError("Fallo después de escribir el historial")

    event.listen(flujo.db2, "after_flush", fallar_despues_de_escribir)
    try:
        respuesta = _decidir(flujo)
    finally:
        event.remove(flujo.db2, "after_flush", fallar_despues_de_escribir)
    assert respuesta.status_code == 503
    assert respuesta.json()["estado_ms2"] == 500
    assert _estado_y_historial(flujo) == (ESPERANDO_APROBACION_PRESUPUESTO, [])
    assert _aplicar(flujo, respuesta.json()["decision_id"]).status_code == 200
    assert len(_estado_y_historial(flujo)[1]) == 1


@pytest.mark.parametrize("decision", ["aprobado", "rechazado"])
def test_modificacion_conserva_comportamiento_y_no_reaplica_transicion_inicial(flujo, decision):
    assert _decidir(flujo).status_code == 201
    estado_aprobado, historial_aprobado = _estado_y_historial(flujo)
    assert estado_aprobado == EN_REPARACION and len(historial_aprobado) == 1
    historial_aprobado = _firma_historial(historial_aprobado)
    with flujo.db3() as db:
        # PostgreSQL marca la versión vigente con un trigger al aprobar; SQLite
        # no ejecuta ese trigger, así que el fixture reproduce su efecto.
        db.scalar(select(VersionPresupuesto)).bloqueada_en = datetime.now(timezone.utc)
        db.commit()

    nueva_version = flujo.ms3.post(
        f"/presupuestos/{flujo.presupuesto_id}/versiones",
        json={}, headers=_headers(99, NombreRol.ADMINISTRADOR),
    )
    assert nueva_version.status_code == 201, nueva_version.text
    version = next(
        version for version in nueva_version.json()["versiones"]
        if version["numero"] == 2
    )
    assert version["es_modificacion"] is True

    llamadas_antes = len([llamada for llamada in flujo.llamadas if llamada[0] == "POST"])
    envio = flujo.ms3.post(
        f"/presupuestos/{flujo.presupuesto_id}/versiones/2/envio",
        headers=_headers(99, NombreRol.ADMINISTRADOR),
    )
    assert envio.status_code == 200, envio.text
    assert envio.json()["efecto_en_orden"] is None
    assert envio.json()["aplicacion_en_orden"] is None
    assert len([llamada for llamada in flujo.llamadas if llamada[0] == "POST"]) == llamadas_antes
    estado_actual, historial_actual = _estado_y_historial(flujo)
    assert estado_actual == estado_aprobado
    assert _firma_historial(historial_actual) == historial_aprobado

    body = {"decision": decision, "motivo": "Rechazo el trabajo adicional"}
    respuesta = flujo.ms3.post(
        f"/presupuestos/{flujo.presupuesto_id}/versiones/2/decision",
        json=body, headers=_headers(),
    )
    assert respuesta.status_code == 201, respuesta.text
    resultado = respuesta.json()
    assert resultado["aplicacion_en_orden"] is None
    assert resultado["efecto_en_orden"] == ("en_reparacion" if decision == "aprobado" else None)
    assert len([llamada for llamada in flujo.llamadas if llamada[0] == "POST"]) == llamadas_antes
    decision_id = resultado["decision_id"]
    assert _aplicar(flujo, decision_id).status_code == 409
    assert flujo.ms3.post(f"/presupuestos/decisiones/{decision_id}/aplicacion",
                         headers=_headers()).status_code == 409
    estado_actual, historial_actual = _estado_y_historial(flujo)
    assert estado_actual == estado_aprobado
    assert _firma_historial(historial_actual) == historial_aprobado


def test_stock_del_reintento_no_cambia_la_rama_persistida(flujo):
    flujo.fallo["modo"] = "antes"
    respuesta = _decidir(flujo, stock=10)
    decision_id = respuesta.json()["decision_id"]
    with flujo.db3() as db:
        db.get(Repuesto, flujo.repuesto_id).stock = 0
        db.commit()
    flujo.fallo["modo"] = None
    assert _aplicar(flujo, decision_id).status_code == 200
    assert _estado_y_historial(flujo)[0] == EN_REPARACION


def test_retry_despues_de_otro_estado_devuelve_aplicacion_original(flujo):
    resultado = _decidir(flujo).json()
    assert flujo.ms2.put(
        f"/ordenes/{flujo.orden_id}/mecanico", json={"mecanico_id": 50},
        headers=_headers(99, NombreRol.ADMINISTRADOR),
    ).status_code == 200
    assert flujo.ms2.patch(f"/ordenes/{flujo.orden_id}/estado", json={"estado_destino": LISTO},
                           headers=_headers(50, NombreRol.MECANICO)).status_code == 200
    flujo.fallo["modo"] = "verificacion"  # Un efecto ya guardado no necesita verificar MS3 otra vez.
    repetida = _aplicar(flujo, resultado["decision_id"])
    assert repetida.status_code == 200 and repetida.json() == resultado["aplicacion_en_orden"]
    estado, historial = _estado_y_historial(flujo)
    assert estado == LISTO and len(historial) == 2


@pytest.mark.parametrize("extra", [{"estado_destino": 8}, {"actor_usuario_id": 99},
                                     {"repuestos_disponibles": True}, {"evento": "rechazo_primer_presupuesto"}])
def test_no_acepta_hechos_actor_ni_destino_del_body(flujo, extra):
    assert _aplicar(flujo, 1, **extra).status_code == 422
    assert _estado_y_historial(flujo)[1] == []


@pytest.mark.parametrize("headers,esperado", [({}, 401), ({"Authorization": "Bearer invalido"}, 401),
                                             (None, 403)])
def test_aplicacion_protegida_por_jwt_y_rol(flujo, headers, esperado):
    if headers is None:
        headers = _headers(99, NombreRol.ADMINISTRADOR)
    assert _aplicar(flujo, 1, headers=headers).status_code == esperado


def test_decision_ajena_o_de_otra_orden_no_se_aplica(flujo):
    flujo.fallo["modo"] = "antes"
    decision_id = _decidir(flujo).json()["decision_id"]
    flujo.fallo["modo"] = None
    with flujo.db3() as db:
        # Hecho remoto de otra orden: MS2 debe comprobarlo, aunque el actor coincida.
        db.get(Presupuesto, flujo.presupuesto_id).orden_id = 999
        db.commit()
    assert _aplicar(flujo, decision_id).status_code == 404
    assert flujo.ms3.get(f"/presupuestos/decisiones/{decision_id}", headers=_headers(88)).status_code == 404
    assert _aplicar(flujo, decision_id, headers=_headers(88)).status_code == 404
    assert _estado_y_historial(flujo)[1] == []


def test_decision_de_otro_usuario_no_pasa_la_verificacion(flujo):
    with flujo.db3() as db:
        version = db.scalar(select(VersionPresupuesto))
        registro = DecisionPresupuesto(version=version, cliente_usuario_id=88,
                                       decision="aprobado", repuestos_disponibles=True)
        db.add(registro)
        db.commit()
        decision_id = registro.decision_id
    assert _aplicar(flujo, decision_id).status_code == 404
    assert _estado_y_historial(flujo)[1] == []


@pytest.mark.parametrize("usuario,esperado", [(42, 201), (88, 404)])
def test_cliente_multirol_solo_decide_presupuesto_de_su_orden(flujo, usuario, esperado):
    token = crear_token_acceso(
        usuario, [NombreRol.CLIENTE, NombreRol.ADMINISTRADOR],
        clave_secreta=settings_ms2.JWT_SECRET_KEY.get_secret_value(),
    )
    respuesta = flujo.ms3.post(
        f"/presupuestos/{flujo.presupuesto_id}/versiones/1/decision",
        json={"decision": "aprobado"},
        headers={"Authorization": f"Bearer {token}", "X-Orden-Propiedad-Verificada": "true"},
    )
    assert respuesta.status_code == esperado, respuesta.text
    with flujo.db3() as db:
        assert db.scalar(select(func.count()).select_from(DecisionPresupuesto)) == (usuario == 42)
    assert len(_estado_y_historial(flujo)[1]) == (usuario == 42)


def test_ms2_sin_confirmacion_de_propiedad_no_deja_decision_guardada(flujo, monkeypatch):
    get_original = httpx.get

    def ms2_anterior(url, **kwargs):
        respuesta = get_original(url, **kwargs)
        if "solo_propietario=true" in url:
            del respuesta.headers["X-Orden-Propiedad-Verificada"]
        return respuesta

    monkeypatch.setattr(httpx, "get", ms2_anterior)
    # La señal enviada por el cliente no sustituye la respuesta interna de MS2.
    respuesta = flujo.ms3.post(
        f"/presupuestos/{flujo.presupuesto_id}/versiones/1/decision",
        json={"decision": "aprobado"},
        headers={**_headers(), "X-Orden-Propiedad-Verificada": "true"},
    )
    assert respuesta.status_code == 503
    assert "decision_id" not in respuesta.json()  # Falló antes del commit en MS3.
    with flujo.db3() as db:
        assert db.scalar(select(func.count()).select_from(DecisionPresupuesto)) == 0
    assert _estado_y_historial(flujo) == (ESPERANDO_APROBACION_PRESUPUESTO, [])


def test_estado_incompatible_no_registra_decision_ni_historial(flujo):
    """SCRUM-525: MS3 lee el estado de la orden en MS2 antes de guardar la decisión.

    Con la orden fuera de "Esperando aprobación de presupuesto" responde 409 y no
    deja una decisión huérfana que MS2 nunca podría aplicar. (Si el estado cambia
    entre la verificación y la aplicación, sigue el camino 503 + reintento.)
    """
    with flujo.db2() as db:
        db.get(OrdenTrabajo, flujo.orden_id).estado_codigo = RECIBIDO
        db.commit()
    respuesta = _decidir(flujo)
    assert respuesta.status_code == 409
    assert "no está esperando la aprobación" in respuesta.json()["detail"]
    with flujo.db3() as db:
        assert db.scalar(select(func.count()).select_from(DecisionPresupuesto)) == 0
    assert _estado_y_historial(flujo) == (RECIBIDO, [])


def test_referencia_de_decision_es_unica_en_la_base(flujo):
    decision_id = _decidir(flujo).json()["decision_id"]
    with flujo.db2() as db:
        db.add(HistorialEstado(orden_id=flujo.orden_id, estado_anterior=3, estado_nuevo=5,
                               actor_usuario_id=42, origen="usuario", decision_presupuesto_id=decision_id))
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()
    assert len(_estado_y_historial(flujo)[1]) == 1


def test_aprobacion_historica_sin_snapshot_no_inventa_stock(flujo):
    with flujo.db3() as db:
        registro = DecisionPresupuesto(version=db.scalar(select(VersionPresupuesto)),
                                       cliente_usuario_id=42, decision="aprobado")
        db.add(registro)
        db.commit()
        decision_id = registro.decision_id
    consulta = flujo.ms3.get(f"/presupuestos/decisiones/{decision_id}", headers=_headers())
    assert consulta.status_code == 409
    assert _aplicar(flujo, decision_id).status_code == 409
    assert _estado_y_historial(flujo)[1] == []


@pytest.mark.parametrize("estado_inicial", [1, 2, 3])
def test_cancelacion_integrada_solicita_confirma_y_reintenta_sin_duplicados(
    flujo, estado_inicial,
):
    with flujo.db2() as db:
        db.get(OrdenTrabajo, flujo.orden_id).estado_codigo = estado_inicial
        db.commit()
    ruta = f"/ordenes/{flujo.orden_id}/cancelacion"
    solicitud = flujo.ms2.post(ruta, json={"motivo": " No continuar "}, headers=_headers())
    assert solicitud.status_code == 201, solicitud.text
    assert _estado_y_historial(flujo) == (estado_inicial, [])
    assert solicitud.json()["cliente_usuario_id"] == 42
    assert solicitud.json()["motivo"] == "No continuar"

    repetida = flujo.ms2.post(ruta, json={"motivo": "No continuar"}, headers=_headers())
    assert repetida.status_code == 200
    assert repetida.json() == solicitud.json()
    admin = _headers(99, NombreRol.ADMINISTRADOR)
    primera = flujo.ms2.post(f"{ruta}/confirmacion", headers=admin)
    segunda = flujo.ms2.post(f"{ruta}/confirmacion", headers=admin)
    assert primera.status_code == segunda.status_code == 200
    assert segunda.json() == primera.json()
    estado, historial = _estado_y_historial(flujo)
    assert estado == CANCELADO
    assert len(historial) == 1
    assert (historial[0].estado_anterior, historial[0].estado_nuevo) == (estado_inicial, CANCELADO)
    assert historial[0].actor_usuario_id == 99
    assert historial[0].observacion == "No continuar"
    with flujo.db2() as db:
        registro = db.scalar(select(SolicitudCancelacion))
        assert registro.cliente_usuario_id == 42
        assert registro.administrador_id == 99
        assert registro.estado == "confirmada" and registro.confirmada_en is not None
        eventos = {fila.tipo: fila.payload for fila in db.scalars(select(EventoOutbox))}
        assert eventos.keys() == {"orden.estado_cambiado", "orden.cancelada"}
        assert eventos["orden.estado_cambiado"]["estado_nuevo"] == CANCELADO
        assert eventos["orden.estado_cambiado"]["cliente_usuario_id"] == 42
        assert eventos["orden.cancelada"]["actor_usuario_id"] == 99
    pendientes = flujo.ms2.get("/ordenes/cancelaciones/pendientes", headers=admin)
    assert pendientes.status_code == 200 and pendientes.json() == []
    assert any("/primera-aprobacion" in url for _, url, _ in flujo.llamadas)


def test_inventario_sigue_disponible_antes_de_migrar_y_configurar_ms3(flujo, monkeypatch):
    monkeypatch.setattr(settings_ms3, "MS2_CANCELACION_SECRET", None)
    with flujo.db3() as db:
        OrdenCancelada.__table__.drop(db.get_bind())

    admin = _headers(99, NombreRol.ADMINISTRADOR)
    respuesta = flujo.ms3.post("/inventario/movimientos", json={
        "repuesto_id": flujo.repuesto_id, "orden_id": flujo.orden_id,
        "tipo": "compromiso", "cantidad": 1, "clave_operacion": "antes-de-migrar",
    }, headers=admin)
    assert respuesta.status_code == 201, respuesta.text
    assert _decidir(flujo).status_code == 201


@pytest.mark.parametrize("origen,actor", [("rechazo", 42), ("confirmacion", 99)])
def test_cancelar_publica_y_libera_stock_aun_si_ms3_debe_reintentarse(
    flujo, monkeypatch, origen, actor,
):
    secreto = "c" * 40
    admin = _headers(99, NombreRol.ADMINISTRADOR)
    monkeypatch.setattr(settings_ms2, "EVENT_SHARED_SECRET", SecretStr("n" * 40))
    monkeypatch.setattr(settings_ms2, "MS3_CANCELACION_SECRET", SecretStr(secreto))
    monkeypatch.setattr(settings_ms3, "MS2_CANCELACION_SECRET", SecretStr(secreto))
    monkeypatch.setattr(publicador_eventos, "SessionLocal", flujo.db2)
    movimiento = {
        "repuesto_id": flujo.repuesto_id, "orden_id": flujo.orden_id,
        "tipo": "compromiso", "cantidad": 3, "clave_operacion": "manual-antes",
    }
    ruta_movimientos = "/inventario/movimientos"
    assert flujo.ms3.post(ruta_movimientos, json=movimiento, headers=admin).status_code == 201
    consumo = {**movimiento, "tipo": "consumo", "cantidad": 1, "clave_operacion": "consumo-previo"}
    assert flujo.ms3.post(ruta_movimientos, json=consumo, headers=admin).status_code == 201
    if origen == "rechazo":
        respuesta = flujo.ms3.post(
            f"/presupuestos/{flujo.presupuesto_id}/versiones/1/decision",
            json={"decision": "rechazado", "motivo": "No continuar", "confirmar_cancelacion": True},
            headers=_headers(),
        )
        assert respuesta.status_code == 201, respuesta.text
    else:
        ruta = f"/ordenes/{flujo.orden_id}/cancelacion"
        assert flujo.ms2.post(ruta, json={"motivo": "No continuar"}, headers=_headers()).status_code == 201
        assert flujo.ms2.post(f"{ruta}/confirmacion", headers=admin).status_code == 200

    ruta_stock = f"/inventario/stock/{flujo.repuesto_id}"
    assert _estado_y_historial(flujo)[0] == CANCELADO
    assert flujo.ms3.get(ruta_stock, headers=admin).json()["comprometido"] == 2

    ruta_evento = "/interno/eventos/ordenes/cancelacion"
    modo = "caida"

    def responder(request):
        assert request.url == f"http://ms3-prueba{ruta_evento}"
        payload = json.loads(request.content)
        assert payload["actor_usuario_id"] == actor
        assert request.headers["X-Service-Token"] == secreto
        if modo == "caida":
            return httpx.Response(503)
        if modo == "respuesta_perdida":
            assert flujo.ms3.post(ruta_evento, json=payload, headers=admin).status_code == 401
        respuesta = flujo.ms3.post(ruta_evento, json=payload, headers=dict(request.headers))
        assert respuesta.status_code == 200, respuesta.text
        if modo == "respuesta_perdida":
            raise httpx.ReadTimeout("respuesta perdida tras guardar")
        return httpx.Response(200, json=respuesta.json())

    async def publicar():
        async with httpx.AsyncClient(transport=httpx.MockTransport(responder)) as cliente:
            assert await publicador_eventos.publicar_siguiente_evento(cliente)

    for modo in ("caida", "respuesta_perdida", "entregado"):
        with flujo.db2() as db:
            evento = db.scalars(select(EventoOutbox).where(EventoOutbox.tipo == "orden.cancelada")).one()
            evento.proxima_tentativa_en = datetime(2000, 1, 1, tzinfo=timezone.utc)
            db.commit()
        asyncio.run(publicar())
        with flujo.db2() as db:
            evento = db.scalars(select(EventoOutbox).where(EventoOutbox.tipo == "orden.cancelada")).one()
            assert (evento.publicado_en is not None) == (modo == "entregado")
            assert (evento.ultimo_error is None) == (modo == "entregado")
        stock = flujo.ms3.get(ruta_stock, headers=admin).json()
        assert (stock["stock"], stock["comprometido"], stock["disponible"]) == (
            9, 2 if modo == "caida" else 0, 7 if modo == "caida" else 9,
        )

    respuesta = flujo.ms3.get(f"{ruta_movimientos}?orden_id={flujo.orden_id}", headers=admin)
    liberaciones = [m for m in respuesta.json()["movimientos"] if m["tipo"] == "liberacion"]
    assert [(m["cantidad"], m["registrado_por_id"]) for m in liberaciones] == [(2, actor)]
    assert flujo.ms3.post(ruta_movimientos, json=movimiento, headers=admin).status_code == 200
    nuevo = {**movimiento, "clave_operacion": "manual-despues"}
    assert flujo.ms3.post(ruta_movimientos, json=nuevo, headers=admin).status_code == 409


@pytest.mark.parametrize("solicitud_previa", [False, True])
def test_cancelacion_rechaza_aprobacion_persistida_aunque_ms2_no_haya_avanzado(
    flujo, solicitud_previa,
):
    ruta = f"/ordenes/{flujo.orden_id}/cancelacion"
    if solicitud_previa:
        solicitud = flujo.ms2.post(ruta, json={"motivo": "No continuar"}, headers=_headers())
        assert solicitud.status_code == 201
    flujo.fallo["modo"] = "antes"
    aprobacion = _decidir(flujo)
    assert aprobacion.status_code == 503
    assert _estado_y_historial(flujo) == (ESPERANDO_APROBACION_PRESUPUESTO, [])
    # MS3 ya confirmó una aprobación; el estado rezagado de MS2 no habilita cancelar.
    if solicitud_previa:
        respuesta = flujo.ms2.post(
            f"{ruta}/confirmacion", headers=_headers(99, NombreRol.ADMINISTRADOR),
        )
    else:
        respuesta = flujo.ms2.post(ruta, json={"motivo": "No continuar"}, headers=_headers())
    assert respuesta.status_code == 409, respuesta.text
    assert "aprobación inicial" in respuesta.json()["detail"]
    assert _estado_y_historial(flujo) == (ESPERANDO_APROBACION_PRESUPUESTO, [])
    with flujo.db2() as db:
        registro = db.scalar(select(SolicitudCancelacion))
        if solicitud_previa:
            assert registro.estado == "pendiente" and registro.administrador_id is None
        else:
            assert registro is None
        assert db.scalar(select(func.count()).select_from(EventoOutbox)) == 0


def test_cancelacion_sin_verificacion_ms3_conserva_solicitud_pendiente(flujo):
    ruta = f"/ordenes/{flujo.orden_id}/cancelacion"
    assert flujo.ms2.post(ruta, json={"motivo": "No continuar"}, headers=_headers()).status_code == 201
    flujo.fallo["modo"] = "verificacion"
    respuesta = flujo.ms2.post(
        f"{ruta}/confirmacion", headers=_headers(99, NombreRol.ADMINISTRADOR),
    )
    assert respuesta.status_code == 503
    assert _estado_y_historial(flujo) == (ESPERANDO_APROBACION_PRESUPUESTO, [])
    with flujo.db2() as db:
        registro = db.scalar(select(SolicitudCancelacion))
        assert registro.estado == "pendiente" and registro.confirmada_en is None
        assert db.scalar(select(func.count()).select_from(EventoOutbox)) == 0


def test_cancelacion_fallo_tras_flush_revierte_confirmacion_estado_historial_y_evento(
    flujo, monkeypatch,
):
    ruta = f"/ordenes/{flujo.orden_id}/cancelacion"
    assert flujo.ms2.post(ruta, json={"motivo": "No continuar"}, headers=_headers()).status_code == 201
    registrar = historial_ordenes.registrar_historial_estado

    def fallar_tras_escribir(db, **datos):
        registrar(db, **datos)
        db.flush()
        raise SQLAlchemyError("Fallo simulado después de escribir todos los registros")

    monkeypatch.setattr(historial_ordenes, "registrar_historial_estado", fallar_tras_escribir)
    admin = _headers(99, NombreRol.ADMINISTRADOR)
    respuesta = flujo.ms2.post(f"{ruta}/confirmacion", headers=admin)
    assert respuesta.status_code == 500
    assert _estado_y_historial(flujo) == (ESPERANDO_APROBACION_PRESUPUESTO, [])
    with flujo.db2() as db:
        registro = db.scalar(select(SolicitudCancelacion))
        assert registro.estado == "pendiente"
        assert registro.administrador_id is None and registro.confirmada_en is None
        assert db.scalar(select(func.count()).select_from(EventoOutbox)) == 0
    monkeypatch.setattr(historial_ordenes, "registrar_historial_estado", registrar)
    assert flujo.ms2.post(f"{ruta}/confirmacion", headers=admin).status_code == 200


@pytest.mark.parametrize("usuario,rol", [(42, NombreRol.CLIENTE), (50, NombreRol.MECANICO)])
def test_cancelacion_cliente_y_mecanico_no_pueden_confirmar_ni_listar_pendientes(
    flujo, usuario, rol,
):
    ruta = f"/ordenes/{flujo.orden_id}/cancelacion"
    assert flujo.ms2.post(ruta, json={"motivo": "No continuar"}, headers=_headers()).status_code == 201
    headers = _headers(usuario, rol)
    assert flujo.ms2.post(f"{ruta}/confirmacion", headers=headers).status_code == 403
    assert flujo.ms2.get("/ordenes/cancelaciones/pendientes", headers=headers).status_code == 403
    assert _estado_y_historial(flujo) == (ESPERANDO_APROBACION_PRESUPUESTO, [])
