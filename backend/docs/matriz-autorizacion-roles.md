# Matriz de autorización por roles — SGTM

Documento de referencia que responde **qué puede hacer cada rol en cada recurso**
del sistema. Cubre los cuatro microservicios y distingue entre lo que ya está
implementado y verificado y lo que solo tiene regla definida pero **sin endpoint**.

No reemplaza al contrato de la API: las rutas, cuerpos y errores están en
[`contratos-api-gateway.md`](contratos-api-gateway.md). Este documento define
**quién** puede consumir cada una. Ante cualquier duda sobre una firma o un status
code, manda el contrato; ante cualquier duda sobre **quién** puede ver o hacer
algo, manda esta matriz.

## 1. Alcance

| Servicio | Puerto | Recurso | Estado |
|---|---|---|---|
| Gateway | 8000 | Enrutado `/api/*` | Enrutado, **no autoriza** |
| MS1 | 8001 | Autenticación, usuarios, notificaciones y dispositivos push | Endpoints de negocio implementados |
| MS2 | 8002 | Vehículos, órdenes de trabajo y nuevas atenciones | Endpoints implementados |
| MS3 | 8003 | Presupuestos, repuestos, proveedores e inventario | Endpoints implementados |
| MS4 | 8004 | Evidencias multimedia | Endpoints de recepción y consulta implementados; la visibilidad se valida contra MS2 |

La Gateway **no valida el JWT**: se limita a reenviar la petición. Toda decisión de
autorización ocurre en el microservicio que atiende la ruta.

## 2. Fuentes de verdad

| Fuente | Qué define |
|---|---|
| `backend/shared/auth.py` | Los tres roles, la emisión del token y su validación. **Contrato único**: no reimplementar la validación del JWT en ningún servicio |
| `backend/shared/auth.py` → `NombreRol` | `cliente`, `mecanico`, `administrador`. No existe `role` en singular |
| `services/ms2_taller/services/ordenes.py` → `_filtro_visibilidad` | La visibilidad de órdenes por rol, con soporte multirol |
| `services/ms2_taller/infrastructure/dependencies.py` → `resolver_cliente_actual` | El guard de vehículos: exige rol Cliente y perfil local |
| `services/ms3_presupuestos/infrastructure/dependencies.py` → `requerir_roles` | Guard de "al menos uno de estos roles"; lo usa `routers/presupuestos.py` (Mecánico o Administrador) |
| `services/ms4_evidencias/infrastructure/dependencies.py` → `obtener_principal_actual` / `obtener_token_bearer` | Validan el token en MS4; el segundo reenvía el JWT a MS2 para validar la orden (§4.5) |
| [`modelo-evidencias.md`](modelo-evidencias.md) §Reglas de visibilidad | La visibilidad de evidencias por rol, en detalle |
| [`maquina-estados-ordenes.md`](maquina-estados-ordenes.md) | Los ocho estados y sus transiciones |

El JWT vigente contiene `sub` (identificador positivo de usuario como texto),
`roles` (lista de roles del usuario) y `exp` (fecha de expiración). El token
viaja en `Authorization: Bearer <jwt>`. Para reproducir los controles por rol
y recurso, ver [las pruebas de acceso cruzado](../tests/test_acceso_indebido_roles.py).

## 3. Los tres roles

| Rol | Valor en el claim `roles` | Qué es |
|---|---|---|
| Cliente | `cliente` | Persona que trae su vehículo y consulta sus órdenes |
| Mecánico | `mecanico` | Profesional que atiende las órdenes que le asignan |
| Administrador | `administrador` | Personal del taller que crea órdenes y asigna responsables |

Un usuario puede tener **más de un rol a la vez**. El registro público asigna
siempre el rol `cliente` en el servidor; el body de registro **no acepta** `role`
(`extra="forbid"` → `422`).

### 3.1 Regla multirol

Los roles **se acumulan**: un usuario Administrador+Mecánico tiene ambos alcances.
La aplicación calcula el alcance del usuario y el adaptador SQL lo aplica
en [las consultas de órdenes](../services/ms2_taller/adapters/outbound/persistence/consultas_orden.py).

| Situación | Resultado |
|---|---|
| Incluye `administrador` | Acceso **global**, sin filtro |
| Incluye `cliente` **y** `mecanico` | **Unión** de ambos alcances, sin duplicados |
| No incluye ninguno de los tres | `false()` — no ve nada |

