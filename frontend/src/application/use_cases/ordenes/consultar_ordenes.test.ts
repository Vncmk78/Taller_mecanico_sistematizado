import { describe, expect, it, vi } from 'vitest';
import type { Order } from '@/domain/entities/Order';
import type { User } from '@/domain/entities/User';
import { consultarOrdenes } from './consultar_ordenes';

const usuario: User = {
    id: '1', email: 'cliente@example.test', full_name: 'Cliente',
    role: 'cliente', roles: ['cliente', 'mecanico'], is_active: true,
};

function orden(id: string, vehicleId: string): Order {
    return {
        id, vehicleId, ingresoId: 1, estadoCodigo: 1, mecanicoActualId: null,
        creadoPorId: '1', creadoEn: '2026-12-01', actualizadoEn: '2026-12-01',
    };
}

function prepararPuertos() {
    const propia = orden('propia', 'v1');
    const ajena = orden('ajena', 'v2');
    const ports = {
        orderService: { getOrders: vi.fn().mockResolvedValue([propia, ajena]) },
        vehicleService: {
            getAllVehicles: vi.fn().mockResolvedValue([
                { id: 'v1', clientId: 'perfil-local' }, { id: 'v2', clientId: 'otro-cliente' },
            ]),
        },
        perfilClienteService: {
            consultar: vi.fn().mockResolvedValue({ clienteId: 'perfil-local', usuarioId: '1', telefono: null }),
        },
    };
    return { ports, propia, ajena };
}

describe('consultarOrdenes', () => {
    it('restringe el portal cliente de una cuenta multirrol a los vehículos de su perfil MS2', async () => {
        const { ports, propia } = prepararPuertos();

        await expect(consultarOrdenes(ports, usuario, 'cliente')).resolves.toEqual([propia]);
        expect(ports.perfilClienteService.consultar).toHaveBeenCalledOnce();
    });

    it('conserva el alcance del servidor desde el portal mecánico', async () => {
        const { ports, propia, ajena } = prepararPuertos();

        await expect(consultarOrdenes(ports, usuario, 'mecanico')).resolves.toEqual([propia, ajena]);
        expect(ports.vehicleService.getAllVehicles).not.toHaveBeenCalled();
    });

    it('propaga errores del perfil sin mostrar órdenes ajenas', async () => {
        const { ports } = prepararPuertos();
        const error = new Error('Perfil no disponible');
        ports.perfilClienteService.consultar.mockRejectedValue(error);

        await expect(consultarOrdenes(ports, usuario, 'cliente')).rejects.toBe(error);
    });
});
