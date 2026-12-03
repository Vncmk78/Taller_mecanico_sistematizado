import { useCallback, useEffect, useRef, useState } from 'react';
import type { Order } from '@/domain/entities/Order';
import type { UserRole } from '@/domain/entities/User';
import { useAuthStore } from '@/infrastructure/stores/useAuthStore';
import { useOrderStore } from '@/infrastructure/stores/useOrderStore';
import { orderListScope } from './useOrderList';
import { useOrderRevalidation } from './useOrderRevalidation';

export function useOrderDetail(
    id: string | undefined,
    portal: UserRole,
    loader: (id: string) => Promise<Order>
) {
    const user = useAuthStore((state) => state.user);
    const session = useOrderStore((state) => state.sessionVersion);
    const mountedSession = useRef(session);
    const listScope = orderListScope(user, portal);
    const scope = JSON.stringify([listScope, id, session]);
    const entity = useOrderStore((state) => state.orders.find((order) => order.id === id));
    const fetchOrder = useOrderStore((state) => state.fetchOrderById);
    const latestLoader = useRef(loader);
    const activeScope = useRef<string | null>(null);
    const [result, setResult] = useState<{
        scope: string;
        notFound: boolean;
        failed: boolean;
        verified: boolean;
        accessLost: boolean;
    }>();

    useEffect(() => {
        latestLoader.current = loader;
    }, [loader]);

    const read = useCallback(async () => {
        if (!id || activeScope.current !== scope || useOrderStore.getState().sessionVersion !== mountedSession.current) return;
        const result = await fetchOrder(id, latestLoader.current, scope);
        if (activeScope.current !== scope || useOrderStore.getState().sessionVersion !== session) return;

        const assigned = portal !== 'mecanico' || !user || result.order?.mecanicoActualId === user.id;
        const { lists } = useOrderStore.getState();
        const authorizedList = lists[listScope]?.ids.has(id) === true;
        const success = !!result.order && !result.readFailed && assigned;
        const notFound = result.notFound || (!!result.order && !assigned);
        if (notFound || result.denied) useOrderStore.getState().removeFromList(listScope, id);
        setResult((previous) => {
            const previouslyVerified = previous?.scope === scope && previous.verified;
            const accessLost = notFound || result.denied === true
                || (!success && previous?.scope === scope && previous.accessLost === true);
            const canKeep = !accessLost && !!result.order && (previouslyVerified || authorizedList);
            return {
                scope,
                accessLost,
                notFound,
                failed: !notFound && !success && !canKeep,
                verified: !notFound && (success || (canKeep && previouslyVerified)),
            };
        });
    }, [id, fetchOrder, scope, session, portal, user, listScope]);

    const markRead = useOrderRevalidation(portal, scope, !!id, read);
    const refetch = useCallback(() => {
        markRead();
        void read();
    }, [markRead, read]);

    useEffect(() => {
        activeScope.current = scope;
        refetch();
        return () => { activeScope.current = null; };
    }, [scope, refetch]);

    const current = result?.scope === scope ? result : undefined;
    const noLongerAssigned = portal === 'mecanico' && !!user && !!entity && entity.mecanicoActualId !== user.id;
    return {
        order: current && !current.failed && !current.notFound && !noLongerAssigned ? entity : undefined,
        loading: !!id && !current,
        notFound: !id || current?.notFound === true || noLongerAssigned,
        failed: current?.failed === true,
        verified: current?.verified === true,
        refetch,
    };
}
