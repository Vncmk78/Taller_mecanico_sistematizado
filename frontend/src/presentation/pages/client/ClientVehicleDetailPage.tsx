import { Link, useLocation, useParams } from 'react-router-dom';
import { ArrowLeft, CalendarPlus, Pencil, SearchX } from 'lucide-react';
import { VehicleInfoPanel } from '@/presentation/components/vehicles/VehicleInfoPanel';
import { OfflineBanner } from '@/presentation/components/vehicles/OfflineBanner';
import { Alert } from '@/presentation/components/ui/Alert';
import { EmptyState } from '@/presentation/components/ui/EmptyState';
import { ErrorState } from '@/presentation/components/ui/ErrorState';
import { LoadingState } from '@/presentation/components/ui/LoadingState';
import { RetryButton } from '@/presentation/components/ui/RetryButton';
import { VehicleOrderHistoryPanel } from '@/presentation/components/orders/VehicleOrderHistoryPanel';
import { useVehicleDetail } from '@/presentation/hooks/useVehicleDetail';
import { useAuthStore } from '@/infrastructure/stores/useAuthStore';
import { useVehicleStore } from '@/infrastructure/stores/useVehicleStore';
import { useServicios } from '@/infrastructure/composicion';

export function ClientVehicleDetailPage() {
    const { vehicleService } = useServicios();
    const { id } = useParams<{ id: string }>();
    const location = useLocation();
    const user = useAuthStore((s) => s.user);
    // Identidad real de la sesión (usuario_id de MS1) para resolver la
    // pertenencia del vehículo en la caché compartida entre portales.
    const clientId = user?.id;
    const { vehicle, loading, notFound, failed, refetch } = useVehicleDetail(id, (vid) =>
        vehicleService.getVehicleById(vid, clientId)
    );
    const { isOffline, error, requestId } = useVehicleStore();
    if (loading) {
        return <LoadingState message="Cargando ficha del vehículo..." className="p-4 sm:p-6 lg:p-10" />;
    }

    // El fetch falló y no hay copia local: se muestra un error reintentable en
    // lugar de un "no encontrado" que no es cierto.
    if (failed) {
        return (
<ErrorState
                className="p-4 sm:p-6 lg:p-10"
                title="No se pudo cargar la ficha del vehículo"
                message={error}
                requestId={requestId}
                onRetry={refetch}
                action={
                    <Link to="/client/vehiculos" className="text-primary-blue text-sm font-medium no-underline hover:underline">
                        Volver a mis vehículos
                    </Link>
                }
            />
        );
    }

    // Ownership check: aunque el vehículo exista en caché, no es tuyo si el clientId no calza.
    if (!vehicle || notFound || vehicle.clientId !== clientId) {
        return (
<EmptyState
                className="p-4 sm:p-6 lg:p-10"
                icon={SearchX}
                title="Vehículo no encontrado o no pertenece a su cuenta."
                description="Verifique la patente o que el vehículo siga registrado a su nombre."
                action={
                    <Link to="/client/vehiculos" className="text-primary-blue text-sm font-medium no-underline hover:underline">
                        Volver a mis vehículos
                    </Link>
                }
            />
        );
    }

    return (
        <div className="p-5 sm:p-8 lg:p-10 animate-fade-in">
            <Link
                to="/client/vehiculos"
                className="inline-flex items-center gap-2 text-text-muted hover:text-primary-blue mb-6 no-underline"
            >
                <ArrowLeft className="w-4 h-4" aria-hidden /> Volver a mis vehículos
            </Link>

            <h1 className="sr-only">Ficha del vehículo {vehicle.brand} {vehicle.model}</h1>

            {(location.state as { justUpdated?: boolean } | null)?.justUpdated && (
                <Alert tone="success" className="mb-6">
                    Los datos del vehículo se actualizaron correctamente.
                </Alert>
            )}

            {isOffline && <OfflineBanner message={error} onRetry={refetch} requestId={requestId} className="mb-6" />}

            {/* Error del servidor con copia local en caché: se conserva la ficha y se avisa. */}
            {!isOffline && error && (
                <Alert tone="error" className="mb-6" action={<RetryButton tone="error" onClick={refetch} />}>
                    {error} Se muestran los últimos datos disponibles.
                </Alert>
            )}

            <div className="grid grid-cols-1 lg:grid-cols-[1fr_1.4fr] gap-6">
                <div className="flex flex-col gap-4">
                    <VehicleInfoPanel vehicle={vehicle} />
                    <Link
                        to={`/client/vehiculos/${vehicle.id}/editar`}
                        className="bg-surface border border-border-custom text-text-main py-3 rounded-lg font-bold text-center flex items-center justify-center gap-2 no-underline hover:bg-bg-secondary transition-colors"
                    >
                        <Pencil className="w-4 h-4" aria-hidden /> Editar vehículo
                    </Link>
                    <Link
                        to="/client/ordenes"
                        className="bg-primary-blue text-white py-3 rounded-lg font-bold text-center flex items-center justify-center gap-2 no-underline hover:bg-primary-blue-hover transition-colors"
                    >
                        <CalendarPlus className="w-4 h-4" aria-hidden /> Consultar mis órdenes
                    </Link>
                </div>

                <VehicleOrderHistoryPanel
                    key={vehicle.id}
                    vehicleId={vehicle.id}
                    detailPathPrefix="/client/ordenes"
                    vehicleLabel={`${vehicle.brand} ${vehicle.model}`}
                />
            </div>
        </div>
    );
}
