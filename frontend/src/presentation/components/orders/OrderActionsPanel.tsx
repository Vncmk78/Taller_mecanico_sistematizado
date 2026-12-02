import { useEffect, useMemo, useRef, useState } from 'react';
import { Link, useLocation } from 'react-router-dom';
import { Wrench } from 'lucide-react';
import type { Order } from '@/domain/entities/Order';
import { ESTADOS_ORDEN, ordenStatusLabel } from '@/domain/entities/Order';
import {
    accionesDisponibles,
    type AccionOrden,
    type ActorOrden,
} from '@/domain/entities/OrderActions';
import type { UsuarioListado } from '@/domain/entities/User';
import { useServicios } from '@/infrastructure/composicion';
import { getApiErrorMessage } from '@/infrastructure/api/errors';
import { useAuthStore } from '@/infrastructure/stores/useAuthStore';
import { useOrderHistoryStore } from '@/infrastructure/stores/useOrderHistoryStore';
import { useOrderStore } from '@/infrastructure/stores/useOrderStore';
import { Alert } from '@/presentation/components/ui/Alert';
import { Button } from '@/presentation/components/ui/Button';
import { ConfirmDialog } from '@/presentation/components/ui/ConfirmDialog';
import { Input } from '@/presentation/components/ui/Input';
import { Select } from '@/presentation/components/ui/Select';
import { useToast } from '@/presentation/components/ui/toastContext';

interface OrderActionsPanelProps {
    order: Order;
    className?: string;
}

/**
 * Presenta las acciones habilitadas para el estado actual de la orden según el
 * rol de la sesión, usando el catálogo centralizado `accionesDisponibles`.
 *
 * Es el panel compartido por los portales de administrador y cliente (y el
 * detalle del mecánico); la vista de "Actualizar Estados" del mecánico conserva
 * su tarjeta con selector, que consume el mismo catálogo.
 */
export function OrderActionsPanel({ order, className }: OrderActionsPanelProps) {
    const user = useAuthStore((s) => s.user);

    const { pathname } = useLocation();
    // El portal expresa la función que ejerce la cuenta; el orden de sus roles no es autoridad.
    const actor: ActorOrden | null = useMemo(() => {
        if (!user) return null;
        const roles = user.roles ?? [user.role];
        const portal = pathname.split('/')[1];
        const rol = portal === 'admin' ? 'administrador' : portal === 'mechanic' ? 'mecanico' : portal === 'client' ? 'cliente' : user.role;
        return roles.includes(rol) ? { rol, userId: user.id } : null;
    }, [user, pathname]);
    const acciones = useMemo(
        () => (actor ? accionesDisponibles(order, actor) : []),
        [order, actor]
    );

    if (!actor || acciones.length === 0) return null;

    return (
        <OrderActionsPanelContent
            key={`${actor.userId}-${actor.rol}-${order.id}`}
            order={order}
            actor={actor}
            acciones={acciones}
            className={className}
        />
    );
}

interface OrderActionsPanelContentProps {
    order: Order;
    actor: ActorOrden;
    acciones: AccionOrden[];
    className?: string;
}

