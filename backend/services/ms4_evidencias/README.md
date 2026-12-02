# MS4 · Evidencias multimedia

Registra metadatos en PostgreSQL de MS4 y carga archivos en MinIO. Comprueba el estado de la orden en MS2 y la asociación del presupuesto en MS3.

- Rutas HTTP. [rutas_evidencias.py](adapters/inbound/http/rutas_evidencias.py).
- Casos de uso en [application/use_cases](application/use_cases), puertos en [application/ports](application/ports) y reglas en [domain](domain).
- Modelos en [adapters/outbound/persistence/models](adapters/outbound/persistence/models), migraciones en [alembic](alembic) y entrada HTTP en [main.py](main.py).
- Consulta los flujos y pruebas en la [guía de defensa](../../../docs/GUIA_DEFENSA.md).
