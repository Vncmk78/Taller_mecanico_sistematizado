import { isAxiosError } from 'axios';
import { create } from 'zustand';
import type { Order } from '@/domain/entities/Order';
import {
    getApiErrorMessage,
    getApiErrorRequestId,
    isNotFoundError,
    isOfflineError,
} from '@/infrastructure/api/errors';
import {
    initialAsyncStatus,
    type AsyncStatus,
    mergeById,
    upsertById,
} from '@/infrastructure/stores/asyncCollection';
import { useOrderHistoryStore } from './useOrderHistoryStore';

interface FetchOrderResult {
    order: Order | null;
    notFound: boolean;
    failed: boolean;
    denied?: boolean;
    readFailed?: boolean;
}

interface OrderList extends AsyncStatus {
    ids: ReadonlySet<string>;
}

export const emptyOrderList: OrderList = { ...initialAsyncStatus, ids: new Set() };

interface OrderState extends AsyncStatus {
    orders: Order[];
    lists: Record<string, OrderList>;
    sessionVersion: number;
    fetchOrders: (scope: string, loader: () => Promise<Order[]>, options?: { background?: boolean; join?: boolean }) => Promise<void>;
    fetchOrderById: (id: string, loader: (id: string) => Promise<Order>, scope?: string) => Promise<FetchOrderResult>;
    removeFromList: (scope: string, id: string) => void;
    updateOrder: (order: Order) => void;
    reset: () => void;
}

function isAccessDenied(error: unknown): boolean {
    return isAxiosError(error) && [401, 403].includes(error.response?.status ?? 0);
}

function historyChanged(previous: Order | undefined, next: Order): boolean {
    return !!previous && (previous.estadoCodigo !== next.estadoCodigo
        || previous.mecanicoActualId !== next.mecanicoActualId);
}

function readError(error: unknown) {
    return {
        error: getApiErrorMessage(error),
        isOffline: isOfflineError(error),
        requestId: getApiErrorRequestId(error),
    };
}

export const useOrderStore = create<OrderState>((set, get) => {
    let sequence = 0;
    const listRequests = new Map<string, number>();
    const detailRequests = new Map<string, number>();
    const pendingLists = new Map<string, Promise<void>>();
    const pendingDetails = new Map<string, Promise<FetchOrderResult>>();
    const entityVersions = new Map<string, number>();

    const loadList: OrderState['fetchOrders'] = async (scope, loader, options) => {
        const request = ++sequence;
        listRequests.set(scope, request);
        const current = () => listRequests.get(scope) === request;
        const previous = get().lists[scope] ?? emptyOrderList;
        const setList = (list: OrderList, orders = get().orders) => {
            set((state) => ({ orders, lists: { ...state.lists, [scope]: list } }));
        };
        if (!options?.background) setList({ ...previous, ...initialAsyncStatus, status: 'loading' });
        try {
            const fetched = await loader();
            if (!current()) return;

            // Una lectura anterior a una mutación puede definir los miembros del
            // listado, pero no reemplazar una entidad ya confirmada.
            const fresh = fetched.filter(({ id }) => (entityVersions.get(id) ?? 0) <= request);
            const cached = get().orders;
            const previousById = new Map(cached.map((order) => [order.id, order]));
            fresh.forEach(({ id }) => entityVersions.set(id, request));
            setList(
                { ...initialAsyncStatus, status: 'success', ids: new Set(fetched.map(({ id }) => id)) },
                mergeById(cached, fresh)
            );
            for (const order of fresh) {
                if (historyChanged(previousById.get(order.id), order)) {
                    useOrderHistoryStore.getState().invalidate(order.id);
                }
            }
        } catch (error) {
            if (!current()) return;
            const retained = isAccessDenied(error) || isNotFoundError(error) ? emptyOrderList : previous;
            setList({ ...retained, ...readError(error), status: 'error' });
        }
    };

    const loadDetail: OrderState['fetchOrderById'] = async (id, loader, scope) => {
        const request = ++sequence;
        const session = get().sessionVersion;
        const key = scope ?? id;
        detailRequests.set(key, request);
        const current = () => get().sessionVersion === session && detailRequests.get(key) === request;
        try {
            const order = await loader(id);
            if (!current()) return { order: null, notFound: false, failed: true };
            const previous = get().orders.find((cached) => cached.id === id);
            if ((entityVersions.get(id) ?? 0) <= request) {
                entityVersions.set(id, request);
                set((state) => ({ orders: upsertById(state.orders, order), ...initialAsyncStatus }));
                if (scope && historyChanged(previous, order)) {
                    useOrderHistoryStore.getState().invalidate(id);
                }
            }
            return { order: get().orders.find((cached) => cached.id === id) ?? order, notFound: false, failed: false };
        } catch (error) {
            if (!current()) return { order: null, notFound: false, failed: true };
            const notFound = isNotFoundError(error);
            const denied = isAccessDenied(error);
            const order = denied || notFound ? null : get().orders.find((cached) => cached.id === id) ?? null;
            if (!notFound && ((entityVersions.get(id) ?? 0) <= request || denied)) set(readError(error));
            return { order, notFound, failed: !notFound && order === null, denied, readFailed: true };
        }
    };

    return {
        orders: [],
        lists: {},
        sessionVersion: 0,
        ...initialAsyncStatus,

        fetchOrders: (scope, loader, options) => {
            const pending = pendingLists.get(scope);
            if (options?.join && pending) return pending;
            const promise = loadList(scope, loader, options).finally(() => {
                if (pendingLists.get(scope) === promise) pendingLists.delete(scope);
            });
            pendingLists.set(scope, promise);
            return promise;
        },

        fetchOrderById: (id, loader, scope) => {
            if (!scope) return loadDetail(id, loader);
            const pending = pendingDetails.get(scope);
            if (pending) return pending;
            const promise = loadDetail(id, loader, scope).finally(() => {
                if (pendingDetails.get(scope) === promise) pendingDetails.delete(scope);
            });
            pendingDetails.set(scope, promise);
            return promise;
        },

        removeFromList: (scope, id) => {
            const list = get().lists[scope];
            if (!list?.ids.has(id)) return;
            const ids = new Set(list.ids);
            ids.delete(id);
            set((state) => ({ lists: { ...state.lists, [scope]: { ...list, ids } } }));
        },

        updateOrder: (order) => {
            entityVersions.set(order.id, ++sequence);
            set((state) => ({ orders: upsertById(state.orders, order) }));
        },

        reset: () => {
            pendingLists.clear();
            pendingDetails.clear();
            listRequests.clear();
            detailRequests.clear();
            entityVersions.clear();
            set((state) => ({
                orders: [],
                lists: {},
                sessionVersion: state.sessionVersion + 1,
                ...initialAsyncStatus,
            }));
        },
    };
});
