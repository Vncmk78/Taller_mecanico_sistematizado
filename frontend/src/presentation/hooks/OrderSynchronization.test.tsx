import { setToken } from '@/infrastructure/config/tokenStorage';
import { useEffect } from 'react';
import { act, renderHook } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { Order } from '@/domain/entities/Order';
import type { UserRole } from '@/domain/entities/User';
import { orderService } from '@/infrastructure/api/OrderService';
import { useAuthStore } from '@/infrastructure/stores/useAuthStore';
import { useOrderHistoryStore } from '@/infrastructure/stores/useOrderHistoryStore';
import { useOrderStore } from '@/infrastructure/stores/useOrderStore';
import { useOrderDetail } from './useOrderDetail';
import { orderListScope, useOrderList } from './useOrderList';
import { useOrderHistory } from './useOrderHistory';

vi.mock('@/infrastructure/api/OrderService', () => ({
    orderService: { getOrders: vi.fn(), getOrderById: vi.fn(), getOrderHistory: vi.fn() },
}));

const order: Order = {
    id: '101', vehicleId: '1', ingresoId: 1, estadoCodigo: 3, mecanicoActualId: 'm1',
    creadoPorId: 'a1', creadoEn: '2026-09-01T10:15:00', actualizadoEn: '2026-09-05T16:30:00',
};

function login(role: UserRole, id: string) {
    setToken('token-' + id);
    useAuthStore.setState({
        user: { id, role, email: 'test@example.test', full_name: 'Prueba', is_active: true },
        token: 'token-' + id, isAuthenticated: true,
    });
}

async function tick() {
    await act(() => vi.advanceTimersByTimeAsync(30_000));
}

function useMechanicOrders() {
    const list = useOrderList('mecanico');
    const { loadOrders } = list;
    useEffect(() => { void loadOrders(); }, [loadOrders]);
    return list;
}

const getDetail = (id: string) => orderService.getOrderById(id, { soloPropietario: true });

describe('sincronización de órdenes con respuestas del servidor', () => {
    beforeEach(() => {
        vi.useFakeTimers();
        vi.spyOn(document, 'visibilityState', 'get').mockReturnValue('visible');
        vi.resetAllMocks();
        useOrderStore.getState().reset();
        useOrderHistoryStore.getState().reset();
    });

    afterEach(() => {
        vi.restoreAllMocks();
        vi.useRealTimers();
    });

    it('reconcilia ambas sesiones y comparte una petición entre listas equivalentes', async () => {
        login('mecanico', 'm1');
        let current = order;
        let release: (() => void) | undefined;
        vi.mocked(orderService.getOrders).mockImplementation(() => {
            const result = current.mecanicoActualId === useAuthStore.getState().user?.id ? [current] : [];
            return new Promise((resolve) => { release = () => resolve(result); });
        });
        const first = renderHook(useMechanicOrders);
        const second = renderHook(useMechanicOrders);
        expect(orderService.getOrders).toHaveBeenCalledTimes(1);
        await act(async () => release?.());
        expect(first.result.current.orders).toEqual([order]);

        current = { ...order, mecanicoActualId: 'm2' };
        await tick();
        await tick();
        expect(orderService.getOrders).toHaveBeenCalledTimes(2);
        await act(async () => release?.());
        expect(first.result.current.orders).toEqual([]);
        expect(second.result.current.orders).toEqual([]);
        first.unmount();
        second.unmount();

        useAuthStore.getState().logout();
        login('mecanico', 'm2');
        const newMechanic = renderHook(useMechanicOrders);
        await act(async () => release?.());
        expect(newMechanic.result.current.orders).toEqual([current]);

        current = { ...current, id: '102' };
        await tick();
        await act(async () => release?.());
        expect(newMechanic.result.current.orders).toEqual([current]);
    });

    it('un 503 conserva el detalle autorizado y el siguiente ciclo aplica la cancelación y su historial', async () => {
        login('cliente', 'c1');
        const cancelled = { ...order, estadoCodigo: 8 };
        vi.mocked(orderService.getOrderById).mockResolvedValueOnce(order)
            .mockRejectedValueOnce({ isAxiosError: true, response: { status: 503 } })
            .mockResolvedValue(cancelled);
        vi.mocked(orderService.getOrderHistory).mockResolvedValueOnce([]).mockResolvedValue([{
            id: 'h1', ordenId: '101', estadoAnteriorCodigo: 3, estadoNuevoCodigo: 8,
            actorUsuarioId: 1, origen: 'usuario', fecha: '2026-09-06T10:15:00', observacion: 'Cancelación',
        }]);
        const { result } = renderHook(() => {
            const detail = useOrderDetail('101', 'cliente', getDetail);
            const history = useOrderHistory(detail.order?.id, orderService.getOrderHistory);
            return { detail, history };
        });
        await act(async () => {});
        expect(result.current.detail.order).toEqual(order);
        await tick();
        expect(result.current.detail.order).toEqual(order);
        expect(useOrderStore.getState().isOffline).toBe(true);
        await tick();
        expect(result.current.detail.order).toEqual(cancelled);
        expect(result.current.history.entries[0].estadoNuevoCodigo).toBe(8);
        expect(orderService.getOrderHistory).toHaveBeenCalledTimes(2);
        await tick();
        expect(orderService.getOrderHistory).toHaveBeenCalledTimes(2);
    });

    it('actualiza el historial aunque la lista detecte el estado antes que el detalle', async () => {
        login('cliente', 'c1');
        const cancelled = { ...order, estadoCodigo: 8 };
        vi.mocked(orderService.getOrderById).mockResolvedValueOnce(order).mockResolvedValue(cancelled);
        vi.mocked(orderService.getOrderHistory).mockResolvedValueOnce([]).mockResolvedValue([{
            id: 'h1', ordenId: '101', estadoAnteriorCodigo: 3, estadoNuevoCodigo: 8,
            actorUsuarioId: 1, origen: 'usuario', fecha: '2026-09-06T10:15:00',
        }]);
        const { result } = renderHook(() => {
            const detail = useOrderDetail('101', 'cliente', getDetail);
            return useOrderHistory(detail.order?.id, orderService.getOrderHistory);
        });
        await act(async () => {});
        const scope = orderListScope(useAuthStore.getState().user, 'cliente');
        await act(() => useOrderStore.getState().fetchOrders(scope, async () => [cancelled]));
        expect(result.current.entries[0]?.estadoNuevoCodigo).toBe(8);
        await tick();
        expect(orderService.getOrderHistory).toHaveBeenCalledTimes(2);
    });

    it.each([401, 403, 404])('retira el detalle tras un %i y un 503 posterior no lo restaura', async (status) => {
        login('cliente', 'c1');
        vi.mocked(orderService.getOrderById).mockResolvedValueOnce(order)
            .mockRejectedValueOnce({ isAxiosError: true, response: { status } })
            .mockRejectedValue({ isAxiosError: true, response: { status: 503 } });
        await useOrderStore.getState().fetchOrders(orderListScope(useAuthStore.getState().user, 'cliente'), async () => [order]);
        const { result } = renderHook(() => useOrderDetail('101', 'cliente', getDetail));
        await act(async () => {});
        expect(result.current.order).toEqual(order);
        await tick();
        expect(result.current.order).toBeUndefined();
        await tick();
        expect(result.current.order).toBeUndefined();
    });
});
