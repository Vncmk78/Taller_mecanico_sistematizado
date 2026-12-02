# MS3 · Presupuestos, inventario y catálogo

Administra presupuestos versionados, decisiones, proveedores, repuestos y reservas en PostgreSQL de MS3. Coordina el resultado con MS2 y envía avisos hacia MS1.

- Rutas HTTP. [rutas_presupuestos.py](adapters/inbound/http/rutas_presupuestos.py). [rutas_inventario.py](adapters/inbound/http/rutas_inventario.py).
- Casos de uso en [application/use_cases](application/use_cases), puertos en [application/ports](application/ports) y reglas en [domain](domain).
- Modelos en [adapters/outbound/persistence/models](adapters/outbound/persistence/models), migraciones en [alembic](alembic) y entrada HTTP en [main.py](main.py).
- Consulta los flujos y pruebas en la [guía de defensa](../../../docs/GUIA_DEFENSA.md).

La [edición de borradores](application/use_cases/presupuestos/borradores.py), la [coordinación con MS2](application/use_cases/presupuestos/sincronizar_orden.py), las [reservas](application/use_cases/inventario/reservas.py) y la [disponibilidad de stock aprobado](application/use_cases/inventario/disponibilidad_repuestos.py) tienen entradas de aplicación. La reserva se confirma localmente antes de comunicar el cambio a MS2.
