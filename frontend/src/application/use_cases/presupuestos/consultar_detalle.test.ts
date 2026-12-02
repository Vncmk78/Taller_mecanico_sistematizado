import { describe, expect, it, vi } from 'vitest';
import type { Presupuesto } from '@/domain/entities/Presupuesto';
import { consultarDetallePresupuesto } from './consultar_detalle';

const resumen = { presupuesto: { id: 'p-1', versiones: [] } as unknown as Presupuesto, notFound: false, failed: false };

describe('consultarDetallePresupuesto', () => {
    it('no inicia la consulta del detalle cuando deja de interesar la orden durante la primera carga', async () => {
        let vigente = true;
        const cargarResumen = async () => {
            vigente = false;
            return resumen;
        };
        const cargarDetalle = vi.fn();

        await expect(consultarDetallePresupuesto('o-1', cargarResumen, cargarDetalle, () => vigente))
            .resolves.toBe('cancelado');
        expect(cargarDetalle).not.toHaveBeenCalled();
    });

    it('distingue un detalle incompleto de una orden sin presupuesto', async () => {
        const cargarDetalle = vi.fn().mockResolvedValue(resumen);
        await expect(consultarDetallePresupuesto('o-1', async () => resumen, cargarDetalle, () => true))
            .resolves.toBe('fallido');
        expect(cargarDetalle).toHaveBeenCalledWith('p-1');

        await expect(consultarDetallePresupuesto(
            'o-2', async () => ({ ...resumen, presupuesto: null, notFound: true }), cargarDetalle, () => true,
        )).resolves.toBe('no-encontrado');
        expect(cargarDetalle).toHaveBeenCalledTimes(1);
    });
});