Nunca se debe intersectar alcances: un usuario con dos roles **no** debe ver menos
que uno que tenga solo uno de ellos.

## 4. Matriz maestra

Leyenda: ✅ permitido · ⚠️ permitido con condición · ❌ prohibido (`403`) ·
— sin endpoint, no consumible · 📐 regla definida, pendiente de implementación

### 4.1 Identidad (MS1)

| Capacidad | Cliente | Mecánico | Administrador |
|---|---|---|---|
| `POST /api/auth/register` | público | público | público |
| `POST /api/auth/login` | público | público | público |
| `GET /api/auth/me` | ✅ el propio | ✅ el propio | ✅ el propio |
| `GET /api/auth/usuarios` (listar cuentas) | ❌ | ❌ | ✅ |
| `GET /api/auth/usuarios/{usuario_id}` (detalle de cualquier cuenta) | ❌ | ❌ | ✅ |
| `POST /api/auth/usuarios/{usuario_id}/roles` (asignar un rol) | ❌ | ❌ | ✅ |
| `DELETE /api/auth/usuarios/{usuario_id}/roles/{rol}` (retirar un rol) | ❌ | ❌ | ✅ |

Los cuatro endpoints de gestión de usuarios exigen el rol `administrador`
(`Depends(requerir_roles(NombreRol.ADMINISTRADOR))`): sin token responden `401`
y con un rol distinto, `403`. El listado y el detalle incluyen también las
cuentas sin roles (`roles: []`). Cada asignación o retirada queda registrada en
`historial_rol` con el administrador responsable y la fecha y hora.

Una cuenta sin roles puede ser consultada, pero no iniciar sesión: `POST
/api/auth/login` responde `403` y `/api/auth/me` devuelve `roles: []`, en lugar
del `500` que daba hasta la corrección del hallazgo §8.3 de
`estudio-rbac-multiples-roles.md`.

### 4.1.1 Notificaciones y dispositivos (MS1)

Estos endpoints son de bandeja personal: exigen JWT válido (`obtener_principal_actual`) y operan solo sobre recursos propios del usuario autenticado. No aplican un rol de negocio específico más allá de estar autenticado; la no enumeración se resuelve con `404` cuando el recurso no pertenece al usuario.

| Capacidad | Cliente | Mecánico | Administrador |
|---|---|---|---|
| `GET /api/notificaciones` | ✅ propias | ✅ propias | ✅ propias |
| `PATCH /api/notificaciones/leer-todas` | ✅ propias | ✅ propias | ✅ propias |
| `PATCH /api/notificaciones/{id}/leer` | ✅ propia | ✅ propia | ✅ propia |
| `POST /api/notificaciones/dispositivos` | ✅ propio | ✅ propio | ✅ propio |
| `GET /api/notificaciones/dispositivos` | ✅ propios | ✅ propios | ✅ propios |
| `DELETE /api/notificaciones/dispositivos/{id}` | ✅ propio | ✅ propio | ✅ propio |
| `GET /api/notificaciones/{id}/entregas` | ✅ propias | ✅ propias | ✅ propias |
| `POST /api/notificaciones/{id}/reintentos` | ✅ propias | ✅ propias | ✅ propias |

Los endpoints internos `/interno/eventos/...` y `/interno/avisos-ms3/aviso` no usan roles de usuario: exigen `X-Service-Token` de servicio y quedan fuera de la matriz de roles de usuario final.

### 4.2 Vehículos (MS2)

`POST` y `PATCH /{id}` pasan por `resolver_cliente_actual`, que exige rol `cliente`
y perfil local `Cliente`; con el rol pero sin perfil local responde `404`.
El listado y el detalle resuelven la visibilidad por rol en el router.

El perfil local se prepara con `POST /api/clientes/perfil` (contrato 2.2.0):
exige rol `cliente` (`403` en otro caso) y toma la identidad del JWT; el body
no admite `usuario_id` ni roles. `GET /api/clientes/perfil` usa el mismo
`resolver_cliente_actual` y nunca crea el perfil.

| Capacidad | Cliente | Mecánico | Administrador |
|---|---|---|---|
| `POST /api/clientes/perfil` | ✅ el propio | ❌ | ⚠️ * |
| `GET /api/clientes/perfil` | ✅ el propio | ❌ | ⚠️ * |

