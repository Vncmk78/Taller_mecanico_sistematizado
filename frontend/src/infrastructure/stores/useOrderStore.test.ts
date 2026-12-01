import { beforeEach, describe, expect, it } from 'vitest';
import type { Order } from '@/domain/entities/Order';
import { useOrderStore } from './useOrderStore';

const scope = 'mecanico-50';

const base: Order = {
    id: '1',
    vehicleId: '1',
    ingresoId: 1,
    estadoCodigo: 1,
    mecanicoActualId: null,
    creadoPorId: 'u1',
    creadoEn: '2026-09-01T10:00:00',
    actualizadoEn: '2026-09-01T10:00:00',
};

const o1b: Order = { ...base, estadoCodigo: 5 };
const o2: Order = { ...base, id: '2', ingresoId: 2 };

const axios404 = { isAxiosError: true, response: { status: 404, data: {} } };
const axios500 = { isAxiosError: true, response: { status: 500, data: {} } };

describe('useOrderStore: caché y estados del listado/detalle de órdenes', () => {
    beforeEach(() => {
        useOrderStore.getState().reset();
    });

    it('reemplaza la pertenencia al listado sin perder las entidades de detalle', async () => {
        const { fetchOrders } = useOrderStore.getState();
        await fetchOrders(scope, async () => [base, o2]);
        await fetchOrders(scope, async () => [o1b]);

        const state = useOrderStore.getState();
        expect(state.lists[scope]).toMatchObject({ status: 'success', isOffline: false });
        expect([...state.lists[scope].ids]).toEqual(['1']);
        expect(state.orders).toEqual([o1b, o2]);

        await fetchOrders(scope, async () => []);
        expect(useOrderStore.getState().lists[scope].ids.size).toBe(0);
    });

    it('un error conserva la última lista del mismo alcance', async () => {
        const { fetchOrders } = useOrderStore.getState();
        await fetchOrders(scope, async () => [base]);
        await fetchOrders(scope, async () => { throw new Error('network'); });
        await fetchOrders('otro-alcance', async () => { throw axios500; });

        const { lists } = useOrderStore.getState();
        expect(lists[scope]).toMatchObject({ status: 'error', isOffline: true });
        expect([...lists[scope].ids]).toEqual(['1']);
        expect(lists['otro-alcance']).toMatchObject({ status: 'error', isOffline: false });
        expect(lists['otro-alcance'].ids.size).toBe(0);
    });

    it('una denegación de acceso retira la lista anterior de ese alcance', async () => {
        const { fetchOrders } = useOrderStore.getState();
        await fetchOrders(scope, async () => [base]);
        await fetchOrders(scope, async () => {
            throw { isAxiosError: true, response: { status: 403, data: {} } };
        });

        const list = useOrderStore.getState().lists[scope];
        expect(list.status).toBe('error');
        expect(list.ids.size).toBe(0);
    });

    it('descarta una lista anterior que llega después de la consulta vigente', async () => {
        const { fetchOrders } = useOrderStore.getState();
        let resolve!: (orders: Order[]) => void;
        const stale = fetchOrders(scope, () => new Promise((done) => { resolve = done; }));
        await fetchOrders(scope, async () => []);
        resolve([base]);
        await stale;

        expect(useOrderStore.getState().lists[scope].ids.size).toBe(0);
        expect(useOrderStore.getState().orders).toEqual([]);
    });

    it('las lecturas anteriores de lista y detalle no pisan la orden confirmada', async () => {
        const { fetchOrders, fetchOrderById, updateOrder } = useOrderStore.getState();
        let resolveList!: (orders: Order[]) => void;
        let resolveDetail!: (order: Order) => void;
        const list = fetchOrders(scope, () => new Promise((done) => { resolveList = done; }));
        const detail = fetchOrderById(base.id, () => new Promise((done) => { resolveDetail = done; }));
        updateOrder(o1b);
        resolveDetail(base);
        resolveList([base]);
        expect((await detail).order).toEqual(o1b);
        await list;
        expect(useOrderStore.getState().orders).toEqual([o1b]);
        expect([...useOrderStore.getState().lists[scope].ids]).toEqual([base.id]);
    });

    it('fetchOrderById hace upsert de la orden', async () => {
        useOrderStore.setState({ orders: [base] });

        const first = await useOrderStore.getState().fetchOrderById('1', async () => o1b);
        expect(first.notFound).toBe(false);
        expect(useOrderStore.getState().orders.find((o) => o.id === '1')?.estadoCodigo).toBe(5);

        const second = await useOrderStore.getState().fetchOrderById('2', async () => o2);
        expect(second.notFound).toBe(false);
        expect(useOrderStore.getState().orders.map((o) => o.id)).toEqual(['1', '2']);
    });

    it('fetchOrderById con 404 marca notFound', async () => {
        const result = await useOrderStore.getState().fetchOrderById('9', async () => {
            throw axios404;
        });

        expect(result.notFound).toBe(true);
        expect(result.failed).toBe(false);
        expect(result.order).toBeNull();
    });

    it('fetchOrderById con error de red usa la caché local sin marcar notFound', async () => {
        useOrderStore.setState({ orders: [{ ...base, estadoCodigo: 5 }] });

        const result = await useOrderStore.getState().fetchOrderById('1', async () => {
            throw new Error('network');
        });

        expect(result.notFound).toBe(false);
        expect(result.failed).toBe(false);
        expect(result.order?.id).toBe('1');
        expect(useOrderStore.getState().isOffline).toBe(true);
        expect(useOrderStore.getState().error).not.toBeNull();
    });

    it('fetchOrderById sin caché local devuelve failed en vez de notFound', async () => {
        const result = await useOrderStore.getState().fetchOrderById('9', async () => {
            throw new Error('network');
        });

        expect(result.notFound).toBe(false);
        expect(result.failed).toBe(true);
        expect(result.order).toBeNull();
    });

    // La caché es compartida entre los tres portales, así que reset() es la vía
    // por la que useAuthStore la purga al cerrar o descartar la sesión.
    it('reset vacía la caché y devuelve los estados a su valor inicial', () => {
        useOrderStore.setState({
            orders: [base],
            status: 'error',
            error: 'Gateway saturada',
            isOffline: true,
            requestId: 'req-9',
        });

        useOrderStore.getState().reset();

        const state = useOrderStore.getState();
        expect(state.orders).toEqual([]);
        expect(state.status).toBe('idle');
        expect(state.error).toBeNull();
        expect(state.isOffline).toBe(false);
        expect(state.requestId).toBeNull();
    });
});