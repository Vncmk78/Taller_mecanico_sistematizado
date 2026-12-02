"""Estados de entrega que admiten un reintento solicitado por el usuario."""


from shared.domain.estados_orden import (
    CANCELADO,
    EN_REPARACION,
    ENTREGADO,
    ESPERANDO_APROBACION_PRESUPUESTO,
    ESPERANDO_DIAGNOSTICO,
    ESPERANDO_REPUESTOS,
    ESTADOS_ORDEN,
    LISTO,
    RECIBIDO,
)


_MENSAJES_ESTADO = {
    RECIBIDO: (
        "El taller confirmó el ingreso de tu vehículo. "
        "El siguiente paso es asignar un mecánico."
    ),
    ESPERANDO_DIAGNOSTICO: (
        "El taller asignó un mecánico a tu orden. El diagnóstico está pendiente."
    ),
    ESPERANDO_APROBACION_PRESUPUESTO: (
        "El taller envió tu presupuesto. Entra a TallerConnect para revisarlo "
        "y decidir si lo apruebas o lo rechazas."
    ),
    ESPERANDO_REPUESTOS: (
        "Tu presupuesto fue aprobado. El taller espera los repuestos "
        "necesarios para comenzar la reparación."
    ),
    EN_REPARACION: (
        "Tu vehículo entró en reparación. Puedes seguir el avance en TallerConnect."
    ),
    LISTO: "Tu vehículo está listo. Coordina el retiro con el taller.",
    ENTREGADO: "El taller registró la entrega de tu vehículo.",
    CANCELADO: (
        "Tu orden fue cancelada. Si tu vehículo sigue en el taller, "
        "coordina la devolución con el taller."
    ),
}


def texto_estado_orden(orden_id: int, estado_nuevo: int) -> tuple[str, str]:
    return f"Orden #{orden_id} · {ESTADOS_ORDEN[estado_nuevo]}", _MENSAJES_ESTADO[estado_nuevo]


def canal_reintentable(estado: str) -> bool:
    return estado in {"fallida", "sin_configuracion"}


def texto_bienvenida_cliente() -> tuple[str, str]:
    return (
        "Te damos la bienvenida a TallerConnect",
        "Tu cuenta de cliente se creó correctamente. "
        "Para comenzar, abre TallerConnect y elige Iniciar sesión con el correo "
        "que usaste al registrarte. Desde tu cuenta puedes registrar tu vehículo "
        "y consultar el avance de tus órdenes.",
    )
