"""Pruebas de la documentación OpenAPI/Swagger de la Gateway.

Verifican que `/openapi.json` publica los endpoints reales de Auth,
Vehículos, Órdenes y Evidencias con sus contratos y seguridad, que el proxy
genérico no aparece, y que las copias de `gateway/contratos` no se
desactualizan respecto a los esquemas reales de MS1, MS2 y MS4.
"""
from __future__ import annotations

import pytest
from fastapi.openapi.models import OpenAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr

from gateway.contratos import auth as contratos_auth
from gateway.contratos import clientes as contratos_clientes
from gateway.contratos import evidencias as contratos_evidencias
from gateway.contratos import inventario as contratos_inventario
from gateway.contratos import ordenes as contratos_ordenes
from gateway.contratos import nuevas_atenciones as contratos_nuevas_atenciones
from gateway.contratos import vehiculos as contratos_vehiculos
from gateway.main import app
from gateway.contratos import catalogo as contratos_catalogo
from gateway.contratos import inventario as contratos_inventario
from gateway.contratos import presupuestos as contratos_presupuestos
from services.ms1_auth.adapters.inbound.http.schemas.auth import (
    LoginSolicitud as Ms1LoginSolicitud,
    RolAsignarSolicitud as Ms1RolAsignarSolicitud,
    RegistroClienteSolicitud as Ms1RegistroClienteSolicitud,
    TokenRespuesta as Ms1TokenRespuesta,
    UsuarioRespuesta as Ms1UsuarioRespuesta,
)
from services.ms1_auth.adapters.inbound.http.schemas.notificacion import (
    NotificacionRespuesta as Ms1NotificacionRespuesta,
)
from services.ms2_taller.infrastructure.config import settings as ms2_settings
from services.ms2_taller.infrastructure.database import get_db as get_db_ms2
from services.ms2_taller.main import app as ms2_app
from services.ms2_taller.adapters.outbound.persistence.models.estado_orden import ESTADOS_ORDEN
from services.ms2_taller.adapters.inbound.http.schemas.cliente import (
    PerfilClientePreparar as Ms2PerfilClientePreparar,
    PerfilClienteRespuesta as Ms2PerfilClienteRespuesta,
)
from services.ms2_taller.adapters.inbound.http.schemas.vehiculo import (
    VehiculoActualizar as Ms2VehiculoActualizar,
    VehiculoCrear as Ms2VehiculoCrear,
    VehiculoRespuesta as Ms2VehiculoRespuesta,
)
from services.ms2_taller.adapters.inbound.http.schemas.orden import (
    AsignacionMecanicoActualizar as Ms2AsignacionMecanicoActualizar,
    CapacidadMecanicoActualizar as Ms2CapacidadMecanicoActualizar,
    CapacidadMecanicoRespuesta as Ms2CapacidadMecanicoRespuesta,
    MecanicoSobreLimite as Ms2MecanicoSobreLimite,
    CupoDiarioIngresosActualizar as Ms2CupoDiarioIngresosActualizar,
    CupoDiarioIngresosRespuesta as Ms2CupoDiarioIngresosRespuesta,
    CambioEstadoSolicitud as Ms2CambioEstadoSolicitud,
    CancelacionClienteSolicitud as Ms2CancelacionClienteSolicitud,
    SolicitudCancelacionRespuesta as Ms2SolicitudCancelacionRespuesta,
    EntregaSolicitud as Ms2EntregaSolicitud,
    DevolucionSolicitud as Ms2DevolucionSolicitud,
    DevolucionOrdenRespuesta as Ms2DevolucionOrdenRespuesta,
    HistorialEstadoRespuesta as Ms2HistorialEstadoRespuesta,
    OrdenCrear as Ms2OrdenCrear,
    OrdenRespuesta as Ms2OrdenRespuesta,
)
from services.ms2_taller.adapters.inbound.http.schemas.bitacora import (
    BitacoraCrear as Ms2BitacoraCrear,
    BitacoraRespuesta as Ms2BitacoraRespuesta,
    RepuestoBitacoraEntrada as Ms2RepuestoBitacoraEntrada,
    RepuestoBitacoraRespuesta as Ms2RepuestoBitacoraRespuesta,
)
from services.ms4_evidencias.adapters.inbound.http.schemas.evidencia import (
    DatosRecepcion as Ms4DatosRecepcion,
    EvidenciaLeida as Ms4EvidenciaLeida,
    UrlDescarga as Ms4UrlDescarga,
)
from services.ms3_presupuestos.adapters.inbound.http.schemas.inventario import (
    RepuestoReservado as Ms3RepuestoReservado,
    DisponibilidadRepuestosRespuesta as Ms3DisponibilidadRepuestosRespuesta,
)
from services.ms2_taller.adapters.inbound.http.schemas import nueva_atencion as ms2_nuevas_atenciones
from shared.auth import NombreRol, crear_token_acceso
from shared.openapi_ordenes import ESTADOS_DOCUMENTADOS
from gateway.contratos import entregas_notificaciones as contratos_entregas
from services.ms1_auth.adapters.inbound.http.schemas import entrega_notificacion as ms1_entregas

import services.ms3_presupuestos.adapters.inbound.http.schemas.catalogo as ms3_catalogo  # noqa: E402
import services.ms3_presupuestos.adapters.inbound.http.schemas.inventario as ms3_inventario  # noqa: E402
import services.ms3_presupuestos.adapters.inbound.http.schemas.presupuesto as ms3_presupuesto  # noqa: E402
from pydantic import BaseModel  # noqa: E402

# Cada modelo de MS3 tiene su copia con el mismo nombre en gateway/contratos.
_PARES_MS3 = [
    (getattr(copia, nombre), real_modelo)
    for copia, real in (
        (contratos_entregas, ms1_entregas),
        (contratos_catalogo, ms3_catalogo),
        (contratos_inventario, ms3_inventario),
        (contratos_presupuestos, ms3_presupuesto),
    )
    for nombre, real_modelo in vars(real).items()
    if isinstance(real_modelo, type)
    and issubclass(real_modelo, BaseModel)
    and real_modelo.__module__ == real.__name__
]

