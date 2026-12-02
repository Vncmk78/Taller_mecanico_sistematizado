import type { InventarioPort } from '@/domain/ports/InventarioPort';
import type { OrderPort } from '@/domain/ports/OrderPort';

interface ConsultasDeOrdenYStock {
    ordenes: Pick<OrderPort, 'getOrderById' | 'getOrderHistory'>;
    inventario: Pick<InventarioPort, 'getDisponibilidadOrden'>;
    actualizarHistorial: (id: string, consultar: OrderPort['getOrderHistory']) => Promise<unknown>;
}

/** Revalida las lecturas independientes después de una operación de inventario. */
export async function actualizarOrdenYStock(
    ordenId: number, { ordenes, inventario, actualizarHistorial }: ConsultasDeOrdenYStock,
) {
    const id = String(ordenId);
    const [orden, , disponibilidad] = await Promise.allSettled([
        ordenes.getOrderById(id),
        actualizarHistorial(id, ordenes.getOrderHistory),
        inventario.getDisponibilidadOrden(ordenId),
    ]);
    return {
        orden: orden.status === 'fulfilled' ? orden.value : undefined,
        disponibilidad: disponibilidad.status === 'fulfilled' ? disponibilidad.value : undefined,
    };
}
