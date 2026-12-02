import type { Order } from '@/domain/entities/Order';
import type { OrderPort } from '@/domain/ports/OrderPort';

type HistorialVehiculo = Pick<OrderPort, 'getVehicleOrderHistory'>;

export interface InstantaneaIngreso {
    total: number;
}

export interface ResultadoVerificacionIngreso {
    estado: 'sin_confirmar' | 'no_encontrada' | 'por_revisar';
    nuevas: Order[];
}

const MAX_ORDENES_REVISION = 10;

export async function tomarInstantaneaIngreso(
    historial: HistorialVehiculo, vehiculoId: string,
): Promise<InstantaneaIngreso | null> {
    try {
        const pagina = await historial.getVehicleOrderHistory(vehiculoId, { limit: 1, offset: 0 });
        return { total: pagina.total };
    } catch {
        return null;
    }
}

/** Detecta nuevas órdenes para revisión sin atribuirlas a una petición incierta. */
export async function verificarIngreso(
    historial: HistorialVehiculo, vehiculoId: string, instantanea: InstantaneaIngreso | null,
): Promise<ResultadoVerificacionIngreso> {
    if (!instantanea) return { estado: 'sin_confirmar', nuevas: [] };
    try {
        const pagina = await historial.getVehicleOrderHistory(vehiculoId, {
            limit: MAX_ORDENES_REVISION,
            offset: 0,
        });
        const cantidadNuevas = pagina.total - instantanea.total;
        if (cantidadNuevas <= 0) return { estado: 'no_encontrada', nuevas: [] };
        return { estado: 'por_revisar', nuevas: pagina.items.slice(0, cantidadNuevas) };
    } catch {
        return { estado: 'sin_confirmar', nuevas: [] };
    }
}
