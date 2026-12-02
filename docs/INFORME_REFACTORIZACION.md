# Informe de avance de la refactorización hexagonal

## Base y estructura

La implementación parte de `7c2e016`. `origin/MartinH` era ancestro de ese commit y se incorporó el historial por avance rápido. La línea base de ese código aprobó 3.159 pruebas de backend y 1.341 de frontend. Se conservaron los cinco documentos OpenAPI antes de cambiar el código y se construyeron las dos imágenes Docker de referencia.

| Área | Estructura anterior | Estructura en MartinH |
| --- | --- | --- |
| MS1 a MS4 | `routers`, `models`, `schemas` y configuración en la raíz de cada servicio. MS2 tenía ya un núcleo de órdenes. | Adaptadores HTTP y esquemas en `adapters/inbound/http`, persistencia en `adapters/outbound/persistence`, conexiones técnicas en `infrastructure` y casos de uso con contratos en `application`. |
| Gateway | Cliente HTTP, catálogo de rutas y OpenAPI a nivel raíz. | `proxy` agrupa el catálogo y HTTPX. `documentation` agrupa OpenAPI. `routers` y `contratos` mantienen su función. |
| Frontend | Entidades y puertos en `domain`, con importaciones directas a los adaptadores HTTP desde pantallas y hooks. | Los componentes obtienen los puertos desde la composición y el listado de órdenes tiene un caso de uso comprobado con dobles. |
| Compartido | Identidad y catálogo en el mismo nivel que autenticación, OpenAPI y correlación. | `shared/domain` agrupa identidad y estados. MS3 lee el catálogo oficial para las reglas de presupuesto. |

[Correspondencia de archivos](MAPA_REFACTORIZACION.md) · [Guía de defensa](GUIA_DEFENSA.md).

## Cambios por componente

- **MS1.** Se separaron el alta pública, la decisión de inicio de sesión, la recepción idempotente de eventos y el procesamiento de entregas. El registro preserva la bienvenida dentro de la transacción. El worker conserva el reclamo con lease, la llamada al proveedor entre transacciones y la actualización condicionada a la concesión vigente.
- **MS2.** Se ubicaron los casos de órdenes existentes bajo `application/use_cases/ordenes` y se conservaron sus puertos específicos. El alta de vehículos y la revisión de nuevas atenciones ya ejecutan casos de uso separados. Las reglas de cupo, capacidad y revisión operan sobre datos de dominio. Las consultas de vehículos y destinatarios se resolvieron en persistencia.
- **MS3.** Se separaron la decisión de una versión, el envío y la consulta de disponibilidad. La persistencia conserva el bloqueo de presupuesto y el orden de los bloqueos de stock. Se extraen las reglas de stock para ingresos, ajustes, compromisos, consumos y liberaciones. La transición remota sigue siendo posterior al commit.
- **MS4.** Las reglas de acceso y asociación, formatos, huella y clave de objeto quedan separadas de HTTP y SQL. El alta coordina los puertos de escritura de metadatos y almacenamiento, con compensación al fallar. Las consultas de metadatos viven en el adaptador SQL.
- **Frontend.** Se conectaron los doce puertos con sus adaptadores desde la composición. Se mantuvo el alcance del portal Cliente en cuentas multirrol y se probó que un error de perfil no muestre órdenes ajenas.
- **Gateway e infraestructura.** Se ajustaron las cargas dinámicas del migrador, los imports de Alembic y las referencias de pruebas. Los cuatro historiales de revisiones están intactos. Los Dockerfiles, las imágenes publicadas por CI y los scripts de Kubero conservan sus puntos de entrada y configuración actual.

## Verificación