| Capacidad | Cliente | Mecánico | Administrador |
|---|---|---|---|
| `POST /api/vehiculos` | ✅ | ❌ 403 | ❌ 403 |
| `GET /api/vehiculos` | ✅ los suyos | ❌ 403 | ✅ todo el parque |
| `GET /api/vehiculos/{id}` | ✅ el suyo | ⚠️ solo con orden asignada | ✅ cualquiera |
| `PATCH /api/vehiculos/{id}` | ✅ el suyo | ❌ 403 | ❌ 403 |
| `GET /api/vehiculos/asignados` | ❌ 403 | ✅ los que atiende | ❌ 403 |

- Con rol `cliente` y sin perfil `Cliente` local, `POST`/`PATCH` y la ruta por
  rama de cliente responden `404` (perfil no existe), no `403`.
- En el detalle, un mecánico sin orden asignada sobre ese vehículo recibe `404`
  indistinguible de un vehículo inexistente, igual que el cliente ajeno.
- La lectura administrativa del parque completo (listado y detalle) es
  intencional y está verificada con pruebas; la escritura en cambio exige el
  rol `cliente`, incluso para el Administrador (`403` de
  `resolver_cliente_actual`).

### 4.3 Órdenes de trabajo (MS2)

| Capacidad | Cliente | Mecánico | Administrador |
|---|---|---|---|
| `POST /api/ordenes` | ❌ | ❌ | ✅ |
| `GET /api/ordenes/configuracion/capacidad/mecanicos` | ❌ | ❌ | ✅ |
| `PUT /api/ordenes/configuracion/capacidad/mecanicos` | ❌ | ❌ | ✅ |
| `GET /api/ordenes/configuracion/capacidad/ingresos-diarios` | ❌ | ❌ | ✅ |
| `PUT /api/ordenes/configuracion/capacidad/ingresos-diarios` | ❌ | ❌ | ✅ |
| `GET /api/ordenes` | ⚠️ de sus vehículos | ⚠️ asignadas | ✅ todas |
| `GET /api/ordenes/{id}` | ⚠️ de sus vehículos | ⚠️ asignada | ✅ cualquiera |
| `PUT /api/ordenes/{id}/mecanico` | ❌ | ❌ | ✅ |
| `GET /api/ordenes/{id}/historial` | ⚠️ de sus vehículos | ⚠️ asignada | ✅ cualquiera |
| `GET /api/ordenes/{id}/bitacora` | ⚠️ de sus vehículos | ⚠️ asignada | ✅ cualquiera |
| `POST /api/ordenes/{id}/bitacora` | ❌ 403 | ⚠️ solo asignada | ✅ |
| `PATCH /api/ordenes/{id}/estado` | ❌ 403 | ⚠️ solo asignadas | ✅ cualquiera |
| `POST /api/ordenes/{id}/entrega` | ❌ 403 | ❌ 403 | ✅ |
| `POST /api/ordenes/{id}/cancelacion` | ⚠️ solicita solo el propietario | ❌ 403 | ❌ 403 |
| `GET /api/ordenes/cancelaciones/pendientes` | ❌ 403 | ❌ 403 | ✅ |
| `POST /api/ordenes/{id}/cancelacion/confirmacion` | ❌ 403 | ❌ 403 | ✅ |
| `POST /api/ordenes/{id}/decisiones-presupuesto` | ⚠️ solo propietario | ❌ 403 | ❌ 403 |

Detalles que condicionan la matriz:

- **Crear** una orden es exclusivo del Administrador (`routers/ordenes.py:50`).
- **Visibilidad**: el alcance del Cliente son las órdenes de los vehículos de su
  perfil; el del Mecánico son las órdenes con `mecanico_actual_id` igual a su
  usuario. Un Cliente o un Mecánico que consulta una orden fuera de su alcance
  recibe `404`, **no** `403`, para no revelar la existencia de recursos ajenos.
- **Asignar o reasignar** es exclusivo del Administrador
  (`routers/ordenes.py:150`). Un Administrador que además es Mecánico **no puede
  autoasignarse**: responde `409`.
- La asignación es **idempotente** si se repite el mismo `mecanico_id`. En la
  primera asignación de una orden `Recibido` la orden pasa a
  `Esperando diagnóstico` y quedan registrados `HistorialAsignacion` e
  `HistorialEstado` en la misma transacción. `Entregado` y `Cancelado` rechazan
  asignaciones con `409`.