_ENDPOINTS_ESPERADOS = {
    ("/api/auth/register", "post"),
    ("/api/auth/login", "post"),
    ("/api/auth/me", "get"),
    ("/api/clientes/perfil", "post"),
    ("/api/clientes/perfil", "get"),
    ("/api/notificaciones", "get"),
    ("/api/notificaciones/dispositivos", "post"),
    ("/api/notificaciones/dispositivos", "get"),
    ("/api/notificaciones/dispositivos/{dispositivo_id}", "delete"),
    ("/api/notificaciones/{notificacion_id}/entregas", "get"),
    ("/api/notificaciones/{notificacion_id}/reintentos", "post"),
    ("/api/notificaciones/leer-todas", "patch"),
    ("/api/notificaciones/{notificacion_id}/leer", "patch"),
    ("/api/inventario/ordenes/{orden_id}/disponibilidad", "post"),
    ("/api/vehiculos", "post"),
    ("/api/vehiculos", "get"),
    ("/api/vehiculos/asignados", "get"),
    ("/api/vehiculos/{vehiculo_id}", "get"),
    ("/api/vehiculos/{vehiculo_id}", "patch"),
    ("/api/ordenes", "post"),
    ("/api/ordenes", "get"),
    ("/api/ordenes/{orden_id}", "get"),
    ("/api/ordenes/{orden_id}/mecanico", "put"),
    ("/api/ordenes/configuracion/capacidad/mecanicos", "get"),
    ("/api/ordenes/configuracion/capacidad/mecanicos", "put"),
    ("/api/ordenes/configuracion/capacidad/ingresos-diarios", "get"),
    ("/api/ordenes/configuracion/capacidad/ingresos-diarios", "put"),
    ("/api/ordenes/{orden_id}/historial", "get"),
    ("/api/ordenes/vehiculo/{vehiculo_id}/historial", "get"),
    ("/api/ordenes/{orden_id}/bitacora", "get"),
    ("/api/ordenes/{orden_id}/bitacora", "post"),
    ("/api/ordenes/{orden_id}/estado", "patch"),
    ("/api/ordenes/{orden_id}/entrega", "post"),
    ("/api/ordenes/{orden_id}/devolucion", "post"),
    ("/api/ordenes/{orden_id}/nueva-atencion", "post"),
    ("/api/ordenes/nuevas-atenciones", "get"),
    ("/api/ordenes/nuevas-atenciones/{solicitud_id}", "get"),
    ("/api/ordenes/nuevas-atenciones/{solicitud_id}/revision", "post"),
    ("/api/ordenes/nuevas-atenciones/{solicitud_id}/orden", "post"),
    ("/api/ordenes/{orden_id}/cancelacion", "post"),
    ("/api/ordenes/cancelaciones/pendientes", "get"),
    ("/api/ordenes/{orden_id}/cancelacion/confirmacion", "post"),
    ("/api/evidencias", "post"),
    ("/api/evidencias", "get"),
    ("/api/evidencias/{evidencia_id}", "get"),
    ("/api/evidencias/{evidencia_id}/descarga", "get"),
    ("/api/ordenes/{orden_id}/decisiones-presupuesto", "post"),
    ("/api/presupuestos/decisiones/{decision_id}", "get"),
    ("/api/presupuestos/decisiones/{decision_id}/aplicacion", "post"),
}

# Semana 7: MS1 usuarios, coordinación MS3 -> MS2 y MS3 completo. Todos exigen
# Bearer y su 404 puede venir de la Gateway o del microservicio.
_ENDPOINTS_SEMANA_7 = {
    ("/api/auth/usuarios", "get"),
    ("/api/auth/usuarios/{usuario_id}", "get"),
    ("/api/auth/usuarios/{usuario_id}/roles", "post"),
    ("/api/auth/usuarios/{usuario_id}/roles/{rol}", "delete"),
    ("/api/ordenes/{orden_id}/envios-presupuesto", "post"),
    ("/api/presupuestos", "post"),
    ("/api/presupuestos", "get"),
    ("/api/presupuestos/ordenes/{orden_id}/primera-aprobacion", "get"),
    ("/api/presupuestos/{presupuesto_id}", "get"),
    ("/api/presupuestos/{presupuesto_id}/versiones/{numero}", "get"),
    ("/api/presupuestos/{presupuesto_id}/versiones", "post"),
    ("/api/presupuestos/{presupuesto_id}/modificacion", "post"),
    ("/api/presupuestos/{presupuesto_id}/versiones/{numero}/items", "put"),
    ("/api/presupuestos/{presupuesto_id}/versiones/{numero}/envio", "post"),
    ("/api/presupuestos/{presupuesto_id}/envio-inicial", "get"),
    ("/api/presupuestos/{presupuesto_id}/envio-inicial/aplicacion", "post"),
    ("/api/presupuestos/{presupuesto_id}/versiones/{numero}/decision", "post"),
    ("/api/repuestos", "get"),
    ("/api/repuestos", "post"),
    ("/api/repuestos/{repuesto_id}", "get"),
    ("/api/repuestos/{repuesto_id}", "patch"),
    ("/api/repuestos/{repuesto_id}", "delete"),
    ("/api/repuestos/{repuesto_id}/trazabilidad", "get"),
    ("/api/proveedores", "get"),
    ("/api/proveedores", "post"),
    ("/api/proveedores/{proveedor_id}", "get"),
    ("/api/proveedores/{proveedor_id}", "patch"),
    ("/api/proveedores/{proveedor_id}", "delete"),
    ("/api/proveedores/{proveedor_id}/trazabilidad", "get"),
    ("/api/inventario/movimientos", "post"),
    ("/api/inventario/movimientos", "get"),
    ("/api/inventario/stock/{repuesto_id}", "get"),
    ("/api/inventario/alertas", "get"),
    ("/api/inventario/umbral-general", "get"),
    ("/api/inventario/umbral-general", "put"),
    ("/api/inventario/historial-umbral", "get"),
    ("/api/inventario/disponibilidad", "post"),
    ("/api/inventario/ordenes/{orden_id}/disponibilidad", "get"),
    ("/api/inventario/ordenes/{orden_id}/reserva", "post"),
    ("/api/inventario/ordenes/{orden_id}/consumos", "post"),
    ("/api/inventario/ordenes/{orden_id}/liberacion", "post"),
}
_ENDPOINTS_ESPERADOS |= _ENDPOINTS_SEMANA_7

