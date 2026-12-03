import { beforeEach, describe, expect, it, vi } from 'vitest';
import type { AuthResponse, User } from '@/domain/entities/User';
import { authService } from '@/infrastructure/api/AuthService';
import { getToken } from '@/infrastructure/config/tokenStorage';
import { useAuthStore } from '@/infrastructure/stores/useAuthStore';
import { useBudgetStore } from '@/infrastructure/stores/useBudgetStore';
import { useEvidenceStore } from '@/infrastructure/stores/useEvidenceStore';
import { useOrderBitacoraStore } from '@/infrastructure/stores/useOrderBitacoraStore';
import { useOrderHistoryStore } from '@/infrastructure/stores/useOrderHistoryStore';
import { useOrderStore } from '@/infrastructure/stores/useOrderStore';
import type { Order } from '@/domain/entities/Order';
import { useVehicleStore } from '@/infrastructure/stores/useVehicleStore';
import { tokenQueVenceEn, tokenVencido } from '@/test/jwt';

vi.mock('@/infrastructure/api/AuthService', () => ({
  authService: {
    login: vi.fn(),
    getProfile: vi.fn(),
  },
}));

const clientUser: User = {
  id: '2',
  email: 'cliente@taller.cl',
  full_name: 'Cliente Test',
  role: 'cliente',
  is_active: true,
};

const authResponse: AuthResponse = {
  access_token: 'token-cliente',
  token_type: 'bearer',
  user: clientUser,
};

beforeEach(() => {
  localStorage.clear();
  useAuthStore.setState({
    user: null,
    token: null,
    isAuthenticated: false,
    isLoading: false,
    isInitializing: false,
  });
  vi.clearAllMocks();
});

describe('useAuthStore: estado inicial', () => {
  it('con un token guardado arranca inicializando, sin usuario todavía', async () => {
    localStorage.setItem('token', 'token-guardado');
    vi.resetModules();
    const { useAuthStore: storeNuevo } = await import('@/infrastructure/stores/useAuthStore');

    expect(storeNuevo.getState()).toMatchObject({
      token: 'token-guardado',
      user: null,
      isAuthenticated: true,
      isInitializing: true,
    });
  });

  it('sin token no queda inicializando', async () => {
    vi.resetModules();
    const { useAuthStore: storeNuevo } = await import('@/infrastructure/stores/useAuthStore');

    expect(storeNuevo.getState()).toMatchObject({ token: null, isInitializing: false });
  });
});

