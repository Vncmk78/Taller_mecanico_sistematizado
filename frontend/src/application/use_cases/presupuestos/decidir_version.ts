import {
    versionPendiente, type DecisionCliente, type Presupuesto, type ResultadoDecision,
} from '@/domain/entities/Presupuesto';
import { AplicacionPresupuestoPendienteError, type PresupuestoPort } from '@/domain/ports/PresupuestoPort';

type DecisionVersion =
    | { estado: 'registrada'; resultado: ResultadoDecision }
    | { estado: 'aplicacion-pendiente'; decisionId: string }
    | { estado: 'cerrada' }
    | { estado: 'cambio-de-version' };

export async function decidirVersion(
    puerto: Pick<PresupuestoPort, 'decidir'>,
    presupuesto: Presupuesto, versionRevisada: number | null,
    tipo: DecisionCliente, motivo?: string, confirmarCancelacion?: boolean,
): Promise<DecisionVersion> {
    const actual = versionPendiente(presupuesto);
    if (!actual) return { estado: 'cerrada' };
    if (versionRevisada !== null && actual.numero !== versionRevisada) return { estado: 'cambio-de-version' };

    try {
        const resultado = await puerto.decidir(presupuesto.id, actual.numero, tipo, motivo, confirmarCancelacion);
        return { estado: 'registrada', resultado };
    } catch (err) {
        if (err instanceof AplicacionPresupuestoPendienteError) {
            return { estado: 'aplicacion-pendiente', decisionId: err.id };
        }
        throw err;
    }
}
