import type { Order } from '@/domain/entities/Order';
import { useServicios } from '@/infrastructure/composicion';
import { useOrderHistoryStore } from '@/infrastructure/stores/useOrderHistoryStore';
import { useOrderHistory } from '@/presentation/hooks/useOrderHistory';
import { OfflineBanner } from '@/presentation/components/vehicles/OfflineBanner';
import { Alert } from '@/presentation/components/ui/Alert';
import { RetryButton } from '@/presentation/components/ui/RetryButton';
import { OrderHistoryTimeline } from './OrderHistoryTimeline';
import { OrderStateStepper } from './OrderStateStepper';

interface OrderStatusAndHistoryProps {
    order: Order;
}

/**
 * Bloque del detalle de orden que junta el ciclo de estados (stepper) y el
 * historial de cambios (timeline). Usado por los 3 portales sobre el panel de
 * información de la orden.
 */
export function OrderStatusAndHistory({ order }: OrderStatusAndHistoryProps) {
    const { orderService } = useServicios();
    const { entries, loading, refetch } = useOrderHistory(
        order.id,
        (ordenId) => orderService.getOrderHistory(ordenId)
    );
    const isOffline = useOrderHistoryStore((s) => s.isOffline);
    const error = useOrderHistoryStore((s) => s.error);
    const requestId = useOrderHistoryStore((s) => s.requestId);
    // El store solo marca isOffline ante fallos de transporte: un error HTTP del
    // servidor se informa aparte para no rotularlo como "sin conexión".
    const isServerError = error !== null && !isOffline;

    return (
        <div className="mt-6 space-y-6">
            {isOffline && <OfflineBanner message={error} onRetry={refetch} requestId={requestId} />}
            {isServerError && (
                <Alert tone="error" action={<RetryButton tone="error" onClick={refetch} />}>
                    {error} Se muestran los últimos datos disponibles del historial.
                    {requestId && (
                        <span className="block mt-1 font-mono text-xs opacity-80">Referencia: {requestId}</span>
                    )}
                </Alert>
            )}
            <OrderStateStepper estadoCodigo={order.estadoCodigo} historial={entries} />
            <OrderHistoryTimeline entries={entries} loading={loading} failed={isServerError} />
        </div>
    );
}