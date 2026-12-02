# MS2 · Vehículos, órdenes y taller

Administra perfiles, vehículos, órdenes, historial, cupos y nuevas atenciones en PostgreSQL de MS2. Consulta usuarios en MS1 y verifica hechos de presupuestos en MS3.

- Rutas HTTP. [rutas_vehiculos.py](adapters/inbound/http/rutas_vehiculos.py). [rutas_ordenes.py](adapters/inbound/http/rutas_ordenes.py).
- Casos de uso en [application/use_cases](application/use_cases), puertos en [application/ports](application/ports) y reglas en [domain](domain).
- Modelos en [adapters/outbound/persistence/models](adapters/outbound/persistence/models), migraciones en [alembic](alembic) y entrada HTTP en [main.py](main.py).
- Consulta los flujos y pruebas en la [guía de defensa](../../../docs/GUIA_DEFENSA.md).