_PUBLICOS = {"/api/auth/register", "/api/auth/login"}
_PROTEGIDOS = {
    "/api/auth/me",
    "/api/clientes/perfil",
    "/api/notificaciones",
    "/api/notificaciones/dispositivos",
    "/api/notificaciones/dispositivos/{dispositivo_id}",
    "/api/notificaciones/{notificacion_id}/entregas",
    "/api/notificaciones/{notificacion_id}/reintentos",
    "/api/notificaciones/{notificacion_id}/leer",
    "/api/notificaciones/leer-todas",
    "/api/inventario/ordenes/{orden_id}/disponibilidad",
    "/api/vehiculos",
    "/api/vehiculos/asignados",
    "/api/vehiculos/{vehiculo_id}",
    "/api/ordenes",
    "/api/ordenes/{orden_id}",
    "/api/ordenes/{orden_id}/mecanico",
    "/api/ordenes/configuracion/capacidad/mecanicos",
    "/api/ordenes/configuracion/capacidad/ingresos-diarios",
    "/api/ordenes/{orden_id}/historial",
    "/api/ordenes/vehiculo/{vehiculo_id}/historial",
    "/api/ordenes/{orden_id}/bitacora",
    "/api/ordenes/{orden_id}/estado",
    "/api/ordenes/{orden_id}/entrega",
    "/api/ordenes/{orden_id}/devolucion",
    "/api/ordenes/{orden_id}/nueva-atencion",
    "/api/ordenes/nuevas-atenciones",
    "/api/ordenes/nuevas-atenciones/{solicitud_id}",
    "/api/ordenes/nuevas-atenciones/{solicitud_id}/revision",
    "/api/ordenes/nuevas-atenciones/{solicitud_id}/orden",
    "/api/ordenes/{orden_id}/cancelacion",
    "/api/ordenes/cancelaciones/pendientes",
    "/api/ordenes/{orden_id}/cancelacion/confirmacion",
    "/api/evidencias",
    "/api/evidencias/{evidencia_id}",
    "/api/evidencias/{evidencia_id}/descarga",
    "/api/ordenes/{orden_id}/decisiones-presupuesto",
    "/api/presupuestos/decisiones/{decision_id}",
    "/api/presupuestos/decisiones/{decision_id}/aplicacion",
} | {ruta for ruta, _ in _ENDPOINTS_SEMANA_7}


@pytest.fixture
def gateway() -> TestClient:
    return TestClient(app)


@pytest.fixture
def esquema(gateway: TestClient) -> dict:
    respuesta = gateway.get("/openapi.json")
    assert respuesta.status_code == 200
    return respuesta.json()


def _operaciones_documentadas(esquema: dict) -> dict[tuple[str, str], dict]:
    """Devuelve {(ruta, método): operación} de los endpoints de negocio."""
    return {
        (ruta, metodo): operacion
        for ruta, item in esquema["paths"].items()
        for metodo in ("get", "post", "put", "patch", "delete")
        if (operacion := item.get(metodo)) is not None
        if "/api/" in ruta and not ruta.startswith("/api/health")
    }


def test_openapi_responde_con_metadatos(esquema: dict) -> None:
    assert esquema["info"]["title"] == "SGTM — API Gateway"
    assert esquema["info"]["version"] == "3.1.0"
    assert esquema["openapi"].startswith("3.")


def test_estan_los_endpoints_con_sus_metodos(esquema: dict) -> None:
    operaciones = set(_operaciones_documentadas(esquema))
    assert operaciones == _ENDPOINTS_ESPERADOS


def _operaciones_reales_via_gateway() -> set[tuple[str, str]]:
    """(ruta pública, método) de todos los endpoints de negocio de MS1..MS4."""
    from services.ms1_auth.main import app as ms1_app
    from services.ms3_presupuestos.main import app as ms3_app
    from services.ms4_evidencias.main import app as ms4_app

    reales: set[tuple[str, str]] = set()
    for servicio in (ms1_app, ms2_app, ms3_app, ms4_app):
        for ruta, item in servicio.openapi()["paths"].items():
            if ruta.startswith("/interno/"):
                continue  # Contrato MS2→MS1 autenticado por servicio, fuera de Gateway.
            if ruta.startswith("/health") or ruta in {"/docs", "/redoc", "/openapi.json"}:
                continue
            for metodo in ("get", "post", "put", "patch", "delete"):
                if metodo in item:
                    reales.add((f"/api{ruta}", metodo))
    return reales


def test_cada_endpoint_de_los_cuatro_microservicios_esta_documentado(
    esquema: dict,
) -> None:
    """El Swagger de la Gateway cubre exactamente lo que publican MS1..MS4.

    Si un microservicio agrega, renombra o elimina un endpoint, esta prueba
    falla hasta que se actualice `gateway/documentation/openapi.py` u `openapi_ms3.py`.
    """
    documentadas = set(_operaciones_documentadas(esquema))
    reales = _operaciones_reales_via_gateway()
    assert reales - documentadas == set(), "endpoints sin documentar en la Gateway"
    assert documentadas - reales == set(), "endpoints documentados que no existen"


def test_documentacion_ms3_usa_los_parametros_reales(esquema: dict) -> None:
    """Los parámetros de path y query documentados existen en MS3."""
    from services.ms3_presupuestos.main import app as ms3_app

    real = ms3_app.openapi()["paths"]
    for ruta, item in real.items():
        if ruta.startswith("/health") or ruta in {"/docs", "/redoc", "/openapi.json"}:
            continue
        for metodo, operacion in item.items():
            if metodo not in ("get", "post", "put", "patch", "delete"):
                continue
            esperados = {(p["name"], p["in"]) for p in operacion.get("parameters", [])}
            documentada = esquema["paths"][f"/api{ruta}"][metodo]
            publicados = {
                (p["name"], p["in"])
                for p in documentada["parameters"]
                if p["name"] != "X-Request-ID"
            }
            assert publicados == esperados, f"{metodo.upper()} {ruta}"


def test_proxy_generico_no_aparece(esquema: dict) -> None:
    assert not any("{ruta" in ruta or "{path" in ruta for ruta in esquema["paths"])


def test_seguridad_bearer_en_protegidos_y_no_en_publicos(esquema: dict) -> None:
    operaciones = _operaciones_documentadas(esquema)
    for ruta, metodo in _ENDPOINTS_ESPERADOS:
        seguridad = operaciones[(ruta, metodo)]["security"]
        esperado = (
            [{"bearerAuth": []}] if ruta in _PROTEGIDOS else []
        )
        assert seguridad == esperado, f"{metodo.upper()} {ruta} con security {seguridad}"

    assert "security" not in esquema
    assert (
        esquema["components"]["securitySchemes"]["bearerAuth"]["type"] == "http"
    )
    assert esquema["components"]["securitySchemes"]["bearerAuth"]["scheme"] == "bearer"


