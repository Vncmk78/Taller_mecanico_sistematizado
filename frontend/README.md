# Frontend — Sistema de Gestión de Talleres Mecánicos

Aplicación web del proyecto "Taller de Integración II" (UCT), desarrollada por
**Gustavo** en la rama `Gustavo`.

React 19 + Vite + TypeScript, con **Tailwind CSS v4** (tema dark glassmorphism)
y arquitectura hexagonal.

## ¿Qué se ha hecho?

### Tarea 1 — Estructura del proyecto React
- Proyecto React + Vite + TypeScript creado desde cero en `frontend/`.
- Organización por **arquitectura hexagonal**:
  - `src/domain/` → entidades (`User`, `Vehicle`, `Order`) y puertos (`AuthPort`).
  - `src/application/` → casos de uso (en preparación).
  - `src/infrastructure/` → cliente HTTP (`apiClient` con Axios e
    interceptores de JWT), estado global de autenticación (`Zustand`).
  - `src/presentation/` → componentes UI, layouts, páginas y rutas.
- Sistema de rutas con React Router (`/`, `/login`, `/admin/*`, `/client`,
  `/mechanic`).
- Tema Tailwind v4 con colores y estilos basados en los prototipos del diseño.

### Tarea 2 — Interfaz de inicio de sesión
- Vista de login con formulario validado con **React Hook Form + Zod**.
- Manejo de estados de carga y errores (mensajes de error desde la API).
- Directamente conectado a la **API Gateway**:
  - Adaptador `AuthService` (`infrastructure/api`) que implementa el puerto `AuthPort`.
  - Envía `POST /auth/login` a la Gateway (por defecto `http://localhost:8000/api`),
    guarda el JWT y redirige según el rol del usuario: admin → `/admin`,
    cliente → `/client`, mecánico → `/mechanic`.
- Cierre de sesión desde el panel de administrador.

### Extras
- Panel de administrador: layout con sidebar y dashboard operativo con
  indicadores reales, cola de trabajo, inventario/proveedores y accesos rápidos
  (la sección “Actividad Reciente” de relleno fue eliminada).
- Skills de desarrollo (`src/skills/`) para el flujo de trabajo asistido
  (excluidas del control de versiones).

### Tarea 3 — Implementar gestión de sesión, token y rutas protegidas
- **Restauración de sesión**: al abrir la app se valida el token guardado con
  `GET /auth/me` y se carga el usuario (`restoreSession`). Token inválido → se
  limpia la sesión.
- **Rutas protegidas**: componente `ProtectedRoute` que redirige a `/login`
  si no hay sesión válida y valida el rol (admin → `/admin/*`, cliente →
  `/client`, mecánico → `/mechanic`).
- **Redirección de retorno**: tras iniciar sesión vuelve a la ruta que se
  intentaba abrir (mantiene el `state.from`).
- Pantalla de carga mientras se verifica la sesión.

### Tarea 5 — Implementar vistas del cliente para consultar vehículos y servicios
- **Estado del Servicio** (`/client/servicios`): vista funcional de consulta de
  los servicios del cliente con su estado en tiempo real. Agrupa las órdenes en
  *Requieren su atención* (presupuesto por aprobar, estado 3), *En proceso*
  y *Finalizados*, usando la API de órdenes de MS2 con fallback local.
  Componente `ServiceCard` para cada servicio con acceso al detalle de la orden
  y la ficha del vehículo.
- **Ficha técnica del vehículo** (`/client/vehiculos/:id`): el historial de
  órdenes se consulta al endpoint paginado por vehículo, muestra estado y fecha
  de ingreso, y enlaza al detalle de cada orden.

- **Fichas de vehículos de Administrador y Mecánico**: muestran el historial
  paginado de órdenes autorizado para su rol y enlazan al detalle de cada orden.

### Tarea 6 — Implementar estados vacío, carga y error en las vistas del cliente
- **Estado del Servicio** (`/client/servicios`): estados de carga
  (`OrderListSkeleton`), vacío (sin servicios registrados), *offline con caché*
  (banner + datos locales) y **error sin datos en caché** (bloque con mensaje y
  botón *Reintentar*).
