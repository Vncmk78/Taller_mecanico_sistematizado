# Órdenes de MS2 en MartinH

El cambio se aplica sobre la revisión `4a2441c` de MartinH. Mantiene la API y
las migraciones propias de esa rama.

- El dominio contiene el catálogo, la máquina de estados y las reglas de
  observación de una orden.
- Los casos de uso de alta, consulta, asignación, cambio de estado, confirmación
  de presupuesto y repuestos, cancelación, entrega y devolución viven en
  `backend/services/ms2_taller/application/ordenes/`.
- Los adaptadores de FastAPI reciben la petición y traducen la respuesta. Los
  adaptadores SQLAlchemy de MS2 conservan los bloqueos, la auditoría, el historial
  y la outbox de esta rama. La composición está en `composicion_ordenes.py`.
- Los listados de órdenes, historial de una orden y solicitudes de cancelación
  conservan su formato y parámetros. El historial de un vehículo mantiene la
  paginación que ya ofrecía la rama.

Para la defensa, el recorrido de marcar una orden como **Listo** pasa por el
[adaptador HTTP](../backend/services/ms2_taller/adapters/http/ordenes/estado.py),
el [caso de uso](../backend/services/ms2_taller/application/ordenes/cambiar_estado.py)
y [la transacción de MS2](../backend/services/ms2_taller/adapters/persistence/transiciones_orden.py).
El caso de uso valida que el mecánico asignado pueda pasar la orden de
**En reparación** a **Listo**. La transacción confirma estado, historial y evento.

Desde `backend/`, `python -m pytest tests/test_arquitectura_ordenes_ms2.py`
prueba los puertos aislados y verifica que el núcleo carga sin dependencias
externas. `python scripts/verificar_backend.py` ejecuta la suite con las bases
y MinIO locales del ambiente de pruebas. Consultar
[el ciclo de la orden](../backend/docs/ciclo-completo-orden.md) y
[los contratos de la Gateway](../backend/docs/contratos-api-gateway.md)
para los detalles propios de MartinH.