- `mecanico_id` es una **referencia lógica** a MS1. MS2 consulta su API con el
  JWT del Administrador y exige usuario existente, activo y con rol `mecanico`
  (`422` en otro caso; `503` si no se puede validar), antes de guardar cambios.
  También aplica el máximo configurable de órdenes activas.
- **Cambio general de estado** (`PATCH /api/ordenes/{id}/estado`): solo el
  Administrador, o el Mecánico asignado a esa orden, con `403` en otro caso. Los
  pares `1 → 2`, `3 → 4/5` y `6 → 7` están reservados a sus operaciones
  específicas y responden `409`; pasar a `Cancelado` exige motivo no vacío.
- **Entrega física** (`POST /api/ordenes/{id}/entrega`): exclusiva del
  Administrador. Cierra `6 → 7`, registra `entregado_en` y `entregado_por_id` con
  la identidad del JWT y el historial. El PATCH `6 → 7` responde `409`.
- **Solicitud de cancelación** (`POST /api/ordenes/{id}/cancelacion`): el Cliente
  propietario puede solicitarla mientras la orden esté en `1`, `2` o `3`. Se
  guarda su motivo y fecha sin cambiar el estado; MS2 verifica que MS3 no tenga
  una aprobación inicial. Una orden inexistente o ajena responde `404`.
- **Revisión y confirmación**: el Administrador consulta
  `GET /api/ordenes/cancelaciones/pendientes` y confirma por
  `POST /api/ordenes/{id}/cancelacion/confirmacion`. MS2 vuelve a verificar la
  aprobación inicial y solo entonces actualiza a `Cancelado` e historial en una
  transacción. `PATCH` no permite saltarse el flujo.
- **Bitácora de trabajo** (`GET`/`POST /api/ordenes/{id}/bitacora`): la lectura
  aplica la misma visibilidad del detalle (`obtener_orden_visible`: fuera del
  alcance → `404` indistinguible). La escritura es del **Mecánico asignado** o
  del **Administrador** (`403` en otro caso): el Cliente propietario lee su
  bitácora pero no registra entradas. Una acción puede declarar repuestos
  utilizados (nombre y cantidad); una observación no. Implementación:
  `services/ms2_taller/services/bitacora.py`.
- MS2 valida la referencia por `GET /auth/usuarios/{id}` de MS1, sin consultar
  su base. La comprobación remota y la transacción local no son atómicas entre
  servicios; una caída o respuesta incompatible impide guardar la asignación.

### 4.3.1 Nuevas atenciones (MS2)

Solicitudes sobre órdenes canceladas. No crean orden/ingreso/reserva hasta la generación administrativa confirmada.

| Capacidad | Cliente | Mecánico | Administrador |
|---|---|---|---|
| `POST /api/ordenes/{id}/nueva-atencion` | ⚠️ solo propietario, incluso multirrol | ❌ 403 si no tiene rol Cliente | ⚠️ solo si también es propietario con rol Cliente |
| `GET /api/ordenes/nuevas-atenciones` | ⚠️ las propias | ❌ 403 si no tiene rol Cliente/Admin | ✅ todas, incluso multirrol |
| `GET /api/ordenes/nuevas-atenciones/{id}` | ⚠️ propia | ❌ 403 si no tiene rol Cliente/Admin | ✅ cualquiera |
| `POST /api/ordenes/nuevas-atenciones/{id}/revision` | ❌ 403 | ❌ 403 | ✅, incluida autorrevisión multirrol |
| `POST /api/ordenes/nuevas-atenciones/{id}/orden` | ❌ 403 | ❌ 403 | ✅ |

Notas: una cuenta Cliente+Administrador puede solicitar sobre su orden cancelada (actúa como Cliente propietario) y también revisar/generar como Administrador. El Mecánico puro no accede a estas rutas. Los errores `404` aplican para solicitudes inexistentes o fuera del alcance permitido.

### 4.4 Presupuestos, repuestos, proveedores e inventario (MS3)