def test_health_e_indice_publicos_no_exigen_token(esquema: dict) -> None:
    # Al no haber seguridad global, /, /api/health y /api/health/servicios quedan
    # públicos: no deben declarar security ni mostrar candado en Swagger.
    assert "security" not in esquema["paths"]["/"]["get"]
    assert "security" not in esquema["paths"]["/api/health"]["get"]
    assert "security" not in esquema["paths"]["/api/health/servicios"]["get"]


def test_errores_404_y_500_distinguen_gateway_de_microservicio(esquema: dict) -> None:
    operaciones = _operaciones_documentadas(esquema)
    # En estas operaciones el 404 también puede venir de MS2 (perfil o recurso
    # ausente): su esquema admite ErrorRespuesta y ErrorDetalle.
    operaciones_con_404_ms = {
        ("/api/notificaciones/dispositivos/{dispositivo_id}", "delete"),
        ("/api/notificaciones/{notificacion_id}/entregas", "get"),
        ("/api/notificaciones/{notificacion_id}/reintentos", "post"),
        ("/api/notificaciones/{notificacion_id}/leer", "patch"),
        ("/api/clientes/perfil", "get"),
        ("/api/vehiculos", "post"),
        ("/api/vehiculos", "get"),
        ("/api/vehiculos/{vehiculo_id}", "get"),
        ("/api/vehiculos/{vehiculo_id}", "patch"),
        ("/api/ordenes", "post"),
        ("/api/ordenes/{orden_id}", "get"),
        ("/api/ordenes/{orden_id}/mecanico", "put"),
        ("/api/ordenes/{orden_id}/historial", "get"),
        ("/api/ordenes/vehiculo/{vehiculo_id}/historial", "get"),
        ("/api/ordenes/{orden_id}/bitacora", "get"),
        ("/api/ordenes/{orden_id}/bitacora", "post"),
        ("/api/ordenes/{orden_id}/estado", "patch"),
        ("/api/ordenes/{orden_id}/entrega", "post"),
        ("/api/ordenes/{orden_id}/devolucion", "post"),
        ("/api/ordenes/{orden_id}/nueva-atencion", "post"),
        ("/api/ordenes/nuevas-atenciones/{solicitud_id}", "get"),
        ("/api/ordenes/nuevas-atenciones/{solicitud_id}/revision", "post"),
        ("/api/ordenes/nuevas-atenciones/{solicitud_id}/orden", "post"),
        ("/api/ordenes/{orden_id}/cancelacion", "post"),
        ("/api/ordenes/{orden_id}/cancelacion/confirmacion", "post"),
        ("/api/evidencias", "post"),
        ("/api/evidencias", "get"),
        ("/api/evidencias/{evidencia_id}", "get"),
        ("/api/evidencias/{evidencia_id}/descarga", "get"),
        ("/api/ordenes/{orden_id}/decisiones-presupuesto", "post"),
        ("/api/inventario/ordenes/{orden_id}/disponibilidad", "post"),
        ("/api/presupuestos/decisiones/{decision_id}", "get"),
        ("/api/presupuestos/decisiones/{decision_id}/aplicacion", "post"),
    } | (_ENDPOINTS_SEMANA_7 - {("/api/auth/usuarios", "get")})
    for ruta, metodo in _ENDPOINTS_ESPERADOS:
        respuestas = operaciones[(ruta, metodo)]["responses"]
        for estado in ("404", "502", "500"):
            esquema_respuesta = respuestas[estado]["content"]["application/json"][
                "schema"
            ]
            if estado == "500" or (
                estado == "404" and (ruta, metodo) in operaciones_con_404_ms
            ):
                referencias = {
                    item["$ref"] for item in esquema_respuesta["oneOf"]
                }
                assert referencias == {
                    "#/components/schemas/ErrorRespuesta",
                    "#/components/schemas/ErrorDetalle",
                }, f"{metodo.upper()} {ruta} {estado}"
            else:
                assert (
                    esquema_respuesta["$ref"]
                    == "#/components/schemas/ErrorRespuesta"
                ), f"{metodo.upper()} {ruta} {estado}"


def test_errores_de_los_microservicios_usan_formato_detalle(esquema: dict) -> None:
    operaciones = _operaciones_documentadas(esquema)
    for ruta, metodo in _ENDPOINTS_ESPERADOS:
        respuestas = operaciones[(ruta, metodo)]["responses"]
        for estado in ("401", "403", "409", "422"):
            if estado not in respuestas:
                continue
            esquema_respuesta = respuestas[estado]["content"]["application/json"][
                "schema"
            ]
            if estado == "409" and (ruta, metodo) in {
                ("/api/inventario/movimientos", "post"),
                ("/api/inventario/ordenes/{orden_id}/consumos", "post"),
            }:
                # El 409 por stock insuficiente de MS3 trae `faltantes`.
                referencias = (
                    {item["$ref"] for item in esquema_respuesta["oneOf"]}
                    if "oneOf" in esquema_respuesta
                    else {esquema_respuesta["$ref"]}
                )
                assert "#/components/schemas/RechazoStock" in referencias
                continue
            assert esquema_respuesta["$ref"] == "#/components/schemas/ErrorDetalle"


