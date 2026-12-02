"""Guarda una evidencia y compensa la transferencia ante un fallo de persistencia."""
import uuid
from collections.abc import Callable
from datetime import datetime, timezone
from typing import BinaryIO, Protocol

from services.ms4_evidencias.application.ports.recepcion import ArchivosEvidencia, RegistroEvidencias
from services.ms4_evidencias.application.use_cases.evidencias.preparar_archivo import preparar_archivo
from services.ms4_evidencias.domain.entities.evidencia import ContextoEvidencia, EstadoEvidencia
from services.ms4_evidencias.domain.rules.asociacion import exigir_orden_abierta
from services.ms4_evidencias.domain.rules.clave_objeto import generar_clave_objeto, nombre_limpio
from services.ms4_evidencias.domain.rules.contexto import normalizar_request_id
from services.ms4_evidencias.domain.rules.validacion_archivos import PoliticaArchivos


class GuardadoEvidenciaError(Exception):
    """La base falló al guardar la evidencia después de subir el archivo (503).

    La subida ya se compensó (rollback + borrado del objeto). Si el borrado
    también falló, `clave_huerfana` trae la clave del objeto que quedó en el
    almacenamiento sin fila que lo respalde, para registrarlo y limpiarlo
    después; si la compensación funcionó, vale None. La causa original va
    encadenada (`__cause__`) y nunca se expone al cliente.
    """

    def __init__(
        self,
        clave_huerfana: str | None = None,
        evidencia_id: uuid.UUID | None = None,
    ) -> None:
        super().__init__("No se pudo guardar la evidencia")
        self.clave_huerfana = clave_huerfana
        self.evidencia_id = evidencia_id


def registrar_evidencia(
    archivos: ArchivosEvidencia, registro: RegistroEvidencias, *, archivo: BinaryIO,
    nombre_original: str, content_type: str, orden_id: int, presupuesto_id: int | None,
    contexto: ContextoEvidencia, visible_cliente: bool | None, autor_usuario_id: int,
    request_id: str | None, politica: PoliticaArchivos,
) -> uuid.UUID:
    content_type, tipo, sha256, tamano = preparar_archivo(archivo, content_type, politica)

    evidencia_id = uuid.uuid4()
    clave = generar_clave_objeto(
        orden_id, content_type, evidencia_id=evidencia_id
    )

    try:
        archivos.subir(clave, archivo, content_type, evidencia_id, orden_id, sha256, autor_usuario_id)
    except Exception:
        archivos.compensar_transferencia(clave, evidencia_id, orden_id)
        raise

    campos: dict = {
        "evidencia_id": evidencia_id,
        "orden_id": orden_id,
        "presupuesto_id": presupuesto_id,
        "autor_usuario_id": autor_usuario_id,
        "contexto": contexto,
        "tipo_archivo": tipo,
        "estado": EstadoEvidencia.CONFIRMADA,
        "clave_objeto": clave,
        "nombre_original": nombre_limpio(nombre_original),
        "content_type": content_type,
        "tamano_bytes": tamano,
        "sha256": sha256,
        "request_id": normalizar_request_id(request_id),
        "confirmada_en": datetime.now(timezone.utc),
    }
    # visible_cliente: si no viene, rige el default por contexto del modelo.
    if visible_cliente is not None:
        campos["visible_cliente"] = visible_cliente

    try:
        registro.confirmar(campos)
    except Exception as exc:
        clave_huerfana = None
        try:
            archivos.eliminar(clave)
        except Exception:
            clave_huerfana = clave
        raise GuardadoEvidenciaError(clave_huerfana, evidencia_id) from exc
    return evidencia_id


class DatosDeCarga(Protocol):
    @property
    def orden_id(self) -> int: ...
    @property
    def presupuesto_id(self) -> int | None: ...


def validar_carga[Datos: DatosDeCarga](
    orden_id: int,
    consultar_orden: Callable[[int], int | None],
    leer_datos: Callable[[], Datos],
    verificar_presupuesto: Callable[[int, int], None],
) -> Datos:
    """Comprueba las referencias antes de transferir el archivo al bucket."""
    exigir_orden_abierta(consultar_orden(orden_id))
    datos = leer_datos()
    if datos.presupuesto_id is not None:
        verificar_presupuesto(datos.presupuesto_id, datos.orden_id)
    return datos
