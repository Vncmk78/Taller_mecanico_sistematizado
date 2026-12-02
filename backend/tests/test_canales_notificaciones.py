"""Canales persistentes, reintentos y propiedad de los dispositivos."""

from datetime import datetime, timedelta, timezone
from uuid import uuid4
import pytest
from pydantic import SecretStr
from sqlalchemy import select, func
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import sessionmaker
from services.ms1_auth.infrastructure.config import settings
from services.ms1_auth.adapters.outbound.persistence.models import (
    DispositivoPush,
    EntregaNotificacion,
    IntentoEntrega,
    Notificacion,
    Usuario,
)
from services.ms1_auth.services import autenticacion
from services.ms1_auth.services import entregas_notificaciones as cola
from services.ms1_auth.adapters.outbound.integrations import proveedores_notificaciones as proveedores
from test_notificaciones_api import _crear_cliente, _evento, _jwt

SECRETO = "secreto-exclusivo-de-pruebas-canales-123456"
TOKEN = "token-fcm-exclusivo-de-pruebas-" + str(uuid4())


def auth(uid=7):
    return {"Authorization": "Bearer " + _jwt(uid)}


def aviso(api, db, monkeypatch):
    _crear_cliente(db, 7)
    monkeypatch.setattr(settings, "EVENT_SHARED_SECRET", SecretStr(SECRETO))
    r = api.post(
        "/interno/eventos/ordenes/estado", json=_evento(), headers={"X-Service-Token": SECRETO}
    )
    assert r.status_code == 200
    return r.json()["notificacion_id"]


def worker(db, monkeypatch):
    monkeypatch.setattr(cola, "SessionLocal", sessionmaker(db.get_bind(), expire_on_commit=False))


def estado(db, nid, canal="correo"):
    db.expire_all()
    return db.scalar(
        select(EntregaNotificacion).where(
            EntregaNotificacion.notificacion_id == nid, EntregaNotificacion.canal == canal
        )
    )


def test_registro_cliente_encola_un_solo_correo_y_el_worker_lo_envia(api, db, monkeypatch):
    datos = {"email": "cliente@example.com", "password": "ClaveSegura123!", "full_name": "Cliente Nuevo"}
    worker(db, monkeypatch)
    enviados = []
    monkeypatch.setattr(
        proveedores, "enviar_correo", lambda *args: enviados.append(args) or "smtp-bienvenida",
    )

    registro = api.post("/auth/register", json=datos)
    assert registro.status_code == 201
    assert api.post("/auth/register", json=datos).status_code == 409
    assert enviados == []
    aviso, = db.scalars(select(Notificacion)).all()
    entrega, = db.scalars(select(EntregaNotificacion)).all()
    assert aviso.destinatario_id == registro.json()["id"]
    assert aviso.tipo == "cliente.registrado"
    assert (entrega.canal, entrega.estado) == ("correo", "pendiente")
    assert "Iniciar sesión" in aviso.mensaje
    assert datos["password"] not in aviso.mensaje
    assert cola.procesar_siguiente()
    assert not cola.procesar_siguiente()
    assert enviados == [(datos["email"], aviso.titulo, aviso.mensaje, str(aviso.evento_id))]
    assert estado(db, aviso.notificacion_id).estado == "aceptada"


def test_fallo_de_cola_revierte_el_registro_y_su_bienvenida(api, db, monkeypatch):
    encolar = autenticacion.encolar_bienvenida_cliente

    def fallar_despues_de_encolar(db, *, usuario_id):
        encolar(db, usuario_id=usuario_id)
        db.flush()
        raise SQLAlchemyError("fallo de persistencia simulado")

    monkeypatch.setattr(autenticacion, "encolar_bienvenida_cliente", fallar_despues_de_encolar)
    respuesta = api.post("/auth/register", json={
        "email": "cliente@example.com", "password": "ClaveSegura123!", "full_name": "Cliente Nuevo",
    })
    assert respuesta.status_code == 500
    for modelo in (Usuario, Notificacion, EntregaNotificacion):
        assert db.scalar(select(func.count()).select_from(modelo)) == 0


