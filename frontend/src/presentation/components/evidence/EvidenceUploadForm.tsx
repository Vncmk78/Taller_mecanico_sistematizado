import { useEffect, useRef, useState, type ChangeEvent, type FormEvent } from 'react';
import { Upload } from 'lucide-react';
import { CONTEXTO_EVIDENCIA_LABEL, type ContextoEvidencia, type Evidencia } from '@/domain/entities/Evidencia';
import type { Presupuesto } from '@/domain/entities/Presupuesto';
import { useServicios } from '@/infrastructure/composicion';
import { Alert } from '@/presentation/components/ui/Alert';
import { Button } from '@/presentation/components/ui/Button';
import { ProgressBar } from '@/presentation/components/ui/ProgressBar';
import { Select } from '@/presentation/components/ui/Select';
import { useToast } from '@/presentation/components/ui/toastContext';
import { useEvidenceUpload } from '@/presentation/hooks/useEvidenceUpload';
import { formatBytes } from '@/presentation/utils/evidenceDisplay';
import { formatearLimitesParaTexto, validarArchivoEvidencia } from '@/presentation/utils/evidenceValidation';

const CONTEXTOS: ContextoEvidencia[] = ['diagnostico', 'presupuesto', 'reparacion', 'resultado_final'];

const FILE_INPUT_CLASS =
    'w-full py-2.5 px-3 bg-surface border border-border-custom rounded-lg text-text-main text-sm outline-none focus:border-primary-blue file:mr-3 file:rounded-md file:border-0 file:bg-primary-blue file:px-3 file:py-1.5 file:text-white file:cursor-pointer';

interface EvidenceUploadFormProps {
    orderId: string;
    onSuccess?: (evidencia: Evidencia) => void;
    className?: string;
}

type EstadoPresupuesto = 'idle' | 'loading' | 'listo' | 'ausente' | 'error';

/**
 * Formulario de carga de evidencia (Mecánico/Administrador). Muestra el progreso
 * real de la subida, confirma el éxito y explica los errores (validación local,
 * del servidor y falta de conexión). En contexto `presupuesto` obtiene el
 * presupuesto de la orden para asociarlo; la evidencia queda visible al cliente.
 */
