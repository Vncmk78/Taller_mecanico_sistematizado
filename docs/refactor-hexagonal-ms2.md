# Arquitectura hexagonal de las órdenes de MS2

La rama local `codex/arquitectura-hexagonal` parte del commit `8ac42e031d8c3a009e2e89409b5e0910b9636a51`, verificado contra `main` en GitHub. El alcance de la implementación se concentra en las órdenes de MS2. El repositorio original, la rama `main` y el despliegue de Kubero se mantuvieron fuera de la intervención.

## Referencias y dependencias observadas

Se contrastaron `01-arquitectura.drawio`, `02-componentes-uml-v3.drawio`, `03-casos-de-uso-uml-v4.drawio`, `DER_taller_mecanico.drawio`, la sistematización final y la arquitectura del repositorio. [Arquitectura del repositorio](01-arquitectura.md). La solución conserva la API compartida por web y móvil, cuatro microservicios, una base por servicio y relaciones entre servicios resueltas por contrato HTTP.

| Área | Implementación revisada |
| --- | --- |
| Frontend | `src/domain` declara entidades y puertos. `src/infrastructure/api` implementa los accesos HTTP. Varios componentes y hooks de `src/presentation` importan adaptadores concretos, como `useOrderList`. |
| Gateway | El proxy decide por prefijo, aplica límites y reenvía `Authorization`. La validación efectiva del JWT está en los microservicios. El diagrama de arquitectura objetivo también la atribuye a la Gateway. |
| MS1 | La autenticación y las notificaciones usan modelos SQLAlchemy desde los servicios. Los proveedores y el trabajador de entregas gestionan las integraciones de correo y push. |
| MS2 | La máquina de estados dependía indirectamente de la configuración y SQLAlchemy. El servicio de órdenes mezclaba reglas, consultas, transacciones y coordinación con MS3. |
| MS3 | Hay repositorios y una unidad de trabajo. Presupuestos e inventario todavía importan modelos ORM y construyen consultas SQLAlchemy. |
| MS4 | Se distinguen persistencia de metadatos, almacenamiento S3 y clientes para MS2/MS3. El adaptador HTTP aún coordina partes de la validación y la infraestructura. |

El DER objetivo deriva el vehículo de la orden a partir de su ingreso. La implementación de `main` conserva `orden_trabajo.vehiculo_id` e `ingreso_id`. La rama respeta las columnas y migraciones vigentes para operar con las bases existentes.

## Flujos de órdenes implementados

| Caso de uso | Puerto de entrada | Puertos o adaptadores de salida |
| --- | --- | --- |
| Alta, incluido el alta incorporada a una nueva atención | `registrar_orden.crear_orden` y `registrar_orden_sin_confirmar` | `PersistenciaAltaOrden` y `RegistroOrdenSQL` |
| Listado, detalle e historial con visibilidad por rol | Funciones de `consultar_ordenes` | `ConsultasOrdenes` y `ConsultasOrdenesSQL` |
| Asignación y reasignación | `asignar_mecanico.verificar_y_asignar_mecanico` | `PersistenciaAsignacion`, `AsignacionesOrdenSQL` y `VerificadorMecanicos` hacia MS1 |
| Cambio directo de estado | `cambiar_estado.cambiar_estado` | `PersistenciaTransiciones` y `TransicionesOrdenSQL` |
| Envío inicial, decisión y disponibilidad de repuestos | Tres funciones de `confirmaciones_ms3` | `PersistenciaTransiciones` y verificadores HTTP de MS3 |
| Solicitud y confirmación de cancelación | Funciones de `cancelar_orden` | `PersistenciaCancelacion`, `CancelacionesOrdenSQL` y `VerificadorAprobacionInicial` hacia MS3 |
| Entrega y devolución física | Funciones de `salida_vehiculo` | `PersistenciaSalida` y `SalidasVehiculoSQL` |

Los módulos `application/ordenes` reciben datos Python y declaran los contratos que consumen. Usan reglas de `domain` y los catálogos e identidad puros de `shared`. Los routers FastAPI validan el formato de la petición y traducen respuestas y errores. `composicion_ordenes.py` enlaza la sesión y los verificadores inyectados con los casos de uso. Los adaptadores de persistencia manejan el ORM y el ciclo de la transacción. Los clientes HTTP existentes validan las respuestas de MS1 y MS3 y conservan la propagación de credenciales.