function OrderActionsPanelContent({ order, actor, acciones, className }: OrderActionsPanelContentProps) {
    const { authService, orderService } = useServicios();
    const updateOrder = useOrderStore((s) => s.updateOrder);
    const isOffline = useOrderStore((s) => s.isOffline);
    const { showToast } = useToast();

    const [confirmacion, setConfirmacion] = useState<{
        accion: AccionOrden;
        estado: number;
        mecanico: Order['mecanicoActualId'];
    } | null>(null);
    const pending = confirmacion?.estado === order.estadoCodigo
        && confirmacion.mecanico === order.mecanicoActualId
        ? acciones.find((accion) => accion.id === confirmacion.accion.id && accion.habilitada) ?? null
        : null;
    const [destino, setDestino] = useState('');
    const [observacion, setObservacion] = useState('');
    const [motivo, setMotivo] = useState('');
    const [motivoError, setMotivoError] = useState('');
    const [mecanicoId, setMecanicoId] = useState('');
    const [mecanicos, setMecanicos] = useState<UsuarioListado[]>([]);
    const [submitting, setSubmitting] = useState(false);
    const enviando = useRef(false);
    const [error, setError] = useState('');

    const requiereMecanicos = acciones.some((a) => a.id === 'asignar_mecanico');
    const [loadingMecanicos, setLoadingMecanicos] = useState(requiereMecanicos);

    useEffect(() => {
        if (!requiereMecanicos) return;
        let active = true;
        authService
            .listarUsuarios()
            .then((usuarios) => {
                if (!active) return;
                setMecanicos(usuarios.filter((u) => u.roles.includes('mecanico') && u.is_active));
            })
            .catch(() => {
                if (!active) return;
                setError('No se pudo cargar la lista de mecánicos.');
            })
            .finally(() => {
                if (active) setLoadingMecanicos(false);
            });
        return () => {
            active = false;
        };
    }, [requiereMecanicos, authService]);

    const resetCampos = () => {
        setDestino('');
        setObservacion('');
        setMotivo('');
        setMotivoError('');
        setMecanicoId('');
    };

    const puedeConfirmar = (accion: AccionOrden) => {
        if (accion.id === 'avanzar_estado') return accion.destinos.some((codigo) => String(codigo) === destino);
        if (accion.id === 'asignar_mecanico') {
            return !loadingMecanicos && mecanicoId !== order.mecanicoActualId
                && mecanicos.some((mecanico) => mecanico.id === mecanicoId);
        }
        return true;
    };

    const ejecutar = async () => {
        if (!pending || enviando.current || isOffline || !puedeConfirmar(pending)) return;

        if (pending.requiereMotivo && !motivo.trim()) {
            setMotivoError('Debe indicar un motivo.');
            return;
        }

        const session = useOrderStore.getState().sessionVersion;
        enviando.current = true;
        setSubmitting(true);
        setError('');
        try {
            let actualizada: Order;
            switch (pending.id) {
                case 'avanzar_estado':
                    actualizada = await orderService.cambiarEstado(
                        order.id,
                        Number(destino),
                        observacion
                    );
                    break;
                case 'asignar_mecanico':
                    actualizada = await orderService.asignarMecanico(
                        order.id,
                        mecanicoId,
                        observacion
                    );
                    break;
                case 'registrar_entrega':
                    actualizada = await orderService.registrarEntrega(order.id, observacion);
                    break;
                case 'cancelar':
                    // Solo el Cliente llega aquí: el Administrador confirma
                    // las solicitudes desde la bandeja /admin/cancelaciones.
                    actualizada = await orderService.cancelarComoCliente(order.id, motivo);
                    break;
                default:
                    return;
            }

            if (useOrderStore.getState().sessionVersion !== session) return;
            updateOrder(actualizada);
            if (actualizada.estadoCodigo !== order.estadoCodigo) {
                useOrderHistoryStore.getState().invalidate(order.id);
            }
            showToast(
                pending.id === 'cancelar'
                    ? `Solicitud de cancelación de la orden n° ${order.id} enviada. Pendiente de confirmación administrativa.`
                    : pending.id === 'asignar_mecanico' && order.mecanicoActualId !== null
                      ? `Orden n° ${order.id} reasignada. Conserva el estado ${ordenStatusLabel(actualizada.estadoCodigo)}.`
                      : `Orden n° ${order.id} actualizada a ${ordenStatusLabel(actualizada.estadoCodigo)}.`,
                'success'
            );
            setConfirmacion(null);
            resetCampos();
        } catch (err) {
            if (useOrderStore.getState().sessionVersion !== session) return;
            setError(getApiErrorMessage(err));
            setConfirmacion(null);
        } finally {
            enviando.current = false;
            setSubmitting(false);
        }
    };

    const abrir = (accion: AccionOrden) => {
        setError('');
        setMotivoError('');
        setConfirmacion({ accion, estado: order.estadoCodigo, mecanico: order.mecanicoActualId });
    };

    return (
        <section className={`card p-6 ${className ?? ''}`} aria-label="Acciones de la orden">
            <h3 className="text-xl font-bold flex items-center gap-2 mb-5 pb-4 border-b border-border-custom">
                <Wrench className="w-5 h-5 text-text-muted" aria-hidden />
                Acciones disponibles
            </h3>

            {error && (
                <Alert tone="error" className="mb-4">
                    {error}
                </Alert>
            )}

            {isOffline && (
                <Alert tone="warning" className="mb-4">
                    Sin conexión: para modificar el estado de la orden necesita estar conectado.
                    Restablezca la conexión e inténtelo nuevamente.
                </Alert>
            )}

            <div className="flex flex-col gap-5">
                {acciones.map((accion) => {
                    if (accion.id === 'decidir_presupuesto') {
                        return (
                            <div key={accion.id} className="flex flex-col gap-2">
                                <p className="text-text-muted text-sm">
                                    El presupuesto de esta orden está pendiente de su decisión.
                                </p>
                                <Link
                                    to={`/client/presupuestos/${order.id}`}
                                    className="text-primary-blue text-sm font-medium no-underline hover:underline"
                                >
                                    {accion.etiqueta}
                                </Link>
                            </div>
                        );
                    }

                    return (
                        <div
                            key={accion.id}
                            className="flex flex-col gap-3 pb-5 border-b border-border-custom last:border-b-0 last:pb-0"
                        >
                            {accion.id === 'avanzar_estado' && (
                                <Select
                                    id={`orden-${order.id}-${accion.id}-destino`}
                                    name="destino"
                                    label="Siguiente estado"
                                    value={destino}
                                    onChange={(e) => setDestino(e.target.value)}
                                    aria-label={`Siguiente estado de la orden ${order.id}`}
                                    aria-required="true"
                                    containerClassName="mb-0"
                                >
                                    <option value="">Seleccionar...</option>
                                    {accion.destinos.map((codigo) => (
                                        <option key={codigo} value={codigo}>
                                            {ESTADOS_ORDEN[codigo]}
                                        </option>
                                    ))}
                                </Select>
                            )}

                            {accion.id === 'asignar_mecanico' && (
                                <Select
                                    id={`orden-${order.id}-${accion.id}-mecanico`}
                                    name="mecanico"
                                    label={order.mecanicoActualId ? 'Nuevo mecánico responsable' : 'Mecánico responsable'}
                                    value={mecanicoId}
                                    onChange={(e) => setMecanicoId(e.target.value)}
                                    aria-label={`Mecánico para la orden ${order.id}`}
                                    aria-required="true"
                                    disabled={loadingMecanicos}
                                    containerClassName="mb-0"
                                >
                                    <option value="">
                                        {loadingMecanicos ? 'Cargando mecánicos...' : 'Seleccionar...'}
                                    </option>
                                    {mecanicos
                                        .filter((m) => m.id !== order.mecanicoActualId)
                                        .map((m) => (
                                            <option key={m.id} value={m.id}>
                                                {m.full_name}
                                            </option>
                                        ))}
                                </Select>
                            )}

                            {accion.requiereMotivo ? (
                                <Input
                                    id={`orden-${order.id}-${accion.id}-motivo`}
                                    type="text"
                                    name="motivo"
                                    label="Motivo (obligatorio)"
                                    value={motivo}
                                    onChange={(e) => {
                                        setMotivo(e.target.value);
                                        if (motivoError) setMotivoError('');
                                    }}
                                    placeholder="Explique el motivo de la cancelación..."
                                    aria-label={`Motivo de la orden ${order.id}`}
                                    aria-required="true"
                                    hint={motivoError ? undefined : 'Obligatorio para cancelar la orden.'}
                                    error={motivoError || undefined}
                                    containerClassName="mb-0"
                                />
                            ) : (
                                accion.id !== 'asignar_mecanico' && accion.id !== 'cancelar' && (
                                    <Input
                                        id={`orden-${order.id}-${accion.id}-observacion`}
                                        type="text"
                                        name="observacion"
                                        label="Observación (opcional)"
                                        value={observacion}
                                        onChange={(e) => setObservacion(e.target.value)}
                                        placeholder="Comentario..."
                                        aria-label={`Observación de la orden ${order.id}`}
                                        containerClassName="mb-0"
                                    />
                                )
                            )}

                            {accion.id === 'asignar_mecanico' && (
                                <Input
                                    id={`orden-${order.id}-${accion.id}-observacion`}
                                    type="text"
                                    name="observacion"
                                    label="Observación (opcional)"
                                    value={observacion}
                                    onChange={(e) => setObservacion(e.target.value)}
                                    placeholder="Comentario de la asignación..."
                                    aria-label={`Observación de la orden ${order.id}`}
                                    containerClassName="mb-0"
                                />
                            )}

                            <Button
                                variant={accion.id === 'cancelar' ? 'danger' : 'primary'}
                                disabled={!accion.habilitada || isOffline || !puedeConfirmar(accion)}
                                onClick={() => abrir(accion)}
                                className="self-start"
                                title={!accion.habilitada && accion.motivoBloqueo ? accion.motivoBloqueo : undefined}
                            >
                                {accion.etiqueta}
                            </Button>
                        </div>
                    );
                })}
            </div>

            <ConfirmDialog
                open={pending !== null}
                tone={pending?.id === 'cancelar' ? 'danger' : 'primary'}
                title={tituloDialogo(pending, actor.rol === 'cliente', order)}
                description={descripcionDialogo(pending, order, {
                    destino, motivo, mecanicos, mecanicoId, solicitudCliente: actor.rol === 'cliente',
                })}
                confirmLabel={etiquetaConfirmar(pending, actor.rol === 'cliente', order)}
                isLoading={submitting}
                onConfirm={ejecutar}
                onCancel={() => setConfirmacion(null)}
            />
        </section>
    );
}

