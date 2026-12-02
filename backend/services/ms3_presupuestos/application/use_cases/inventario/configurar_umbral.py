"""Cambia el umbral general y registra los cruces en la misma transacción."""

from services.ms3_presupuestos.application.ports.umbral_inventario import RegistroUmbral, UmbralVigente
from services.ms3_presupuestos.domain.rules.inventario import esta_bajo_umbral, resolver_umbral


def cambiar(
    registro: RegistroUmbral, *, valor: int, administrador_id: int, observacion: str | None,
) -> UmbralVigente:
    with registro.transaccion():
        anterior = registro.bloquear_umbral()
        if anterior != valor:
            registro.guardar_cambio(valor, anterior, administrador_id, observacion)
            for repuesto in registro.bloquear_repuestos(incluir_particulares=anterior is None):
                antes = resolver_umbral(repuesto.umbral_particular, anterior)
                ahora = resolver_umbral(repuesto.umbral_particular, valor)
                if ahora is not None and esta_bajo_umbral(repuesto.stock, ahora) and not esta_bajo_umbral(repuesto.stock, antes):
                    registro.alertar(repuesto.repuesto_id, ahora)
    return registro.vigente()
