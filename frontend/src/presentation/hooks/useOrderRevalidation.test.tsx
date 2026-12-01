import { setToken } from '@/infrastructure/config/tokenStorage';
import { act, renderHook } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { useAuthStore } from '@/infrastructure/stores/useAuthStore';
import { useOrderStore } from '@/infrastructure/stores/useOrderStore';
import { useOrderRevalidation } from './useOrderRevalidation';

describe('revalidación de órdenes en una vista activa', () => {
    let visibility: DocumentVisibilityState;
    const focus = () => window.dispatchEvent(new Event('focus'));
    const visibilityChange = () => document.dispatchEvent(new Event('visibilitychange'));

    beforeEach(() => {
        vi.useFakeTimers();
        visibility = 'visible';
        vi.spyOn(document, 'visibilityState', 'get').mockImplementation(() => visibility);
        setToken('sesion-prueba');
        useAuthStore.setState({
            user: { id: 'm1', role: 'mecanico', full_name: 'Prueba', email: 'test@example.test', is_active: true },
            isAuthenticated: true,
            token: 'sesion-prueba',
        });
        useOrderStore.getState().reset();
    });

    afterEach(() => {
        vi.restoreAllMocks();
        vi.useRealTimers();
    });

    it('agrupa focus y visibilitychange y vuelve a consultar al regresar más tarde', () => {
        const refresh = vi.fn().mockResolvedValue(undefined);
        const { result } = renderHook(() => useOrderRevalidation('mecanico', 'lista', true, refresh));
        act(() => result.current());
        act(() => vi.advanceTimersByTime(3_000));
        act(() => { focus(); visibilityChange(); focus(); });
        expect(refresh).toHaveBeenCalledTimes(1);

        visibility = 'hidden';
        act(() => vi.advanceTimersByTime(3_000));
        act(() => { visibilityChange(); focus(); });
        expect(refresh).toHaveBeenCalledTimes(1);

        visibility = 'visible';
        act(visibilityChange);
        expect(refresh).toHaveBeenCalledTimes(2);
    });

    it('consulta cada 30 s solo mientras la vista está visible y montada', () => {
        const refresh = vi.fn().mockResolvedValue(undefined);
        const { unmount } = renderHook(() => useOrderRevalidation('mecanico', 'lista', true, refresh));
        act(() => vi.advanceTimersByTime(29_999));
        expect(refresh).not.toHaveBeenCalled();
        act(() => vi.advanceTimersByTime(1));
        expect(refresh).toHaveBeenCalledTimes(1);
        visibility = 'hidden';
        act(() => vi.advanceTimersByTime(60_000));
        expect(refresh).toHaveBeenCalledTimes(1);
        unmount();
        visibility = 'visible';
        act(() => { focus(); visibilityChange(); vi.advanceTimersByTime(60_000); });
        expect(refresh).toHaveBeenCalledTimes(1);
    });

    it('omite la consulta si otra pestaña cambió la credencial compartida', () => {
        const refresh = vi.fn().mockResolvedValue(undefined);
        renderHook(() => useOrderRevalidation('mecanico', 'lista', true, refresh));
        setToken('otra-sesion');
        act(() => { focus(); vi.advanceTimersByTime(30_000); });
        expect(refresh).not.toHaveBeenCalled();
    });

    it('deja de consultar al cerrar la sesión', () => {
        const refresh = vi.fn().mockResolvedValue(undefined);
        renderHook(() => useOrderRevalidation('mecanico', 'lista', true, refresh));
        act(() => vi.advanceTimersByTime(30_000));
        expect(refresh).toHaveBeenCalledTimes(1);
        act(() => {
            useAuthStore.getState().logout();
            focus();
            vi.advanceTimersByTime(60_000);
        });
        expect(refresh).toHaveBeenCalledTimes(1);
    });
});
