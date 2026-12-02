"""Consulta el presupuesto con la identidad de la solicitud."""
from services.ms4_evidencias.application.ports.servicio_presupuestos import VerificadorPresupuestos
from services.ms4_evidencias.domain.rules.asociacion import exigir_misma_orden


def verificar_presupuesto(
    verificador: VerificadorPresupuestos, presupuesto_id: int, orden_id: int, token: str,
) -> None:
    exigir_misma_orden(orden_id, verificador.orden_del_presupuesto(presupuesto_id, token))
