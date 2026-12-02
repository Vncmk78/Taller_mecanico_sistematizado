"""Consulta a MS2 si una orden es visible para quien llama (§8: validación por API).

MS3 guarda `orden_id` como referencia lógica: no sabe quién es el dueño del
vehículo. Para que SOLO el cliente propietario vea y decida el presupuesto
(§4.3), MS3 llama a `GET {MS2_URL}/ordenes/{orden_id}` con el MISMO JWT del
usuario. MS2 aplica su propia visibilidad por rol:

    200 → la orden es visible para ese usuario (es suya)
    404 / 403 → no existe o no es suya  → OrdenNoVisible
    otro / sin conexión / timeout       → ServicioOrdenesNoDisponible (503)

`VerificadorOrdenes` es el puerto; los routers lo reciben por dependencia, así
las pruebas lo reemplazan sin levantar MS2.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

import httpx
from pydantic import BaseModel, ConfigDict, Field

from services.ms3_presupuestos.infrastructure.config import settings
from shared.auth import NombreRol, PrincipalAutenticado
from shared.correlacion import cabeceras_correlacion
from shared.traza_cancelacion import TrazaLlamada, propagar_traza
from shared.contratos_decisiones import (
    AplicacionDecisionRespuesta,
    AplicacionDisponibilidadRepuestosRespuesta,
    AplicacionEnvioPresupuestoRespuesta,
    DisponibilidadRepuestosSolicitud,
)


class OrdenNoVisible(Exception):
    """La orden no existe o no pertenece al usuario."""


class AplicacionDisponibilidadPendienteError(Exception):
    """MS3 reservó stock, pero no confirmó el cambio de estado en MS2."""

    def __init__(self, orden_id: int, clave_operacion: str, status_code: int | None = None):
        super().__init__("La aplicación de disponibilidad en MS2 no está confirmada")
        self.orden_id = orden_id
        self.clave_operacion = clave_operacion
        self.status_code = status_code


class ReservaRepuestosNoAplicableError(Exception):
    """MS2 rechazó la transición por incompatibilidad de orden o reserva."""

    def __init__(self, status_code: int):
        super().__init__(f"MS2 rechazó la aplicación ({status_code})")
        self.status_code = status_code


class ServicioOrdenesNoDisponible(Exception):
    """MS2 no respondió de forma utilizable; no se puede validar la orden."""


@dataclass(frozen=True)
class OrdenVisible:
    """Lo que MS3 necesita saber de la orden (MS2 es la fuente, §8).

    `estado_codigo` es None si MS2 no lo informó: en ese caso MS3 no puede
    aplicar reglas por estado y deja la decisión final a MS2.
    """

    orden_id: int
    estado_codigo: int | None = None


class VerificadorOrdenes(Protocol):
    def verificar_creacion_presupuesto(
        self, orden_id: int, token: str, principal: PrincipalAutenticado,
    ) -> OrdenVisible | None:
        """Exige existencia y, salvo Administrador, asignación al mecánico."""

    def verificar_acceso(self, orden_id: int, token: str) -> OrdenVisible | None:
        """Lanza OrdenNoVisible o ServicioOrdenesNoDisponible si no hay acceso."""

    def verificar_propiedad(self, orden_id: int, token: str) -> OrdenVisible | None:
        """Exige propietario; la visibilidad por otro rol no es suficiente."""


class _OrdenParaPresupuesto(BaseModel):
    model_config = ConfigDict(strict=True)

    orden_id: int = Field(gt=0)
    mecanico_actual_id: int | None = Field(gt=0)


class VerificadorOrdenesHttp:
    def __init__(self, url_base: str, timeout: float) -> None:
        self.url_base = url_base.rstrip("/")
        self.timeout = timeout

    def verificar_creacion_presupuesto(
        self, orden_id: int, token: str, principal: PrincipalAutenticado,
    ) -> OrdenVisible:
        respuesta = self._verificar(f"/ordenes/{orden_id}", orden_id, token)
        try:
            orden = _OrdenParaPresupuesto.model_validate(respuesta.json())
        except ValueError as exc:
            raise ServicioOrdenesNoDisponible() from exc
        if orden.orden_id != orden_id:
            raise ServicioOrdenesNoDisponible()
        if (
            NombreRol.ADMINISTRADOR not in principal.roles
            and orden.mecanico_actual_id != principal.usuario_id
        ):
            raise OrdenNoVisible(orden_id)
        return _orden(orden_id, respuesta)

    def verificar_acceso(self, orden_id: int, token: str) -> OrdenVisible:
        return _orden(orden_id, self._verificar(f"/ordenes/{orden_id}", orden_id, token))

    def verificar_propiedad(self, orden_id: int, token: str) -> OrdenVisible:
        return _orden(orden_id, self._verificar(
            f"/ordenes/{orden_id}", orden_id, token, solo_propietario=True,
        ))

    def _verificar(
        self, ruta: str, orden_id: int, token: str, *, solo_propietario: bool = False,
    ) -> httpx.Response:
        url = f"{self.url_base}{ruta}"
        if solo_propietario:
            url += "?solo_propietario=true"
        cabeceras = {"Authorization": f"Bearer {token}", **cabeceras_correlacion()}
        propagar_traza(cabeceras)
        with TrazaLlamada(
            origen="ms3", destino="ms2",
            operacion="verificar_propiedad" if solo_propietario else "verificar_acceso",
            url=url, ruta=ruta, cabeceras=cabeceras, timeout=self.timeout,
        ) as traza:
            try:
                respuesta = traza.respuesta = httpx.get(
                    url, headers=cabeceras, timeout=self.timeout,
                )
            except httpx.HTTPError as exc:
                raise ServicioOrdenesNoDisponible(str(exc)) from exc
            if respuesta.status_code != 200:
                if traza.request_id is not None:
                    traza.categoria = traza.clasificar_http()
                if respuesta.status_code in (403, 404):
                    raise OrdenNoVisible(orden_id)
                raise ServicioOrdenesNoDisponible(f"MS2 respondió {respuesta.status_code}")
            if solo_propietario and respuesta.headers.get("X-Orden-Propiedad-Verificada") != "true":
                # Un MS2 anterior puede ignorar la query. Se exige confirmación explícita.
                traza.categoria = "propiedad_no_confirmada"
                raise ServicioOrdenesNoDisponible("MS2 no confirmó la verificación de propiedad")
            if traza.request_id is not None:
                traza.categoria = _diagnosticar_orden(respuesta, orden_id, solo_propietario)
            return respuesta


def _diagnosticar_orden(respuesta: httpx.Response, orden_id: int, solo_propietario: bool) -> str:
    """Distingue respuestas anómalas para la traza sin cambiar el contrato del verificador."""
    try:
        datos = respuesta.json()
    except ValueError:
        tipo = respuesta.headers.get("content-type", "").partition(";")[0].strip().lower()
        return "html_inesperado" if tipo in ("text/html", "application/xhtml+xml") else "json_invalido"
    recibido = datos.get("orden_id") if isinstance(datos, dict) else None
    if type(recibido) is not int:
        return "contrato_invalido"
    if recibido != orden_id:
        return "orden_discordante"
    return "propiedad_verificada" if solo_propietario else "acceso_verificado"


def _orden(orden_id: int, respuesta: httpx.Response) -> OrdenVisible:
    """Lee `estado_codigo` de OrdenRespuesta; si no viene o no es válido, queda None."""
    try:
        cuerpo = respuesta.json()
    except ValueError:
        return OrdenVisible(orden_id)
    estado = cuerpo.get("estado_codigo") if isinstance(cuerpo, dict) else None
    valido = isinstance(estado, int) and not isinstance(estado, bool) and 1 <= estado <= 8
    return OrdenVisible(orden_id, estado if valido else None)


def obtener_verificador_ordenes() -> VerificadorOrdenes:
    return VerificadorOrdenesHttp(settings.MS2_URL, settings.MS2_TIMEOUT_SEGUNDOS)


class DecisionAplicacionPendienteError(Exception):
    """MS3 guardó la decisión, pero el efecto en MS2 no está confirmado."""

    def __init__(self, orden_id: int, decision_id: int,
                 estado_ms2: int | None = None, detalle_ms2: str | None = None) -> None:
        super().__init__("La aplicación en MS2 no está confirmada")
        self.orden_id = orden_id
        self.decision_id = decision_id
        self.estado_ms2 = estado_ms2
        self.detalle_ms2 = detalle_ms2


class CoordinadorOrdenes(Protocol):
    def aplicar(self, orden_id: int, decision_id: int, token: str) -> AplicacionDecisionRespuesta: ...


class CoordinadorOrdenesHttp:
    def __init__(self, url_base: str, timeout: float) -> None:
        self.url_base = url_base.rstrip("/")
        self.timeout = timeout

    def aplicar(self, orden_id: int, decision_id: int, token: str) -> AplicacionDecisionRespuesta:
        try:
            respuesta = httpx.post(
                f"{self.url_base}/ordenes/{orden_id}/decisiones-presupuesto",
                json={"decision_id": decision_id},
                headers={"Authorization": f"Bearer {token}", **cabeceras_correlacion()}, timeout=self.timeout,
            )
        except httpx.HTTPError as exc:
            raise DecisionAplicacionPendienteError(orden_id, decision_id) from exc
        if respuesta.status_code != 200:
            try:
                body = respuesta.json()
                detalle = body.get("detail") if isinstance(body, dict) else None
            except ValueError:
                detalle = None
            raise DecisionAplicacionPendienteError(
                orden_id, decision_id, respuesta.status_code,
                detalle if isinstance(detalle, str) else None,
            )
        try:
            aplicada = AplicacionDecisionRespuesta.model_validate(respuesta.json())
        except ValueError as exc:
            raise DecisionAplicacionPendienteError(orden_id, decision_id) from exc
        if aplicada.decision_id != decision_id or aplicada.orden_id != orden_id:
            raise DecisionAplicacionPendienteError(orden_id, decision_id)
        return aplicada


def obtener_coordinador_ordenes() -> CoordinadorOrdenes:
    return CoordinadorOrdenesHttp(settings.MS2_URL, settings.MS2_TIMEOUT_SEGUNDOS)


class CoordinadorDisponibilidadRepuestos:
    def __init__(self, url_base: str, timeout: float) -> None:
        self.url_base = url_base.rstrip("/")
        self.timeout = timeout

    def aplicar(
        self, orden_id: int, clave_operacion: str, token: str,
    ) -> AplicacionDisponibilidadRepuestosRespuesta:
        try:
            respuesta = httpx.post(
                f"{self.url_base}/ordenes/{orden_id}/disponibilidad-repuestos",
                json=DisponibilidadRepuestosSolicitud(
                    clave_operacion=clave_operacion
                ).model_dump(),
                headers={"Authorization": f"Bearer {token}", **cabeceras_correlacion()},
                timeout=self.timeout,
            )
        except httpx.HTTPError as exc:
            raise AplicacionDisponibilidadPendienteError(
                orden_id, clave_operacion
            ) from exc
        if respuesta.status_code in (400, 401, 403, 404, 409, 422):
            raise ReservaRepuestosNoAplicableError(respuesta.status_code)
        if respuesta.status_code != 200:
            raise AplicacionDisponibilidadPendienteError(
                orden_id, clave_operacion, respuesta.status_code
            )
        try:
            aplicada = AplicacionDisponibilidadRepuestosRespuesta.model_validate(
                respuesta.json()
            )
        except ValueError as exc:
            raise AplicacionDisponibilidadPendienteError(
                orden_id, clave_operacion
            ) from exc
        if (
            aplicada.orden_id != orden_id
            or aplicada.clave_operacion != clave_operacion
            or aplicada.estado_aplicado != 5
        ):
            raise AplicacionDisponibilidadPendienteError(
                orden_id, clave_operacion
            )
        return aplicada


def obtener_coordinador_disponibilidad_repuestos() -> CoordinadorDisponibilidadRepuestos:
    return CoordinadorDisponibilidadRepuestos(
        settings.MS2_URL, settings.MS2_TIMEOUT_SEGUNDOS
    )


class EnvioPresupuestoAplicacionPendienteError(Exception):
    """MS3 guardó el envío, pero MS2 no confirmó la transición de la orden."""

    def __init__(self, orden_id: int, presupuesto_id: int,
                 estado_ms2: int | None = None, detalle_ms2: str | None = None) -> None:
        super().__init__("La aplicación del envío inicial en MS2 no está confirmada")
        self.orden_id = orden_id
        self.presupuesto_id = presupuesto_id
        self.estado_ms2 = estado_ms2
        self.detalle_ms2 = detalle_ms2


class CoordinadorEnviosPresupuesto(Protocol):
    def aplicar(self, orden_id: int, presupuesto_id: int, token: str
                ) -> AplicacionEnvioPresupuestoRespuesta: ...


class CoordinadorEnviosPresupuestoHttp:
    def __init__(self, url_base: str, timeout: float) -> None:
        self.url_base = url_base.rstrip("/")
        self.timeout = timeout

    def aplicar(self, orden_id: int, presupuesto_id: int, token: str
                ) -> AplicacionEnvioPresupuestoRespuesta:
        try:
            respuesta = httpx.post(
                f"{self.url_base}/ordenes/{orden_id}/envios-presupuesto",
                json={"presupuesto_id": presupuesto_id},
                headers={"Authorization": f"Bearer {token}", **cabeceras_correlacion()}, timeout=self.timeout,
            )
        except httpx.HTTPError as exc:
            raise EnvioPresupuestoAplicacionPendienteError(
                orden_id, presupuesto_id,
            ) from exc
        if respuesta.status_code != 200:
            try:
                body = respuesta.json()
                detalle = body.get("detail") if isinstance(body, dict) else None
            except ValueError:
                detalle = None
            raise EnvioPresupuestoAplicacionPendienteError(
                orden_id, presupuesto_id, respuesta.status_code,
                detalle if isinstance(detalle, str) else None,
            )
        try:
            aplicada = AplicacionEnvioPresupuestoRespuesta.model_validate(respuesta.json())
        except ValueError as exc:
            raise EnvioPresupuestoAplicacionPendienteError(
                orden_id, presupuesto_id,
            ) from exc
        if aplicada.presupuesto_id != presupuesto_id or aplicada.orden_id != orden_id:
            raise EnvioPresupuestoAplicacionPendienteError(orden_id, presupuesto_id)
        return aplicada


def obtener_coordinador_envios_presupuesto() -> CoordinadorEnviosPresupuesto:
    return CoordinadorEnviosPresupuestoHttp(settings.MS2_URL, settings.MS2_TIMEOUT_SEGUNDOS)
