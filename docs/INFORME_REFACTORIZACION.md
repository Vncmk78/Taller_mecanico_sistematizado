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

- **MS1.** El alta, el inicio de sesión, los roles, los avisos y la administración de dispositivos tienen entradas de aplicación. La selección y el reintento de canales usan puertos propios. La bandeja aplica el alcance del destinatario y registra la lectura idempotente. La bienvenida se guarda en la transacción del alta. El worker de MS1 conserva el lease, llama al proveedor entre transacciones y actualiza solo con la concesión vigente.
- **MS2.** Se conservaron los casos de uso de órdenes y sus puertos específicos. Se separaron perfil, alcance de vehículos, bitácora, límites y validaciones de capacidad y cupos. Los casos de nueva atención coordinan solicitud, revisión y generación. Los adaptadores conservan el bloqueo de vehículo, orden y solicitud, el outbox y la auditoría del cupo rechazado. La publicación de eventos separa la reclamación SQL, el envío HTTP y el reintento.
- **MS3.** Se separaron los borradores, la selección de versiones visibles y el cálculo de totales, la consulta de una decisión histórica, el envío y la decisión coordinados con MS2, los movimientos, las reservas, el catálogo el umbral general y la lectura de trazabilidad. El caso de decisión invoca los puertos de evaluación y reserva en la misma transacción. El publicador de avisos conserva el lease y la confirmación condicionada al intento vigente. La confirmación de disponibilidad conserva la reserva local ante una respuesta remota incierta y compensa mediante movimientos ante un rechazo definitivo. Los adaptadores mantienen el orden de bloqueo y la aplicación remota sigue al commit local.
- **MS4.** La validación de referencias precede a la transferencia. La recepción compensa la subida si falla el registro. Consulta y descarga aplican el alcance de la orden y la visibilidad en aplicación. La conciliación distingue objetos ajenos, recientes, huérfanos y filas sin objeto mediante sus puertos de PostgreSQL y MinIO.
- **Frontend.** La composición mantiene doce puertos. Los casos de uso resuelven el alcance de órdenes por portal, cargan versiones de presupuestos, revalidan orden, historial y stock y comparan el historial ante una respuesta incierta al registrar un ingreso. Se conserva la corrección del formulario de repuestos y el formulario de proveedores inicializa sus campos al abrir. El editor guarda y envía por el puerto de presupuestos. La aprobación verifica que la versión siga vigente y distingue una decisión registrada cuya aplicación remota sigue pendiente.
- **Gateway e infraestructura.** Las rutas públicas, los cuatro historiales de Alembic y los puntos de entrada de las imágenes mantienen la compatibilidad con la base.

## Verificación

| Control | Resultado observado |
| --- | --- |
| Arquitectura | La prueba revisa los imports de cada módulo de aplicación y dominio, ejecuta el núcleo con Python sin paquetes de terceros y comprueba que las fachadas históricas deleguen las operaciones SQL. Incluye los subpaquetes sin `__init__.py` y el dominio compartido. |
| Backend | La primera entrega aprobó 3.164 pruebas. La suite local de la continuación aprobó 3.184 pruebas con PostgreSQL y MinIO reales antes de la comprobación final del commit publicado en GitHub Actions. La suite registra una advertencia de deprecación de Starlette/TestClient. |
| Contratos | Los JSON estructurales de Gateway y MS1–MS4 coinciden con la línea base. La verificación del contrato congelado de Gateway 3.1.0 pasa. |
| Frontend | 1.348 pruebas aprobadas en la continuación, lint limpio y build correcto. Vite mantiene la advertencia de tamaño del bundle que ya aparecía en la línea base. |
| Docker | Ambas imágenes compilaron. Gateway, MS1 a MS4 y web arrancaron en contenedores. Las sondas, OpenAPI, PostgreSQL, MinIO y el paso de `/api/health` por Nginx respondieron correctamente. |
| Alembic | Las cuatro cadenas completaron `upgrade head`, `downgrade base` y otro `upgrade head` en bases desechables. MS3 conserva los tres índices trigram que el propio diagnóstico clasifica como drift aceptado. |
| Recorridos | 61 de 61 pasos del script E2E pasaron contra las imágenes y PostgreSQL/MinIO reales, con Cliente, Mecánico y Administrador. Incluyen acceso, configuración, orden completa, presupuesto rechazado, cancelación y verificaciones de permisos. El recorrido de inventario en Chromium aprobó sus 11 comprobaciones. Busca el proveedor y el repuesto por el nombre de la ejecución para que las filas de recorridos anteriores no afecten la prueba. |

## Git, CI e infraestructura de producción

La línea de trabajo comprende `7c2e016..MartinH`. La última publicación se limita a `MartinH` y deja producción en `main` sobre `7c2e016`. La verificación de la rama puede consultarse en [GitHub Actions](https://github.com/Vncmk78/Taller_mecanico_sistematizado/actions/workflows/verificacion.yml?query=branch%3AMartinH). Los builds verificados son locales con tags `taller-hex-backend:final` y `taller-hex-frontend:final`. La publicación de imágenes de producción y la verificación del tag efectivo de Kubero corresponden a la integración futura en `main`.

El recorrido en navegador detectó que una respuesta tardía del catálogo de proveedores podía reiniciar el formulario de repuestos. Se separó la selección inicial del reinicio del formulario, se agregó una prueba de regresión y se repitió el recorrido contra la imagen web reconstruida. En esta continuación se detectó que el formulario de proveedores también podía limpiar el nombre al abrir. Se inicializa al montar el formulario y conserva los cambios mientras se edita el mismo proveedor.

## Punto de continuación

La separación arquitectónica sigue abierta. La prueba de imports cubre los cuatro núcleos y el dominio compartido. Las pruebas de las fachadas históricas detectan operaciones SQL directas. Quedan estos puntos antes de integrar en `main`:

1. **MS3.** Desacoplar las lecturas `pendientes_de_orden`, `estado_stock` y `alertas` de los modelos ORM y las proyecciones HTTP. Estas fachadas aún coordinan lectores concretos con el cálculo de la vista. Conservar el orden de las consultas y los límites de lecturas cubiertos por las pruebas de rendimiento. [Disponibilidad](../backend/services/ms3_presupuestos/services/disponibilidad.py) · [Inventario](../backend/services/ms3_presupuestos/services/inventario.py).
2. **Estructura.** Conciliar los nombres funcionales de los casos y puertos con la estructura detallada del prompt base. La operación de borradores vive en `borradores.py`, la aprobación y el rechazo comparten `decidir.py`, y los adaptadores del catálogo comparten `catalogo_sql.py`. Verificar la correspondencia completa de nombres y entidades antes de dar por cerrado el alcance. [Mapa de refactorización](MAPA_REFACTORIZACION.md).
3. Revisar los cambios que lleguen a `main`, repetir las verificaciones del candidato que cierre estos puntos y comprobar GitHub Actions en `MartinH`. Tras la integración, verificar el mismo tag SHA en Gateway, MS1, MS2, MS3, MS4 y web, y comprobar las sondas, las cuatro bases y MinIO en Kubero.

El contrato base de evidencias abarca carga, consulta y descarga. La eliminación lógica del modelo de MS4 sigue sin endpoint DELETE público, y la conciliación mantiene la simulación como comportamiento predeterminado.
