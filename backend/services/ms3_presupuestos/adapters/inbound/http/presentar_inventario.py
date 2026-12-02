"""Convierte resultados de inventario en sus contratos HTTP."""

from dataclasses import asdict

from services.ms3_presupuestos.adapters.inbound.http.schemas.inventario import (
    AlertaRepuesto,
    CompromisoOrden,
    DisponibilidadRepuesto,
    PaginaAlertas,
    ResultadoDisponibilidad,
    StockSalida,
)
from services.ms3_presupuestos.application.use_cases.inventario.consultar_alertas import AlertaInventario
from services.ms3_presupuestos.application.use_cases.inventario.consultar_disponibilidad import DisponibilidadConsultada
from services.ms3_presupuestos.application.use_cases.inventario.consultar_stock import EstadoStock


def presentar_stock(resultado: EstadoStock) -> StockSalida:
    return StockSalida(
        **asdict(resultado.existencia),
        comprometido=resultado.comprometido,
        disponible=resultado.disponible,
        umbral_efectivo=resultado.umbral_efectivo,
        bajo_umbral=resultado.bajo_umbral,
        compromisos=[CompromisoOrden(orden_id=orden, comprometido=cantidad)
                     for orden, cantidad in resultado.compromisos],
    )


def presentar_alertas(general: int | None, alertas: list[AlertaInventario]) -> PaginaAlertas:
    return PaginaAlertas(
        umbral_general=general,
        total=len(alertas),
        alertas=[AlertaRepuesto(
            **asdict(alerta.existencia), umbral_efectivo=alerta.umbral_efectivo, faltan=alerta.faltan,
        ) for alerta in alertas],
    )


def presentar_disponibilidad(resultado: DisponibilidadConsultada) -> ResultadoDisponibilidad:
    return ResultadoDisponibilidad(
        orden_id=resultado.orden_id,
        disponible=resultado.disponible,
        repuestos=[DisponibilidadRepuesto.model_validate(repuesto, from_attributes=True)
                   for repuesto in resultado.repuestos],
        presupuesto_id=resultado.presupuesto_id,
        version=resultado.version,
    )
