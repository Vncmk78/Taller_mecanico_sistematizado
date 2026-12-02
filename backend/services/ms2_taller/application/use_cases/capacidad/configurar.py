"""Aplica cambios de capacidad, con auditoría únicamente cuando difiere el valor."""

from datetime import date

from services.ms2_taller.application.ports.configuracion_taller import RegistroCapacidad, RegistroCupo


def configurar_mecanicos[Configuracion](
    registro: RegistroCapacidad[Configuracion], limite: int, administrador_id: int,
) -> tuple[Configuracion, list[dict[str, int]]]:
    with registro.transaccion():
        if registro.bloquear_limite() != limite:
            registro.cambiar_limite(limite, administrador_id)
        configuracion = registro.confirmar_configuracion()
        return configuracion, registro.sobre_limite(limite)


def configurar_ingresos[Configuracion](
    registro: RegistroCupo[Configuracion], limite: int, administrador_id: int,
) -> tuple[Configuracion, date, int, bool]:
    with registro.transaccion():
        if registro.bloquear_limite() != limite:
            registro.cambiar_limite(limite, administrador_id)
        jornada = registro.jornada_actual()
        configuracion = registro.confirmar_configuracion()
        cantidad = registro.contar_ingresos(jornada)
        return configuracion, jornada, cantidad, cantidad > limite