def test_body_obligatorio_donde_corresponde(esquema: dict) -> None:
    operaciones = _operaciones_documentadas(esquema)
    con_cuerpo = {
        ("/api/auth/register", "post"): "RegistroSolicitud",
        ("/api/auth/login", "post"): "LoginSolicitud",
        ("/api/clientes/perfil", "post"): "PerfilClientePreparar",
        ("/api/vehiculos", "post"): "VehiculoCrear",
        ("/api/vehiculos/{vehiculo_id}", "patch"): "VehiculoActualizar",
        ("/api/ordenes", "post"): "OrdenCrear",
        (
            "/api/ordenes/{orden_id}/mecanico",
            "put",
        ): "AsignacionMecanicoActualizar",
        (
            "/api/ordenes/configuracion/capacidad/mecanicos",
            "put",
        ): "CapacidadMecanicoActualizar",
        (
            "/api/ordenes/configuracion/capacidad/ingresos-diarios",
            "put",
        ): "CupoDiarioIngresosActualizar",
        ("/api/ordenes/{orden_id}/estado", "patch"): "CambioEstadoSolicitud",
        ("/api/ordenes/{orden_id}/entrega", "post"): "EntregaSolicitud",
        ("/api/ordenes/{orden_id}/devolucion", "post"): "DevolucionSolicitud",
        ("/api/ordenes/{orden_id}/nueva-atencion", "post"): "NuevaAtencionSolicitud",
        ("/api/ordenes/nuevas-atenciones/{solicitud_id}/revision", "post"): "RevisionNuevaAtencionSolicitud",
        ("/api/ordenes/nuevas-atenciones/{solicitud_id}/orden", "post"): "GeneracionNuevaAtencionSolicitud",
        ("/api/ordenes/{orden_id}/cancelacion", "post"): "CancelacionClienteSolicitud",
        ("/api/ordenes/{orden_id}/bitacora", "post"): "BitacoraCrear",
        ("/api/ordenes/{orden_id}/decisiones-presupuesto", "post"): "DecisionOrdenSolicitud",
    }
    for (ruta, metodo), ref in con_cuerpo.items():
        esquema_cuerpo = operaciones[(ruta, metodo)]["requestBody"]["content"][
            "application/json"
        ]["schema"]
        assert esquema_cuerpo["$ref"] == f"#/components/schemas/{ref}"
    for (ruta, metodo) in (
        ("/api/auth/me", "get"),
        ("/api/clientes/perfil", "get"),
        ("/api/notificaciones", "get"),
    ("/api/notificaciones/leer-todas", "patch"),
    ("/api/notificaciones/{notificacion_id}/leer", "patch"),
        ("/api/inventario/ordenes/{orden_id}/disponibilidad", "post"),
        ("/api/vehiculos", "get"),
        ("/api/vehiculos/asignados", "get"),
        ("/api/vehiculos/{vehiculo_id}", "get"),
        ("/api/ordenes", "get"),
        ("/api/ordenes/{orden_id}", "get"),
        ("/api/ordenes/configuracion/capacidad/mecanicos", "get"),
        ("/api/ordenes/configuracion/capacidad/ingresos-diarios", "get"),
        ("/api/ordenes/{orden_id}/historial", "get"),
        ("/api/ordenes/vehiculo/{vehiculo_id}/historial", "get"),
        ("/api/ordenes/{orden_id}/bitacora", "get"),
        ("/api/evidencias", "get"),
        ("/api/evidencias/{evidencia_id}", "get"),
        ("/api/evidencias/{evidencia_id}/descarga", "get"),
    ):
        assert "requestBody" not in operaciones[(ruta, metodo)]

    # La subida de evidencias es multipart (archivo + campos), no JSON.
    subida = operaciones[("/api/evidencias", "post")]["requestBody"]
    assert subida["required"] is True
    assert set(subida["content"]) == {"multipart/form-data"}
    assert subida["content"]["multipart/form-data"]["schema"]["$ref"] == (
        "#/components/schemas/EvidenciaSubida"
    )


def test_docs_y_swagger_cargan(gateway: TestClient) -> None:
    assert gateway.get("/docs").status_code == 200
    assert gateway.get("/redoc").status_code == 200


@pytest.mark.parametrize(
    ("contrato", "real"),
    [
        (contratos_auth.RegistroSolicitud, Ms1RegistroClienteSolicitud),
        (contratos_auth.LoginSolicitud, Ms1LoginSolicitud),
        (contratos_auth.UsuarioRespuesta, Ms1UsuarioRespuesta),
        (contratos_auth.TokenRespuesta, Ms1TokenRespuesta),
        (contratos_auth.NotificacionRespuesta, Ms1NotificacionRespuesta),
        (contratos_inventario.RepuestoReservado, Ms3RepuestoReservado),
        (
            contratos_inventario.DisponibilidadRepuestosRespuesta,
            Ms3DisponibilidadRepuestosRespuesta,
        ),
        (contratos_clientes.PerfilClientePreparar, Ms2PerfilClientePreparar),
        (contratos_clientes.PerfilClienteRespuesta, Ms2PerfilClienteRespuesta),
        (contratos_vehiculos.VehiculoCrear, Ms2VehiculoCrear),
        (contratos_vehiculos.VehiculoActualizar, Ms2VehiculoActualizar),
        (contratos_vehiculos.VehiculoRespuesta, Ms2VehiculoRespuesta),
        (contratos_ordenes.OrdenCrear, Ms2OrdenCrear),
        *[(getattr(contratos_nuevas_atenciones, nombre), getattr(ms2_nuevas_atenciones, nombre)) for nombre in ("NuevaAtencionSolicitud", "SolicitudNuevaAtencionRespuesta", "SolicitudesNuevaAtencionRespuesta", "RevisionNuevaAtencionSolicitud", "GeneracionNuevaAtencionSolicitud", "GeneracionNuevaAtencionRespuesta")],
        (contratos_ordenes.DevolucionSolicitud, Ms2DevolucionSolicitud),
        (contratos_ordenes.DevolucionOrdenRespuesta, Ms2DevolucionOrdenRespuesta),
        (
            contratos_ordenes.AsignacionMecanicoActualizar,
            Ms2AsignacionMecanicoActualizar,
        ),
        (
            contratos_ordenes.CapacidadMecanicoActualizar,
            Ms2CapacidadMecanicoActualizar,
        ),
        (
            contratos_ordenes.CapacidadMecanicoRespuesta,
            Ms2CapacidadMecanicoRespuesta,
        ),
        (
            contratos_ordenes.MecanicoSobreLimite,
            Ms2MecanicoSobreLimite,
        ),
        (
            contratos_ordenes.CupoDiarioIngresosActualizar,
            Ms2CupoDiarioIngresosActualizar,
        ),
        (
            contratos_ordenes.CupoDiarioIngresosRespuesta,
            Ms2CupoDiarioIngresosRespuesta,
        ),
        (contratos_ordenes.OrdenRespuesta, Ms2OrdenRespuesta),
        (
            contratos_ordenes.CambioEstadoSolicitud,
            Ms2CambioEstadoSolicitud,
        ),
        (
            contratos_ordenes.EntregaSolicitud,
            Ms2EntregaSolicitud,
        ),
        (
            contratos_ordenes.CancelacionClienteSolicitud,
            Ms2CancelacionClienteSolicitud,
        ),
        (
            contratos_ordenes.SolicitudCancelacionRespuesta,
            Ms2SolicitudCancelacionRespuesta,
        ),
        (
            contratos_ordenes.HistorialEstadoRespuesta,
            Ms2HistorialEstadoRespuesta,
        ),
        (contratos_ordenes.BitacoraCrear, Ms2BitacoraCrear),
        (contratos_ordenes.BitacoraRespuesta, Ms2BitacoraRespuesta),
        (
            contratos_ordenes.RepuestoBitacoraEntrada,
            Ms2RepuestoBitacoraEntrada,
        ),
        (
            contratos_ordenes.RepuestoBitacoraRespuesta,
            Ms2RepuestoBitacoraRespuesta,
        ),
        (contratos_evidencias.EvidenciaRespuesta, Ms4EvidenciaLeida),
        (contratos_evidencias.UrlDescargaRespuesta, Ms4UrlDescarga),
        (contratos_auth.RolAsignarSolicitud, Ms1RolAsignarSolicitud),
        *_PARES_MS3,
    ],
)
def test_contrato_coincide_con_esquema_real(contrato, real) -> None:
    """Las copias de la Gateway no se desactualizan respecto a MS1/MS2.

    Se comparan los campos y su obligatoriedad. No se compara el tipo exacto
    (la Gateway usa str en lugar de EmailStr o del enum de roles, para no
    importar código de los microservicios).
    """
    assert set(contrato.model_fields) == set(real.model_fields)
    for nombre, campo_real in real.model_fields.items():
        assert (
            contrato.model_fields[nombre].is_required() == campo_real.is_required()
        ), f"El campo '{nombre}' cambió su obligatoriedad"


