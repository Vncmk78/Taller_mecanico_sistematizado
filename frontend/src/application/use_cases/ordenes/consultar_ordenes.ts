import type { User, UserRole } from '@/domain/entities/User';
import type { Servicios } from '@/application/servicios';

interface ConsultaOrdenes {
    orderService: Pick<Servicios['orderService'], 'getOrders'>;
    vehicleService: Pick<Servicios['vehicleService'], 'getAllVehicles'>;
    perfilClienteService: Pick<Servicios['perfilClienteService'], 'consultar'>;
}

export async function consultarOrdenes(
    { orderService, vehicleService, perfilClienteService }: ConsultaOrdenes,
    user: User | null, portal: UserRole,
) {
    const roles = user?.roles ?? (user ? [user.role] : []);
    if (portal !== 'cliente' || !roles.some((role) => role !== 'cliente')) {
        return orderService.getOrders();
    }

    // MS2 suma la visibilidad de los roles. El listado de vehículos también
    // puede incluir todo el taller, por lo que usamos el ID del perfil MS2.
    const [orders, vehicles, perfil] = await Promise.all([
        orderService.getOrders(),
        vehicleService.getAllVehicles(),
        perfilClienteService.consultar(),
    ]);
    const propios = new Set(vehicles.filter((v) => v.clientId === perfil.clienteId).map((v) => v.id));
    return orders.filter((order) => propios.has(order.vehicleId));
}
