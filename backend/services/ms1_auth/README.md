# MS1 · Autenticación, usuarios y notificaciones

Emite JWT, administra cuentas y roles y recibe avisos de órdenes y presupuestos. Los datos de identidad y notificaciones viven en PostgreSQL de MS1. La entrega intenta usar los proveedores configurados.

- Rutas HTTP. [rutas_autenticacion.py](adapters/inbound/http/rutas_autenticacion.py). [rutas_notificaciones.py](adapters/inbound/http/rutas_notificaciones.py).
- Casos de uso en [application/use_cases](application/use_cases), puertos en [application/ports](application/ports) y reglas en [domain](domain).
- Modelos en [adapters/outbound/persistence/models](adapters/outbound/persistence/models), migraciones en [alembic](alembic) y entrada HTTP en [main.py](main.py).
- Consulta los flujos y pruebas en la [guía de defensa](../../../docs/GUIA_DEFENSA.md).

Los [roles existentes](application/use_cases/usuarios/administrar_roles.py) tienen su [adaptador SQL](adapters/outbound/persistence/usuarios_sql.py). La [bandeja](application/use_cases/notificaciones/bandeja.py) conserva el alcance del destinatario y el [worker](application/use_cases/notificaciones/procesar_entregas.py) reclama la entrega con lease.
