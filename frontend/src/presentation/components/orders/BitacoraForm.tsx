import { useEffect, useState } from 'react';
import { useFieldArray, useForm, useWatch } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import { Plus, Trash2 } from 'lucide-react';
import { z } from 'zod';
import type { BitacoraEntradaCrear, BitacoraEntry } from '@/domain/entities/Bitacora';
import { getApiErrorMessage, isOfflineError } from '@/infrastructure/api/errors';
import { useServicios } from '@/infrastructure/composicion';
import { useOrderBitacoraStore } from '@/infrastructure/stores/useOrderBitacoraStore';
import { useOrderStore } from '@/infrastructure/stores/useOrderStore';
import { Alert } from '@/presentation/components/ui/Alert';
import { Button } from '@/presentation/components/ui/Button';
import { Input } from '@/presentation/components/ui/Input';
import { Select } from '@/presentation/components/ui/Select';
import { Textarea } from '@/presentation/components/ui/Textarea';
import { useToast } from '@/presentation/components/ui/toastContext';

const repuestoSchema = z.object({
    nombre: z
        .string()
        .trim()
        .min(1, 'Indica el nombre del repuesto')
        .max(120, 'Máximo 120 caracteres'),
    cantidad: z
        .string()
        .trim()
        .min(1, 'Indica la cantidad')
        .regex(/^\d+$/, 'Cantidad inválida')
        .refine((valor) => Number(valor) > 0, 'La cantidad debe ser mayor que 0'),
});

const bitacoraSchema = z.object({
    tipo: z.enum(['observacion', 'accion']),
    descripcion: z.string().trim().min(1, 'Describe la observación o la acción realizada'),
    repuestos: z.array(repuestoSchema).max(50, 'Máximo 50 repuestos por entrada'),
});

type BitacoraFormValues = z.infer<typeof bitacoraSchema>;

interface BitacoraFormProps {
    ordenId: string;
    onSuccess?: (entry: BitacoraEntry) => void;
    className?: string;
}

/**
 * Formulario del mecánico para registrar una entrada de bitácora: una
 * observación (nota libre) o una acción (trabajo realizado) que puede declarar
 * los repuestos utilizados. Valida con Zod antes de enviar y publica la entrada
 * confirmada en la caché compartida. El selector oculta y limpia los repuestos
 * al elegir "observación": una observación nunca registra repuestos.
 */
export function BitacoraForm({ ordenId, onSuccess, className }: BitacoraFormProps) {
    const { orderService } = useServicios();
    const addEntry = useOrderBitacoraStore((s) => s.addEntry);
    const isOffline = useOrderStore((s) => s.isOffline);
    const { showToast } = useToast();
    const [submitting, setSubmitting] = useState(false);
    const [error, setError] = useState('');

    const {
        register,
        control,
        handleSubmit,
        reset,
        formState: { errors },
    } = useForm<BitacoraFormValues>({
        resolver: zodResolver(bitacoraSchema),
        defaultValues: { tipo: 'accion', descripcion: '', repuestos: [] },
        mode: 'onSubmit',
    });

    const { fields, append, remove, replace } = useFieldArray({ control, name: 'repuestos' });
    const tipoSeleccionado = useWatch({ control, name: 'tipo' });

    useEffect(() => {
        if (tipoSeleccionado === 'observacion') {
            replace([]);
        }
    }, [tipoSeleccionado, replace]);

    const submit = handleSubmit(async (values) => {
        setSubmitting(true);
        setError('');
        try {
            const entrada: BitacoraEntradaCrear = {
                tipo: values.tipo,
                descripcion: values.descripcion.trim(),
                repuestos:
                    values.tipo === 'accion'
                        ? values.repuestos.map((repuesto) => ({
                              nombre: repuesto.nombre.trim(),
                              cantidad: Number(repuesto.cantidad),
                          }))
                        : [],
            };
            const entry = await orderService.registrarBitacora(ordenId, entrada);
            addEntry(entry);
            showToast('Entrada registrada en la bitácora.', 'success');
            reset({ tipo: 'accion', descripcion: '', repuestos: [] });
            onSuccess?.(entry);
        } catch (err) {
            setError(
                isOfflineError(err)
                    ? 'Sin conexión. La bitácora necesita conexión para registrarse.'
                    : getApiErrorMessage(err)
            );
        } finally {
            setSubmitting(false);
        }
    });

    return (
        <form onSubmit={submit} className={className} noValidate>
            <h4 className="mb-4 font-semibold">Registrar entrada</h4>

            {isOffline && (
                <Alert tone="warning" className="mb-4">
                    Sin conexión. No se puede registrar una entrada hasta recuperar la conexión.
                </Alert>
            )}
            {error && (
                <Alert tone="error" className="mb-4">
                    {error}
                </Alert>
            )}

            <Select
                id="bitacora-tipo"
                label="Tipo"
                aria-label="Tipo de entrada"
                containerClassName="mb-4"
                {...register('tipo')}
            >
                <option value="accion">Acción</option>
                <option value="observacion">Observación</option>
            </Select>

            <Textarea
                id="bitacora-descripcion"
                label="Descripción"
                rows={3}
                aria-label="Descripción de la entrada"
                required
                placeholder="Describe la observación o la acción realizada..."
                containerClassName="mb-4"
                error={errors.descripcion?.message}
                {...register('descripcion')}
            />

            {tipoSeleccionado === 'accion' && (
                <fieldset className="mb-4">
                    <legend className="mb-2 text-sm text-text-muted">
                        Repuestos utilizados (opcional)
                    </legend>
                    <div className="space-y-3">
                        {fields.map((field, index) => (
                            <div key={field.id} className="flex items-start gap-2">
                                <div className="flex-1">
                                    <Input
                                        id={`bitacora-repuesto-${index}-nombre`}
                                        aria-label={`Nombre del repuesto ${index + 1}`}
                                        required
                                        placeholder="Nombre del repuesto"
                                        containerClassName="mb-0"
                                        error={errors.repuestos?.[index]?.nombre?.message}
                                        {...register(`repuestos.${index}.nombre`)}
                                    />
                                </div>
                                <div className="w-24">
                                    <Input
                                        id={`bitacora-repuesto-${index}-cantidad`}
                                        type="number"
                                        min={1}
                                        inputMode="numeric"
                                        aria-label={`Cantidad del repuesto ${index + 1}`}
                                        required
                                        containerClassName="mb-0"
                                        error={errors.repuestos?.[index]?.cantidad?.message}
                                        {...register(`repuestos.${index}.cantidad`)}
                                    />
                                </div>
                                <Button
                                    variant="danger"
                                    className="!px-3 !py-2.5"
                                    aria-label={`Quitar repuesto ${index + 1}`}
                                    onClick={() => remove(index)}
                                >
                                    <Trash2 className="h-4 w-4" aria-hidden />
                                </Button>
                            </div>
                        ))}
                    </div>
                    {fields.length < 50 && (
                        <Button
                            variant="secondary"
                            className="!px-4 !py-2 mt-3"
                            onClick={() => append({ nombre: '', cantidad: '1' })}
                        >
                            <span className="inline-flex items-center gap-2">
                                <Plus className="h-4 w-4" aria-hidden />
                                Agregar repuesto
                            </span>
                        </Button>
                    )}
                </fieldset>
            )}

            <Button type="submit" variant="primary" className="mt-2" isLoading={submitting} disabled={isOffline}>
                Registrar entrada
            </Button>
        </form>
    );
}
