import { createContext, useContext } from 'react';
import type { Servicios } from '@/application/servicios';
import { authService } from './api/AuthService';
import { configuracionTallerService } from './api/ConfiguracionTallerService';
import { evidenciaService } from './api/EvidenciaService';
import { inventarioService } from './api/InventarioService';
import { notificationService } from './api/NotificationService';
import { nuevaAtencionService } from './api/NuevaAtencionService';
import { orderService } from './api/OrderService';
import { perfilClienteService } from './api/PerfilClienteService';
import { presupuestoService } from './api/PresupuestoService';
import { proveedorService } from './api/ProveedorService';
import { repuestoService } from './api/RepuestoService';
import { vehicleService } from './api/VehicleService';

const adaptadores: Servicios = {
    authService,
    configuracionTallerService,
    evidenciaService,
    inventarioService,
    notificationService,
    nuevaAtencionService,
    orderService,
    perfilClienteService,
    presupuestoService,
    proveedorService,
    repuestoService,
    vehicleService,
};

export const ContextoServicios = createContext<Servicios>(adaptadores);

export function useServicios(): Servicios {
    return useContext(ContextoServicios);
}
