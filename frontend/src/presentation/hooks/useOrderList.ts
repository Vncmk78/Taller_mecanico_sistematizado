import { useCallback, useMemo, useRef } from 'react';
import type { User, UserRole } from '@/domain/entities/User';
import { orderService } from '@/infrastructure/api/OrderService';
import { perfilClienteService } from '@/infrastructure/api/PerfilClienteService';
import { vehicleService } from '@/infrastructure/api/VehicleService';
import { useAuthStore } from '@/infrastructure/stores/useAuthStore';
import { emptyOrderList, useOrderStore } from '@/infrastructure/stores/useOrderStore';
import { useOrderRevalidation } from './useOrderRevalidation';

export function orderListScope(user: User | null, portal: UserRole): string {
    return JSON.stringify([user?.id, portal, [...(user?.roles ?? (user ? [user.role] : []))].sort()]);
}

export function useOrderList(portal: UserRole, automatic = true) {
    const user = useAuthStore((state) => state.user);
    const scope = orderListScope(user, portal);
    const mountedSession = useRef(useOrderStore.getState().sessionVersion);
    const list = useOrderStore((state) => state.lists[scope] ?? emptyOrderList);
    const entities = useOrderStore((state) => state.orders);
    const fetchOrders = useOrderStore((state) => state.fetchOrders);

    const load = useCallback(async (background: boolean) => {
        if (useOrderStore.getState().sessionVersion !== mountedSession.current) return;
        await fetchOrders(scope, async () => {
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
        }, { background, join: true });
    }, [scope, fetchOrders, portal, user]);

    const markRead = useOrderRevalidation(portal, scope, automatic, () => load(true));
    const loadOrders = useCallback(() => {
        markRead();
        return load(false);
    }, [markRead, load]);

    const orders = useMemo(() => entities.filter((order) => list.ids.has(order.id)), [entities, list.ids]);
    return { ...list, orders, loadOrders, scope };
}