def test_formulario_de_subida_coincide_con_ms4() -> None:
    """`EvidenciaSubida` = campos de `DatosRecepcion` de MS4 + la parte `archivo`."""
    formulario = contratos_evidencias.EvidenciaSubida.model_fields
    real = Ms4DatosRecepcion.model_fields
    assert set(formulario) == set(real) | {"archivo"}
    assert formulario["archivo"].is_required()
    for nombre, campo_real in real.items():
        assert formulario[nombre].is_required() == campo_real.is_required(), nombre


def test_contrato_evidencias_documenta_formulario_y_seguridad(esquema: dict) -> None:
    schemas = esquema["components"]["schemas"]
    subida = schemas["EvidenciaSubida"]
    assert set(subida["required"]) == {"archivo", "orden_id", "contexto"}
    assert subida["properties"]["archivo"]["format"] == "binary"
    assert subida["properties"]["contexto"]["enum"] == [
        "diagnostico",
        "presupuesto",
        "reparacion",
        "resultado_final",
    ]
    # Nunca se publican datos internos del almacenamiento.
    for nombre in ("EvidenciaRespuesta", "UrlDescargaRespuesta"):
        propiedades = set(schemas[nombre]["properties"])
        assert not propiedades & {"clave_objeto", "sha256", "autor_usuario_id"}, nombre

    paths = esquema["paths"]
    subir = paths["/api/evidencias"]["post"]["responses"]
    # 413 puede venir de la Gateway (body > 12 MiB) o de MS4 (foto > 10 MiB).
    assert subir["413"]["content"]["application/json"]["schema"]["oneOf"] == [
        {"$ref": "#/components/schemas/ErrorRespuesta"},
        {"$ref": "#/components/schemas/ErrorDetalle"},
    ]
    assert "415" in subir
    listado = paths["/api/evidencias"]["get"]
    consultas = {p["name"]: p for p in listado["parameters"] if p["in"] == "query"}
    assert consultas["orden_id"]["required"] is True
    assert {"limite", "desde"} <= set(consultas)
    descarga = paths["/api/evidencias/{evidencia_id}/descarga"]["get"]["responses"]["200"]
    assert {"Cache-Control", "X-Content-Type-Options"} <= set(descarga["headers"])


def test_todos_los_listados_paginados_documentan_422_y_total(esquema: dict) -> None:
    """Los diez GET operativos comparten el mismo contrato de paginación."""

    rutas_paginadas = (
        "/api/auth/usuarios",
        "/api/notificaciones/dispositivos",
        "/api/notificaciones/{notificacion_id}/entregas",
        "/api/vehiculos",
        "/api/vehiculos/asignados",
        "/api/ordenes",
        "/api/ordenes/{orden_id}/historial",
        "/api/ordenes/{orden_id}/bitacora",
        "/api/ordenes/cancelaciones/pendientes",
        "/api/evidencias",
    )
    for ruta in rutas_paginadas:
        operacion = esquema["paths"][ruta]["get"]
        consultas = {p["name"] for p in operacion.get("parameters", []) if p["in"] == "query"}
        assert {"limite", "desde"} <= consultas, ruta
        respuestas = operacion["responses"]
        assert "422" in respuestas, ruta
        assert "X-Total-Count" in respuestas["200"].get("headers", {}), ruta
        limite = next(p for p in operacion["parameters"] if p["name"] == "limite")
        desde = next(p for p in operacion["parameters"] if p["name"] == "desde")
        assert limite["schema"]["minimum"] == 1 and limite["schema"]["maximum"] == 100
        assert desde["schema"]["minimum"] == 0


def test_componentes_incluyen_contratos_y_formato_comun(esquema: dict) -> None:
    schemas = esquema["components"]["schemas"]
    for nombre in (
        "RegistroSolicitud",
        "LoginSolicitud",
        "UsuarioRespuesta",
        "TokenRespuesta",
        "NotificacionRespuesta",
        "RepuestoReservado",
        "DisponibilidadRepuestosRespuesta",
        "VehiculoCrear",
        "VehiculoActualizar",
        "VehiculoRespuesta",
        "OrdenCrear",
        "AsignacionMecanicoActualizar",
        "OrdenRespuesta",
        "CambioEstadoSolicitud",
        "EntregaSolicitud",
        "CancelacionClienteSolicitud",
        "SolicitudCancelacionRespuesta",
        "HistorialEstadoRespuesta",
        "BitacoraCrear",
        "BitacoraRespuesta",
        "RepuestoBitacoraEntrada",
        "RepuestoBitacoraRespuesta",
        "MecanicoSobreLimite",
        "EvidenciaSubida",
        "EvidenciaRespuesta",
        "UrlDescargaRespuesta",
        "ErrorRespuesta",
        "DetalleError",
        "ErrorDetalle",
    ):
        assert nombre in schemas
    # Los 422 de FastAPI ponen una lista de errores en detail, no un string.
    detalle = schemas["ErrorDetalle"]["properties"]["detail"]
    assert detalle["oneOf"] == [
        {"type": "string"},
        {"type": "array", "items": {"type": "object"}},
    ]


def test_contrato_detalla_email_y_roles(esquema: dict) -> None:
    schemas = esquema["components"]["schemas"]
    email_login = schemas["LoginSolicitud"]["properties"]["email"]
    assert email_login["format"] == "email"
    roles = schemas["UsuarioRespuesta"]["properties"]["roles"]
    assert roles["items"]["enum"] == ["cliente", "mecanico", "administrador"]


