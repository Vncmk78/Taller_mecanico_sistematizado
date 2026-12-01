import { create } from 'zustand';
import type { OrderHistoryEntry } from '@/domain/entities/OrderHistory';
import type { OrderPort } from '@/domain/ports/OrderPort';
import { initialAsyncStatus, type AsyncStatus, fetchCollection, replaceWhere } from './asyncCollection';

interface OrderHistoryState extends AsyncStatus {
    entries: OrderHistoryEntry[];
    revisions: Record<string, number>;
    fetchOrderHistory: (ordenId: string, loader: OrderPort['getOrderHistory'], reusePending?: boolean) => Promise<void>;
    invalidate: (ordenId: string) => void;
    reset: () => void;
}

export const useOrderHistoryStore = create<OrderHistoryState>((set) => {
    let sequence = 0;
    const pending = new Map<string, { request: number; promise: Promise<void> }>();

    return {
        entries: [],
        revisions: {},
        ...initialAsyncStatus,

        fetchOrderHistory: (ordenId, loader, reusePending = false) => {
            const existing = pending.get(ordenId);
            if (reusePending && existing) return existing.promise;

            const request = ++sequence;
            // La lectura se inicia después de registrar su identidad para que
            // una respuesta invalidada nunca publique entradas ni errores.
            const promise = Promise.resolve().then(() => {
                if (pending.get(ordenId)?.request !== request) return;
                return fetchCollection<OrderHistoryEntry, OrderHistoryState>(
                    () => loader(ordenId),
                    (update) => {
                        if (pending.get(ordenId)?.request === request) set(update);
                    },
                    (state, fetched) => ({
                        entries: replaceWhere(state.entries, 'ordenId', ordenId, fetched),
                    })
                );
            }).finally(() => {
                if (pending.get(ordenId)?.request === request) pending.delete(ordenId);
            });
            pending.set(ordenId, { request, promise });
            return promise;
        },

        invalidate: (ordenId) => {
            pending.delete(ordenId);
            set((state) => ({
                revisions: { ...state.revisions, [ordenId]: (state.revisions[ordenId] ?? 0) + 1 },
            }));
        },

        reset: () => {
            pending.clear();
            set({ entries: [], revisions: {}, ...initialAsyncStatus });
        },
    };
});
