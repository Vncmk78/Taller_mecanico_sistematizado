"""Reprograma los canales reintentables de un aviso propio."""

from services.ms1_auth.application.ports.canales_notificacion import ReintentoEntregas
from services.ms1_auth.domain.rules.notificaciones import canal_reintentable


def reintentar[Aviso, Entrega](
    registro: ReintentoEntregas[Aviso, Entrega], usuario_id: int, notificacion_id: int,
) -> list[Entrega]:
    aviso = registro.obtener_aviso_propio(usuario_id, notificacion_id)
    with registro.transaccion():
        registro.preparar_canales(aviso)
        for entrega in registro.bloquear_entregas(notificacion_id):
            if canal_reintentable(entrega.estado):
                registro.reprogramar(entrega.entrega_id)
    return registro.leer_entregas(notificacion_id)