def test_contrato_vehiculo_no_inventa_formato_o_rangos(esquema: dict) -> None:
    propiedades_crear = esquema["components"]["schemas"]["VehiculoCrear"][
        "properties"
    ]
    patente = propiedades_crear["patente"]
    assert patente["minLength"] == 1
    assert "maxLength" not in patente
    assert "pattern" not in patente

    for campo in ("anio", "kilometraje"):
        contrato = propiedades_crear[campo]
        assert "minimum" not in contrato
        assert "maximum" not in contrato


def test_contrato_ordenes_refleja_flujo_implementado(esquema: dict) -> None:
    schemas = esquema["components"]["schemas"]
    assert schemas["OrdenCrear"]["additionalProperties"] is False
    assert schemas["OrdenCrear"]["properties"]["vehiculo_id"][
        "exclusiveMinimum"
    ] == 0
    assert schemas["AsignacionMecanicoActualizar"]["additionalProperties"] is False
    assert schemas["AsignacionMecanicoActualizar"]["properties"]["mecanico_id"][
        "exclusiveMinimum"
    ] == 0
    observacion = schemas["AsignacionMecanicoActualizar"]["properties"][
        "observacion"
    ]
    assert any(variante.get("minLength") == 1 for variante in observacion["anyOf"])

    paths = esquema["paths"]
    descripcion_listado = paths["/api/ordenes"]["get"]["description"]
    assert "Administrador ve todas" in descripcion_listado
    assert "Cliente" in descripcion_listado
    assert "Mecánico" in descripcion_listado
    assert "multirol" in descripcion_listado

    descripcion_asignacion = paths["/api/ordenes/{orden_id}/mecanico"]["put"][
        "description"
    ]
    assert "Recibido a Esperando diagnóstico" in descripcion_asignacion
    assert "reasignación conserva el estado" in descripcion_asignacion
    assert "Entregado y Cancelado" in descripcion_asignacion

    descripcion_capacidad = paths[
        "/api/ordenes/configuracion/capacidad/mecanicos"
    ]["put"]["description"]
    assert "entero positivo" in descripcion_capacidad
    assert "valor anterior y el nuevo" in descripcion_capacidad

    cambio = schemas["CambioEstadoSolicitud"]
    assert cambio["additionalProperties"] is False
    assert cambio["examples"][0] == {
        "estado_destino": 6,
        "observacion": "Trabajo autorizado finalizado",
    }
    assert ESTADOS_ORDEN[cambio["examples"][0]["estado_destino"]] == "Listo"
    assert cambio["properties"]["estado_destino"]["exclusiveMinimum"] == 0
    assert "observacion" not in cambio["required"]
    assert "Obligatoria al pasar a Cancelado" in (
        cambio["properties"]["observacion"]["description"]
    )
    assert "exige un motivo no vacío" in (
        paths["/api/ordenes/{orden_id}/estado"]["patch"]["description"]
    )
    descripcion_cambio = paths["/api/ordenes/{orden_id}/estado"]["patch"]["description"]
    assert "1 → 2" in descripcion_cambio and "3 → 4/5/8" in descripcion_cambio
    assert "operaciones" in descripcion_cambio or "decisión verificada" in descripcion_cambio
    assert "bloquearlos no implementa esos flujos" in descripcion_cambio
    assert "5 → 6 al Mecánico asignado" in descripcion_cambio
    assert "operación específica" in paths["/api/ordenes/{orden_id}/estado"]["patch"]["responses"]["409"]["description"]
    assert paths["/api/ordenes/{orden_id}/estado"]["patch"]["requestBody"][
        "content"
    ]["application/json"]["schema"]["$ref"] == (
        "#/components/schemas/CambioEstadoSolicitud"
    )
    assert paths["/api/ordenes/{orden_id}/estado"]["patch"]["responses"]["200"][
        "content"
    ]["application/json"]["schema"]["$ref"] == "#/components/schemas/OrdenRespuesta"

    assert (
        paths["/api/ordenes/{orden_id}/historial"]["get"]["responses"]["200"][
            "content"
        ]["application/json"]["schema"]["items"]["$ref"]
        == "#/components/schemas/HistorialEstadoRespuesta"
    )
    assert (
        paths["/api/ordenes/vehiculo/{vehiculo_id}/historial"]["get"]["responses"][
            "200"
        ]["content"]["application/json"]["schema"]["$ref"]
        == "#/components/schemas/HistorialOrdenesVehiculoRespuesta"
    )


@pytest.mark.parametrize("aplicacion,prefijo", [(app, "/api"), (ms2_app, "")])
def test_ejemplos_ordenes_y_catalogo_en_ambos_openapi(aplicacion, prefijo: str) -> None:
    esquema = aplicacion.openapi()
    OpenAPI.model_validate(esquema)
    assert ESTADOS_DOCUMENTADOS == ESTADOS_ORDEN
    assert len(ESTADOS_DOCUMENTADOS) == 8
    contrato = esquema["components"]["schemas"]["OrdenRespuesta"]
    estado = contrato["properties"]["estado_codigo"]
    assert estado["examples"] == list(ESTADOS_ORDEN)
    for codigo, nombre in ESTADOS_ORDEN.items():
        assert f"{codigo} = {nombre}" in estado["description"]

    for ruta, metodo, codigo in (
        ("/ordenes", "post", "201"),
        ("/ordenes", "get", "200"),
        ("/ordenes/{orden_id}", "get", "200"),
        ("/ordenes/{orden_id}/mecanico", "put", "200"),
    ):
        respuestas = esquema["paths"][prefijo + ruta][metodo]["responses"]
        ejemplos = respuestas[codigo]["content"]["application/json"]["examples"]
        for ejemplo in ejemplos.values():
            valor = ejemplo["value"]
            ordenes = valor if isinstance(valor, list) else [valor]
            for orden in ordenes:
                Ms2OrdenRespuesta.model_validate(orden)
                assert orden["estado_codigo"] in ESTADOS_ORDEN
                if metodo == "post":
                    assert orden["estado_codigo"] == 1
                    assert orden["mecanico_actual_id"] is None
                if metodo == "put":
                    assert orden["estado_codigo"] == 2
                    assert orden["mecanico_actual_id"] is not None
        assert "sin_token" in respuestas["401"]["content"]["application/json"][
            "examples"
        ]
        if metodo in ("post", "put"):
            for error in ("403", "404", "422"):
                assert respuestas[error]["content"]["application/json"]["examples"]
        elif "{orden_id}" in ruta:
            assert respuestas["404"]["content"]["application/json"]["examples"]
            assert respuestas["422"]["content"]["application/json"]["examples"]
    assert [orden["estado_codigo"] for orden in contrato["examples"]] == [1, 2]


