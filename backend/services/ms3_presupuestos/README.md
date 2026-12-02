# MS3 · Presupuestos, inventario y catálogo

Administra presupuestos versionados, decisiones, proveedores, repuestos y reservas en PostgreSQL de MS3. Coordina el resultado con MS2 y envía avisos hacia MS1.

- Rutas HTTP. [rutas_presupuestos.py](adapters/inbound/http/rutas_presupuestos.py). [rutas_inventario.py](adapters/inbound/http/rutas_inventario.py).
- Casos de uso en [application/use_cases](application/use_cases), puertos en [application/ports](application/ports) y reglas en [domain](domain).
- Modelos en [adapters/outbound/persistence/models](adapters/outbound/persistence/models), migraciones en [alembic](alembic) y entrada HTTP en [main.py](main.py).
- Consulta los flujos y pruebas en la [guía de defensa](../../../docs/GUIA_DEFENSA.md).
