"""Selecciona los canales de un aviso y conserva su clave de deduplicación."""

from uuid import UUID

from services.ms1_auth.application.ports.canales_notificacion import EncoladoCanales


def encolar(encolado: EncoladoCanales, evento_id: UUID, tipo: str, *, solo_correo: bool) -> None:
    existentes = encolado.claves_existentes()

    def agregar(canal: str, dispositivo: UUID | None = None, estado: str = "pendiente") -> None:
        clave = f'{canal}:{evento_id}:{dispositivo or "ninguno"}'
        if clave not in existentes:
            encolado.agregar(canal, clave, dispositivo, estado)

    agregar("correo")
    if solo_correo or tipo == "stock.alerta":
        return
    dispositivos = list(encolado.dispositivos_activos())
    for dispositivo in dispositivos:
        agregar("push", dispositivo)
    if not dispositivos:
        agregar("push", estado="sin_dispositivo")