| Capacidad | Cliente | Mecánico | Administrador |
|---|---|---|---|
| Crear presupuesto de una orden (`POST /presupuestos`, versión 1 en borrador) | ❌ 403 | ✅ solo asignada | ✅ orden existente |
| Listar / buscar por orden (`GET /presupuestos?orden_id=`) | ✅ solo su orden y con `orden_id` | ✅ | ✅ |
| Detalle y versión (`GET /presupuestos/{id}`, `/versiones/{n}`) | ✅ solo sus órdenes, sin borradores | ✅ | ✅ |
| Crear la versión siguiente (`POST /presupuestos/{id}/versiones`) | ❌ 403 | ✅ solo órdenes asignadas | ✅ |
| Reemplazar ítems de una versión en borrador (`PUT .../versiones/{n}/items`) | ❌ 403 | ✅ solo órdenes asignadas | ✅ |
| Enviar la versión al cliente (`POST .../versiones/{n}/envio`) | ❌ 403 | ❌ 403 | ✅ |
| Aprobar o rechazar (`POST .../versiones/{n}/decision`) | ✅ solo dueño | ❌ 403 | ❌ 403 |
| Consultar el hecho de una decisión (`GET /presupuestos/decisiones/{decision_id}`) | ✅ solo las propias | ❌ 403 | ❌ 403 |
| Reintentar la aplicación de una decisión (`POST /presupuestos/decisiones/{decision_id}/aplicacion`) | ✅ solo las propias | ❌ 403 | ❌ 403 |
| Listar / ver proveedores y repuestos (`GET /proveedores`, `/repuestos`, con `bajo_umbral`) | ❌ 403 | ✅ | ✅ |
| Crear, modificar o eliminar proveedores y repuestos (`POST`/`PATCH`/`DELETE`) | ❌ 403 | ❌ 403 | ✅ |
| Consultar movimientos, stock, alertas, umbral e historial (`GET /inventario/...`) | ❌ 403 | ✅ | ✅ |
| Compromiso, consumo y liberación de una orden (`POST /inventario/movimientos`) | ❌ 403 | ✅ solo órdenes asignadas | ✅ |
| Ingreso y ajuste de stock (`POST /inventario/movimientos`) | ❌ 403 | ❌ 403 | ✅ |
| Cambiar el umbral general (`PUT /inventario/umbral-general`) | ❌ 403 | ❌ 403 | ✅ |
| Validar disponibilidad (`POST /inventario/disponibilidad`) | ❌ 403 | ✅, con `orden_id` solo si está asignada | ✅ |
| Ver disponibilidad de orden aprobada (`GET /inventario/ordenes/{id}/disponibilidad`) | ❌ 403 | ✅ solo órdenes asignadas | ✅ |
| Reservar presupuesto aprobado (`POST /inventario/ordenes/{id}/reserva`) | ❌ 403 | ✅ solo órdenes asignadas | ✅ |
| Consumir repuestos de orden (`POST /inventario/ordenes/{id}/consumos`) | ❌ 403 | ✅ solo órdenes asignadas | ✅ |
| Liberar reserva de orden (`POST /inventario/ordenes/{id}/liberacion`) | ❌ 403 | ✅ solo órdenes asignadas | ✅ |
| Confirmar disponibilidad y solicitar 4→5 (`POST /inventario/ordenes/{id}/disponibilidad`) | ❌ 403 | ❌ 403 | ✅ |
| Verificar reserva confirmada (`GET /inventario/ordenes/{id}/disponibilidad/{clave}`, interno, no publicado) | ❌ 403 | ❌ 403 | ✅ |
| Consultar verificación de envío inicial (`GET /presupuestos/{id}/envio-inicial`) | ❌ 403 | ❌ 403 | ✅ |
| Reintentar aplicación de envío inicial (`POST /presupuestos/{id}/envio-inicial/aplicacion`) | ❌ 403 | ❌ 403 | ✅ |

- Guards en `services/ms3_presupuestos/adapters/inbound/http/rutas_presupuestos.py` y `rutas_inventario.py` (`requerir_roles` y validaciones de servicio).
- **Propiedad del cliente:** MS3 no conoce al dueño del vehículo (§8). Llama a
  `GET {MS3_MS2_URL}/ordenes/{orden_id}` con el JWT del cliente: si MS2 no se la
  muestra, MS3 responde `404` (sin revelar si el presupuesto existe); si MS2 no
  responde, `503`. Implementación: `services/ms3_presupuestos/adapters/outbound/integrations/cliente_ms2.py`.
- El cliente no ve versiones en borrador: para él no existen (`404`).
- Al crear un presupuesto, MS3 valida en MS2 existencia y asignación con el JWT
  original. Un Cliente+Mecánico propietario sigue necesitando la asignación;
  solo Administrador está exento. Rechaza con `404` si la orden no corresponde,
  o `503` si MS2 no permite validarla, sin escrituras.
