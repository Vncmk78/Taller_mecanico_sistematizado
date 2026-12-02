"""Congela una versión y determina si el envío requiere sincronizar la orden."""
from services.ms3_presupuestos.application.ports.envio_presupuesto import RegistroEnvio
from services.ms3_presupuestos.application.ports.errores import ConflictoDeDatos, ReglaDeDatosViolada


def enviar(registro: RegistroEnvio) -> str | None:
    with registro.transaccion():
        version = registro.bloquear_version()
        if version.enviada:
            raise ConflictoDeDatos(f"La versión {version.numero} ya fue enviada")
        if version.numero != version.ultima:
            raise ConflictoDeDatos(
                f"La versión {version.numero} fue reemplazada por la versión {version.ultima}"
            )
        if not version.tiene_items:
            raise ReglaDeDatosViolada(f"La versión {version.numero} no tiene ítems; no se puede enviar")
        if version.items_sin_precio:
            raise ReglaDeDatosViolada(
                "Complete el precio de estos ítems antes de enviar: "
                + ", ".join(version.items_sin_precio)
            )
        registro.confirmar_envio()
        return None if version.con_aprobacion else "esperando_aprobacion"
