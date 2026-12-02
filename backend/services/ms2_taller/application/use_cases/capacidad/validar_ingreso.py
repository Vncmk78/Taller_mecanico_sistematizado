"""Valida el cupo con la lectura bloqueada de la jornada local."""

from services.ms2_taller.application.ports.configuracion_taller import LecturaCupo
from services.ms2_taller.domain.rules.cupo_ingresos import ValidacionCupoIngreso, evaluar_cupo


def validar(
    cupo: LecturaCupo, *, vehiculo_id: int, administrador_id: int,
) -> ValidacionCupoIngreso:
    jornada, cantidad, maximo = cupo.leer_cupo_bloqueado()
    return evaluar_cupo(
        vehiculo_id=vehiculo_id, administrador_id=administrador_id,
        jornada=jornada, cantidad=cantidad, maximo=maximo,
    )