- **Alcance del mecánico ampliado a versiones e inventario (§4.4):** los mismos
  controles se aplican a `crear_version`, `reemplazar_items` y a los movimientos
  de stock con `orden_id` (compromiso, consumo y liberación) de
  `inventario.py::registrar`. La validación ocurre antes de escribir datos:
  nada se registra (ni se toca stock) sin acceso confirmado (fail-closed).
  Orden ajena o inexistente → `404` (`Presupuesto {id}` / `Orden {id}` no
  existe); MS2 no disponible → `503`. El Administrador opera sin filtro.
  Se confirma explícitamente `mecanico_actual_id` con el JWT y el principal,
  reutilizando el verificador de creación. Una cuenta Cliente+Mecánico
  propietaria necesita igualmente la asignación; ver su propia orden en MS2
  no la autoriza a versionar, modificar ítems o mover stock como Mecánico.
- Una versión enviada o aprobada no se edita (`409`); la base lo garantiza además
  con triggers (`0003_ms3`).
- El cliente no ve el catálogo: ve el repuesto y su proveedor dentro de su presupuesto (§4.3).
- **SCRUM-438 (coordinación con MS2):** la primera decisión se aplica en la
  orden vía `POST /ordenes/{id}/decisiones-presupuesto` reenviando el JWT del
  cliente. Si la decisión quedó registrada pero MS2 no confirmó el efecto, el
  endpoint de decisión responde `503` con el hecho persistido y
  `POST /presupuestos/decisiones/{id}/aplicacion` reintenta la aplicación de
  forma idempotente; `GET /presupuestos/decisiones/{id}` lee el hecho sin
  llamar a MS2. Ambos son solo del Cliente responsable: una decisión ajena
  responde el mismo `404` que una inexistente.

### 4.5 Evidencias multimedia (MS4)

| Capacidad | Cliente | Mecánico | Administrador |
|---|---|---|---|
| Recepción (subir) | ❌ 403 | ⚠️ solo de órdenes que atiende (se valida contra MS2) | ✅ |
| Consulta | ⚠️ las visibles para cliente, de sus órdenes (MS2) | ⚠️ las de órdenes que atiende (se valida contra MS2) | ✅ todas, incluidas las eliminadas |
| Cambiar `visible_cliente` | 📐 ❌ | 📐 ⚠️ salvo contexto `presupuesto` | 📐 ✅ |
| Eliminar | 📐 ❌ | 📐 ⚠️ solo las propias | 📐 ✅ |

Implementado en la Semana 5 (`routers/evidencias.py`, controles 3.1, 3.2, 3.3
y 3.4): la subida (`POST /evidencias`) exige rol **Mecánico o Administrador** y
el `403` se resuelve antes de leer el archivo. La pertenencia de la orden se
valida **contra MS2** (`services/ms4_evidencias/adapters/outbound/integrations/cliente_ms2.py`, mismo
contrato que MS3): MS4 reenvía el MISMO JWT a `GET {MS2_URL}/ordenes/{orden_id}`
en subir, listar, detalle y descarga; si MS2 responde 404/403 → `404` (orden
ajena o inexistente, sin enumerar) y si MS2 no responde → `503`. En
detalle/descarga el **Administrador no consulta a MS2** (auditoría: ve todo,
incluidas las eliminadas). La consulta aplica los tres filtros acumulativos del
cliente (`visible_cliente = true`, `estado = confirmada`, `eliminada_en IS
NULL`), el listado del administrador **incluye las eliminadas**, y la evidencia
ajena responde el **mismo 404** que una inexistente (no enumeración). Cambiar
`visible_cliente` y eliminar siguen sin endpoint (📐).

El detalle vigente está en
[`modelo-evidencias.md`](modelo-evidencias.md) §Reglas de visibilidad, que esta
matriz no sustituye:

| Rol | Qué ve | Qué puede hacer |
|---|---|---|
| Cliente | Evidencias de sus órdenes con `visible_cliente = true`, `estado = confirmada` y `eliminada_en IS NULL` | Solo lectura |
| Mecánico | Las confirmadas y no eliminadas de las órdenes que atiende | Subir, cambiar `visible_cliente` (salvo contexto `presupuesto`), eliminar las propias |
| Administrador | Todo, incluidas las eliminadas (auditoría) | Todo |

`obtener_principal_actual` ya está lista en
`services/ms4_evidencias/infrastructure/dependencies.py:24` y valida el token con el contrato
compartido, sin consultar la base de MS1.