def test_ejemplos_errores_coinciden_con_respuestas_reales_ms2(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    secreto = SecretStr("secreto-solo-pruebas-openapi-scrum-357-123456")
    monkeypatch.setattr(ms2_settings, "JWT_SECRET_KEY", secreto)

    def db_sin_consultas():
        # Estos rechazos ocurren antes de consultar o escribir en la base.
        yield None

    monkeypatch.setitem(ms2_app.dependency_overrides, get_db_ms2, db_sin_consultas)
    token_admin = crear_token_acceso(
        99, [NombreRol.ADMINISTRADOR], clave_secreta=secreto.get_secret_value(),
    )
    token_cliente = crear_token_acceso(
        10, [NombreRol.CLIENTE], clave_secreta=secreto.get_secret_value(),
    )
    headers_admin = {"Authorization": f"Bearer {token_admin}"}
    headers_cliente = {"Authorization": f"Bearer {token_cliente}"}
    casos = (
        ("/ordenes", "post", "401", "sin_token", {}, {"vehiculo_id": 12}),
        (
            "/ordenes", "post", "401", "token_invalido",
            {"Authorization": "Bearer invalido"}, {"vehiculo_id": 12},
        ),
        (
            "/ordenes", "post", "403", "rol_no_autorizado",
            headers_cliente, {"vehiculo_id": 12},
        ),
        (
            "/ordenes", "post", "422", "id_no_positivo",
            headers_admin, {"vehiculo_id": 0},
        ),
        (
            "/ordenes/{orden_id}/mecanico", "put", "422", "id_no_positivo",
            headers_admin, {"mecanico_id": 0},
        ),
        (
            "/ordenes/{orden_id}", "get", "422", "id_invalido",
            headers_admin, None,
        ),
    )
    esquemas = [(app.openapi(), "/api"), (ms2_app.openapi(), "")]
    with TestClient(ms2_app) as cliente:
        for ruta, metodo, codigo, nombre, headers, body in casos:
            url = ruta.replace("{orden_id}", "abc" if metodo == "get" else "31")
            respuesta = cliente.request(metodo, url, headers=headers, json=body)
            assert respuesta.status_code == int(codigo)
            for esquema, prefijo in esquemas:
                ejemplo = esquema["paths"][prefijo + ruta][metodo]["responses"][codigo][
                    "content"
                ]["application/json"]["examples"][nombre]["value"]
                assert respuesta.json() == ejemplo


@pytest.mark.parametrize("aplicacion,prefijo", [(app, "/api"), (ms2_app, "")])
def test_openapi_historial_publica_lista_protegida_y_errores(aplicacion, prefijo) -> None:
    esquema = aplicacion.openapi()
    operacion = esquema["paths"][f"{prefijo}/ordenes/{{orden_id}}/historial"]["get"]
    assert operacion["security"]
    assert "requestBody" not in operacion
    respuesta = operacion["responses"]["200"]["content"]["application/json"]["schema"]
    assert respuesta["type"] == "array"
    assert respuesta["items"] == {"$ref": "#/components/schemas/HistorialEstadoRespuesta"}
    assert {"200", "401", "404", "422", "500"} <= set(operacion["responses"])


def test_openapi_ms2_documenta_coordinacion_idempotente_de_envio_inicial() -> None:
    operacion = ms2_app.openapi()["paths"][
        "/ordenes/{orden_id}/envios-presupuesto"
    ]["post"]
    assert "únicamente presupuesto_id" in operacion["description"]
    assert "idempotente el reintento" in operacion["description"]
    assert {"403", "409", "503"} <= set(operacion["responses"])


def test_openapi_ms2_patch_distingue_rechazo_inicial_de_cancelacion_generica() -> None:
    descripcion = ms2_app.openapi()["paths"]["/ordenes/{orden_id}/estado"]["patch"][
        "description"
    ]
    assert "4/5/8" in descripcion
    assert "rechazo inicial verificado" in descripcion
    assert "no por cancelación genérica" in descripcion



def test_contrato_historial_coincide_en_tipos_y_nulabilidad() -> None:
    def tipos(valor):
        if isinstance(valor, dict):
            return {
                clave: tipos(contenido) for clave, contenido in valor.items()
                if clave not in {"title", "description", "examples"}
            }
        if isinstance(valor, list):
            return [tipos(item) for item in valor]
        return valor

    gateway_schema = contratos_ordenes.HistorialEstadoRespuesta.model_json_schema()
    ms2_schema = Ms2HistorialEstadoRespuesta.model_json_schema()
    assert set(gateway_schema["required"]) == set(ms2_schema["required"])
    assert tipos(gateway_schema["properties"]) == tipos(ms2_schema["properties"])
    assert gateway_schema["properties"]["origen"]["enum"] == ["usuario", "sistema"]


def test_coordinacion_publica_contrato_minimo_y_error_reintentable(esquema: dict) -> None:
    from shared.contratos_decisiones import (
        AplicacionDecisionRespuesta, DecisionOrdenSolicitud, DecisionPresupuestoVerificada,
    )
    schemas = esquema["components"]["schemas"]
    for modelo in (AplicacionDecisionRespuesta, DecisionOrdenSolicitud, DecisionPresupuestoVerificada):
        assert schemas[modelo.__name__]["properties"] == modelo.model_json_schema()["properties"]
    solicitud = schemas["DecisionOrdenSolicitud"]
    assert set(solicitud["properties"]) == {"decision_id"}
    assert solicitud["additionalProperties"] is False
    reintento = esquema["paths"]["/api/presupuestos/decisiones/{decision_id}/aplicacion"]["post"]
    refs = reintento["responses"]["503"]["content"]["application/json"]["schema"]["oneOf"]
    assert {ref["$ref"] for ref in refs} == {
        "#/components/schemas/DecisionAplicacionPendiente", "#/components/schemas/ErrorRespuesta",
    }
    assert reintento["security"] == [{"bearerAuth": []}]
    parametros = esquema["paths"]["/api/ordenes/{orden_id}"]["get"]["parameters"]
    propiedad = next(p for p in parametros if p["name"] == "solo_propietario")
    assert propiedad["in"] == "query" and propiedad["schema"]["default"] is False