- **Ficha técnica del vehículo** (`/client/vehiculos/:id`): estados de carga,
  vehículo no encontrado o ajeno, **error al cargar los datos del vehículo**
  (distinto de "no encontrado", con reintento) y **error al cargar el historial
  de órdenes** (con reintento), además del banner *offline* con datos de caché.

### Tarea 7 — Revisar comportamiento responsive de las vistas implementadas
- **Portal Cliente (topnav)**: navegación con scroll horizontal en pantallas
  angostas, badge y datos del usuario plegados en móvil, y padding del header
  reducido en breakpoints chicos.
- **Estado del Servicio** (`/client/servicios`): columnas de tarjetas que pasan a
  1 columna en móvil (`sm:grid-cols-2`), padding del contenedor y de los estados
  vacío/error adaptado (`p-5 sm:p-8 lg:p-10` / `p-8 sm:p-14`).
- **Ficha técnica del vehículo** (`/client/vehiculos/:id`): el detalle apila la
  ficha bajo el historial en pantallas menores a `lg`, con el mismo padding
  adaptado; `VehicleInfoPanel` permite envolver título/patente y `ServiceCard`
  mantiene el badge fijo frente al título truncado.

Ver [revisión de compatibilidad y tamaños de pantalla](docs/correcciones-responsive-compatibilidad.md).

### Tarea 8 — Crear pruebas de visualización de información según cliente autenticado
- Pruebas de que el portal Cliente muestra información según la **identidad de la
  sesión** (`user.id`), no según el cliente demo:
  - **Ficha del vehículo**: un vehículo cuyo `clientId` no calza con el
    autenticado se oculta ("Vehículo no encontrado o no pertenece a su cuenta") y
    el control de pertenencia usa el id de la sesión.
  - **Estado del Servicio / Mis Órdenes**: en *offline*, el filtro por vehículos
    del cliente usa al cliente autenticado (no el demo `c1`).
  - **Panel del cliente** (`/client`): saluda con `full_name` del autenticado.
  - **Layout topnav**: muestra la identidad (nombre/email) del usuario de sesión.

### Tarea 9 — Implementar detalle de estado y seguimiento del servicio
- **`/client/ordenes/:id`** (reutilizado por "Ver detalle" en Estado del Servicio):
  complementa el panel de la orden con el seguimiento completo del servicio:
  - **Ciclo de estados** (stepper) con el estado actual destacado (`aria-current`).
  - **Historial de cambios** con fechas, responsable y observaciones
    (`GET /api/ordenes/{id}/historial` vía `orderService.getOrderHistory`, con caché
    en `useOrderHistoryStore`).
  - Estados robustos: *loading*, **404 real** ("Orden no encontrada." con regreso a
    mis órdenes) y **error de servidor / sin conexión**, que ya no se disfraza de
    "no encontrada" y ofrece Reintentar. Sin conexión conserva el detalle y el
    seguimiento desde la caché compartida mostrando el banner offline.
- Padding responsive (`p-5 sm:p-8 lg:p-10`) consistente con el resto del portal.
- Pruebas nuevas en `ClientServiceTracking.test.tsx` (estado actual + historial,
  404 vs 500, offline con caché y error con caché) sin modificar los tests de
  detalle ya existentes.

### Tarea 10 — Crear componente reutilizable para mostrar estado e historial de la orden
- **`OrderStatusAndHistory`** (`presentation/components/orders/OrderStatusAndHistory.tsx`)
  es el componente reutilizable que muestra el **estado** (stepper del ciclo de 8
  estados con la etapa actual marcada con `aria-current`) y el **historial**
  (timeline con fechas, responsable y observaciones) de una orden a partir de un
  único contrato: la prop `order`. Se incrusta en las vistas de detalle de los
  3 portales: `ClientOrderDetailPage`, `AdminOrderDetailPage` y
  `MechanicOrderDetailPage`.
  - **Fuente de datos**: `useOrderHistory` → `OrderService.getOrderHistory`
    (`GET /api/ordenes/{id}/historial`) con caché compartida en
    `useOrderHistoryStore`.
  - **Comportamiento**: ante *offline* o error del servidor conserva el historial
    en caché y avisa con `OfflineBanner` (reintento incluido); sin registros
    muestra el estado vacío del timeline.
  - **Reuso garantizado por tests**: los del bloque (`OrderStateStepper`,
    `OrderHistoryTimeline`, `OrderStatusAndHistory`) más
    `OrderStatusAndHistory.reuse.test.tsx`, que fija el contrato de reuso y los
    casos offline/error con caché.
