import { setToken } from '@/infrastructure/config/tokenStorage';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import type { Order } from '@/domain/entities/Order';
import { orderService } from '@/infrastructure/api/OrderService';
import { seedOrderList } from '@/test/seedOrderList';
import { orderListScope } from '@/presentation/hooks/useOrderList';
import { useAuthStore } from '@/infrastructure/stores/useAuthStore';
import { useOrderStore } from '@/infrastructure/stores/useOrderStore';
import { AdminOrdersPage } from './AdminOrdersPage';

vi.mock('@/infrastructure/api/OrderService', () => ({
    orderService: {
        getOrders: vi.fn(),
        getOrderById: vi.fn(),
        getOrderHistory: vi.fn(),
    },
}));

function orden(id: string, estadoCodigo: number, patente: string, actualizadoEn: string): Order {
    return {
        id,
        vehicleId: '1',
        ingresoId: Number(id),
        estadoCodigo,
        mecanicoActualId: 'm1',
        creadoPorId: 'u1',
        creadoEn: '2026-09-01T10:00:00',
        actualizadoEn,
        patente,
        vehiculo: `Vehículo ${id}`,
    };
}

const ord1 = orden('1', 5, 'ABCD-12', '2026-09-05T16:30:00');
const ord2 = orden('2', 1, 'EFGH-34', '2026-09-04T12:00:00');
const ord3 = orden('3', 5, 'IJKL-56', '2026-09-03T10:00:00');

const ocho = Array.from({ length: 8 }, (_, i) =>
    orden(
        String(i + 1),
        i % 2 === 0 ? 5 : 1,
        `PT-${i}`,
        `2026-09-${String(i + 1).padStart(2, '0')}T12:00:00`
    )
);

// Error de red simulado: es un error Axios pero sin respuesta HTTP del servidor.
const axiosNetworkError = { isAxiosError: true };
// Error del servidor: llegó respuesta con status 500, así que no es "sin conexión".
const axiosServerError = { isAxiosError: true, response: { status: 500, data: {} } };

function renderPage() {
    return render(
        <MemoryRouter>
            <AdminOrdersPage />
        </MemoryRouter>
    );
}

