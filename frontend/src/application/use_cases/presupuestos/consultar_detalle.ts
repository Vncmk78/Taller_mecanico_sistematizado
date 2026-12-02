import type { Presupuesto } from '@/domain/entities/Presupuesto';

export interface FetchPresupuestoResult {
    presupuesto: Presupuesto | null;
    notFound: boolean;
    failed: boolean;
}

export async function consultarDetallePresupuesto(
    ordenId: string,
    cargarResumen: (id: string) => Promise<FetchPresupuestoResult>,
    cargarDetalle: (id: string) => Promise<FetchPresupuestoResult>,
    vigente: () => boolean,
): Promise<'encontrado' | 'no-encontrado' | 'fallido' | 'cancelado'> {
    const resumen = await cargarResumen(ordenId);
    if (!vigente()) return 'cancelado';
    if (resumen.failed) return 'fallido';
    if (resumen.notFound || !resumen.presupuesto) return 'no-encontrado';

    const detalle = await cargarDetalle(resumen.presupuesto.id);
    if (!vigente()) return 'cancelado';
    const sinPartidas = detalle.presupuesto !== null && detalle.presupuesto.versiones.length === 0;
    return detalle.failed || detalle.notFound || sinPartidas ? 'fallido' : 'encontrado';
}