`routers/ordenes.py` pasa de 2.350 a 25 líneas y monta las rutas en el orden original. `services/ordenes.py` pasa de 1.311 a 42 líneas y conserva las importaciones utilizadas por otros componentes y pruebas. El arranque canónico de MS2 vive en `main.py`, con acceso diferido desde `services.ms2_taller.app`.

### Recorrido para la defensa

El mecánico asignado envía `PATCH /api/ordenes/{id}/estado` para finalizar el trabajo. La Gateway lo reenvía a MS2. El adaptador HTTP valida la petición y recibe la identidad autenticada. El caso de uso comprueba el rol, la asignación y la transición de **En reparación** a **Listo**. El adaptador de persistencia bloquea la fila y registra estado, historial y outbox en la misma transacción. El publicador existente envía el aviso a MS1. [Ruta HTTP](../backend/services/ms2_taller/adapters/http/ordenes/estado.py) · [Caso de uso](../backend/services/ms2_taller/application/ordenes/cambiar_estado.py) · [Adaptador SQL](../backend/services/ms2_taller/adapters/persistence/transiciones_orden.py).

## Verificación reproducible

Desde `backend/`, instalar `requirements-dev.txt` y ejecutar:

```bash
python -m pytest -q tests/test_arquitectura_ordenes_ms2.py
python scripts/ambiente_pruebas.py configurar
python scripts/ambiente_pruebas.py infra
SGTM_ENV_FILE=.env.pruebas python scripts/exportar_openapi.py --verificar
python scripts/verificar_backend.py
```

La prueba del núcleo importa los módulos de dominio y aplicación con `python -S`, sin cargar dependencias externas. Las otras pruebas usan dobles de los puertos para cubrir reutilización del ingreso, finalización por el mecánico, reintento de una decisión y visibilidad del historial. Los casos de fallo existentes siguen inyectando sus errores en la escritura del historial, en su ubicación actual.

Desde `frontend/`, las verificaciones equivalentes a CI son `npm ci`, `npm run lint`, `npm test` y `npm run build`.

En la versión final pasaron **3.160 pruebas de backend**, con PostgreSQL y MinIO reales en contenedores locales desechables. Pasaron las **1.334 pruebas de frontend**, el lint y la compilación.

El contrato congelado de la Gateway coincide con el archivo publicado. El OpenAPI de MS2 coincide íntegramente con el de `main` al comparar los JSON con claves ordenadas. Compilaron ambas imágenes Docker y se probó el arranque de MS2 con `SGTM_SERVICIO=ms2`, incluyendo `GET /health` y `GET /openapi.json`.

## Riesgos y alcance pendiente

- El tramo más delicado es la coordinación con MS3. Los verificadores siguen consultando el mismo hecho con el JWT original. Los reintentos conservan el resultado original del historial. La entrega, la devolución y el alta mantienen su orden de bloqueos sobre el vehículo y la orden.
- La configuración de cupos, las reglas de capacidad y la bitácora mantienen servicios acoplados a SQLAlchemy. Sus rutas quedaron separadas y el alta y la asignación consumen las operaciones existentes a través de sus adaptadores. La creación desde nueva atención reutiliza el caso de alta dentro de la transacción de la solicitud. El resto de vehículos, clientes y solicitudes de MS2 conserva su implementación previa.
- La reorganización interna de MS1, MS3, MS4 y la inyección de adaptadores en el frontend quedan pendientes. La Gateway conserva su función de proxy. Las diferencias mencionadas entre diagramas e implementación son anteriores a esta rama.
- Se conservaron `backend/_legacy_monolito_20260907/` y `presupuestos-service/`. El README los identifica como históricos y el Dockerfile y los flujos activos revisados no los usan como entrada. La conservación evita retirar referencias externas o material de entrega sin una revisión específica.
- El workflow de imágenes y Kubero publica desde `main`. Las pruebas locales comprueban el comportamiento de la rama con datos desechables. La rama queda disponible para revisión local antes de cualquier integración.
