import type { AuthPort } from '@/domain/ports/AuthPort';
import type { ConfiguracionTallerPort } from '@/domain/ports/ConfiguracionTallerPort';
import type { EvidenciaPort } from '@/domain/ports/EvidenciaPort';
import type { InventarioPort } from '@/domain/ports/InventarioPort';
import type { NotificationPort } from '@/domain/ports/NotificationPort';
import type { NuevaAtencionPort } from '@/domain/ports/NuevaAtencionPort';
import type { OrderPort } from '@/domain/ports/OrderPort';
import type { PerfilClientePort } from '@/domain/ports/PerfilClientePort';
import type { PresupuestoPort } from '@/domain/ports/PresupuestoPort';
import type { ProveedorPort } from '@/domain/ports/ProveedorPort';
import type { RepuestoPort } from '@/domain/ports/RepuestoPort';
import type { VehiclePort } from '@/domain/ports/VehiclePort';

export interface Servicios {
    authService: AuthPort;
    configuracionTallerService: ConfiguracionTallerPort;
    evidenciaService: EvidenciaPort;
    inventarioService: InventarioPort;
    notificationService: NotificationPort;
    nuevaAtencionService: NuevaAtencionPort;
    orderService: OrderPort;
    perfilClienteService: PerfilClientePort;
    presupuestoService: PresupuestoPort;
    proveedorService: ProveedorPort;
    repuestoService: RepuestoPort;
    vehicleService: VehiclePort;
}
