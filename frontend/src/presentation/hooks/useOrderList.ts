import { consultarOrdenes } from '@/application/use_cases/ordenes/consultar_ordenes';
import { useCallback, useMemo, useRef } from 'react';
import type { User, UserRole } from '@/domain/entities/User';
import { useServicios } from '@/infrastructure/composicion';
import { useAuthStore } from '@/infrastructure/stores/useAuthStore';
import { emptyOrderList, useOrderStore } from '@/infrastructure/stores/useOrderStore';
import { useOrderRevalidation } from './useOrderRevalidation';

export function orderListScope(user: User | null, portal: UserRole): string {
    return JSON.stringify([user?.id, portal, [...(user?.roles ?? (user ? [user.role] : []))].sort()]);
}

export function useOrderList(portal: UserRole, automatic = true) {
    const servicios = useServicios();
    const user = useAuthStore((state) => state.user);
    const scope = orderListScope(user, portal);
    const mountedSession = useRef(useOrderStore.getState().sessionVersion);
    const list = useOrderStore((state) => state.lists[scope] ?? emptyOrderList);
    const entities = useOrderStore((state) => state.orders);
    const fetchOrders = useOrderStore((state) => state.fetchOrders);

    const load = useCallback(async (background: boolean) => {
        if (useOrderStore.getState().sessionVersion !== mountedSession.current) return;
        await fetchOrders(scope, () => consultarOrdenes(servicios, user, portal), { background, join: true });
    }, [scope, fetchOrders, portal, user, servicios]);

    const markRead = useOrderRevalidation(portal, scope, automatic, () => load(true));
    const loadOrders = useCallback(() => {
        markRead();
        return load(false);
    }, [markRead, load]);

    const orders = useMemo(() => entities.filter((order) => list.ids.has(order.id)), [entities, list.ids]);
    return { ...list, orders, loadOrders, scope };
}