## 5. Semántica de errores de autorización

| Código | Significado | Ejemplo |
|---|---|---|
| `401` | No hay token, es inválido o expiró. Se envía `WWW-Authenticate: Bearer` | Token ausente o con otro `JWT_SECRET_KEY` |
| `403` | Identidad válida, pero el rol no alcanza | Un Cliente intenta `POST /api/ordenes` |
| `404` | El recurso no existe **o** está fuera del alcance del solicitante | Un Cliente consulta la orden de otro Cliente |
| `409` | Conflicto de estado o de datos | Patente duplicada, correo registrado, autoasignación, orden en estado terminal |

Regla de no enumeración: `404` por falta de alcance **solo** donde la visibility
filter lo aplica (órdenes y evidencias). Un `403` de rol no revela existencia de
recursos: se rechaza antes de buscar nada.

## 6. Reglas para las tareas que dependen de esta matriz

Estas reglas dicen qué debe respetar cada tarea. No autorizan endpoints nuevos.

### 6.1 Permisos y asignación antes de mostrar acciones al mecánico

Cuando un cliente web o app móvil muestre acciones a un mecánico, debe atenerse
a esta matriz:

- El mecánico solo ve órdenes donde `mecanico_actual_id` coincide con su usuario.
  Sobre ellas puede cambiar el estado (`PATCH /api/ordenes/{id}/estado`), registrar
  bitácora y subir evidencias (§4.3 y `contratos-integracion-iv.md`).
- **Asignar y reasignar es solo del Administrador.** El mecánico no puede
  autoasignarse ni cambiar el responsable de una orden.
- Ofrecer el cambio de estado solo en órdenes asignadas al mecánico, y sin los pares
  reservados a operaciones específicas (`1 → 2`, `3 → 4/5`, `6 → 7` responden `409`).
- El listado de vehículos para el mecánico es `GET /api/vehiculos/asignados`,
  limitado a los vehículos con órdenes asignadas a él; otros roles reciben `403`.
- Ocultar una acción por rol es una medida de experiencia de usuario, **no** de
  seguridad. Cada endpoint que exponga esa acción debe repetir la comprobación en el
  servidor; confiar solo en la interfaz permite saltarse el permiso con `curl`.

### 6.2 Autorización y visibilidad de evidencias por rol

- Reutilizar `obtener_principal_actual` y `obtener_token_bearer` de
  `services/ms4_evidencias/infrastructure/dependencies.py`. **No** reimplementar la validación
  del token: `shared/auth.py` es el contrato único.
- La pertenencia de la orden al solicitante (dueño del vehículo / mecánico que
  la atiende) la decide MS2 con su `_filtro_visibilidad`: MS4 reenvía el mismo
  JWT a `GET {MS2_URL}/ordenes/{orden_id}`
  (`services/ms4_evidencias/adapters/outbound/integrations/cliente_ms2.py`, mismo contrato de MS3) —
  implementado en `routers/evidencias.py`.
- Respetar los tres filtros acumulativos del cliente: `visible_cliente = true`,
  `estado = confirmada` y `eliminada_en IS NULL`.
- Aplicar la misma no enumeración de MS2: orden o evidencia fuera del alcance →
  `404`, no `403`; en detalle/descarga el 404 de una evidencia ajena es IDÉNTICO
  al de una evidencia inexistente.
- Aplicar la regla multirol por unión, nunca por intersección.
- El administrador ve todas las evidencias, incluidas las eliminadas, y **no
  consulta a MS2** en detalle/descarga (auditoría).

## 7. Qué no autoriza este documento

- **No crea endpoints.** Ninguna fila marcada — ni 📐 autoriza una ruta.
- **No habilita roles ni permisos nuevos.** Los tres roles de `NombreRol` son los
  únicos válidos.
- **No cambia el contrato de la API.** Para rutas, cuerpos y errores ver
  [`contratos-api-gateway.md`](contratos-api-gateway.md).
- **No sustituye** la tabla «Roles y visibilidad actuales» de ese contrato, que
  describe el mismo comportamiento en el contexto de los endpoints publicados; si
  divergen, es un bug y hay que reportarlo.

## 8. Cómo mantener esta matriz

