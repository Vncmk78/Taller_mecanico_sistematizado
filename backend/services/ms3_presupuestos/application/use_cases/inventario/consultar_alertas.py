"""Consulta y prioriza alertas por unidades faltantes y nombre."""

from dataclasses import dataclass

from services.ms3_presupuestos.application.ports.repositorio_inventario import ConsultaAlertas
from services.ms3_presupuestos.domain.rules.disponibilidad import Existencia
from services.ms3_presupuestos.domain.rules.inventario import resolver_umbral


@dataclass(frozen=True)
class AlertaInventario:
    existencia: Existencia
    umbral_efectivo: int
    faltan: int


def consultar_alertas(inventario: ConsultaAlertas) -> tuple[int | None, list[AlertaInventario]]:
    general = inventario.umbral_general()
    alertas = []
    for repuesto in inventario.bajo_umbral(general, limite=200):
        efectivo = resolver_umbral(repuesto.umbral_particular, general)
        if efectivo is not None:
            existencia = repuesto.existencia
            alertas.append(AlertaInventario(existencia, efectivo, efectivo - existencia.stock))
    alertas.sort(key=lambda alerta: (-alerta.faltan, alerta.existencia.nombre.lower()))
    return general, alertas
