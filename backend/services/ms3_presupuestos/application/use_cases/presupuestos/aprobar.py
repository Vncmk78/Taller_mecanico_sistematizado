"""Evalúa y reserva inventario para una aprobación en curso."""

from services.ms3_presupuestos.application.ports.decision_presupuesto import RegistroDecision


def preparar_aprobacion[Faltante](
    registro: RegistroDecision[Faltante], cliente_usuario_id: int,
) -> tuple[list[Faltante], dict[int, int]]:
    pendientes = registro.calcular_pendientes()
    faltantes = registro.bloquear_y_consultar_faltantes(pendientes)
    if faltantes:
        return faltantes, {}
    registro.ajustar_reserva(pendientes, cliente_usuario_id)
    return [], {repuesto: cantidad for repuesto, cantidad in pendientes.items() if cantidad}
