import { useEffect, useMemo, useState } from 'react';
import { Car, Search } from 'lucide-react';
import { VehicleCard } from '@/presentation/components/vehicles/VehicleCard';
import { VehicleListSkeleton } from '@/presentation/components/vehicles/VehicleListSkeleton';
import { OfflineBanner } from '@/presentation/components/vehicles/OfflineBanner';
import { Alert } from '@/presentation/components/ui/Alert';
import { EmptyState } from '@/presentation/components/ui/EmptyState';
import { ErrorState } from '@/presentation/components/ui/ErrorState';
import { Pagination } from '@/presentation/components/ui/Pagination';
import { RetryButton } from '@/presentation/components/ui/RetryButton';
import { useClientPagination } from '@/presentation/hooks/useClientPagination';
import { useVehicleStore } from '@/infrastructure/stores/useVehicleStore';
import { useOrderList } from '@/presentation/hooks/useOrderList';
import { useAuthStore } from '@/infrastructure/stores/useAuthStore';
import { isInitialLoad } from '@/infrastructure/stores/asyncCollection';
import { useServicios } from '@/infrastructure/composicion';
import { filterOrdersByMechanic, filterVehiclesByOrders } from '@/presentation/utils/mechanicScope';
import { useDebouncedValue } from '@/presentation/hooks/useDebouncedValue';

export function MechanicVehiclesPage() {
    const { vehicleService } = useServicios();
    const [search, setSearch] = useState('');
    const debouncedSearch = useDebouncedValue(search);
    const { vehicles, status, error, isOffline, requestId, fetchVehicles } = useVehicleStore();
    const orderList = useOrderList('mecanico');
    const { orders, loadOrders } = orderList;
    const mechanicId = useAuthStore((s) => s.user?.id);

    useEffect(() => {
        void fetchVehicles(() => vehicleService.getAssignedVehicles());
        // Solo se muestran vehículos que figuran en el listado de órdenes vigente.
        void loadOrders();
    }, [loadOrders, fetchVehicles, vehicleService]);

    const retry = () => {
        void fetchVehicles(() => vehicleService.getAssignedVehicles());
        void loadOrders();
    };

    const assignedVehicles = useMemo(() => {
    const term = debouncedSearch.trim().toLowerCase();
    // Online, getAssignedVehicles() ya devuelve solo los vehículos de las
    // órdenes asignadas al mecánico. El acotado por órdenes es la segunda
    // barrera: online no descarta nada y offline evita que se vean los
    // vehículos que otro portal dejó en la caché compartida.
    const myOrders = filterOrdersByMechanic(orders, mechanicId);
    return filterVehiclesByOrders(vehicles, myOrders).filter((v) =>
        term ? [v.patent, v.brand, v.model].some((field) => field.toLowerCase().includes(term)) : true
    );
    }, [vehicles, orders, mechanicId, debouncedSearch]);

    const paginacion = useClientPagination(assignedVehicles, {
    resetDeps: [debouncedSearch],
    });

    // El store solo marca isOffline ante fallos de transporte: un error HTTP del
    // servidor se muestra aparte para no rotularlo como "sin conexión".
    const offline = isOffline || orderList.isOffline;
    const failure = error ?? orderList.error;
    const failureId = requestId ?? orderList.requestId;
    const isServerError = (status === 'error' || orderList.status === 'error') && !offline;

    return (
    <div className="animate-fade-in p-4 sm:p-6 lg:p-10">
        <h2 className="text-3xl font-bold mb-2">Vehículos en Mis Órdenes Asignadas</h2>
        <p className="text-text-muted mb-6">
        Ficha técnica de solo lectura de los vehículos que tiene actualmente asignados.
        </p>

        <div role="search" aria-label="Buscar vehículos asignados" className="relative w-full sm:w-[320px] mb-6">
        <Search className="absolute left-4 top-1/2 -translate-y-1/2 w-4 h-4 text-text-muted" aria-hidden="true" />
        <input
            type="search"
            name="buscar-vehiculos-asignados"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Buscar por patente, marca o modelo..."
            aria-label="Buscar por patente, marca o modelo"
            autoComplete="off"
            className="w-full py-2.5 pl-11 pr-4 bg-surface border border-border-custom rounded-lg text-text-main text-sm outline-none focus:border-primary-blue"
        />
        </div>

        {offline && <OfflineBanner message={failure} onRetry={retry} requestId={failureId} className="mb-6" />}

        {isServerError && assignedVehicles.length > 0 && (
        <Alert tone="error" className="mb-6" action={<RetryButton tone="error" onClick={retry} />}>
            {failure ?? 'No se pudieron cargar los vehículos.'} Se muestran los últimos datos disponibles.
        </Alert>
        )}

        {isInitialLoad(status, assignedVehicles.length > 0) || isInitialLoad(orderList.status, orders.length > 0) ? (
        <VehicleListSkeleton count={3} />
        ) : isServerError && assignedVehicles.length === 0 ? (
        <ErrorState
            title="No se pudieron cargar los vehículos"
            message={failure}
            requestId={failureId}
            onRetry={retry}
        />
        ) : (
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-6">
            {paginacion.pageItems.map((vehicle) => (
            <VehicleCard
                key={vehicle.id}
                vehicle={vehicle}
                ownerName={vehicle.clientId ? `Cliente #${vehicle.clientId}` : undefined}
                detailPath={`/mechanic/vehiculos/${vehicle.id}`}
            />
            ))}
            {assignedVehicles.length === 0 && (
            <EmptyState
                icon={Car}
                title={
                    search.trim()
                        ? `No se encontraron vehículos para "${search}".`
                        : 'No tiene vehículos asignados por el momento.'
                }
                description={
                    search.trim()
                        ? 'Pruebe con otra patente, marca o modelo.'
                        : 'Los vehículos de las órdenes que se le asignen aparecerán aquí.'
                }
            />
            )}
        </div>
        )}

        <Pagination
            className="mt-6"
            page={paginacion.page}
            pageCount={paginacion.pageCount}
            onPageChange={paginacion.setPage}
            pageSize={paginacion.pageSize}
            onPageSizeChange={paginacion.setPageSize}
            rangeStart={paginacion.rangeStart}
            rangeEnd={paginacion.rangeEnd}
            total={paginacion.total}
            label="vehículos"
            ariaLabel="Paginación de vehículos"
            sizeLabel="Vehículos por página"
        />
    </div>
    );
}