import { AxiosError, type AxiosAdapter } from 'axios';
import { afterEach, expect, it, vi } from 'vitest';
import apiClient, { setForbiddenHandler, setUnauthorizedHandler } from './apiClient';
import { setToken } from './tokenStorage';

afterEach(() => {
    setUnauthorizedHandler(null);
    setForbiddenHandler(null);
});

it.each([
    { status: 401, changed: true }, { status: 403, changed: true },
    { status: 401, changed: false }, { status: 403, changed: false },
])('un $status ejecuta su manejador solo para la sesión vigente (cambio: $changed)', async ({ status, changed }) => {
    setToken('anterior');
    const handler = vi.fn();
    setUnauthorizedHandler(handler);
    setForbiddenHandler(handler);
    const adapter: AxiosAdapter = async (config) => {
        if (changed) setToken('vigente');
        throw new AxiosError('error', undefined, config, undefined, {
            config, status, statusText: 'error', data: {}, headers: {},
        });
    };

    await expect(apiClient.get('/ordenes', { adapter })).rejects.toBeInstanceOf(AxiosError);
    expect(handler).toHaveBeenCalledTimes(changed ? 0 : 1);
});