@pytest.mark.parametrize(
    "anterior,nuevo,nombre,detalle",
    [
        (None, 1, "Recibido", "El taller confirmó el ingreso"),
        (1, 2, "Esperando diagnóstico", "El taller asignó un mecánico"),
        (2, 3, "Esperando aprobación de presupuesto", "El taller envió tu presupuesto"),
        (3, 4, "Esperando repuestos", "El taller espera los repuestos"),
        (4, 5, "En reparación", "Tu vehículo entró en reparación"),
        (5, 6, "Listo", "Coordina el retiro"),
        (6, 7, "Entregado", "El taller registró la entrega"),
        (3, 8, "Cancelado", "coordina la devolución"),
    ],
)
def test_cambio_de_estado_comparte_el_aviso_detallado_en_bandeja_y_correo(
    api, db, monkeypatch, anterior, nuevo, nombre, detalle
):
    _crear_cliente(db, 7)
    monkeypatch.setattr(settings, "EVENT_SHARED_SECRET", SecretStr(SECRETO))
    evento = {**_evento(), "estado_anterior": anterior, "estado_nuevo": nuevo}
    respuesta = api.post(
        "/interno/eventos/ordenes/estado",
        json=evento,
        headers={"X-Service-Token": SECRETO},
    )
    assert respuesta.status_code == 200
    notificacion_id = respuesta.json()["notificacion_id"]

    bandeja = api.get("/notificaciones", headers=auth())
    assert bandeja.status_code == 200
    notificacion, = bandeja.json()
    assert notificacion["notificacion_id"] == notificacion_id
    assert notificacion["titulo"] == f"Orden #{evento['orden_id']} · {nombre}"
    assert detalle in notificacion["mensaje"]

    worker(db, monkeypatch)
    enviados = []
    monkeypatch.setattr(
        proveedores, "enviar_correo", lambda *args: enviados.append(args) or "smtp-ok"
    )
    assert cola.procesar_siguiente()
    assert enviados == [
        (
            "cliente-7@example.com",
            notificacion["titulo"],
            notificacion["mensaje"],
            evento["evento_id"],
        )
    ]
    assert estado(db, notificacion_id).estado == "aceptada"


def test_avisos_y_canales_se_guardan_juntos_sin_duplicar_recibo(api, db, monkeypatch):
    nid = aviso(api, db, monkeypatch)
    assert db.scalar(select(func.count()).select_from(Notificacion)) == 1
    assert estado(db, nid).estado == "pendiente"
    assert estado(db, nid, "push").estado == "sin_dispositivo"
    assert api.get(f"/notificaciones/{nid}/entregas", headers=auth()).status_code == 200
    _crear_cliente(db, 8)
    assert api.get(f"/notificaciones/{nid}/entregas", headers=auth(8)).status_code == 404
    assert api.post(f"/notificaciones/{nid}/reintentos", headers=auth(8)).status_code == 404
    assert api.get(f"/notificaciones/{nid}/entregas").status_code == 401
    n = db.get(Notificacion, nid)
    cola.encolar_canales(db, n)
    db.commit()
    assert db.scalar(select(func.count()).select_from(EntregaNotificacion)) == 2


def test_sin_proveedor_no_afirma_envio_y_conserva_el_intento(api, db, monkeypatch):
    nid = aviso(api, db, monkeypatch)
    worker(db, monkeypatch)
    monkeypatch.setattr(settings, "SMTP_HOST", None)
    assert cola.procesar_siguiente()
    e = estado(db, nid)
    assert e.estado == "sin_configuracion" and e.intentos == 1 and e.aceptada_en is None
    i = db.scalar(select(IntentoEntrega))
    assert i.resultado == "sin_configuracion" and i.finalizado_en
    assert not cola.procesar_siguiente()
    assert api.get("/notificaciones", headers=auth()).json()[0]["notificacion_id"] == nid