| Cambio en el código | Efecto en esta matriz |
|---|---|
| Se agrega o se cambia un endpoint | Actualizar la sección del servicio correspondiente |
| Se agrega un rol a `NombreRol` | Actualizar §3 y §4 completas |
| Cambia `_filtro_visibilidad` | Actualizar §4.3 y revisar §6 |
| Se implementa un router en MS3 o MS4 | Quitar 📐 y pasar las filas a ✅/⚠️/❌ con su endpoint |
| Cambia la visibilidad de evidencias | Actualizar §4.5 **y** `modelo-evidencias.md`, en el mismo cambio |

## 9. Auditoría contra casos de uso (2026-12-02)

Auditoría realizada sobre `DerisA` contrastando esta matriz con `Requerimientos.md`, `docs/01-arquitectura.md`, `backend/docs/contratos-api-gateway.md`, `backend/docs/maquina-estados-ordenes.md` y guards reales de routers/dependencies en MS1–MS4. Sin modificar frontend.

### Cobertura por caso de uso

| Caso de uso / RF | Recurso | Cobertura en matriz/código | Observación |
|---|---|---|---|
| RF-01/02/03/04/05 Autenticación y sesión | MS1 `/auth/*` | Cubierto | Registro, login, `/me`, JWT, 401/403/429 alineados. Cierre de sesión es cliente; token stateless. |
| RF-06/07/08 Vehículos | MS2 `/vehiculos`, `/clientes/perfil` | Cubierto parcialmente | CRUD parcial: no existe eliminar vehículo (RF-06 lo menciona); la matriz no lo declara. Lectura por patente/historial se cubre por consulta de vehículo/órdenes. |
| RF-09/10/11/12 Órdenes, estados, evidencia, decisión presupuesto | MS2 `/ordenes/*`, MS3 `/presupuestos/*`, MS4 `/evidencias/*` | Cubierto | Transiciones sensibles con operaciones específicas; evidencias y decisiones con guards por rol/propiedad/asignación. |
| RF-13/14/15 Inventario y distribuidores | MS3 `/repuestos`, `/proveedores`, `/inventario/*` | Cubierto | Catálogo, alertas/umbrales, movimientos y trazabilidad con separación Admin/Mecánico. |
| Notificaciones internas y bandeja | MS1 `/notificaciones*` | Cubierto tras auditoría | Faltaba en la matriz; se agregó §4.1.1. Son recursos propios autenticados, no por rol de negocio. |
| Nuevas atenciones post-cancelación | MS2 `/ordenes/nuevas-atenciones*` | Cubierto tras auditoría | Faltaba en la matriz; se agregó §4.3.1 con reglas Cliente propietario/Admin. |

### Hallazgos y acciones tomadas

1. **Matriz incompleta para recursos existentes (corregido en la matriz).** No incluía notificaciones/dispositivos/entregas de MS1, nuevas atenciones de MS2, ni varios endpoints de inventario/envío inicial de MS3. Se agregaron §4.1.1, §4.3.1 y filas de inventario/envío inicial en §4.4.
2. **Divergencia con `contratos-api-gateway.md` (corregido).** La sección "Roles y visibilidad actuales" solo cubría vehículos/órdenes. Se actualizó a un resumen alineado con la matriz y se agregó referencia explícita a esta matriz.
3. **Endpoints internos/servicio no son de rol de usuario (sin cambio de comportamiento).** `/interno/*` (MS1/MS2) y endpoints `include_in_schema=False` de verificación interna usan `X-Service-Token` o son internos; se documentó que quedan fuera de la matriz de roles de usuario.
4. **Brecha funcional vs RF-06 (pendiente, no es bug de permisos).** Requerimientos menciona eliminar vehículos; no hay endpoint `DELETE /api/vehiculos/{id}` ni fila en matriz. No se implementa aquí por estar fuera del alcance de auditoría.

### Verificación de esta auditoría

- Revisión de guards en: `ms1_auth/routers/auth.py`, `ms1_auth/routers/notificaciones.py`, `ms1_auth/routers/entregas_notificaciones.py`, `ms2_taller/dependencies.py`, `ms2_taller/routers/ordenes.py`, `vehiculos.py`, `clientes.py`, `nuevas_atenciones.py`, `ms3_presupuestos/dependencies.py`, `presupuestos.py`, `inventario.py`, `repuestos.py`, `proveedores.py`, `ms4_evidencias/dependencies.py`, `evidencias.py`.
- Pruebas ejecutadas: no se ejecutaron pruebas automatizadas en esta auditoría documental; se basó en inspección de código y contratos existentes. Riesgo bajo porque no se cambió lógica de backend, solo documentación.