interface DescripcionContexto {
    destino: string;
    motivo: string;
    mecanicos: UsuarioListado[];
    mecanicoId: string;
    solicitudCliente: boolean;
}

function tituloDialogo(accion: AccionOrden | null, solicitudCliente: boolean, order: Order): string {
    switch (accion?.id) {
        case 'asignar_mecanico':
            return order.mecanicoActualId ? '¿Confirmar la reasignación?' : '¿Confirmar la asignación?';
        case 'registrar_entrega':
            return '¿Registrar la entrega del vehículo?';
        case 'cancelar':
            return solicitudCliente ? '¿Solicitar la cancelación?' : '¿Confirmar la cancelación?';
        default:
            return '¿Confirmar el avance de estado?';
    }
}

function etiquetaConfirmar(accion: AccionOrden | null, solicitudCliente: boolean, order: Order): string {
    switch (accion?.id) {
        case 'asignar_mecanico':
            return order.mecanicoActualId ? 'Reasignar mecánico' : 'Asignar mecánico';
        case 'registrar_entrega':
            return 'Registrar entrega';
        case 'cancelar':
            return solicitudCliente ? 'Solicitar cancelación' : 'Confirmar cancelación';
        default:
            return 'Avanzar estado';
    }
}

function descripcionDialogo(
    accion: AccionOrden | null,
    order: Order,
    ctx: DescripcionContexto
): string {
    if (!accion) return '';
    switch (accion.id) {
        case 'asignar_mecanico': {
            const nombre =
                ctx.mecanicos.find((m) => m.id === ctx.mecanicoId)?.full_name ?? 'el mecánico elegido';
            return order.mecanicoActualId
                ? `La orden n° ${order.id} pasará a ${nombre} y conservará su estado (${ordenStatusLabel(order.estadoCodigo)}).`
                : `La orden n° ${order.id} quedará a cargo de ${nombre} y pasará a Esperando diagnóstico.`;
        }
        case 'registrar_entrega':
            return `La orden n° ${order.id} pasará a Entregado. Confirme que el vehículo fue entregado al cliente.`;
        case 'cancelar':
            return ctx.solicitudCliente
                ? `Se solicitará cancelar la orden n° ${order.id}. Su estado no cambiará hasta que un administrador confirme.${ctx.motivo ? `\nMotivo: ${ctx.motivo}` : ''}`
                : `Se confirmará la solicitud pendiente de la orden n° ${order.id}. MS2 comprobará que no exista una aprobación del presupuesto antes de cancelarla.`;
        default:
            return `La orden n° ${order.id} pasará de ${ordenStatusLabel(order.estadoCodigo)} a ${
                ctx.destino ? ordenStatusLabel(Number(ctx.destino)) : ''
            }.`;
    }
}