describe('useAuthStore: flujo funcional de autenticación', () => {
  it('inicia sesión con éxito, guarda el token y autentica al usuario', async () => {
    vi.mocked(authService.login).mockResolvedValue(authResponse);

    const user = await useAuthStore
      .getState()
      .login('cliente@taller.cl', 'ClientePrueba123!');

    expect(user).toEqual(clientUser);
    expect(getToken()).toBe('token-cliente');
    expect(useAuthStore.getState().user).toEqual(clientUser);
    expect(useAuthStore.getState().token).toBe('token-cliente');
    expect(useAuthStore.getState().isAuthenticated).toBe(true);
    expect(useAuthStore.getState().isLoading).toBe(false);
  });

  it('con credenciales inválidas propaga el error y no deja sesión activa', async () => {
    vi.mocked(authService.login).mockRejectedValue(new Error('Credenciales incorrectas'));

    await expect(
      useAuthStore.getState().login('cliente@taller.cl', 'clave-incorrecta')
    ).rejects.toThrow('Credenciales incorrectas');

    expect(getToken()).toBeNull();
    expect(useAuthStore.getState().isAuthenticated).toBe(false);
    expect(useAuthStore.getState().isLoading).toBe(false);
  });

  it('restaura una sesión válida consultando el perfil', async () => {
    vi.mocked(authService.getProfile).mockResolvedValue(clientUser);
    localStorage.setItem('token', 'token-cliente');
    useAuthStore.setState({
      token: 'token-cliente',
      isAuthenticated: false,
      isInitializing: true,
    });

    await useAuthStore.getState().restoreSession();

    expect(useAuthStore.getState().user).toEqual(clientUser);
    expect(useAuthStore.getState().isAuthenticated).toBe(true);
    expect(useAuthStore.getState().isInitializing).toBe(false);
  });

  it('descarta la sesión cuando el perfil responde con token inválido o expirado', async () => {
    vi.mocked(authService.getProfile).mockRejectedValue(
      new Error('Token inválido o expirado')
    );
    localStorage.setItem('token', 'token-expirado');
    useAuthStore.setState({
      token: 'token-expirado',
      isAuthenticated: false,
      isInitializing: true,
    });

    await useAuthStore.getState().restoreSession();

    expect(getToken()).toBeNull();
    expect(useAuthStore.getState().user).toBeNull();
    expect(useAuthStore.getState().token).toBeNull();
    expect(useAuthStore.getState().isAuthenticated).toBe(false);
    expect(useAuthStore.getState().isInitializing).toBe(false);
  });

  it('sin token no consulta el perfil y finaliza la inicialización', async () => {
    await useAuthStore.getState().restoreSession();

    expect(authService.getProfile).not.toHaveBeenCalled();
    expect(useAuthStore.getState().isAuthenticated).toBe(false);
    expect(useAuthStore.getState().isInitializing).toBe(false);
  });

  it('con un JWT vigente consulta el perfil para restaurar la sesión', async () => {
    vi.mocked(authService.getProfile).mockResolvedValue(clientUser);
    const token = tokenQueVenceEn(10 * 60_000);
    localStorage.setItem('token', token);
    useAuthStore.setState({
      token,
      isAuthenticated: true,
      isInitializing: true,
    });

    await useAuthStore.getState().restoreSession();

    expect(authService.getProfile).toHaveBeenCalledTimes(1);
    expect(useAuthStore.getState().user).toEqual(clientUser);
    expect(useAuthStore.getState().isAuthenticated).toBe(true);
  });

  it('con un JWT ya vencido no consulta el perfil y limpia la sesión', async () => {
    const token = tokenVencido();
    localStorage.setItem('token', token);
    useAuthStore.setState({
      token,
      isAuthenticated: true,
      isInitializing: true,
    });

    await useAuthStore.getState().restoreSession();

    // No se gasta una petición en /auth/me: el exp ya dice que no sirve.
    expect(authService.getProfile).not.toHaveBeenCalled();
    expect(getToken()).toBeNull();
    expect(useAuthStore.getState().token).toBeNull();
    expect(useAuthStore.getState().user).toBeNull();
    expect(useAuthStore.getState().isAuthenticated).toBe(false);
    expect(useAuthStore.getState().isInitializing).toBe(false);
  });

  it('cerrar sesión elimina el token y la sesión', () => {
    localStorage.setItem('token', 'token-cliente');
    useAuthStore.setState({
      user: clientUser,
      token: 'token-cliente',
      isAuthenticated: true,
    });

    useAuthStore.getState().logout();

    expect(getToken()).toBeNull();
    expect(useAuthStore.getState().user).toBeNull();
    expect(useAuthStore.getState().token).toBeNull();
    expect(useAuthStore.getState().isAuthenticated).toBe(false);
  });

  it('clearSession limpia la sesión para un token expirado', () => {
    localStorage.setItem('token', 'token-expirado');
    useAuthStore.setState({
      user: clientUser,
      token: 'token-expirado',
      isAuthenticated: true,
    });

    useAuthStore.getState().clearSession();

    expect(getToken()).toBeNull();
    expect(useAuthStore.getState().user).toBeNull();
    expect(useAuthStore.getState().isAuthenticated).toBe(false);
  });

  // Todas las cachés de dominio son compartidas entre portales y viven en
  // memoria, así que sin esta purga el siguiente usuario en el mismo navegador
  // heredaría datos privados del anterior.
  describe('purga de las cachés compartidas', () => {
    beforeEach(() => {
      useBudgetStore.setState({
        presupuestos: [
          {
            id: 'p1',
            orderId: '1',
            creadoEn: '2026-09-01T10:00:00',
            cantidadVersiones: 1,
            ultimaVersion: 1,
            estadoUltimaVersion: 'enviada',
            totalUltimaVersion: 100,
            versionVigente: null,
            versiones: [],
          },
        ],
        status: 'success',
      });
      useEvidenceStore.setState({
        evidencias: [
          {
            id: 'e1',
            orderId: '1',
            presupuestoId: null,
            contexto: 'diagnostico',
            tipoArchivo: 'foto',
            visibleCliente: true,
            estado: 'confirmada',
            nombreOriginal: 'foto.jpg',
            contentType: 'image/jpeg',
            tamanoBytes: 100,
            creadaEn: '2026-09-01T10:00:00',
          },
        ],
        status: 'success',
      });
      useOrderBitacoraStore.setState({
        entries: [
          {
            id: 'b1',
            ordenId: '1',
            autorUsuarioId: '1',
            tipo: 'observacion',
            descripcion: 'Revisión previa',
            creadoEn: '2026-09-01T10:00:00',
            repuestos: [],
          },
        ],
        status: 'success',
      });
      useOrderHistoryStore.setState({
        entries: [
          {
            id: 'h1',
            ordenId: '1',
            estadoAnteriorCodigo: null,
            estadoNuevoCodigo: 1,
            actorUsuarioId: null,
            origen: 'sistema',
            fecha: '2026-09-01T10:00:00',
            observacion: 'ingreso',
          },
        ],
        status: 'success',
      });
      useOrderStore.setState({
        orders: [
          {
            id: '1',
            vehicleId: '1',
            ingresoId: 1,
            estadoCodigo: 5,
            mecanicoActualId: '1',
            creadoPorId: '1',
            creadoEn: '2026-09-01T10:00:00',
            actualizadoEn: '2026-09-05T16:30:00',
          },
        ],
        status: 'success',
      });
      useVehicleStore.setState({
        vehicles: [
          { id: '1', patent: 'ABCD-12', brand: 'Ford', model: 'Fiesta', year: 2018, mileage: 1, clientId: 'c1' },
        ],
        status: 'success',
        error: 'error previo',
        isOffline: true,
        requestId: 'req-1',
      });
    });

    function expectCachesVacias() {
      expect(useOrderStore.getState().orders).toEqual([]);
      expect(useVehicleStore.getState().vehicles).toEqual([]);
      expect(useBudgetStore.getState().presupuestos).toEqual([]);
      expect(useEvidenceStore.getState().evidencias).toEqual([]);
      expect(useOrderBitacoraStore.getState().entries).toEqual([]);
      expect(useOrderHistoryStore.getState().entries).toEqual([]);
    }

    it('logout vacía todas las cachés de dominio', () => {
      useAuthStore.getState().logout();

      expectCachesVacias();
    });

    it('logout descarta lecturas de órdenes e historial de la sesión anterior', async () => {
      const store = useOrderStore.getState();
      const orden = store.orders[0];
      let resolveList!: (orders: Order[]) => void;
      let resolveDetail!: (order: Order) => void;
      let resolveHistory!: (entries: []) => void;
      const list = store.fetchOrders('cliente-2', () => new Promise((done) => { resolveList = done; }));
      const detail = store.fetchOrderById(orden.id, () => new Promise((done) => { resolveDetail = done; }));
      const history = useOrderHistoryStore.getState().fetchOrderHistory(
        orden.id, () => new Promise((done) => { resolveHistory = done; })
      );
      await Promise.resolve();

      useAuthStore.getState().logout();
      await useOrderStore.getState().fetchOrders('cliente-3', async () => []);
      resolveList([orden]);
      resolveDetail(orden);
      resolveHistory([]);
      await Promise.all([list, detail, history]);

      expect(useOrderStore.getState().orders).toEqual([]);
      expect(Object.keys(useOrderStore.getState().lists)).toEqual(['cliente-3']);
      expect(useOrderHistoryStore.getState().status).toBe('idle');
    });

    it('clearSession también vacía las cachés compartidas', () => {
      useAuthStore.getState().clearSession();

      expectCachesVacias();
    });

    it('la purga devuelve los estados de carga a su valor inicial', () => {
      useAuthStore.getState().logout();

      for (const store of [
        useOrderStore,
        useVehicleStore,
        useBudgetStore,
        useEvidenceStore,
        useOrderBitacoraStore,
        useOrderHistoryStore,
      ]) {
        const estado = store.getState();
        expect(estado.status).toBe('idle');
        expect(estado.error).toBeNull();
        expect(estado.isOffline).toBe(false);
        expect(estado.requestId).toBeNull();
      }
    });
  });
});