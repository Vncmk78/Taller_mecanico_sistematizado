"""Catálogo de estados de una orden de trabajo de MS2."""

# Códigos fijos del catálogo. Se usan desde el código en vez de "números mágicos".
RECIBIDO = 1
ESPERANDO_DIAGNOSTICO = 2
ESPERANDO_APROBACION_PRESUPUESTO = 3
ESPERANDO_REPUESTOS = 4
EN_REPARACION = 5
LISTO = 6
ENTREGADO = 7
CANCELADO = 8

ESTADOS_ORDEN: dict[int, str] = {
    RECIBIDO: "Recibido",
    ESPERANDO_DIAGNOSTICO: "Esperando diagnóstico",
    ESPERANDO_APROBACION_PRESUPUESTO: "Esperando aprobación de presupuesto",
    ESPERANDO_REPUESTOS: "Esperando repuestos",
    EN_REPARACION: "En reparación",
    LISTO: "Listo",
    ENTREGADO: "Entregado",
    CANCELADO: "Cancelado",
}

ESTADOS_TERMINALES: frozenset[int] = frozenset({ENTREGADO, CANCELADO})
