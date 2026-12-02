"""Cupo diario y datos de auditoría de un ingreso físico."""
from dataclasses import dataclass
from datetime import date


@dataclass(frozen=True)
class RechazoCupoIngreso:
    """Datos de una validación rechazada, tomados en el momento de validar.

    La validación ya no confirma nada por sí misma: quien la llama deshace su
    transacción y después guarda esta auditoría con `registrar_rechazo_cupo`.
    """

    vehiculo_id: int
    jornada_local: date
    ingresos_registrados: int
    max_ingresos_diarios: int | None
    administrador_id: int
    resultado: str


class _RechazoCupoError(Exception):
    def __init__(self, mensaje: str, rechazo: RechazoCupoIngreso | None = None) -> None:
        super().__init__(mensaje)
        self.rechazo = rechazo


class CupoDiarioNoConfiguradoError(_RechazoCupoError):
    """El Administrador debe configurar el máximo diario antes de recibir."""


class CupoDiarioExcedidoError(_RechazoCupoError):
    """El taller ya alcanzó el máximo diario de ingresos físicos."""


@dataclass(frozen=True)
class ValidacionCupoIngreso:
    jornada_local: date
    ingresos_registrados: int
    max_ingresos_diarios: int
    administrador_id: int
    vehiculo_id: int


def evaluar_cupo(
    *, vehiculo_id: int, administrador_id: int, jornada: date,
    cantidad: int, maximo: int | None,
) -> ValidacionCupoIngreso:
    """Evalúa el cupo con los valores leídos bajo el bloqueo de la jornada."""
    if maximo is None:
        raise CupoDiarioNoConfiguradoError(
            "Configura el máximo diario de ingresos físicos antes de recibir vehículos",
            RechazoCupoIngreso(
                vehiculo_id=vehiculo_id,
                jornada_local=jornada,
                ingresos_registrados=cantidad,
                max_ingresos_diarios=None,
                administrador_id=administrador_id,
                resultado="cupo_no_configurado",
            ),
        )
    if cantidad >= maximo:
        raise CupoDiarioExcedidoError(
            "El taller ya alcanzó el máximo diario de ingresos físicos",
            RechazoCupoIngreso(
                vehiculo_id=vehiculo_id,
                jornada_local=jornada,
                ingresos_registrados=cantidad,
                max_ingresos_diarios=maximo,
                administrador_id=administrador_id,
                resultado="cupo_excedido",
            ),
        )
    return ValidacionCupoIngreso(
        jornada_local=jornada,
        ingresos_registrados=cantidad,
        max_ingresos_diarios=maximo,
        administrador_id=administrador_id,
        vehiculo_id=vehiculo_id,
    )