def test_fallo_y_recuperacion_sin_duplicar_aviso_y_sin_reenviar_aceptado(api, db, monkeypatch):
    nid = aviso(api, db, monkeypatch)
    worker(db, monkeypatch)

    def fallo(*args):
        raise proveedores.FalloCanal("smtp_sin_confirmacion")

    monkeypatch.setattr(proveedores, "enviar_correo", fallo)
    assert cola.procesar_siguiente()
    assert estado(db, nid).estado == "fallida"
    enviados = []
    monkeypatch.setattr(
        proveedores, "enviar_correo", lambda *args: enviados.append(args) or "message-id-estable"
    )
    r = api.post(f"/notificaciones/{nid}/reintentos", headers=auth())
    assert r.status_code == 200
    assert cola.procesar_siguiente()
    assert estado(db, nid).estado == "aceptada" and estado(db, nid).intentos == 2
    assert db.scalar(select(func.count()).select_from(Notificacion)) == 1
    assert db.scalar(select(func.count()).select_from(IntentoEntrega)) == 2
    api.post(f"/notificaciones/{nid}/reintentos", headers=auth())
    assert not cola.procesar_siguiente() and len(enviados) == 1
    assert "message-id-estable" == estado(db, nid).proveedor_id


def test_registro_propiedad_idempotencia_y_cierre_de_dispositivo(api, db):
    _crear_cliente(db, 7)
    _crear_cliente(db, 8)
    body = {"token": TOKEN, "plataforma": "android"}
    r = api.post("/notificaciones/dispositivos", headers=auth(), json=body)
    assert r.status_code == 201 and "token" not in r.json()
    did = r.json()["dispositivo_id"]
    r2 = api.post("/notificaciones/dispositivos", headers=auth(), json=body)
    assert r2.status_code == 200 and r2.json()["dispositivo_id"] == did
    assert len(api.get("/notificaciones/dispositivos", headers=auth()).json()) == 1
    assert api.get("/notificaciones/dispositivos", headers=auth(8)).json() == []
    assert api.delete(f"/notificaciones/dispositivos/{did}", headers=auth(8)).status_code == 404
    assert api.delete(f"/notificaciones/dispositivos/{did}", headers=auth()).status_code == 204
    assert api.delete(f"/notificaciones/dispositivos/{did}", headers=auth()).status_code == 204
    assert api.get("/notificaciones/dispositivos", headers=auth()).json()[0]["activo"] is False


def test_dispositivos_paginados_con_total(api, db):
    _crear_cliente(db, 7)
    registrados = []
    for indice in range(3):
        r = api.post(
            "/notificaciones/dispositivos",
            headers=auth(),
            json={
                "token": f"token-paginado-{indice}-{uuid4()}",
                "plataforma": "android",
            },
        )
        assert r.status_code == 201, r.text
        registrados.append(r.json()["dispositivo_id"])

    pagina = api.get(
        "/notificaciones/dispositivos",
        params={"limite": 2, "desde": 1},
        headers=auth(),
    )

    assert pagina.status_code == 200
    assert pagina.headers["x-total-count"] == "3"
    assert [d["dispositivo_id"] for d in pagina.json()] == registrados[1:]


@pytest.mark.parametrize(
    "params",
    [{"limite": 0}, {"limite": 101}, {"desde": -1}],
)
def test_dispositivos_rechazan_paginacion_invalida(api, db, params):
    _crear_cliente(db, 7)

    respuesta = api.get(
        "/notificaciones/dispositivos", params=params, headers=auth()
    )

    assert respuesta.status_code == 422


def test_dispositivos_vacios_y_desde_fuera_de_rango(api, db):
    _crear_cliente(db, 7)

    vacia = api.get("/notificaciones/dispositivos", headers=auth())
    assert vacia.status_code == 200
    assert vacia.json() == []
    assert vacia.headers["x-total-count"] == "0"

    api.post(
        "/notificaciones/dispositivos",
        headers=auth(),
        json={"token": f"token-vacio-{uuid4()}", "plataforma": "android"},
    )
    fuera_de_rango = api.get(
        "/notificaciones/dispositivos",
        params={"desde": 999},
        headers=auth(),
    )
    assert fuera_de_rango.status_code == 200
    assert fuera_de_rango.json() == []
    assert fuera_de_rango.headers["x-total-count"] == "1"