- El bloque se mantiene descompuesto por responsabilidad (S.O.L.I.D/Hexagonal):
  `OrderStateStepper` (ciclo), `OrderHistoryTimeline` (seguimiento) y
  `OrderStatusBadge` (etiqueta del estado).

### Tarea 11 — Implementar flujo visual de aprobación y rechazo de presupuesto
- **`/client/presupuestos`** (lista): muestra los presupuestos de las órdenes del
  cliente, destacando los que **esperan su decisión** (versión enviada pendiente)
  frente a los ya aprobados o rechazados. Como el contrato de MS3 no expone un
  listado global para el cliente, el listado se deriva de las órdenes del cliente
  y se resuelve cada una con `GET /api/presupuestos?orden_id={id}` (consultas en
  paralelo vía `useClientBudgets`/`useBudgetStore`).
- **`/client/presupuestos/:ordenId`** (detalle y decisión):
  - Trae el detalle con versiones e ítems (`GET /api/presupuestos/{id}`), muestra
    las **partidas** (repuesto / mano de obra) y el **total** en CLP.
  - **Aprobar** pide confirmación y envía
    `{ decision: "aprobado" }`.
  - **Rechazar** exige `motivo`; si se rechaza **antes de la primera aprobación**
    (cancela el servicio) además exige confirmar la cancelación, tal como lo
    declara el contrato (`confirmar_cancelacion`).
  - `201` refleja el nuevo estado en caché y muestra el **efecto en la orden**;
    `409/422` muestran el mensaje de negocio y `503` se informa como decisión
    guardada con aplicación pendiente (sin invitar a repetir la decisión).
- Componentes y utilidades: `BudgetStatusBadge`, `BudgetItemRow`, `BudgetCard`,
  `RejectBudgetDialog`; `formatMoneyCLP` (CLP sin decimales) y `EFECTO_EN_ORDEN_LABEL`.
- Estados de carga, vacío, *offline* con caché y error reintentable coherentes con
  el resto del portal.
- Pruebas: `PresupuestoService.test.ts` (mapeo del contrato),
  `ClientBudgetsPage.test.tsx` y `ClientBudgetDetailPage.test.tsx` (lista,
  aprobación, rechazo con motivo/cancelación y estados de error).

### Tarea 12 — Agregar confirmaciones y validaciones antes de aprobar o rechazar
- **Aprobar**: nuevo diálogo `ApproveBudgetDialog` que resume el **total** y la
  cantidad de partidas y exige marcar *"He revisado las partidas y el total"*
  antes de habilitar la confirmación (aprobar autoriza el cobro y no se deshace).
- **Rechazar**: el **motivo** ahora exige un mínimo de 5 caracteres (con contador),
  además de ser obligatorio; se conserva la confirmación de cancelación cuando
  rechazar cancela el servicio.
- **Versión vigente**: se recuerda la versión pendiente al abrir el diálogo y se
  compara antes de enviar; si cambió —o el backend responde `409`— **no** se envía
  la decisión obsoleta: se refresca el detalle y se avisa al cliente.
- **Sin conexión**: se bloquean aprobar y rechazar con un aviso (no se envía una
  decisión que el servidor no registraría). Un presupuesto **sin partidas** no se
  puede aprobar.
- **Doble envío**: la decisión queda bloqueada mientras hay una petición en curso.
- Pruebas: `ApproveBudgetDialog.test.tsx` y casos nuevos en
  `ClientBudgetDetailPage.test.tsx` (bloqueo de aprobación, conflicto `409` y
  decisiones bloqueadas sin conexión).

### Tarea 13 — Crear pruebas de presupuesto y evidencia multimedia
- **Pruebas de presupuesto**: se suman `Presupuesto.test.ts` (reglas de decisión
  del dominio: versión pendiente/vigente y cancelación del servicio) y pruebas de
  `formatMoneyCLP`/diálogos ya existentes, para cubrir la lógica sin depender de la UI.