export function EvidenceUploadForm({ orderId, onSuccess, className }: EvidenceUploadFormProps) {
    const { presupuestoService } = useServicios();
    const { subir, progress, isUploading, success, error, requestId, isOffline, reset } =
        useEvidenceUpload(orderId);
    const { showToast } = useToast();

    const fileRef = useRef<HTMLInputElement>(null);
    const consultaPresupuestoRef = useRef<{
        orderId: string;
        promesa: Promise<Presupuesto | null>;
    } | null>(null);
    const [archivo, setArchivo] = useState<File | null>(null);
    const [contexto, setContexto] = useState<ContextoEvidencia>('diagnostico');
    const [visibleCliente, setVisibleCliente] = useState(false);
    const [errorArchivo, setErrorArchivo] = useState('');
    const [errorLocal, setErrorLocal] = useState('');
    const [presupuestoResuelto, setPresupuestoResuelto] = useState<{
        orderId: string;
        id: string | null;
    } | null>(null);
    const [errorConsulta, setErrorConsulta] = useState<{
        orderId: string;
        mensaje: string;
    } | null>(null);
    const [intentoPresupuesto, setIntentoPresupuesto] = useState(0);

    const esPresupuesto = contexto === 'presupuesto';
    const resultadoActual = presupuestoResuelto?.orderId === orderId ? presupuestoResuelto : null;
    const errorPresupuesto = errorConsulta?.orderId === orderId ? errorConsulta.mensaje : null;
    const presupuestoId = resultadoActual?.id ?? null;
    const estadoPresupuesto: EstadoPresupuesto = errorPresupuesto
        ? 'error'
        : resultadoActual
            ? (presupuestoId ? 'listo' : 'ausente')
            : (esPresupuesto ? 'loading' : 'idle');

    // Reutiliza la petición de esta orden al cambiar de contexto. Cada efecto
    // observa la misma promesa y descarta su resultado cuando deja de estar activo.
    useEffect(() => {
        if (!esPresupuesto) return;
        let active = true;
        if (consultaPresupuestoRef.current?.orderId !== orderId) {
            consultaPresupuestoRef.current = {
                orderId,
                promesa: presupuestoService.getByOrder(orderId),
            };
        }
        consultaPresupuestoRef.current.promesa
            .then((presupuesto) => {
                if (!active) return;
                setPresupuestoResuelto({ orderId, id: presupuesto?.id ?? null });
                setErrorConsulta(null);
            })
            .catch(() => {
                if (!active) return;
                // "No encontrado" y "falló la consulta" no son lo mismo: un
                // error de red/500 no puede afirmar que la orden no tiene
                // presupuesto ni bloquear la carga sin ofrecer reintento.
                setErrorConsulta({
                    orderId,
                    mensaje: 'No se pudo consultar el presupuesto de la orden.',
                });
                setPresupuestoResuelto(null);
            });
        return () => {
            active = false;
        };
    }, [esPresupuesto, orderId, intentoPresupuesto, presupuestoService]);

    const reintentarPresupuesto = () => {
        consultaPresupuestoRef.current = null;
        setErrorConsulta(null);
        setIntentoPresupuesto((n) => n + 1);
    };

    const limpiarResultado = () => {
        reset();
        setErrorArchivo('');
        setErrorLocal('');
    };

    const seleccionarArchivo = (evento: ChangeEvent<HTMLInputElement>) => {
        const archivoSeleccionado = evento.target.files?.[0] ?? null;
        limpiarResultado();

        if (!archivoSeleccionado) {
            setArchivo(null);
            return;
        }

        const resultado = validarArchivoEvidencia(archivoSeleccionado);
        if (!resultado.valido) {
            setErrorArchivo(resultado.error ?? 'Archivo inválido.');
            setArchivo(null);
            if (fileRef.current) fileRef.current.value = '';
            return;
        }

        setArchivo(archivoSeleccionado);
    };

    const onSubmit = async (evento: FormEvent) => {
        evento.preventDefault();
        if (isUploading) return;

        setErrorArchivo('');
        setErrorLocal('');

        if (!archivo) {
            setErrorArchivo('Selecciona una foto o un video.');
            return;
        }

        const resultado = validarArchivoEvidencia(archivo);
        if (!resultado.valido) {
            setErrorArchivo(resultado.error ?? 'Archivo inválido.');
            setArchivo(null);
            if (fileRef.current) fileRef.current.value = '';
            return;
        }
        if (esPresupuesto && estadoPresupuesto === 'loading') {
            setErrorLocal('Esperando el presupuesto de la orden...');
            return;
        }
        if (errorPresupuesto) {
            setErrorLocal(`${errorPresupuesto} Reintente antes de subir la evidencia.`);
            return;
        }
        if (esPresupuesto && !presupuestoId) {
            setErrorLocal('Esta orden no tiene un presupuesto al que asociar la evidencia.');
            return;
        }

        const evidencia = await subir({
            archivo,
            contexto,
            presupuestoId: esPresupuesto ? presupuestoId : null,
            visibleCliente: esPresupuesto ? true : visibleCliente,
        });
        if (evidencia) {
            showToast('Evidencia subida correctamente.', 'success');
            setArchivo(null);
            if (fileRef.current) fileRef.current.value = '';
            onSuccess?.(evidencia);
        }
    };

    const mensajeErrorGeneral = errorLocal || error;

    return (
        <form onSubmit={onSubmit} className={className} noValidate aria-label="Subir evidencia">
            <div className="grid gap-4 sm:grid-cols-2">
                <div className="flex flex-col gap-1 text-sm">
                    <label htmlFor="evidencia-archivo" className="text-text-muted">
                        Archivo (foto o video)
                    </label>
                    <input
                        ref={fileRef}
                        id="evidencia-archivo"
                        type="file"
                        name="archivo"
                        accept="image/jpeg,image/png,image/webp,video/mp4,video/quicktime,.jpg,.jpeg,.png,.webp,.mp4,.mov"
                        onChange={seleccionarArchivo}
                        className={FILE_INPUT_CLASS}
                        aria-invalid={errorArchivo ? true : undefined}
                        aria-describedby={
                            errorArchivo
                                ? 'evidencia-archivo-hint evidencia-archivo-error'
                                : 'evidencia-archivo-hint'
                        }
                    />
                    {archivo && (
                        <span className="text-xs text-text-muted">
                            {archivo.name} · {formatBytes(archivo.size)}
                        </span>
                    )}
                    <span id="evidencia-archivo-hint" className="text-xs text-text-muted">
                        {formatearLimitesParaTexto()}
                    </span>
                    {errorArchivo && (
                        <p id="evidencia-archivo-error" role="alert" className="text-sm text-status-red">
                            {errorArchivo}
                        </p>
                    )}
                </div>

                <Select
                    id="evidencia-contexto"
                    name="contexto"
                    label="Contexto"
                    value={contexto}
                    onChange={(evento) => {
                        setContexto(evento.target.value as ContextoEvidencia);
                        limpiarResultado();
                    }}
                    aria-describedby={esPresupuesto ? 'evidencia-contexto-hint' : undefined}
                    containerClassName="mb-0"
                    disabled={isUploading}
                >
                    {CONTEXTOS.map((valor) => (
                        <option key={valor} value={valor}>
                            {CONTEXTO_EVIDENCIA_LABEL[valor]}
                        </option>
                    ))}
                </Select>
            </div>

            {esPresupuesto ? (
                <>
                    <p id="evidencia-contexto-hint" className="mt-3 text-sm text-text-muted">
                        La evidencia del presupuesto se asocia automáticamente y siempre es visible para
                        el cliente.
                        {estadoPresupuesto === 'ausente' && (
                            <span className="block mt-1 text-status-yellow">
                                Esta orden no tiene un presupuesto registrado.
                            </span>
                        )}
                    </p>
                    {errorPresupuesto && (
                        <Alert tone="error" className="mt-3">
                            <span className="block mb-2">{errorPresupuesto}</span>
                            <Button variant="secondary" onClick={reintentarPresupuesto}>
                                Reintentar consulta
                            </Button>
                        </Alert>
                    )}
                </>
            ) : (
                <div className="mt-4 flex items-center justify-between rounded-lg border border-border-custom px-4 py-3">
                    <div>
                        <label htmlFor="evidencia-visible-cliente" className="cursor-pointer text-sm font-medium">
                            Visible para el cliente
                        </label>
                        <p id="evidencia-visible-cliente-hint" className="text-xs text-text-muted">
                            Permite que el cliente vea esta evidencia desde su portal.
                        </p>
                    </div>
                    <label className="relative inline-flex cursor-pointer items-center">
                        <input
                            id="evidencia-visible-cliente"
                            type="checkbox"
                            aria-describedby="evidencia-visible-cliente-hint"
                            className="peer sr-only"
                            checked={visibleCliente}
                            disabled={isUploading}
                            onChange={(event) => setVisibleCliente(event.target.checked)}
                        />
                        <div className="peer h-6 w-11 rounded-full bg-bg-secondary after:absolute after:left-[2px] after:top-[2px] after:h-5 after:w-5 after:rounded-full after:border after:border-border-custom after:bg-white after:transition-all after:content-[''] peer-checked:bg-primary-blue peer-checked:after:translate-x-full peer-checked:after:border-white peer-focus-visible:outline peer-focus-visible:outline-2 peer-focus-visible:outline-primary-blue peer-disabled:opacity-50"></div>
                    </label>
                </div>
            )}

            {isUploading && (
                <div className="mt-4" aria-live="polite">
                    <div className="mb-1 flex items-center justify-between text-sm text-text-muted">
                        <span>Subiendo evidencia...</span>
                        <span>{progress}%</span>
                    </div>
                    <ProgressBar value={progress} className="mt-1" />
                </div>
            )}

            {success && !isUploading && (
                <Alert tone="success" className="mt-4">
                    Evidencia subida correctamente.
                </Alert>
            )}

            {mensajeErrorGeneral && !isUploading && (
                <Alert tone="error" className="mt-4">
                    {isOffline
                        ? 'Sin conexión: no se pudo subir la evidencia. Revisa tu red e inténtalo de nuevo.'
                        : mensajeErrorGeneral}
                    {requestId && (
                        <span className="block mt-1 font-mono text-xs opacity-80">
                            Referencia: {requestId}
                        </span>
                    )}
                </Alert>
            )}

            <Button
                type="submit"
                variant="primary"
                className="mt-4 inline-flex items-center gap-2"
                isLoading={isUploading}
                disabled={isUploading || !archivo}
            >
                <Upload className="h-4 w-4" aria-hidden />
                Subir evidencia
            </Button>
        </form>
    );
}