def test_entregas_paginadas_con_total(api, db, monkeypatch):
    nid = aviso(api, db, monkeypatch)

    pagina = api.get(
        f"/notificaciones/{nid}/entregas",
        params={"limite": 1, "desde": 1},
        headers=auth(),
    )

    assert pagina.status_code == 200
    assert pagina.headers["x-total-count"] == "2"
    assert len(pagina.json()) == 1

    for params in ({"limite": 0}, {"limite": 101}, {"desde": -1}):
        respuesta = api.get(
            f"/notificaciones/{nid}/entregas", params=params, headers=auth()
        )
        assert respuesta.status_code == 422


def test_entregas_desde_fuera_de_rango_devuelve_vacio_y_conserva_el_total(
    api, db, monkeypatch
):
    nid = aviso(api, db, monkeypatch)

    respuesta = api.get(
        f"/notificaciones/{nid}/entregas",
        params={"limite": 1, "desde": 999},
        headers=auth(),
    )

    assert respuesta.status_code == 200
    assert respuesta.json() == []
    assert respuesta.headers["x-total-count"] == "2"


def test_cambio_de_cuenta_en_mismo_dispositivo_no_entrega_avisos_del_anterior(api, db, monkeypatch):
    _crear_cliente(db, 8)
    nid = aviso(api, db, monkeypatch)
    worker(db, monkeypatch)
    body = {"token": TOKEN, "plataforma": "android"}
    api.post("/notificaciones/dispositivos", headers=auth(), json=body)
    api.post(f"/notificaciones/{nid}/reintentos", headers=auth())
    api.post("/notificaciones/dispositivos", headers=auth(8), json=body)
    enviados = []
    monkeypatch.setattr(proveedores, "enviar_correo", lambda *args: "correo-ok")
    monkeypatch.setattr(proveedores, "enviar_push", lambda *args: enviados.append(args) or "fcm-ok")
    assert cola.procesar_siguiente()
    assert cola.procesar_siguiente()
    db.expire_all()
    push = db.scalar(
        select(EntregaNotificacion).where(
            EntregaNotificacion.notificacion_id == nid,
            EntregaNotificacion.dispositivo_id.is_not(None),
        )
    )
    assert push.estado == "omitida" and enviados == []


def test_fcm_no_registrado_desactiva_token_sin_tocar_aviso(api, db, monkeypatch):
    nid = aviso(api, db, monkeypatch)
    worker(db, monkeypatch)
    api.post(
        "/notificaciones/dispositivos",
        headers=auth(),
        json={"token": TOKEN, "plataforma": "android"},
    )
    api.post(f"/notificaciones/{nid}/reintentos", headers=auth())
    monkeypatch.setattr(proveedores, "enviar_correo", lambda *args: "correo-ok")

    def fallo(*args):
        raise proveedores.FalloCanal("fcm_token_no_registrado", desactivar_dispositivo=True)

    monkeypatch.setattr(proveedores, "enviar_push", fallo)
    assert cola.procesar_siguiente()
    assert cola.procesar_siguiente()
    db.expire_all()
    assert db.scalar(select(DispositivoPush)).activo is False
    assert db.get(Notificacion, nid) is not None


def test_mismo_trabajo_reclamado_no_se_envia_otra_vez(api, db, monkeypatch):
    nid = aviso(api, db, monkeypatch)
    worker(db, monkeypatch)
    e = estado(db, nid)
    e.estado = "procesando"
    e.lease_token = uuid4()
    e.lease_hasta = datetime.now(timezone.utc) + timedelta(seconds=60)
    db.commit()
    enviados = []
    monkeypatch.setattr(proveedores, "enviar_correo", lambda *args: enviados.append(args))
    assert not cola.procesar_siguiente() and enviados == []
