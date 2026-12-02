import type { Presupuesto, VersionPresupuesto } from '@/domain/entities/Presupuesto';
import type { ItemPresupuestoInput, PresupuestoPort } from '@/domain/ports/PresupuestoPort';

export async function guardarBorrador(
    puerto: Pick<PresupuestoPort, 'replaceItems' | 'createVersion'>,
    presupuesto: Presupuesto, version: VersionPresupuesto, items: ItemPresupuestoInput[],
): Promise<void> {
    if (version.estado === 'borrador') {
        await puerto.replaceItems(presupuesto.id, version.numero, items);
    } else {
        await puerto.createVersion(presupuesto.id, { items });
    }
}

export async function enviarBorrador(
    puerto: Pick<PresupuestoPort, 'replaceItems' | 'send'>,
    presupuestoId: string, numero: number, items: ItemPresupuestoInput[],
    borradorGuardado: () => void,
) {
    await puerto.replaceItems(presupuestoId, numero, items);
    borradorGuardado();
    return puerto.send(presupuestoId, numero);
}
