"""Coordina un intento. La red se usa entre las dos transacciones SQL."""
from services.ms1_auth.application.ports.proveedor_notificaciones import (
    ColaEntregas, FalloCanal, ProveedorNotificaciones, SinConfiguracion,
)
from services.ms1_auth.domain.entities.entrega_notificacion import EntregaReclamada, ResultadoEntrega


def procesar_siguiente(cola: ColaEntregas, proveedor: ProveedorNotificaciones) -> bool:
    entrega = cola.reclamar()
    if entrega is None:
        return False
    cola.finalizar(entrega, enviar(entrega, proveedor))
    return True


def enviar(entrega: EntregaReclamada, proveedor: ProveedorNotificaciones) -> ResultadoEntrega:
    if not entrega.permitido:
        return ResultadoEntrega("omitida", "destinatario_no_disponible")
    try:
        return ResultadoEntrega("aceptada", proveedor=proveedor.enviar(entrega))
    except SinConfiguracion:
        return ResultadoEntrega("sin_configuracion", "proveedor_no_configurado")
    except FalloCanal as exc:
        estado = "omitida" if exc.desactivar_dispositivo else "fallida"
        return ResultadoEntrega(estado, exc.codigo, desactivar_dispositivo=exc.desactivar_dispositivo)
    except Exception:
        return ResultadoEntrega("fallida", "error_de_canal")