| Control | Resultado observado |
| --- | --- |
| Arquitectura | La prueba de los cuatro servicios revisa los imports de cada módulo de aplicación y dominio y ejecuta los imports con Python sin paquetes de terceros. Incluye los subpaquetes sin `__init__.py` y el dominio compartido. |
| Backend | 3.164 pruebas aprobadas con PostgreSQL y MinIO reales. La suite registra una advertencia de deprecación de Starlette/TestClient. |
| Contratos | Los JSON estructurales de Gateway y MS1–MS4 coinciden con la línea base. La verificación del contrato congelado de Gateway 3.1.0 pasa. |
| Frontend | 1.345 pruebas aprobadas, lint limpio y build correcto. Vite mantiene la advertencia de tamaño del bundle que ya aparecía en la línea base. |
| Docker | Ambas imágenes compilaron. Gateway, MS1 a MS4 y web arrancaron en contenedores. Las sondas, OpenAPI, PostgreSQL, MinIO y el paso de `/api/health` por Nginx respondieron correctamente. |
| Alembic | Las cuatro cadenas completaron `upgrade head`, `downgrade base` y otro `upgrade head` en bases desechables. MS3 conserva los tres índices trigram que el propio diagnóstico clasifica como drift aceptado. |
| Recorridos | 61 de 61 pasos del script E2E pasaron contra las imágenes y PostgreSQL/MinIO reales, con Cliente, Mecánico y Administrador. Incluyen acceso, configuración, orden completa, presupuesto rechazado, cancelación y verificaciones de permisos. El recorrido de inventario en Chromium aprobó sus 11 comprobaciones. |

## Git, CI e infraestructura de producción

El contenido publicado comprende los cambios de `7c2e016..MartinH`. `main` se mantiene en `7c2e016` al momento de publicar este avance. La verificación de la rama puede consultarse en [GitHub Actions](https://github.com/Vncmk78/Taller_mecanico_sistematizado/actions/workflows/verificacion.yml?query=branch%3AMartinH). Los builds verificados son locales con tags `taller-hex-backend:final` y `taller-hex-frontend:final`. La publicación de imágenes de producción y la verificación del tag efectivo de Kubero corresponden a la integración futura en `main`.

El recorrido en navegador detectó que una respuesta tardía del catálogo de proveedores podía reiniciar el formulario de repuestos. Se separó la selección inicial del reinicio del formulario, se agregó una prueba de regresión y se repitió el recorrido contra la imagen web reconstruida.

## Punto de continuación

La refactorización sigue abierta. Las pruebas de límites protegen los módulos que ya conforman el núcleo, y queda lógica de aplicación acoplada a SQLAlchemy y a esquemas HTTP fuera de esos paquetes. La siguiente etapa debe empezar por los flujos de mayor riesgo que siguen allí:

1. **MS3.** Extraer del adaptador HTTP la coordinación de envío y decisión con MS2. Llevar creación y edición de versiones, reservas, inventario y catálogo a casos de uso tipados con sus puertos transaccionales. Partir de [rutas_presupuestos](../backend/services/ms3_presupuestos/adapters/inbound/http/rutas_presupuestos.py), [presupuestos](../backend/services/ms3_presupuestos/services/presupuestos.py) y [reservas](../backend/services/ms3_presupuestos/services/reservas.py).
2. **MS2.** Separar la lógica pendiente de clientes, bitácora, configuración de capacidad y generación de orden para nueva atención. Preservar los bloqueos, el outbox y la auditoría del cupo rechazado. Partir de [clientes](../backend/services/ms2_taller/services/clientes.py), [nuevas_atenciones](../backend/services/ms2_taller/services/nuevas_atenciones.py) y [bitácora](../backend/services/ms2_taller/services/bitacora.py).
3. **MS1 y MS4.** Completar los casos de administración de roles, bandeja de notificaciones y consultas de evidencias. Separar el proceso de conciliación de objetos huérfanos. Partir de [autenticación](../backend/services/ms1_auth/services/autenticacion.py), [notificaciones](../backend/services/ms1_auth/services/notificaciones.py) y [huérfanos](../backend/services/ms4_evidencias/services/huerfanos.py).
4. **Frontend.** Extraer a aplicación las coordinaciones con reglas propias que aún viven en pantallas o stores, preservando la navegación, revalidación, manejo de resultados inciertos y permisos.
5. Volver a ejecutar las pruebas de arquitectura, las dos suites, los recorridos reales, las comparaciones OpenAPI, las migraciones y ambos builds. Revisar CI e integrar solo después de cumplir los requisitos pendientes. Verificar en Kubero el tag aplicado a las seis apps después de la integración.

El inventario de OpenAPI de MS4 incluye carga, consulta y descarga. La eliminación lógica aparece en el modelo de persistencia, sin un endpoint DELETE público en los contratos base. Se conservó ese alcance. La guía de defensa identifica dónde siguen viviendo los flujos que aún no tienen un caso de uso separado.