- **Evidencia multimedia (MS4, portal Cliente)**: nueva vista
  **`/client/ordenes/:id/evidencias`** que lista las fotos y videos que el taller
  marcó como **visibles para el cliente** (`GET /api/evidencias?orden_id={id}`).
  - Cada archivo se muestra con una **URL prefirmada** obtenida al momento
    (`GET /api/evidencias/{id}/descarga`); como es efímera **no se cachea** y se
    vuelve a pedir al ver o descargar.
  - Vista previa a pantalla completa (`EvidencePreviewDialog`) con opción de
    **descargar el original**; si la URL falla, la tarjeta ofrece reintentar.
  - El cliente **no puede subir** evidencia (`POST /api/evidencias` responde `403`):
    la vista es de solo lectura.
  - Accesos desde **Estado del Servicio** (`ServiceCard`) y desde el detalle del
    presupuesto. Estados de carga, vacío, *offline* con caché y error reintentable
    coherentes con el resto del portal.
- Capas: `domain/entities/Evidencia.ts` (+ `domain/ports/EvidenciaPort.ts`),
  `infrastructure/api/EvidenciaService.ts`, `infrastructure/stores/useEvidenceStore.ts`,
  `presentation/hooks/useOrderEvidence.ts` y
  `presentation/components/evidence/*` (`EvidenceCard`, `EvidenceGallery`,
  `EvidencePreviewDialog`).
- Pruebas: `EvidenciaService.test.ts` (mapeo del contrato),
  `ClientOrderEvidencePage.test.tsx` (listado, vacío, `404`, error, *offline*,
  vista previa/descarga y reintento de URL) y `evidenceDisplay.test.ts`.

### Tarea 14 — Carga de evidencia con progreso, éxito y error
- **Subida de evidencia (MS4, Mecánico y Administrador)**: el personal sube fotos
  o videos con `POST /api/evidencias` (multipart) desde el detalle de la orden y
  desde rutas propias **`/admin/ordenes/:id/evidencias`** y
  **`/mechanic/ordenes/:id/evidencias`**.
  - **Progreso real** con la barra accesible `ProgressBar` (`role="progressbar"`),
    alimentada por `onUploadProgress` de axios (no una animación simulada).
  - **Éxito** confirmado con `Alert` + toast y la evidencia nueva entra a la caché
    (`upsertById`); **error** diferenciado: validación local (tipo/tamaño), error
    del servidor (con `Referencia` si el contrato da `request_id`) y **sin
    conexión**.
  - Formulario con `archivo`, `contexto` (`diagnostico`/`presupuesto`/
    `reparacion`/`resultado_final`) y `visible_cliente`; en contexto
    **presupuesto** se resuelve el presupuesto de la orden
    (`GET /api/presupuestos?orden_id={id}`), se asocia y queda visible al cliente.
  - Un envío a la vez (`subir` ignora un segundo intento en curso) y límite de
    **12 MiB** alineado con el cuerpo de la Gateway.
  - El Cliente sigue siendo **solo lectura** (`POST /api/evidencias` → `403`).
- Capas: `domain/entities/Evidencia.ts` (`EvidenciaEntradaCrear`,
  `TAMANO_MAXIMO_EVIDENCIA_BYTES`, `esContentTypeEvidenciaPermitido`),
  `domain/ports/EvidenciaPort.ts`, `infrastructure/api/EvidenciaService.ts`
  (`crear`), `infrastructure/stores/useEvidenceStore.ts` (estado de subida),
  `presentation/hooks/useEvidenceUpload.ts`,
  `presentation/components/ui/ProgressBar.tsx` y
  `presentation/components/evidence/*` (`EvidenceUploadForm`,
  `OrderEvidenceSection`), con `OrderEvidencePage` como página compartida.
- Pruebas: `EvidenciaService.test.ts` (crear multipart + progreso),
  `useEvidenceStore.test.ts` (subir/errores), `ProgressBar.test.tsx`,
  `EvidenceUploadForm.test.tsx` y `OrderEvidencePage.test.tsx`.

