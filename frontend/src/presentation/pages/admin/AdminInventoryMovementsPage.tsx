import { useCallback, useEffect, useRef, useState } from 'react';
import { useServicios } from '@/infrastructure/composicion';
import {
    esResultadoIncierto,
    getApiErrorMessage,
    getApiErrorRequestId,
    isOfflineError,
} from '@/infrastructure/api/errors';
import { generarIdOperacion } from '@/infrastructure/utils/idOperacion';
import type { Movimiento, TipoMovimiento } from '@/domain/entities/Inventario';
import { Alert } from '@/presentation/components/ui/Alert';
import { EmptyState } from '@/presentation/components/ui/EmptyState';
import { ErrorState } from '@/presentation/components/ui/ErrorState';
import { FormActions } from '@/presentation/components/ui/FormActions';
import { FormModal } from '@/presentation/components/ui/FormModal';
import { Input } from '@/presentation/components/ui/Input';
import { LoadingState } from '@/presentation/components/ui/LoadingState';
import { OfflineBanner } from '@/presentation/components/vehicles/OfflineBanner';
import { Pagination } from '@/presentation/components/ui/Pagination';
import { RetryButton } from '@/presentation/components/ui/RetryButton';
import { Select } from '@/presentation/components/ui/Select';
import { useClientPagination } from '@/presentation/hooks/useClientPagination';
import { isAdminInventoryMode, type InventoryPortalMode } from '@/presentation/utils/inventoryPortal';
import {
    Table, TableBody, TableCell, TableHead, TableHeaderCell, TableRow,
} from '@/presentation/components/ui/Table';

type FetchStatus = 'idle' | 'loading' | 'success' | 'error';

const TIPOS: TipoMovimiento[] = ['ingreso', 'ajuste', 'compromiso', 'consumo', 'liberacion'];
/**
 * El mecánico solo puede mover stock de sus órdenes asignadas. Ingresos y
 * ajustes son exclusivos del administrador (MS3 responde 403).
 */
const TIPOS_MECANICO: TipoMovimiento[] = ['compromiso', 'consumo', 'liberacion'];

/**
 * Tope de una sola página de `GET /inventario/movimientos`: el backend rechaza
 * con 422 cualquier `limite` mayor a 200 (`LIMITE_MAXIMO` de MS3). Se carga el
 * máximo y la tabla pagina en el cliente, igual que el resto de listados.
 */
const LIMITE_MOVIMIENTOS = 200;

interface AdminInventoryMovementsPageProps {
    mode?: InventoryPortalMode;
}