describe('AdminOrdersPage: listado de órdenes (filtros, paginación, offline)', () => {
    beforeEach(() => {
        useOrderStore.getState().reset();
        vi.clearAllMocks();
    });

    it('carga y muestra las órdenes con su estado', async () => {
        vi.mocked(orderService.getOrders).mockResolvedValue([ord1, ord2]);

        renderPage();

        expect(await screen.findByText('Gestión de Órdenes')).toBeInTheDocument();
        expect(await screen.findByText('Orden n° 1')).toBeInTheDocument();
        expect(screen.getByText('Orden n° 2')).toBeInTheDocument();
        expect(screen.getByText('ABCD-12')).toBeInTheDocument();
        expect(screen.getByTitle('En reparación')).toBeInTheDocument();
        expect(screen.getByTitle('Recibido')).toBeInTheDocument();
    });

    it('una revalidación automática conserva búsqueda y página', async () => {
        vi.useFakeTimers();
        const visibility = vi.spyOn(document, 'visibilityState', 'get').mockReturnValue('visible');
        setToken('t');
        useAuthStore.setState({
            user: { id: 'a1', role: 'administrador', email: 'a@example.test', full_name: 'Admin', is_active: true },
            isAuthenticated: true,
            token: 't',
        });
        const nuevas = ocho.map((item) => item.id === '2' ? { ...item, estadoCodigo: 6 } : item);
        vi.mocked(orderService.getOrders).mockResolvedValueOnce(ocho).mockResolvedValue(nuevas);
        const page = renderPage();
        try {
            await act(async () => {});
            const search = screen.getByLabelText('Buscar órdenes');
            fireEvent.change(search, { target: { value: 'PT-' } });
            fireEvent.click(screen.getByRole('button', { name: 'Siguiente' }));
            expect(screen.getByText('Orden n° 2')).toBeInTheDocument();
            expect(screen.queryByText('Orden n° 8')).not.toBeInTheDocument();

            await act(() => vi.advanceTimersByTimeAsync(30_000));

            expect(screen.getByLabelText('Buscar órdenes')).toBe(search);
            expect(search).toHaveValue('PT-');
            expect(screen.getByText('Orden n° 2')).toBeInTheDocument();
            expect(screen.queryByText('Orden n° 8')).not.toBeInTheDocument();
            expect(screen.getByTitle('Listo')).toBeInTheDocument();
            expect(orderService.getOrders).toHaveBeenCalledTimes(2);
        } finally {
            page.unmount();
            useAuthStore.getState().logout();
            visibility.mockRestore();
            vi.useRealTimers();
        }
    });

    it('filtra por búsqueda y muestra el mensaje vacío', async () => {
        vi.mocked(orderService.getOrders).mockResolvedValue([ord1, ord2, ord3]);

        renderPage();
        await screen.findByText('Orden n° 3');

        fireEvent.change(screen.getByLabelText('Buscar órdenes'), { target: { value: 'EFGH' } });

        await waitFor(() => {
            expect(screen.queryByText('Orden n° 1')).not.toBeInTheDocument();
        });
        expect(screen.getByText('Orden n° 2')).toBeInTheDocument();

        fireEvent.change(screen.getByLabelText('Buscar órdenes'), { target: { value: 'zzz' } });

        expect(
            await screen.findByText('No se encontraron órdenes para "zzz".')
        ).toBeInTheDocument();
    });

    it('filtra por estado y muestra el mensaje vacío por estado', async () => {
        vi.mocked(orderService.getOrders).mockResolvedValue([ord1, ord2, ord3]);

        renderPage();
        await screen.findByText('Orden n° 3');

        fireEvent.change(screen.getByLabelText('Filtrar por estado'), { target: { value: '1' } });

        expect(screen.queryByText('Orden n° 1')).not.toBeInTheDocument();
        expect(screen.getByText('Orden n° 2')).toBeInTheDocument();

        fireEvent.change(screen.getByLabelText('Filtrar por estado'), { target: { value: '6' } });

        expect(
            await screen.findByText('No hay órdenes en el estado "Listo".')
        ).toBeInTheDocument();
    });

    it('pagina cuando el total supera el tamaño de página', async () => {
        vi.mocked(orderService.getOrders).mockResolvedValue(ocho);

        renderPage();
        // Más reciente primero: la primera página muestra las ids 8..3.
        await screen.findByText('Orden n° 8');
        expect(screen.getByText('Mostrando 1–6 de 8 órdenes')).toBeInTheDocument();
        expect(screen.queryByText('Orden n° 1')).not.toBeInTheDocument();

        fireEvent.click(screen.getByRole('button', { name: 'Siguiente' }));

        expect(await screen.findByText('Orden n° 1')).toBeInTheDocument();
    });

    it('muestra el skeleton mientras carga', () => {
        vi.mocked(orderService.getOrders).mockImplementation(() => new Promise<Order[]>(() => {}));

        const { container } = renderPage();

        expect(container.querySelector('.animate-pulse')).not.toBeNull();
    });

    it('queda offline con banner y conserva la caché', async () => {
        seedOrderList(orderListScope(null, 'administrador'), [ord1]);
        vi.mocked(orderService.getOrders).mockRejectedValue(axiosNetworkError);

        renderPage();

        expect(
            await screen.findByText(/No se pudo conectar con el servidor/)
        ).toBeInTheDocument();
        expect(screen.getByText('Orden n° 1')).toBeInTheDocument();
        expect(screen.getByRole('button', { name: 'Reintentar' })).toBeInTheDocument();
    });

    it('un error del servidor sin caché muestra el estado de error, no el banner offline', async () => {
        vi.mocked(orderService.getOrders).mockRejectedValue(axiosServerError);

        renderPage();

        expect(await screen.findByText('No se pudieron cargar las órdenes')).toBeInTheDocument();
        expect(screen.getByText('El servidor tuvo un problema. Intente más tarde.')).toBeInTheDocument();
        expect(screen.queryByText(/No se pudo conectar con el servidor/)).not.toBeInTheDocument();
    });

    it('reintenta la carga desde el estado de error', async () => {
        vi.mocked(orderService.getOrders).mockRejectedValue(axiosServerError);

        renderPage();

        const reintentar = await screen.findByRole('button', { name: 'Reintentar' });
        vi.mocked(orderService.getOrders).mockResolvedValue([ord1]);
        fireEvent.click(reintentar);

        expect(await screen.findByText('Orden n° 1')).toBeInTheDocument();
    });

    it('con error del servidor y caché previa avisa pero conserva las órdenes', async () => {
        seedOrderList(orderListScope(null, 'administrador'), [ord1]);
        vi.mocked(orderService.getOrders).mockRejectedValue(axiosServerError);

        renderPage();

        expect(await screen.findByText('Orden n° 1')).toBeInTheDocument();
        expect(screen.getByRole('alert')).toHaveTextContent('El servidor tuvo un problema.');
    });
});