### Tarea 15 — Crear pruebas de formularios y flujo de evidencia
- **Formulario de carga** (`EvidenceUploadForm.validacion.test.tsx`, 19 pruebas):
  - Validaciones antes de enviar: sin archivo (botón deshabilitado y aviso),
    tipos no permitidos (PDF, sin tipo), videos aceptados y el límite exacto de
    **12 MiB** (justo en el límite pasa, un byte más se rechaza).
  - Datos enviados según el contexto: los cuatro contextos oficiales, la casilla
    *Visible para el cliente*, y en **presupuesto** la asociación automática
    (sin casilla, una sola consulta del presupuesto, espera mientras llega y
    bloqueo si la orden no tiene presupuesto o la consulta falla).
  - Durante y después de la subida: controles bloqueados y un solo envío,
    limpieza del archivo tras el éxito, `onSuccess` con la evidencia creada,
    `Referencia` del error para soporte y reintento después de un fallo.
- **Flujo completo** (`OrderEvidenceFlow.test.tsx`, 7 pruebas) con un servidor
  falso en memoria que guarda lo subido, informa el progreso y filtra por
  visibilidad cuando consulta el cliente:
  - El mecánico sube y la evidencia aparece en su galería sin recargar.
  - El cliente ve solo lo marcado como visible; la evidencia de presupuesto
    queda asociada y siempre visible.
  - El cliente abre la vista previa de un video recién subido; el personal
    abre una foto recién subida y la descarga.
  - Si la subida falla no aparece nada y al reintentar se completa el flujo.
  - Sin permiso de carga se ve la galería pero no el formulario.
- Ejecutar: `npx vitest run src/presentation/components/evidence src/presentation/pages/shared`.

### Tarea 16 — Revisar accesibilidad de inputs, validaciones y mensajes
- **Campos compartidos**: `Input` admite `hint` y combina `aria-describedby`
  (descripción externa + ayuda + error); `required` se refleja en `required` y
  `aria-required`. `Alert` expone `id` y `aria-atomic="true"`. Los diálogos
  `ConfirmDialog`, `ApproveBudgetDialog` y `RejectBudgetDialog` se asocian con su
  título y descripción mediante `aria-labelledby`/`aria-describedby`.
- **Validaciones por campo**: en `BitacoraForm`, `OrderActionsPanel`,
  `EvidenceUploadForm`, `RejectBudgetDialog` y `MechanicStatusPage` cada error
  tiene `id` y el campo lo referencia con `aria-describedby` y `aria-invalid`
  (después de interactuar). El error de archivo de evidencia se separa del error
  general (presupuesto/servidor) y el campo muestra formatos y tamaño máximo.
- **Formularios públicos y de cliente**: `LoginPage` usa `h2`, `noValidate` y
  logos decorativos con `aria-hidden`; `ClientVehicleFormPage` marca
  patente/marca/modelo como obligatorios y usa teclado numérico en año y
  kilometraje.
- **Búsquedas**: `OrderListToolbar`, los listados de vehículos y la búsqueda
  global del layout admin exponen `role="search"`, `type="search"`, `name` y
  `autoComplete="off"`; las pruebas consultan el rol `searchbox`.
- Pruebas: `Input.test.tsx`, `Alert.test.tsx`, `ConfirmDialog.test.tsx`,
  `BitacoraForm.test.tsx`, `EvidenceUploadForm.validacion.test.tsx`,
  `RejectBudgetDialog.test.tsx` (nuevo), `ApproveBudgetDialog.test.tsx`,
  `OrderActionsPanel.test.tsx`, `OrderListToolbar.test.tsx` (nuevo),
  `MechanicStatusPage.test.tsx`, `LoginPage.test.tsx` y
  `ClientVehicleFormPage.test.tsx`. Total del frontend: **619/619** pruebas en
  85 archivos; `npm run lint` y `npx tsc -b` sin errores.
- Documentación: [`docs/revision-accesibilidad.md`](docs/revision-accesibilidad.md)
  (Tarea 16).

### Completar formularios y operaciones web pendientes según permisos
- **Edición de vehículo (Cliente)**: nueva ruta
  `/client/vehiculos/:id/editar` con el formulario compartido `VehicleForm`
  (alta y edición). Envía `PATCH /api/vehiculos/{id}` con `marca`, `modelo`,
  `anio` y `kilometraje`; la patente no se edita porque el contrato no la acepta.
  El store actualiza el vehículo en caché conservando su `clientId`.