export function AdminInventoryMovementsPage({ mode = 'admin' }: AdminInventoryMovementsPageProps) {
    const { inventarioService, repuestoService } = useServicios();
    const isAdmin = isAdminInventoryMode(mode);
    const tiposFormulario = isAdmin ? TIPOS : TIPOS_MECANICO;
    const [movimientos, setMovimientos] = useState<Movimiento[]>([]);
    const [total, setTotal] = useState(0);
    const [status, setStatus] = useState<FetchStatus>('loading');
    const [error, setError] = useState<string | null>(null);
    const [isOffline, setIsOffline] = useState(false);
    const [requestId, setRequestId] = useState<string | null>(null);
    const [repuestoId, setRepuestoId] = useState('');
    const [tipo, setTipo] = useState('');
    const [movementOpen, setMovementOpen] = useState(false);
    const [movementSubmitting, setMovementSubmitting] = useState(false);
    const [movementError, setMovementError] = useState<string | null>(null);
    const [mRepuestoId, setMRepuestoId] = useState('');
    const [mTipo, setMTipo] = useState<TipoMovimiento>(isAdmin ? 'ingreso' : 'compromiso');
    const [mCantidad, setMCantidad] = useState('');
    const [mOrdenId, setMOrdenId] = useState('');
    const [mProveedorId, setMProveedorId] = useState('');
    const [nombres, setNombres] = useState<Record<string, string>>({});
    // Misma clave mientras el resultado sea incierto: si MS3 aplicó el
    // movimiento pero se perdió la respuesta, reintentar no debe mover stock dos veces.
    const claveMovimientoRef = useRef<{ clave: string; firma: string } | null>(null);

    useEffect(() => {
        // Nombres de repuestos para mostrar el movimiento con su repuesto, no solo el id.
        void repuestoService.getRepuestos({ limite: 200 })
            .then((pagina) => setNombres(Object.fromEntries(pagina.repuestos.map((r) => [r.repuestoId, r.nombre]))))
            .catch(() => setNombres({}));
    }, [repuestoService]);

    const load = useCallback(async () => {
        setStatus('loading');
        setError(null);
        setIsOffline(false);
        setRequestId(null);
        try {
            const response = await inventarioService.listMovimientos({
                repuestoId: repuestoId ? Number(repuestoId) : null,
                tipo: tipo ? (tipo as TipoMovimiento) : null,
                limite: LIMITE_MOVIMIENTOS,
            });
            setMovimientos(response.movimientos);
            setTotal(response.total);
            setStatus('success');
        } catch (err) {
            setError(getApiErrorMessage(err, 'No se pudieron cargar los movimientos.'));
            setIsOffline(isOfflineError(err));
            setRequestId(getApiErrorRequestId(err));
            setStatus('error');
        }
    }, [repuestoId, tipo, inventarioService]);

    useEffect(() => {
        // eslint-disable-next-line react/set-state-in-effect
        void load();
    }, [load]);

    const handleRetry = () => void load();

    const handleRegister = async (e: React.FormEvent) => {
        e.preventDefault();
        const repuestoIdNum = Number(mRepuestoId);
        const cantidadNum = Number(mCantidad);
        if (!Number.isFinite(repuestoIdNum) || repuestoIdNum <= 0) {
            setMovementError('Repuesto inválido.');
            return;
        }
        if (!Number.isFinite(cantidadNum) || cantidadNum === 0) {
            setMovementError('Cantidad inválida.');
            return;
        }
        if (!isAdmin) {
            if (!TIPOS_MECANICO.includes(mTipo)) {
                setMovementError('Solo puedes registrar compromisos, consumos o liberaciones.');
                return;
            }
            if (mOrdenId.trim() === '') {
                setMovementError('Indica la orden asignada a la que pertenece el movimiento.');
                return;
            }
        }
        const ordenIdNum = mOrdenId ? Number(mOrdenId) : null;
        const proveedorIdNum = isAdmin && mProveedorId ? Number(mProveedorId) : null;
        const firma = JSON.stringify([repuestoIdNum, cantidadNum, mTipo, ordenIdNum, proveedorIdNum]);
        if (!claveMovimientoRef.current || claveMovimientoRef.current.firma !== firma) {
            claveMovimientoRef.current = { clave: generarIdOperacion(), firma };
        }
        const claveOperacion = claveMovimientoRef.current.clave;

        setMovementSubmitting(true);
        setMovementError(null);
        try {
            await inventarioService.registrarMovimiento({
                claveOperacion,
                repuestoId: repuestoIdNum,
                tipo: mTipo,
                cantidad: cantidadNum,
                ordenId: ordenIdNum,
                proveedorId: proveedorIdNum,
            });
            claveMovimientoRef.current = null;
            setMovementOpen(false);
            setMRepuestoId('');
            setMCantidad('');
            setMOrdenId('');
            setMProveedorId('');
            await load();
        } catch (err) {
            if (esResultadoIncierto(err)) {
                // No descartar la clave: el servidor pudo confirmar la operación.
                setMovementError(
                    'La operación pudo quedar registrada; reintentar con los mismos datos es seguro.'
                );
            } else {
                claveMovimientoRef.current = null;
                setMovementError(mensajeMovimiento(err));
            }
        } finally {
            setMovementSubmitting(false);
        }
    };
    const paginacion = useClientPagination(movimientos, {
        resetDeps: [repuestoId, tipo],
    });

    const isServerError = status === 'error' && !isOffline;

    return (
        <div className="p-4 sm:p-6 lg:p-10 animate-fade-in">
            <div className="mb-6 flex flex-col gap-4 sm:flex-row sm:justify-between sm:items-center">
                <div>
                    <h2 className="text-3xl font-bold mb-2 tracking-tight">Movimientos de inventario</h2>
                    <p className="text-text-muted text-lg">
                        {isAdmin
                            ? 'Historial de ingresos, ajustes, compromisos, consumos y liberaciones'
                            : 'Historial de movimientos y registro de compromisos, consumos o liberaciones de tus órdenes'}
                    </p>
                    {status === 'success' && <p className="text-sm text-text-muted mt-2" aria-live="polite">{total} movimientos</p>}
                </div>
                <button
                    type="button"
                    onClick={() => {
                        setMovementError(null);
                        if (!isAdmin) setMTipo('compromiso');
                        setMovementOpen(true);
                    }}
                    className="px-4 py-2.5 rounded-lg bg-primary-blue text-white text-sm font-medium hover:bg-primary-blue-hover transition-colors shrink-0"
                >
                    Registrar movimiento
                </button>
            </div>

            <div className="card p-6 mb-6 flex flex-wrap gap-4 items-end">
                <Input
                    label="Repuesto ID"
                    type="number"
                    value={repuestoId}
                    onChange={(e) => setRepuestoId(e.target.value)}
                    containerClassName="mb-0"
                />
                <Select
                    label="Tipo"
                    value={tipo}
                    onChange={(e) => setTipo(e.target.value)}
                    containerClassName="mb-0"
                >
                    <option value="">Todos</option>
                    {TIPOS.map((t) => <option key={t} value={t}>{t}</option>)}
                </Select>
                <button
                    type="button"
                    onClick={handleRetry}
                    className="px-4 py-2 rounded-lg bg-primary-blue text-white text-sm font-medium"
                >
                    Buscar
                </button>
            </div>

            {isOffline && <OfflineBanner message={error} onRetry={handleRetry} requestId={requestId} className="mb-6" />}
            {isServerError && movimientos.length > 0 && (
                <div className="card p-6 mb-6 flex flex-wrap items-center justify-between gap-4">
                    <p className="text-status-red text-sm">{error}</p>
                    <RetryButton tone="error" onClick={handleRetry} />
                </div>
            )}

            {status === 'success' && total > movimientos.length && (
                <Alert tone="info" className="mb-6">
                    El historial tiene {total} movimientos; esta vista muestra los primeros{' '}
                    {movimientos.length}.
                </Alert>
            )}

            {status === 'loading' ? (
                <div className="card p-16 flex justify-center"><LoadingState message="Cargando movimientos..." /></div>
            ) : isServerError && movimientos.length === 0 ? (
                <div className="card p-8">
                    <ErrorState title="No se pudieron cargar los movimientos" message={error} requestId={requestId} onRetry={handleRetry} />
                </div>
            ) : movimientos.length === 0 ? (
                <div className="card p-8">
                    <EmptyState title="No hay movimientos" description="Los movimientos de stock aparecerán aquí." />
                </div>
            ) : (
                <div className="card overflow-hidden">
                    <Table>
                        <TableHead className="border-b border-border-custom">
                            <TableRow>
                                <TableHeaderCell>Fecha</TableHeaderCell>
                                <TableHeaderCell>Repuesto</TableHeaderCell>
                                <TableHeaderCell>Tipo</TableHeaderCell>
                                <TableHeaderCell className="text-right">Cantidad</TableHeaderCell>
                                <TableHeaderCell>Orden</TableHeaderCell>
                                <TableHeaderCell>Responsable</TableHeaderCell>
                            </TableRow>
                        </TableHead>
                        <TableBody>
                            {paginacion.pageItems.map((m) => (
                                <TableRow key={m.movimientoId}>
                                    <TableCell className="text-text-muted">{new Date(m.fechaHora).toLocaleString('es-CL')}</TableCell>
                                    <TableCell className="font-medium">
                                        {nombres[String(m.repuestoId)] ? `${nombres[String(m.repuestoId)]} (#${m.repuestoId})` : `#${m.repuestoId}`}
                                    </TableCell>
                                    <TableCell>{m.tipo}</TableCell>
                                    <TableCell className="text-right">{m.cantidad}</TableCell>
                                    <TableCell className="text-text-muted">{m.ordenId ?? '-'}</TableCell>
                                    <TableCell className="text-text-muted">Usuario #{m.registradoPorId}</TableCell>
                                </TableRow>
                            ))}
                        </TableBody>
                    </Table>
                </div>
            )}

            <Pagination
                className="mt-4"
                page={paginacion.page}
                pageCount={paginacion.pageCount}
                onPageChange={paginacion.setPage}
                pageSize={paginacion.pageSize}
                onPageSizeChange={paginacion.setPageSize}
                rangeStart={paginacion.rangeStart}
                rangeEnd={paginacion.rangeEnd}
                total={paginacion.total}
                label="movimientos"
                ariaLabel="Paginación de movimientos"
                sizeLabel="Movimientos por página"
            />

            {movementOpen && (
                <FormModal
                    open={movementOpen}
                    title="Registrar movimiento"
                    onClose={() => setMovementOpen(false)}
                >
                    <form onSubmit={handleRegister} className="space-y-4">
                        <Input
                            label="Repuesto ID"
                            type="number"
                            value={mRepuestoId}
                            onChange={(e) => setMRepuestoId(e.target.value)}
                            containerClassName="mb-0"
                        />
                        <Select
                            label="Tipo"
                            value={mTipo}
                            onChange={(e) => setMTipo(e.target.value as TipoMovimiento)}
                            containerClassName="mb-0"
                        >
                            {tiposFormulario.map((t) => <option key={t} value={t}>{t}</option>)}
                        </Select>
                        <Input
                            label="Cantidad"
                            type="number"
                            value={mCantidad}
                            onChange={(e) => setMCantidad(e.target.value)}
                            containerClassName="mb-0"
                        />
                        <Input
                            label={isAdmin ? 'Orden ID (opcional)' : 'Orden asignada (obligatoria)'}
                            type="number"
                            value={mOrdenId}
                            onChange={(e) => setMOrdenId(e.target.value)}
                            containerClassName="mb-0"
                        />
                        {isAdmin && (
                            <Input
                                label="Proveedor ID (opcional)"
                                type="number"
                                value={mProveedorId}
                                onChange={(e) => setMProveedorId(e.target.value)}
                                containerClassName="mb-0"
                            />
                        )}
                        {!isAdmin && (
                            <p className="text-sm text-text-muted">
                                Solo puedes mover stock de las órdenes que tienes asignadas.
                            </p>
                        )}
                        {movementError && <p className="text-status-red text-sm">{movementError}</p>}
                        <FormActions>
                            <button type="button" onClick={() => setMovementOpen(false)} className="px-4 py-2 rounded-lg border border-border-custom text-sm">Cancelar</button>
                            <button type="submit" disabled={movementSubmitting} className="px-4 py-2 rounded-lg bg-primary-blue text-white text-sm font-medium">
                                {movementSubmitting ? 'Guardando...' : 'Registrar'}
                            </button>
                        </FormActions>
                    </form>
                </FormModal>
            )}
        </div>
    );
}

interface FaltanteApi { nombre: string; solicitado: number; disponible: number; faltan: number }

/** Mensaje del rechazo: con stock insuficiente detalla cuánto falta de cada repuesto. */
function mensajeMovimiento(err: unknown): string {
    const base = getApiErrorMessage(err, 'No se pudo registrar el movimiento.');
    const faltantes = (err as { response?: { data?: { faltantes?: FaltanteApi[] } } })?.response?.data?.faltantes;
    if (!faltantes?.length) return base;
    const detalle = faltantes
        .map((f) => `${f.nombre}: faltan ${f.faltan} (disponible ${f.disponible}, solicitado ${f.solicitado})`)
        .join('; ');
    return `Stock insuficiente. ${detalle}. No se registró ningún cambio.`;
}
