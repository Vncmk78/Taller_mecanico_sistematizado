"""Trazas del intercambio HTTP de aprobación inicial entre MS2 y MS3."""
from __future__ import annotations

import json
import logging
import re
from contextvars import ContextVar
from time import perf_counter
from types import TracebackType
from urllib.parse import urlsplit

import httpx
from starlette.datastructures import Headers, MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from shared.correlacion import request_id_actual as request_id_correlacion
from shared.request_id import extraer_o_generar_request_id

logger = logging.getLogger("sgtm.cancelacion")
_request_id: ContextVar[str | None] = ContextVar("request_id_cancelacion", default=None)
_CABECERA_TRAZA = "x-sgtm-traza"
_CABECERA_SERVICIO = "x-sgtm-traza-servicio"
_APROBACION = re.compile(r"/presupuestos/ordenes/[0-9]{1,20}/primera-aprobacion")
_ORDEN = re.compile(r"/ordenes/[0-9]{1,20}")
_CANCELACION = re.compile(r"/ordenes/[0-9]{1,20}/cancelacion(?:/confirmacion)?")
_TIPOS = {"application/json", "application/problem+json", "text/html",
          "application/xhtml+xml", "text/plain", "application/octet-stream"}


def configurar_logs() -> None:
    # La captura de stdout/stderr del runtime no depende del logger del servidor ASGI.
    logger.setLevel(logging.INFO)
    if not logger.handlers:
        logger.addHandler(logging.StreamHandler())
    logger.propagate = False


def request_id_actual() -> str | None:
    return _request_id.get()


def propagar_traza(cabeceras: dict[str, str]) -> None:
    if (request_id := request_id_actual()) is not None:
        cabeceras["X-Request-ID"] = request_id
        cabeceras[_CABECERA_TRAZA] = "primera-aprobacion"


def _registrar(evento: str, **campos: object) -> None:
    logger.info(json.dumps({"evento": evento, **campos}, separators=(",", ":")))


def _tipo_contenido(cabeceras: httpx.Headers) -> str | None:
    tipo = cabeceras.get("content-type", "").partition(";")[0].strip().lower()
    return (tipo if tipo in _TIPOS else "otro") if tipo else None


def _detalle_es(respuesta: httpx.Response, detalle: str) -> bool:
    if _tipo_contenido(respuesta.headers) != "application/json" or len(respuesta.content) > 512:
        return False
    try:
        return respuesta.json() == {"detail": detalle}
    except ValueError:
        return False


def _destino_seguro(url: str, ruta: str) -> tuple[str | None, str]:
    try:
        destino = urlsplit(url)
        host = destino.hostname
    except ValueError:
        return None, "/[ruta-omitida]"
    if host and not re.fullmatch(r"[A-Za-z0-9.:-]{1,253}", host):
        host = None

    # Solo se publican los segmentos conocidos del contrato. Una URL explícita
    # puede contener datos privados en usuario, query o en un prefijo de ruta.
    if not destino.path.endswith(ruta):
        return host, "/[ruta-omitida]"
    prefijo = destino.path[:-len(ruta)]
    if prefijo not in ("", "/api", "/ms2", "/ms3"):
        prefijo = "/[prefijo-omitido]"
    return host, prefijo + ruta