- **Cancelaciones**: el Cliente solo **solicita** la cancelación (con motivo)
  desde el detalle de su orden. La **confirmación** es exclusiva del
  Administrador y se realiza en `/admin/cancelaciones`, que lista las
  solicitudes pendientes (`GET /ordenes/cancelaciones/pendientes`) y las
  confirma por orden. Se retiró la acción de cancelar del detalle
  administrativo para que el flujo pase siempre por la bandeja.
- **Consumo de repuestos**: panel `ConsumoRepuestosPanel` en el detalle de la
  orden de Administrador y Mecánico, habilitado en los estados 4–6 (en taller).
  Carga la disponibilidad del presupuesto aprobado
  (`GET /inventario/ordenes/{id}/disponibilidad`), limita cada ítem a
  `min(requerido, disponible)`, envía una `clave_operacion` idempotente y maneja
  el `409` con `faltantes` (operación todo o nada) refrescando la disponibilidad
  y la orden.
- **Inventario del mecánico**: las pantallas de inventario se reutilizan con
  `mode="mechanic"` en `/mechanic/inventario*`. El mecánico consulta catálogo,
  alertas, movimientos, stock, umbral e historial y distribuidores, pero no ve
  las acciones administrativas (crear/editar/eliminar repuestos o proveedores,
  ingresos, ajustes ni cambio de umbral). En movimientos solo puede registrar
  `compromiso`, `consumo` o `liberación` indicando una orden asignada; el
  backend valida esa asignación. El modo del portal manda incluso si la cuenta
  acumula también el rol `administrador`.
- **Usuarios y roles**: nueva vista `/admin/usuarios` que lista las cuentas y
  permite acumular/retirar roles con `POST` y `DELETE
  /auth/usuarios/{id}/roles`. La propia cuenta del administrador queda bloqueada
  para no perder el acceso y se pide confirmación antes de dejar una cuenta con
  `roles: []`. Si una actualización falla, se recarga el listado para reflejar el
  estado real del servidor.
- **Documentación corregida**: se actualizaron
  [`docs/mapa-de-rutas.md`](docs/mapa-de-rutas.md) y
  [`docs/escenarios-funcionales-cubiertos.md`](docs/escenarios-funcionales-cubiertos.md)
  con las rutas reales y se dejó constancia de que `/client/agendar` **no está
  implementada** (no existe endpoint de agenda; redirige a `/client/ordenes`).
- Pruebas: `ClientVehicleEditPage.test.tsx`, `AdminCancelacionesPage.test.tsx`,
  `ConsumoRepuestosPanel.test.tsx`, `AdminUsersPage.test.tsx`, más los casos de
  roles en `AuthService.test.ts` y los ajustes en `OrderActionsPanel` y los
  detalles de orden.

### Búsqueda con espera (debounce) en los listados
- **Hook `useDebouncedValue`** (`presentation/hooks/useDebouncedValue.ts`):
  devuelve el valor retrasado 300 ms (sin dependencias externas). El input sigue
  respondiendo a cada tecla con el valor inmediato; el filtrado, los contadores y
  las consultas usan el valor retrasado. Con `delayMs = 0` no hay espera (usado
  por pruebas síncronas).
- **Filtrado local**: órdenes (admin/cliente/mecánico y estados del mecánico),
  clientes, usuarios y vehículos (admin/cliente/mecánico) filtran en memoria con
  el término debounced. En `useOrderListFilters` la opción `debounceMs` permite
  ajustar el retardo (300 por defecto).
- **Consultas al servidor**:
  - `GET /proveedores?q=` en Distribuidores (admin y mecánico). El `q` de MS3
    busca en nombre o contacto, la misma semántica que la vista anterior. Se
    conserva el catálogo sin filtro para restaurar la lista al limpiar la
    búsqueda y se descartan respuestas fuera de orden.
  - `GET /repuestos?q=` en Inventario (admin y mecánico). Como el `q` de MS3
    busca **solo por nombre**, el resultado se combina con una búsqueda local por
    proveedor y código sobre el catálogo cargado. La búsqueda por nombre alcanza
    todo el catálogo; la de proveedor/código sigue limitada a los primeros 200
    repuestos (`LIMITE_REPUESTOS`).
- Pruebas: `useDebouncedValue.test.ts`, casos de espera en
  `useOrderListFilters.test.ts`, y verificación de que no se consulta antes del
  retardo y de que se hace una sola consulta al escribir rápido en
  `AdminInventoryPage.test.tsx` y `AdminDistributorsPage.test.tsx`.

### Completar panel y vistas operativas de órdenes, inventario y proveedores
- **Dashboard administrativo real** (`/admin`): reemplaza los valores fijos por
  datos de la API. Muestra órdenes totales/activas, vehículos, mecánicos,
  esperando diagnóstico (estado 2), listos para entrega (estado 6), vehículos en
  taller y **Presupuestos por Revisar** (versión `enviada`).
- **Cola de trabajo activa**: hasta 5 órdenes con estado distinto de 7
  (entregada) y 8 (cancelada), ordenadas por estado y fecha, con vehículo,
  patente, mecánico y enlace al detalle. Incluye acceso a `/admin/ordenes`.
- **Panel de inventario y proveedores**: totales de alertas, repuestos, repuestos
  bajo umbral y distribuidores; últimas alertas y movimientos con enlaces a
  `/admin/inventario/alertas`, `/admin/inventario/movimientos` y
  `/admin/inventario/stock/:repuestoId`.
- **Accesos rápidos**: órdenes, inventario, alertas y distribuidores. Se
  eliminaron el guion `'—'` permanentemente visible y la sección de relleno
  “Actividad Reciente”.
- **Carga parcial y estados**: usa `Promise.allSettled`; si falla un servicio se
  avisa con “Datos parciales” y se conserva el resto del panel. Solo se muestra
  error general si fallan simultáneamente vehículos, usuarios y órdenes.
  Mantiene carga, reintento y paginación de la carga de mecánicos.
- **`PresupuestoService.listar()`**: `GET /presupuestos?limite=200` para roles de
  personal (`AdminDashboardPage` lo usa para el KPI). El cliente sigue usando
  `getByOrder`, porque el listado global no filtra por orden.
- Pruebas: `AdminDashboardPage.test.tsx` (indicadores, cola, inventario, enlaces,
  fallo parcial, carga, reintento y paginación) y
  `PresupuestoService.test.ts` (listado y normalización).

## ¿Qué puede hacer el sistema en estos momentos?

El mapa completo de rutas está documentado en
[`docs/mapa-de-rutas.md`](docs/mapa-de-rutas.md).