class TrazaLlamada:
    """Observa una llamada y su resultado sin serializar la petición ni el cuerpo."""

    def __init__(
        self, *, origen: str, destino: str, operacion: str, url: str, ruta: str,
        cabeceras: dict[str, str], timeout: float,
    ) -> None:
        self.origen = origen
        self.destino = destino
        self.operacion = operacion
        self.url = url
        self.ruta = ruta
        self.envio_autorizacion = "Authorization" in cabeceras
        self.timeout = timeout
        self.request_id = request_id_actual()
        self.respuesta: httpx.Response | None = None
        self.categoria = "error_inesperado"
        self.inicio = perf_counter()
        self.campos: dict[str, object] = {}

    def __enter__(self) -> TrazaLlamada:
        if self.request_id is not None:
            host, ruta = _destino_seguro(self.url, self.ruta)
            self.campos = dict(
                origen=self.origen, destino=self.destino, operacion=self.operacion,
                request_id=self.request_id, host=host, ruta=ruta, timeout_s=self.timeout,
                autorizacion_enviada=self.envio_autorizacion,
            )
            _registrar("cancelacion_llamada_iniciada", **self.campos)
        return self

    def __exit__(
        self, _tipo: type[BaseException] | None, exc: BaseException | None,
        _traceback: TracebackType | None,
    ) -> None:
        if self.request_id is None:
            return
        # Los verificadores mantienen sus excepciones de dominio; la causa
        # conserva el tipo de transporte y se inspecciona sin registrar su texto.
        error = exc
        if not isinstance(exc, (httpx.HTTPError, httpx.InvalidURL)):
            error = getattr(exc, "__cause__", None) or exc
        if isinstance(error, httpx.TimeoutException):
            self.categoria = "timeout"
        elif isinstance(error, httpx.ConnectError):
            self.categoria = "error_conexion"
        elif isinstance(error, httpx.InvalidURL):
            self.categoria = "url_invalida"
        elif isinstance(error, httpx.HTTPError):
            self.categoria = "error_transporte"
        respuesta = self.respuesta
        tipo = _tipo_contenido(respuesta.headers) if respuesta is not None else None
        _registrar(
            "cancelacion_llamada_interna", **self.campos,
            estado_http=respuesta.status_code if respuesta is not None else None,
            duracion_ms=round((perf_counter() - self.inicio) * 1000, 1),
            tipo_contenido=tipo, categoria=self.categoria,
            html_inesperado=tipo in ("text/html", "application/xhtml+xml"),
            destino_confirmado=True if self._destino_confirmado() else None,
            propiedad_confirmada=(
                respuesta.headers.get("x-orden-propiedad-verificada") == "true"
                if respuesta is not None and self.operacion == "verificar_propiedad" else None
            ),
        )

    def _destino_confirmado(self) -> bool:
        return (
            self.respuesta is not None
            and self.respuesta.headers.get(_CABECERA_SERVICIO) == self.destino
            and self.respuesta.headers.get("x-request-id") == self.request_id
        )

    def clasificar_http(self) -> str:
        respuesta = self.respuesta
        assert respuesta is not None
        estado = respuesta.status_code
        confirmado = self._destino_confirmado()
        tipo = _tipo_contenido(respuesta.headers)
        if 300 <= estado < 400:
            return "redireccion_inesperada"
        if estado in (401, 403) and not confirmado and tipo in ("text/html", "application/xhtml+xml"):
            return "posible_proteccion_plataforma"
        if estado in (401, 403):
            return "error_autorizacion" if confirmado else "autorizacion_sin_confirmar"
        if estado == 404:
            if _detalle_es(respuesta, "Not Found"):
                return "ruta_no_encontrada"
            return "orden_no_visible" if confirmado else "ruta_o_recurso_no_visible"
        if (estado == 503 and confirmado and self.destino == "ms3"
                and _detalle_es(respuesta, "No fue posible verificar la orden")):
            return "fallo_verificacion_en_ms2"
        if estado >= 500:
            return "error_servicio" if confirmado else "error_servidor_sin_confirmar"
        if tipo in ("text/html", "application/xhtml+xml"):
            return "html_inesperado"
        return "respuesta_http_inesperada"


class TrazaCancelacionMiddleware:
    """Confirma llegada al servicio en las rutas de este intercambio, incluso si falla el JWT."""

    def __init__(self, app: ASGIApp, servicio: str) -> None:
        self.app = app
        self.servicio = servicio

    def _operacion(self, ruta: str, metodo: str, cabeceras: Headers) -> str | None:
        if self.servicio == "ms3" and metodo == "GET" and _APROBACION.fullmatch(ruta):
            return "primera_aprobacion"
        if self.servicio == "ms2":
            if metodo == "POST" and _CANCELACION.fullmatch(ruta):
                return "confirmar_cancelacion" if ruta.endswith("/confirmacion") else "solicitar_cancelacion"
            if (metodo == "GET" and _ORDEN.fullmatch(ruta)
                    and cabeceras.get(_CABECERA_TRAZA) == "primera-aprobacion"):
                return "consultar_orden"
        return None

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        cabeceras = Headers(scope=scope)
        ruta = scope["path"]
        root_path = scope.get("root_path", "")
        if root_path and ruta.startswith(root_path + "/"):
            ruta = ruta.removeprefix(root_path)
        operacion = self._operacion(ruta, scope["method"], cabeceras)
        if operacion is None:
            await self.app(scope, receive, send)
            return

        request_id = request_id_correlacion() or extraer_o_generar_request_id(
            scope.get("headers", [])
        )
        campos = dict(servicio=self.servicio, operacion=operacion, request_id=request_id,
                      ruta=ruta, metodo=scope["method"])
        inicio = perf_counter()
        _registrar("cancelacion_peticion_recibida", **campos)
        token_contexto = _request_id.set(request_id)

        async def responder(mensaje: Message) -> None:
            if mensaje["type"] == "http.response.start":
                salida = MutableHeaders(scope=mensaje)
                salida["x-request-id"] = request_id
                if cabeceras.get(_CABECERA_TRAZA) == "primera-aprobacion":
                    salida[_CABECERA_SERVICIO] = self.servicio
                _registrar("cancelacion_respuesta_servicio", **campos, estado_http=mensaje["status"],
                           duracion_ms=round((perf_counter() - inicio) * 1000, 1))
            await send(mensaje)

        try:
            await self.app(scope, receive, responder)
        except Exception:
            _registrar("cancelacion_excepcion_servicio", **campos, categoria="excepcion_no_controlada",
                       duracion_ms=round((perf_counter() - inicio) * 1000, 1))
            raise
        finally:
            _request_id.reset(token_contexto)