| Ruta | Vista | Estado |
| --- | --- | --- |
| `/` | Landing | Funcional |
| `/login`, `/registro` | Inicio de sesión y registro público de cliente | Funcional |
| `/admin` | Dashboard operativo del administrador (KPIs, cola activa, inventario y accesos) | Funcional (solo rol administrador) |
| `/admin/ordenes` (+ `/:id`, `/:id/presupuesto`, `/:id/evidencias`) | Gestión de órdenes, detalle, presupuesto y evidencia | Funcional |
| `/admin/nuevas-atenciones` (+ `/:id`) | Nuevas atenciones | Funcional |
| `/admin/cancelaciones` | Cancelaciones pendientes (bandeja y confirmación) | Funcional |
| `/admin/usuarios` | Usuarios y roles (asignar/retirar) | Funcional |
| `/admin/clientes`, `/admin/configuracion`, `/admin/distribuidores` | Clientes, capacidad del taller y distribuidores | Funcional |
| `/admin/vehiculos` y `/admin/vehiculos/:id` | Catálogo y ficha del vehículo | Funcional |
| `/admin/inventario` (+ `/alertas`, `/movimientos`, `/stock/:repuestoId`, `/umbral`) | Inventario, alertas, movimientos, stock y umbral | Funcional |
| `/admin/notificaciones` | Centro de avisos | Funcional |
| `/client` | Portal Cliente (dashboard) | Funcional (solo rol cliente) |
| `/client/vehiculos` (+ `/nuevo`, `/:id`, `/:id/editar`) | Mis vehículos, registro, ficha con historial y edición | Funcional |
| `/client/agendar` | Agendar mantención | No implementada (redirige a `/client/ordenes`; no existe endpoint de agenda) |
| `/client/servicios` | Estado del Servicio (consulta de servicios) | Funcional |
| `/client/ordenes` (+ `/:id`) | Órdenes del cliente y detalle de estado y seguimiento | Funcional |
| `/client/presupuestos` (+ `/:ordenId`) | Presupuestos: lista y detalle con aprobación/rechazo | Funcional |
| `/client/ordenes/:id/evidencias` | Evidencia multimedia del servicio (fotos y videos visibles) | Funcional |
| `/client/nuevas-atenciones` (+ `/:id`) | Nuevas atenciones del cliente | Funcional |
| `/client/notificaciones` | Centro de avisos | Funcional |
| `/admin/ordenes/:id/evidencias` y `/mechanic/ordenes/:id/evidencias` | Evidencia multimedia con carga (progreso/éxito/error) para el personal | Funcional |
| `/mechanic` | Portal Mecánico (dashboard) | Funcional (solo rol mecánico) |
| `/mechanic/vehiculos` (+ `/:id`) | Vehículos asignados | Funcional |
| `/mechanic/ordenes` (+ `/:id`, `/:id/presupuesto`, `/:id/evidencias`) | Mis órdenes, detalle, presupuesto y evidencia | Funcional |
| `/mechanic/estados` | Actualizar estados | Funcional |
| `/mechanic/inventario` (+ `/alertas`, `/movimientos`, `/stock/:repuestoId`, `/umbral`, `/distribuidores`) | Consulta de inventario: catálogo, alertas, movimientos, stock, umbral e historial y distribuidores | Funcional (solo lectura, salvo movimientos de órdenes asignadas) |
| `/mechanic/notificaciones` | Centro de avisos | Funcional |

Nota: el login consume la **API Gateway** (`POST /api/auth/login`), que enruta al
MS1 vigente de `backend/services/ms1_auth/`. El directorio alternativo
`auth-service/` fue retirado. Los mocks se conservan para las pruebas; el estado
del ambiente publicado debe comprobarse por separado.

### Accesibilidad

La revisión básica de accesibilidad del portal Cliente (criterios WCAG 2.1 A/AA,
hallazgos y correcciones aplicadas) está documentada en
[`docs/revision-accesibilidad.md`](docs/revision-accesibilidad.md).

## Cómo ejecutar el proyecto localmente

Requisitos: **Node.js 24.x**, compatible con las versiones actuales de Vite y Vitest.

```bash
cd frontend
npm install
npm run dev
```

Se abre en: `http://localhost:5173`

### Variables de entorno

Crear un archivo `.env` en `frontend/` con:

```env
VITE_API_URL=http://localhost:8000/api
```

Si no se define, se usa `http://localhost:8000/api` por defecto.

### Otros comandos

```bash
npm run build   # compilar para producción (tsc + vite build)
npm run preview # previsualizar el build de producción
npm run lint    # análisis estático con Oxlint
```

## Arquitectura

```
frontend/
├── src/
│   ├── domain/          # Entidades y puertos (reglas de negocio)
│   ├── application/     # Casos de uso
│   ├── infrastructure/  # Axios, Zustand, config
│   ├── presentation/    # UI, layouts, páginas, rutas
│   └── skills/          # Skills de desarrollo (gitignored)
├── index.html
├── package.json
├── vite.config.ts       # Alias @ → src, plugin Tailwind
└── tsconfig.app.json    # Alias @/*
```


## Capas del código

`src/domain` define entidades y puertos. `src/application` contiene la consulta de órdenes por portal. `src/infrastructure/composicion.ts` conecta los doce puertos con los adaptadores HTTP de `src/infrastructure/api`. Las pantallas y hooks viven en `src/presentation` y las pruebas se ubican junto al código que verifican.

La [guía de defensa](../docs/GUIA_DEFENSA.md) enlaza las pantallas y sus rutas en el backend.

Los [casos de uso web](src/application/use_cases) coordinan el alcance de órdenes por portal, la carga de versiones del presupuesto y la revalidación de orden, historial y stock. Los hooks mantienen el estado de la vista y descartan resultados cuando cambia la consulta activa.
