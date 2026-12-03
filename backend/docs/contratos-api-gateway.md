# Contratos de la API Gateway — SGTM

Este documento es el contrato único que consume el frontend web (React) y la
app móvil (Integración IV). La fuente de verdad interactiva está en el Swagger
de la Gateway: <http://localhost:8000/docs> y su versión JSON en
<http://localhost:8000/openapi.json>.

**Contrato de esta entrega: 3.1.0.** La versión efectiva de cada despliegue debe
comprobarse en su `/openapi.json`; publicar código no migra automáticamente las bases.
Copia 3.1.0 para preparar la integración sin
levantar la Gateway: [`docs/openapi/sgtm-gateway-3.1.0.json`](openapi/sgtm-gateway-3.1.0.json).
Reglas de versionado e historial: [`versionado-contrato-openapi.md`](versionado-contrato-openapi.md).

En 3.1.0, los listados operativos de MS1, MS2 y MS4 aceptan `limite` (1–100,
por defecto 50) y `desde` (≥ 0, por defecto 0), mantienen el cuerpo como arreglo
plano y publican el total en la cabecera `X-Total-Count`. Los valores fuera de
rango responden `422`. El detalle por ruta está en
[`versionado-contrato-openapi.md`](versionado-contrato-openapi.md) y en
[`docs/05-api-app-movil.md`](../../docs/05-api-app-movil.md).

En 3.0.0, `POST /api/ordenes` responde `409` si el vehículo ya tiene una orden
activa (cualquier estado salvo Entregado o Cancelado), indicando su número.
Este rechazo no genera registros. La actualización del despliegue requiere
coordinar consumidores y aplicar la migración con diagnóstico previo:
[una orden activa por vehículo](orden-activa-por-vehiculo.md).

Reglas que se aplican a todos los endpoints:

- La Gateway escucha en `/api/*` y reenvía al microservicio sin modificar el
  body, el query string ni la cabecera `Authorization`.
- Las respuestas exitosas y los errores de los microservicios pasan tal cual.
- El `Authorization: Bearer <token>` se obtiene en `POST /api/auth/login`.
- La cabecera opcional `X-Request-ID` permite rastrear una petición en la
  Gateway y en el microservicio; si no viene (o es inválida), la Gateway
  genera un UUID y lo devuelve en la respuesta.
- Errores propios de la Gateway: `RUTA_NO_ENCONTRADA` (404),
  `MICROSERVICIO_INALCANZABLE` (502), `TIEMPO_AGOTADO` (504),
  `GATEWAY_SATURADA` (503), `CUERPO_DEMASIADO_GRANDE` (413),
  `RESPUESTA_INVALIDA` (502), `SOLICITUD_INTERRUMPIDA` (400),
  `ERROR_MICROSERVICIO` y `ERROR_INTERNO` (500), todos con el cuerpo
  `{"detail": "...", "error": {"codigo", "estado", "ruta", "request_id"}}`.
  `GATEWAY_SATURADA`, `ERROR_MICROSERVICIO` y `CUERPO_DEMASIADO_GRANDE` son de
  la Semana 4/5 (mapeo de errores, cabeceras y límites de body);
  `RESPUESTA_INVALIDA` y `SOLICITUD_INTERRUMPIDA` son de la Semana 10 (ver
  `escenarios-error-gateway.md`).
- Límites de body por prefijo (checklist 4.2): la Gateway rechaza con `413`
  (`CUERPO_DEMASIADO_GRANDE`, mensaje genérico) los bodies mayores al límite
  del prefijo antes de llamar al microservicio. Si la longitud declarada
  supera el límite, puede rechazar la petición antes de leer el body. El `prefijo`
  `evidencias` admite hasta 12 MiB (multipart con foto de hasta 10 MB); el
  resto de los prefijos (JSON de MS1/MS2/MS3) admite hasta 1 MiB. Un
  `Content-Length` no numérica responde `400` (`ERROR_HTTP`).
- Errores de los microservicios: `{"detail": "mensaje"}` con su status code.
  En los `422` (validación de body en MS1/MS2), `detail` es una **lista** de
  errores de FastAPI, no un string:

  ```json
  { "detail": [ { "loc": ["body", "email"], "msg": "value is not a valid email address", "type": "value_error" } ] }
  ```

### Errores que vienen de los microservicios

Un 4xx/5xx que responde el microservicio **no es un error de la Gateway**:
- Si el body es **JSON** (`{"detail": ...}` de FastAPI) se reenvía **tal
  cual**, con su status code, para que el frontend siga leyendo `detail`.
- Si el body **no es JSON** (texto plano o HTML, típico de un proxy
  intermedio) se normaliza al formato común con el código
  `ERROR_MICROSERVICIO` y el mismo estado. Los `404` y `405` no-JSON usan
  `RUTA_NO_ENCONTRADA` y `METODO_NO_PERMITIDO` con sus mensajes habituales.
  `WWW-Authenticate` y `Retry-After` se conservan.

Fallo de red del proxy (no llega ninguna respuesta del microservicio):

| Excepción | Estado | Código |
|---|---|---|
| `ConnectError`, `ConnectTimeout` | 502 | `MICROSERVICIO_INALCANZABLE` |
| `ReadTimeout`, `WriteTimeout` | 504 | `TIEMPO_AGOTADO` |
| `PoolTimeout` | 503 | `GATEWAY_SATURADA` |
| `RemoteProtocolError`, `DecodingError` | 502 | `RESPUESTA_INVALIDA` |
| Otro `RequestError` | 502 | `MICROSERVICIO_INALCANZABLE` |

Respuesta del microservicio que no se puede usar (Semana 10): un `2xx` que
declara `Content-Type: application/json` pero cuyo body no es JSON válido se
reemplaza por `502 RESPUESTA_INVALIDA`; el body recibido no se reenvía ni se
registra. Si el cliente corta la conexión mientras la Gateway lee el body
(subida interrumpida), responde `400 SOLICITUD_INTERRUMPIDA` sin llamar al
microservicio.

### Cabeceras de la respuesta

La Gateway reenvía las cabeceras que manda el microservicio
(`WWW-Authenticate`, `Content-Disposition`, `Cache-Control`, `Set-Cookie`,
`Retry-After`, …), excepto las de conexión (*hop-by-hop*), `Content-Length`,
`Content-Encoding`, `Server`, `Date`, `X-Request-ID` (lo pone la Gateway) y
las `Access-Control-*` (el CORS lo resuelve la Gateway). Un `Location` que
apunte a la URL interna del microservicio (por ejemplo la redirección 307 de
FastAPI por la barra final) se traduce a la URL pública de la Gateway con
`/api`: `http://localhost:8002/vehiculos` → `https://<gateway>/api/vehiculos`.

## Swagger y OpenAPI (`/docs`)

La fuente interactiva del contrato es <http://localhost:8000/docs> y su versión
JSON es <http://localhost:8000/openapi.json>. Además de los esquemas, el esquema
publica **un ejemplo real por body y por respuesta**, para que el frontend y la
app móvil puedan copiar un payload sin inventarlo.

### Cobertura de la versión 3.1.0

El Swagger de la Gateway documenta **todos** los endpoints de negocio de los
cuatro microservicios (91 operaciones en 3.1.0, sin contar salud). Cubre la
gestión de usuarios y roles en MS1, la coordinación
`POST /api/ordenes/{orden_id}/envios-presupuesto` en MS2, presupuestos,
repuestos, proveedores e inventario en MS3 y evidencias en MS4.
`tests/test_gateway_openapi.py::test_cada_endpoint_de_los_cuatro_microservicios_esta_documentado`
lee el OpenAPI real de los cuatro apps y falla si un endpoint queda sin
documentar o si se documenta uno que no existe. Los contratos de MS3 son copias
en `gateway/contratos/{presupuestos,catalogo,inventario}.py` y otra prueba
compara sus campos y obligatoriedad con los modelos reales de MS3.

### Validar autenticación desde Swagger UI

En <http://localhost:8000/docs>:

1. Ejecutar `POST /api/auth/register` (público) y después `POST /api/auth/login`;
   copiar el `access_token` de la respuesta.
2. Clic en **Authorize**, esquema `bearerAuth`, y pegar **solo el token**, sin
   el prefijo `Bearer `: Swagger construye la cabecera
   `Authorization: Bearer <token>`.
3. Ejecutar una operación protegida, por ejemplo `GET /api/auth/me`: debe
   responder `200`. Sin **Authorize**, la misma operación responde `401` con
   `WWW-Authenticate: Bearer`. Las operaciones protegidas muestran el candado.

`tests/test_swagger_autenticacion.py` automatiza el flujo: valida el esquema
`http`/`bearer`/JWT que publica `/docs` y comprueba, con los cuatro
microservicios reales en proceso, que un endpoint protegido representativo por
prefijo responde `401` sin autorizar y deja de responder `401` con el token del
login.

### Respuestas reutilizables

`components.responses` publica las respuestas que se repiten en todas las
operaciones, con su cabecera `X-Request-ID` y sus ejemplos:

| Respuesta | Estado | Cuándo se usa |
|---|---|---|
| `NoAutenticado` | 401 | Falta el token, expiró o su firma no es válida (documenta `WWW-Authenticate: Bearer`) |
| `ErrorInterno` | 500 | Error no controlado de la Gateway (`ERROR_INTERNO`) o respuesta no JSON (`ERROR_MICROSERVICIO`) |
| `ServicioNoDisponible` | 502 | El microservicio no respondió |
| `GatewaySaturada` | 503 | El pool de conexiones de la Gateway está agotado |
| `TiempoAgotado` | 504 | El microservicio tardó demasiado |

Las operaciones de negocio describen el `504` de la Gateway. El `503` puede
indicar saturación de la Gateway o una dependencia fallida en el microservicio.
Por ejemplo, MS2 lo devuelve al validar un mecánico en MS1 o al consultar MS3
antes de cancelar. Revisa el cuerpo antes de elegir la acción: el error de
la Gateway incluye `error.codigo`; una aplicación de presupuesto pendiente
puede incluir un ID de operación y una ruta de reintento. El `401`, el `500` y el `502` se describen en
línea en cada operación porque no son idénticos en todas: dependen de si el error
lo genera la Gateway (`ErrorRespuesta`) o el microservicio (`ErrorDetalle`), y el
OpenAPI publica en cada caso el esquema que corresponde.

### Ejemplos nombrados

`components.examples` guarda los cuerpos reales, referenciables por nombre desde
`openapi.json`:

| Prefijo | Ejemplos |
|---|---|
| `error_*` | Los ocho errores de la Gateway: `error_ruta_no_encontrada` (404), `error_metodo_no_permitido` (405), `error_cuerpo_demasiado_grande` (413), `error_interno_gateway` (500), `error_microservicio` (respuesta no JSON), `error_microservicio_no_disponible` (502), `error_gateway_saturada` (503) y `error_tiempo_agotado` (504) |
| `detalle_*` | Los errores que responden MS1, MS2 y MS4: token ausente, token inválido, credenciales incorrectas, rol insuficiente, vehículo inexistente, perfil Cliente ausente, correo o patente ya registrados, los dos `422` de validación y los de evidencias (orden o evidencia no encontrada, tipo de archivo no permitido o contenido distinto al declarado (415), foto demasiado grande (413), archivo vacío o dañado, orden cerrada (409), presupuesto de otra orden, almacenamiento u órdenes no disponibles) |

Los mensajes de los errores de la Gateway se importan de `gateway/errores.py`, así
que el ejemplo no puede divergir del texto que la Gateway responde realmente. Los
ejemplos de los microservicios usan los `detail` exactos de MS1 y MS2 (por ejemplo
`"No tienes permiso para realizar esta operación"` en el `403` de vehículos). Los
ejemplos de órdenes son los de `shared/openapi_ordenes.py` y se conservan sin
cambios.

Ninguna URL interna (`localhost:8001`, `localhost:8002`, …) ni token real se
publica en el esquema: el `access_token` de ejemplo es un JWT ficticio que no
habilita ninguna llamada.

### Cabecera `X-Request-ID` y health checks

Todas las respuestas bajo `/api` declaran la cabecera `X-Request-ID` en el
OpenAPI, con su descripción y su ejemplo (`abc-123`); es la misma clave que viaja
en `error.request_id`. Los dos endpoints de salud muestran también sus ejemplos:
`200` con los cuatro microservicios en `ok` y el `503` con `status: degradado`
(ver la sección siguiente).

### Verificación

```bash
python -m pytest tests/test_gateway_openapi.py tests/test_gateway_openapi_ejemplos.py tests/test_gateway_openapi_evidencias.py -v
```

`tests/test_gateway_openapi_ejemplos.py` valida el documento con
`openapi-spec-validator`, comprueba que **todos** los ejemplos (incluidos los de
órdenes) cumplen el esquema que los acompaña, que no hay URLs internas ni tokens
reales y que `gateway/documentation/openapi_ejemplos.py` es idempotente. La dependencia de
desarrollo se instala con `pip install -r requirements-dev.txt`.

## Health checks (`/api/health`)

Públicos (no exigen `Authorization`) y de solo lectura: miden la salud del
sistema, no son endpoints de negocio.

### GET `/api/health`

Responde la propia Gateway, **sin consultar a los microservicios** (lo usa
la Gateway y no puede depender de que estén arriba). `200` siempre que el proceso
de la Gateway esté vivo:

```json
// Response 200
{ "status": "ok", "servicio": "gateway" }
```

### GET `/api/health/servicios`

Consulta `/health/db` de los cuatro microservicios en paralelo con un timeout
de `GATEWAY_HEALTH_TIMEOUT_SECONDS` (5 s por defecto) por servicio. `200` si
todos responden; `503` si al menos uno no lo está. Toda respuesta trae
`Cache-Control: no-store`. El body no expone URLs internas.

```json
// Response 200
{
  "status": "ok",
  "gateway": "ok",
  "servicios": {
    "ms1_auth": { "estado": "ok", "latencia_ms": 3 },
    "ms2_taller": { "estado": "ok", "latencia_ms": 4 },
    "ms3_presupuestos": { "estado": "ok", "latencia_ms": 2 },
    "ms4_evidencias": { "estado": "ok", "latencia_ms": 5 }
  }
}
```

```json
// Response 503
{
  "status": "degradado",
  "gateway": "ok",
  "servicios": {
    "ms1_auth": { "estado": "ok", "latencia_ms": 3 },
    "ms2_taller": { "estado": "ok", "latencia_ms": 4 },
    "ms3_presupuestos": { "estado": "caido" },
    "ms4_evidencias": { "estado": "sin_base", "latencia_ms": 6, "codigo_http": 503 }
  }
}
```

Estados por servicio:

- `ok` — respondió `200` a `/health/db` en menos del timeout (`latencia_ms` en
  milisegundos enteros).
- `sin_base` — el proceso responde pero su health/base falla; incluye
  `codigo_http`.
- `tiempo_agotado` — superó el timeout de 2 s.
- `caido` — sin conexión (servicio apagado o no arrancado).

### GET `/api/health/servicios/{servicio}` (diagnóstico, Semana 7)

Diagnóstico de **un** microservicio (`ms1_auth`, `ms2_taller`,
`ms3_presupuestos` o `ms4_evidencias`). Comprueba en paralelo y por separado:

| Comprobación | Camino interno | Servicios |
|---|---|---|
| `proceso` | `/health` | Los cuatro |
| `base` | `/health/db` | Los cuatro |
| `almacenamiento` | `/health/storage` (MinIO/S3) | Solo `ms4_evidencias` |

```json
{
  "servicio": "ms3_presupuestos",
  "descripcion": "Presupuestos, Repuestos, Proveedores e Inventario",
  "estado": "degradado",
  "comprobaciones": {
    "proceso": { "estado": "ok", "latencia_ms": 3 },
    "base": { "estado": "error", "latencia_ms": 15, "codigo_http": 500 }
  },
  "prefijos": ["/api/inventario", "/api/presupuesto", "/api/presupuestos", "/api/proveedores", "/api/repuestos"],
  "timeouts": { "conexion": 3.0, "lectura": 15.0, "escritura": 15.0, "health": 2.0 },
  "comprobado_en": "2026-10-31T23:40:00+00:00"
}
```

- Estado de cada comprobación: `ok`, `error` (respondió con otro código; trae
  `codigo_http`), `tiempo_agotado` o `caido`.
- `estado` general: `ok` (todo responde, `200`), `degradado` (el proceso vive
  pero falla la base o el almacenamiento, `503`) o `caido` (ni el proceso
  responde, `503`).
- `timeouts` son los que la Gateway aplica a ese servicio (incluye
  `GATEWAY_MS<n>_TIMEOUT_SECONDS` si está definido).
- Un nombre desconocido responde `404 RUTA_NO_ENCONTRADA` sin consultar a nadie.
- `Cache-Control: no-store`; no expone URLs internas (el detalle queda en el log).

Uso típico ante un `502`/`504`: consultar el diagnóstico del servicio que
aparece en el log de la Gateway para saber si cayó el proceso o una dependencia.

## Rutas de Presupuestos y Evidencias

La Gateway decide el destino por el **primer segmento** de la ruta y reenvía
el resto del camino, el query string y el body tal cual. Por eso MS3 y MS4
deben publicar sus endpoints bajo sus prefijos propios y **nunca** colgarlos
bajo `/ordenes/...`: ese prefijo resuelve a MS2.

| Prefijos | Microservicio | Ejemplo |
|---|---|---|
| `auth` | MS1 (Autenticación y Usuarios) | `/api/auth/login` → `POST /auth/login` |
| `vehiculos`, `vehiculo`, `ordenes`, `orden`, `clientes`, `mecanicos` | MS2 (Vehículos y Órdenes) | `/api/ordenes/31/mecanico` → `PUT /ordenes/31/mecanico` |
| `presupuestos`, `presupuesto`, `repuestos`, `proveedores`, `inventario` | MS3 (Presupuestos) | `/api/presupuestos` → `GET /presupuestos` |
| `evidencias`, `evidencia` | MS4 (Evidencia Multimedia) | `/api/evidencias?orden_id=31` → `GET /evidencias?orden_id=31` |

Convención que deben respetar los endpoints de la Semana 5:

- **MS4 publica todo bajo `/evidencias`**, por ejemplo `POST /evidencias`
  (subida de archivos) y `GET /evidencias?orden_id=...` (listado de una
  orden). **No existe** `GET /ordenes/{id}/evidencias`: esa ruta llegaría a
  MS2, no a MS4.
- **MS3 publica bajo sus propios prefijos**, por ejemplo
  `GET /presupuestos?orden_id=...`. Tampoco se cuelga bajo `/ordenes/...`.
- El microservicio recibe la ruta sin el prefijo `/api` (p. ej. MS4 recibe
  `/evidencias`, no `/api/evidencias`).

Nota sobre la subida de archivos: la Gateway conserva el `Content-Type` con el
`boundary` del multipart y aplica un límite de tamaño de body por prefijo
(checklist 4.2): 1 MiB para los prefijos JSON y 12 MiB para `evidencias` (foto
de hasta 10 MB + margen del multipart). Superarlo responde `413
CUERPO_DEMASIADO_GRANDE` sin llamar al microservicio. No hay streaming hacia
MS4 (riesgo 4.3 acotado por ese límite): los videos usan el flujo C (POST
prefirmado directo a MinIO, Semana 6+). Detalle en
[checklist-seguridad-evidencias.md](checklist-seguridad-evidencias.md) (4.2,
4.3 y 4.5) y `estudio-almacenamiento-objetos.md` (sección 6).

Deuda registrada (decisión pendiente): existen alias en singular
(`presupuesto`, `evidencia`, `orden`, `vehiculo`) que reenvían la ruta tal
cual, de modo que `/api/evidencia/x` llegaría a MS4 como `/evidencia/x`, una
ruta que ningún servicio expone. Se conservan por compatibilidad con MS2 (los
usa el equipo) y no se consideran contrato: MS3 y MS4 publican únicamente sus
prefijos en plural.

### POST `/api/inventario/ordenes/{orden_id}/disponibilidad`

Solo Administrador. MS3 identifica la versión aprobada vigente y suma las
cantidades de repuestos requeridas. Las cantidades de repuestos deben ser
enteras, acorde con el inventario actual; la mano de obra conserva su escala
decimal. MS3 bloquea los repuestos en orden estable, resta los compromisos
pendientes de otras órdenes al stock físico y registra movimientos de
`compromiso` solo si el stock libre cubre todas las unidades. Si una versión
aprobada reemplaza otra que ya tenía compromisos, libera el saldo anterior y
reserva el nuevo alcance en una sola transacción.

Después de reservar, MS3 envía a MS2 una clave determinista derivada de la orden
y versión. MS2 verifica esa reserva en MS3, comprueba que la orden esté en
`Esperando repuestos` y guarda el cambio a `En reparación` junto con el historial
del Administrador. Repetir la petición devuelve la misma aplicación, sin
duplicar movimientos ni historial.

```http
POST /api/inventario/ordenes/71/disponibilidad
Authorization: Bearer <token-administrador>
```

```json
{
  "clave_operacion": "disp:71:42",
  "orden_id": 71,
  "version_presupuesto": 3,
  "repuestos": [{ "repuesto_id": 8, "cantidad": 2 }],
  "aplicacion_confirmada": true
}
```

`409` informa que falta stock libre, que no hay una aprobación vigente o que
el estado de la orden ya no permite continuar. `422` rechaza cantidades de
repuestos fraccionarias. Un `503` significa que MS3 ya guardó la reserva, pero
MS2 no confirmó el cambio; debe repetirse la misma operación para completar la
transición idempotente. La reserva queda registrada para no ofrecer esas
unidades a otra orden mientras se resuelve el reintento.

## Relaciones y flujo inicial de MS2

La aplicación web y la aplicación móvil consumen estas relaciones únicamente a
través de la API Gateway. No deben conectarse directamente a MS2 ni asumir que
los identificadores de MS1 tienen claves foráneas en la base de MS2.

La cadena funcional implementada hasta Semana 3 es:

`Cliente → Vehículo → Ingreso físico → Orden de trabajo → Mecánico responsable → Estado → Historial`

### Relaciones físicas dentro de MS2

Estas relaciones tienen claves foráneas porque sus tablas viven en la misma
base PostgreSQL de MS2:

| Relación | Cardinalidad y columna física |
|---|---|
| Cliente → Vehículo | `Cliente 1:N Vehiculo`; FK `vehiculo.cliente_id` |
| Vehículo → Ingreso físico | `Vehiculo 1:N IngresoVehiculo`; FK `ingreso_vehiculo.vehiculo_id` |
| Vehículo → Orden | `Vehiculo 1:N OrdenTrabajo`; FK `orden_trabajo.vehiculo_id` |
| Ingreso físico → Orden | `IngresoVehiculo 1:N OrdenTrabajo`; FK `orden_trabajo.ingreso_id` |
| Estado → Orden | `EstadoOrden 1:N OrdenTrabajo`; FK `orden_trabajo.estado_codigo` |
| Orden → HistorialEstado | `OrdenTrabajo 1:N HistorialEstado`; FK `historial_estado.orden_id` |
| Orden → HistorialAsignacion | `OrdenTrabajo 1:N HistorialAsignacion`; FK `historial_asignacion.orden_id` |
| Orden → BitacoraOrden | `OrdenTrabajo 1:N BitacoraOrden`; FK `bitacora_orden.orden_id` |
| BitacoraOrden → BitacoraRepuesto | `BitacoraOrden 1:N BitacoraRepuesto`; FK `bitacora_repuesto.bitacora_id` |
| Estado → HistorialEstado | `estado_anterior` opcional y `estado_nuevo` obligatorio apuntan al catálogo local `estado_orden` |

Un ingreso abierto puede asociarse a más de una orden cuando una nueva atención
comienza sin que el vehículo haya salido físicamente del taller. Las órdenes y
sus historiales se conservan como trazabilidad; no se borran al cancelar.

### Referencias lógicas hacia MS1

Estas columnas guardan identificadores de usuarios administrados por MS1. No
tienen ni deben tener FK física entre bases de microservicios:

| Columna de MS2 | Referencia lógica |
|---|---|
| `cliente.usuario_id` | Usuario de MS1 dueño del perfil Cliente; es único en MS2 |
| `ingreso_vehiculo.registrado_por_id` | Usuario Administrador que registró el ingreso |
| `orden_trabajo.creado_por_id` | Usuario Administrador que creó la orden |
| `orden_trabajo.mecanico_actual_id` | Usuario que actúa como responsable actual; puede ser nulo |
| `historial_asignacion.mecanico_anterior_id` / `mecanico_nuevo_id` | Responsables anterior y nuevo |
| `historial_asignacion.administrador_id` | Administrador que asignó o reasignó |
| `historial_estado.actor_usuario_id` | Usuario que originó el cambio cuando `origen=usuario` |
| `bitacora_orden.autor_usuario_id` | Mecánico que registró la entrada de la bitácora |
| `entregado_por_id` | Usuario que registró la entrega física; lo fija `POST /api/ordenes/{id}/entrega` |
| `diagnostico_autor_id`, `devuelto_por_id` | Referencias previstas por el modelo para etapas posteriores; todavía no tienen endpoints |

Antes de asignar o reasignar, MS2 consulta `GET {MS2_MS1_URL}/auth/usuarios/{mecanico_id}`
con el mismo JWT del Administrador. Exige `id` coincidente, `is_active: true` y
`roles` que contenga `mecanico`: destino inexistente, inactivo o sin ese rol
responde `422`. MS1 no disponible o respuesta incompleta/incompatible responde
`503`, sin escrituras locales. El timeout se configura con
`MS2_MS1_TIMEOUT_SEGUNDOS` (3 segundos por defecto). No se accede a tablas de MS1.
La comprobación es puntual: no constituye una transacción distribuida con MS1.

### Alta y asignación inicial

1. Un Cliente autenticado (con su perfil preparado mediante
   `POST /api/clientes/perfil`) registra uno o varios vehículos propios.
2. Un Administrador confirma el ingreso físico al crear una orden para un
   vehículo registrado. Si ya hay un ingreso abierto, se reutiliza.
3. La orden se crea en `Recibido`, sin mecánico obligatorio, junto con su
   entrada inicial de `HistorialEstado`.
4. El Administrador asigna el primer mecánico.
5. La primera asignación cambia `Recibido → Esperando diagnóstico` y registra,
   en la misma transacción, `HistorialAsignacion` e `HistorialEstado`.
6. El Administrador puede reasignar; la reasignación registra al responsable
   anterior y al nuevo, pero conserva el estado actual.
7. Repetir exactamente el mismo responsable es idempotente y no crea otro
   cambio de historial.
8. `Entregado` y `Cancelado` son estados terminales y rechazan asignaciones o
   reasignaciones.

El [ciclo completo](ciclo-completo-orden.md) reúne las operaciones de
presupuesto, inventario, entrega y cancelación. La
[máquina de estados](maquina-estados-ordenes.md) detalla las precondiciones
y los ocho estados oficiales.

### Roles y visibilidad actuales

Resumen rápido. La referencia completa y auditada por recurso/endpoint está en
[`matriz-autorizacion-roles.md`](matriz-autorizacion-roles.md).

| Rol efectivo | Vehículos | Órdenes | Presupuestos/inventario | Evidencias | Notificaciones |
|---|---|---|---|---|---|
| Administrador | Consulta y administra el parque completo; la escritura de vehículo exige rol Cliente | Crea, ve todas, asigna/reasigna, cambia estado, entrega y confirma cancelaciones | Gestiona catálogo/stock/umbrales, envía presupuestos, confirma disponibilidad; no decide como Cliente | Sube y ve todo, incluidas eliminadas (auditoría) | Ve y gestiona su propia bandeja/dispositivos |
| Cliente | Registra, lista, consulta y modifica únicamente sus vehículos | Ve solo órdenes de sus vehículos; solicita cancelación y decide presupuestos propios | Ve sus presupuestos (sin borradores) y decide versiones enviadas; no ve catálogo | Ve solo evidencias visibles/confirmadas/no eliminadas de sus órdenes | Ve y gestiona su propia bandeja/dispositivos |
| Mecánico | Lista/consulta solo vehículos con órdenes asignadas a él; no escribe vehículos | Ve y atiende solo órdenes asignadas; registra bitácora/cambio de estado permitido | Crea/versiona/edita borradores y opera movimientos de órdenes asignadas; consulta catálogo/stock | Sube y consulta evidencias no eliminadas de órdenes que atiende | Ve y gestiona su propia bandeja/dispositivos |
| Multirol | Acumula permisos por rol; la escritura de vehículo sigue exigiendo rol Cliente | Unión de alcances; si incluye Administrador, visibilidad global | Unión de permisos permitidos por cada rol, con las restricciones de propiedad/asignación vigentes | Unión de alcances; Admin conserva auditoría global | Propia bandeja/dispositivos |

Reglas transversales: recurso inexistente o fuera de alcance puede responder `404` para no enumerar (órdenes, evidencias, nuevas atenciones). Un `403` de rol se decide antes de exponer existencia cuando corresponde. Los endpoints internos `/interno/*` no son de rol de usuario final: usan credenciales de servicio.

## Autenticación (MS1)

### POST `/api/auth/register`

Registro público de un cliente (el rol Cliente se asigna en el servidor).

| Atributo | Descripción |
|---|---|
| Auth | No requiere |
| Body | `{"email": string, "password": string (mín. 8), "full_name": string}` |
| Respuesta OK | `201` con `UsuarioRespuesta` |
| Errores | `409` correo ya registrado · `422` datos inválidos · `404/502/500` de la Gateway |

```json
// Request
{ "email": "ana@correo.cl", "password": "clave-segura-123", "full_name": "Ana Pérez" }
// Response 201
{ "id": 7, "email": "ana@correo.cl", "full_name": "Ana Pérez",
  "roles": ["cliente"], "is_active": true }
```

### POST `/api/auth/login`

Inicia sesión y entrega el token de acceso.

| Atributo | Descripción |
|---|---|
| Auth | No requiere |
| Body | `{"email": string, "password": string}` |
| Respuesta OK | `200` con `TokenRespuesta` |
| Errores | `401` credenciales inválidas · `403` la cuenta no tiene roles asignados · `422` body inválido · `429` cuenta bloqueada por intentos fallidos (cabecera `Retry-After` en segundos) · `404/502/500` de la Gateway |

```json
// Request
{ "email": "ana@correo.cl", "password": "clave-segura-123" }
// Response 200
{ "access_token": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9...", "token_type": "bearer",
  "user": { "id": 7, "email": "ana@correo.cl", "full_name": "Ana Pérez",
            "roles": ["cliente"], "is_active": true } }
```

Una cuenta a la que un administrador le retiró todos los roles responde `403`
con `{"detail": "El usuario no posee roles"}`: las credenciales son correctas,
pero el contrato del token exige un claim `roles` no vacío, así que no hay
token que emitir. No es un error del servidor (`500`) ni una credencial
inválida (`401`).

### GET `/api/auth/me`

Devuelve el usuario identificado por el token.

| Atributo | Descripción |
|---|---|
| Auth | `Authorization: Bearer <token>` |
| Body | — |
| Respuesta OK | `200` con `UsuarioRespuesta`, con `roles: []` si la cuenta ya no tiene roles |
| Errores | `401` JWT ausente o inválido · `404/502/500` de la Gateway |

```json
// Response 200
{ "id": 7, "email": "ana@correo.cl", "full_name": "Ana Pérez",
  "roles": ["cliente"], "is_active": true }
```

### Gestión de usuarios (solo Administrador)

Los cuatro endpoints siguientes son la administración de usuarios de MS1. Todos
exigen `Authorization: Bearer <token>` con rol Administrador: sin token
responden `401` y con un token de Cliente o Mecánico, `403`. El listado y el
detalle incluyen también las cuentas sin roles (`roles: []`).

#### GET `/api/auth/usuarios`

Lista todas las cuentas de MS1, activas y desactivadas, ordenadas por `id`
ascendente.

| Atributo | Descripción |
|---|---|
| Auth | `Bearer` con rol Administrador |
| Body | — |
| Respuesta OK | `200` con `UsuarioRespuesta[]` |
| Errores | `401` JWT ausente o inválido · `403` rol insuficiente · `404/502/500` de la Gateway |

```json
// Response 200
[ { "id": 7, "email": "ana@correo.cl", "full_name": "Ana Pérez",
    "roles": ["cliente"], "is_active": true },
  { "id": 9, "email": "leo@correo.cl", "full_name": "Leo Díaz",
    "roles": [], "is_active": false } ]
```

#### GET `/api/auth/usuarios/{usuario_id}`

Devuelve una cuenta concreta, activa o no.

| Atributo | Descripción |
|---|---|
| Auth | `Bearer` con rol Administrador |
| Body | — |
| Respuesta OK | `200` con `UsuarioRespuesta` |
| Errores | `401` · `403` · `404` la cuenta no existe · `404/502/500` de la Gateway |

```json
// Response 200
{ "id": 7, "email": "ana@correo.cl", "full_name": "Ana Pérez",
  "roles": ["cliente"], "is_active": true }
```

#### POST `/api/auth/usuarios/{usuario_id}/roles`

Asigna un rol restringido (`cliente`, `mecanico` o `administrador`) a una cuenta
existente. Es idempotente: repetir un rol ya asignado no lo duplica ni devuelve
error.

| Atributo | Descripción |
|---|---|
| Auth | `Bearer` con rol Administrador |
| Body | `{"rol": "administrador"}`, con `rol` entre los tres valores de `NombreRol` |
| Respuesta OK | `200` con `UsuarioRespuesta` ya actualizado |
| Errores | `401` · `403` · `404` la cuenta no existe · `422` rol desconocido · `404/502/500` de la Gateway |

```json
// Request
{ "rol": "administrador" }
// Response 200
{ "id": 7, "email": "ana@correo.cl", "full_name": "Ana Pérez",
  "roles": ["administrador", "cliente"], "is_active": true }
```

#### DELETE `/api/auth/usuarios/{usuario_id}/roles/{rol}`

Retira un rol de una cuenta existente. Es idempotente: retirar un rol que la
cuenta no tiene no cambia nada ni devuelve error. Se permite retirar el último
rol; la cuenta queda con `roles: []`.

| Atributo | Descripción |
|---|---|
| Auth | `Bearer` con rol Administrador |
| Body | — |
| Respuesta OK | `200` con `UsuarioRespuesta` ya actualizado |
| Errores | `401` · `403` · `404` la cuenta no existe · `422` rol de la ruta desconocido · `404/502/500` de la Gateway |

```json
// Response 200 (se retiró "cliente")
{ "id": 7, "email": "ana@correo.cl", "full_name": "Ana Pérez",
  "roles": [], "is_active": true }
```

Cada asignación y retirada queda registrada en `historial_rol` con el
administrador responsable y la fecha y hora; el alta inicial de `cliente` en el
registro se registra con responsable nulo (sistema).

### El JWT: claims, validación y quién las aplica

Esta sección es la **fuente de verdad** del token de acceso. La implementación
que la garantiza es [`shared/auth.py`](../shared/auth.py), un módulo puro sin
FastAPI, SQLAlchemy ni conexión a base de datos, pensado para que todos los
microservicios compartan exactamente el mismo contrato. Si este documento y el
código discrepan, el código es la referencia: no se reimplementa la validación
en otro lado.

#### Claims emitidos

`POST /api/auth/login` entrega un JWT firmado con **HS256** que contiene
exactamente tres claims:

| Claim | Tipo | Obligatorio | Contenido |
|---|---|---|---|
| `sub` | `string` | Sí | El `usuario_id` de MS1 como texto **entero positivo** (`"7"`, nunca `"usr_7"`) |
| `roles` | `list[string]` | Sí | Lista **no vacía y sin duplicados** con los roles del usuario, ordenada alfabéticamente |
| `exp` | `number` | Sí | Vencimiento en epoch seconds (por defecto 60 minutos, `MS1_JWT_EXPIRE_MINUTES`) |

Los valores de `roles` solo pueden ser `cliente`, `mecanico` o `administrador`
(enum `NombreRol`). Cualquier otro valor hace que el token sea rechazado.

Deliberadamente **no** viajan `email`, `role` (singular), `nombre` ni `iat`: la
identidad se resuelve siempre contra la base de MS1 o MS2 en el momento de la
petición, de modo que un token no queda obsoleto si el usuario cambia de correo,
nombre o roles mientras el token sigue vigente. El correo y el nombre completos
se obtienen en `GET /api/auth/me`.

> **Atención al integrarse con otros módulos:** el claim es `roles` y es una
> **lista**, aunque el usuario tenga un único rol. Un cliente que lea
> `payload.role` (singular) o que asuma un string en lugar de un array obtendrá
> `undefined` y denegará el acceso a usuarios legítimos.

#### Quién valida el token

**La Gateway no valida el JWT.** Reenvía la cabecera `Authorization` al
microservicio destino sin inspeccionarla, y por eso no lee ni necesita el secreto
de firma. Cada microservicio valida por su cuenta, y lo hace siempre con
`shared.auth.validar_token_acceso`, que:

- exige `sub` y `exp` presentes (`require_sub`, `require_exp`);
- rechaza firmas inválidas y tokens expirados con el mismo error `401`;
- devuelve un `PrincipalAutenticado` con `usuario_id: int` y
  `roles: frozenset[NombreRol]`, sin tocar la base de datos;
- no acepta un `sub` no numérico, una `roles` vacía, con duplicados o con un rol
  desconocido.

La ventaja de este diseño es que la Gateway no puede falsificar una identidad ni
filtrar el token, y que el secreto de cada microservicio se mantiene en su
propio prefijo de variables (`MS1_JWT_SECRET_KEY`, `MS2_JWT_SECRET_KEY`, …).

El secreto es obligatorio, se lee solo del entorno y debe tener **al menos 32
caracteres**: `shared/auth.py` lanza `ConfiguracionJWTError` en el arranque si
falta, es corto o si el algoritmo no es `HS256`. No debe existir un valor por
defecto en el código, porque un default conocido permitiría firmar tokens
válidos.

#### Errores de autenticación y autorización

| Situación | Respuesta |
|---|---|
| Sin cabecera `Authorization`, o con un esquema distinto de `Bearer` | `401` + `WWW-Authenticate: Bearer` |
| Token con firma inválida, expirado, o con `sub`/`roles` mal formados | `401` + `WWW-Authenticate: Bearer` |
| Token válido, pero el usuario ya no existe o está inactivo | `401` |
| Token válido, pero el principal no tiene ninguno de los roles exigidos | `403` |
| Recurso inexistente **o** ajeno al principal | `404` (se usa el mismo código para no revelar la existencia de recursos de otros) |

La distinción `401` / `403` es parte del contrato: `401` significa "identifícate
otra vez" y `403` significa "identificado, pero no te corresponde". Un cliente
que limpie la sesión ante un `401` debe ignorar los `403` y puede mostrar un
mensaje de permisos.

Para obtener las tres identidades de prueba (Cliente, Mecánico y
Administrador) existe `scripts/seed_usuarios_prueba.py`; el registro público solo
puede crear clientes, porque los roles se asignan en el servidor.

## Notificaciones (MS1)

### GET `/api/notificaciones`

Lista los avisos del usuario autenticado, ordenados desde el más reciente. Cada
usuario solo consulta su propia bandeja.

| Atributo | Descripción |
|---|---|
| Auth | `Authorization: Bearer <token>` |
| Query | `limite` opcional (1–100, por defecto 50), `offset` opcional (por defecto 0) |
| Respuesta | Lista con `notificacion_id`, `tipo`, `orden_id`, `vehiculo_id`, `titulo`, `mensaje`, `ocurrido_en` y `creado_en` |
| Error | `401` si el token falta o no es válido · `500` si MS1 no puede consultar la bandeja |

El contrato interno de MS2 es `POST /interno/eventos/ordenes/estado`, llamado
directamente al servicio MS1, fuera de la Gateway. Requiere
`X-Service-Token`, comparado en tiempo constante contra `MS1_EVENT_SHARED_SECRET`;
MS2 usa el mismo valor como `MS2_EVENT_SHARED_SECRET`. El payload versionado por
tipo `orden.estado_cambiado` lleva `evento_id` UUID estable, hora con zona,
`orden_id`, `vehiculo_id`, `cliente_usuario_id` y códigos de estado anterior y
nuevo. MS1 verifica que el destinatario sea una cuenta Cliente activa y crea un
aviso lógico una sola vez por `evento_id`; las repeticiones devuelven la misma
notificación. El mensaje lo compone MS1, no se acepta texto arbitrario del
productor.

Esta primera entrega cubre almacenamiento y consulta web de avisos. No afirma
que correo o push hayan sido enviados: requieren sus canales/proveedores y el
registro de dispositivos de Integración IV.

## Perfil Cliente (MS2)

MS1 guarda la cuenta (nombre y correo oficiales) y MS2 guarda aparte el perfil
`Cliente`: referencia lógica al usuario y teléfono opcional (sistematización
§4.1). El registro público no crea ese perfil; la web y la app lo preparan con
esta operación después del login de un Cliente y antes de usar vehículos u
órdenes. Antes de 2.2.0 solo lo creaba `scripts/seed_usuarios_prueba.py`.

### POST `/api/clientes/perfil`

Prepara el perfil Cliente del usuario del JWT. Es idempotente: repetirlo o
ejecutarlo en paralelo deja un único perfil (restricción única
`uq_cliente_usuario_id`; la llamada que pierde la carrera recupera el perfil
ganador). No modifica un perfil existente.

| Atributo | Descripción |
|---|---|
| Auth | `Authorization: Bearer <token>` con rol Cliente |
| Body | `{}` o `{"telefono": string}` (1 a 30 caracteres, sin formato prescrito). No admite `usuario_id`, `cliente_id` ni roles (`422`) |
| Respuesta OK | `201` si esta llamada creó el perfil · `200` si ya existía (sin cambios) · cuerpo `PerfilClienteRespuesta` |
| Errores | `401` JWT ausente/inválido · `403` sin rol Cliente · `409` existe con otro teléfono (no se modificó) · `422` body inválido · `500` persistencia (se puede reintentar) · `502/503/504` de infraestructura |

```json
// Request
{ "telefono": "+56 9 1234 5678" }
// Response 201 (o 200 si ya existía)
{ "cliente_id": 7, "usuario_id": 42, "telefono": "+56 9 1234 5678" }
```

Un teléfono ausente (`{}`) significa «no lo informo», no «bórralo». Si la
preparación falla, la cuenta de MS1 ya existe: el cliente reintenta la
preparación (también tras volver a iniciar sesión) y no se registra otra vez.

### GET `/api/clientes/perfil`

Consulta el perfil del usuario del JWT sin crearlo: `200` con
`PerfilClienteRespuesta`, `404` si todavía no fue preparado, `403` sin rol
Cliente. Igual que `GET /api/vehiculos`, una consulta nunca crea el perfil.

## Vehículos (MS2)

Todas requieren `Authorization: Bearer <token>`. Para registrar o editar,
el Cliente necesita su perfil local en MS2, creado con
`POST /api/clientes/perfil`. El JWT identifica al propietario. El listado
general y el detalle aplican los alcances de lectura descritos arriba.

### POST `/api/vehiculos`

Registra un vehículo del cliente autenticado.

La patente es obligatoria, no puede quedar vacía y debe ser única. Se eliminan
espacios exteriores como normalización técnica, pero no se prescribe una regex,
un largo funcional ni una combinación de letras y números. `anio` y
`kilometraje` son enteros opcionales sin rangos funcionales adicionales definidos.

| Atributo | Descripción |
|---|---|
| Auth | `Authorization: Bearer <token>` |
| Body | `{"patente": string, "marca": string, "modelo": string, "anio"?: int, "kilometraje"?: int}` |
| Respuesta OK | `201` con `VehiculoRespuesta` |
| Errores | `401` JWT ausente/inválido · `403` sin rol Cliente · `404` sin perfil Cliente local · `409` patente existente · `422` datos inválidos · `502/500` de infraestructura |

```jsonc
// Request
{ "patente": "AB1234", "marca": "Toyota", "modelo": "Corolla", "anio": 2018, "kilometraje": 45000 }
// Response 201
{ "vehiculo_id": 12, "patente": "AB1234", "marca": "Toyota", "modelo": "Corolla",
  "anio": 2018, "kilometraje": 45000 }
```

### GET `/api/vehiculos`

Administrador lista todos los vehículos del taller; Cliente lista los suyos. Un
usuario con rol Mecánico (aun con perfil Cliente activo, sin rol Cliente) recibe
`403` y usa `/api/vehiculos/asignados`.

| Atributo | Descripción |
|---|---|
| Auth | `Authorization: Bearer <token>` con rol Cliente o Administrador |
| Body | — |
| Respuesta OK | `200` con lista de `VehiculoRespuesta` |
| Errores | `401` JWT ausente/inválido · `403` sin rol Cliente o Administrador · `404` sin perfil Cliente local (rol Cliente) · `502/500` de infraestructura |

```json
// Response 200
[ { "vehiculo_id": 12, "patente": "AB1234", "marca": "Toyota", "modelo": "Corolla",
    "anio": 2018, "kilometraje": 45000 } ]
```

### GET `/api/vehiculos/asignados`

Lista los vehículos con órdenes de trabajo asignadas al Mecánico autenticado,
sin duplicados (una misma patente con varias órdenes aparece una sola vez).

| Atributo | Descripción |
|---|---|
| Auth | `Authorization: Bearer <token>` con rol Mecánico |
| Body | — |
| Respuesta OK | `200` con lista de `VehiculoRespuesta` |
| Errores | `401` JWT ausente/inválido · `403` sin rol Mecánico · `502/500` de infraestructura |

### GET `/api/vehiculos/{vehiculo_id}`

Devuelve un vehículo según el rol: el Cliente solo los propios, el
Administrador cualquiera del taller y el Mecánico solo los asignados a él.
El detalle comprueba primero Administrador, luego Cliente y finalmente el
alcance por asignación. Un Cliente + Mecánico sin rol Administrador puede
obtener `404` en el detalle de un vehículo asignado que no es suyo, aunque
figure en `GET /api/vehiculos/asignados`. Un vehículo ajeno y uno inexistente
producen el mismo `404`.

| Atributo | Descripción |
|---|---|
| Auth | `Authorization: Bearer <token>` |
| Body | — |
| Respuesta OK | `200` con `VehiculoRespuesta` |
| Errores | `401` JWT ausente/inválido · `404` inexistente o fuera del alcance del rol · `422` identificador no numérico · `502/500` de infraestructura |

### PATCH `/api/vehiculos/{vehiculo_id}`

Actualiza parcialmente un vehículo propio (enviar al menos un campo). La
patente y el propietario no son modificables después del registro.

| Atributo | Descripción |
|---|---|
| Auth | `Authorization: Bearer <token>` |
| Body | `{"marca"?: string, "modelo"?: string, "anio"?: int, "kilometraje"?: int}` |
| Respuesta OK | `200` con `VehiculoRespuesta` |
| Errores | `401` JWT ausente/inválido · `403` sin rol Cliente · `404` vehículo inexistente, ajeno o perfil local ausente · `422` datos inválidos · `502/500` de infraestructura |

```jsonc
// Request
{ "modelo": "Corolla Cross" }
// Response 200
{ "vehiculo_id": 12, "patente": "AB1234", "marca": "Toyota", "modelo": "Corolla Cross",
  "anio": 2018, "kilometraje": 45000 }
```

## Órdenes de trabajo (MS2)

Todos los endpoints requieren `Authorization: Bearer <token>`. La respuesta
`OrdenRespuesta` expone el estado actual y el responsable actual; los
historiales se consultan por separado con `GET /api/ordenes/{orden_id}/historial`:

```json
{
  "orden_id": 31,
  "vehiculo_id": 12,
  "ingreso_id": 18,
  "estado_codigo": 1,
  "mecanico_actual_id": null,
  "creado_por_id": 99,
  "creado_en": "2026-09-28T10:30:00-03:00",
  "actualizado_en": "2026-09-28T10:30:00-03:00",
  "devuelto_en": null,
  "devuelto_por_id": null
}
```

### POST `/api/ordenes`

Crea una orden para un vehículo registrado. Solo una identidad con rol
Administrador puede ejecutar la operación; el Cliente no crea directamente su
orden. El servidor controla `ingreso_id`, estado, responsable, creador, fechas e
historiales, por lo que esos campos no se aceptan en el body.

La orden se crea en `Recibido` (`estado_codigo=1`) y puede permanecer con
`mecanico_actual_id=null`. En la misma transacción se crea o reutiliza el ingreso
físico y se registra el historial inicial con el Administrador como actor. Si
no existe un ingreso abierto, se comprueba y audita el cupo diario antes de
crear el ingreso. Reutilizar un ingreso abierto no consume otro cupo. Si ya
hay una orden activa para el vehículo, MS2 responde `409` con el número de esa
orden antes de registrar otro ingreso, orden, historial o auditoría de cupo.

| Atributo | Descripción |
|---|---|
| Auth | `Authorization: Bearer <token>` con rol Administrador |
| Body | `{"vehiculo_id": int positivo}` |
| Respuesta OK | `201` con `OrdenRespuesta` |
| Errores | `401` JWT ausente/inválido · `403` sin rol Administrador · `404` vehículo inexistente · `409` orden activa, cupo diario agotado o no configurado · `422` body inválido o campos controlados · `500` persistencia · `502` MS2 no disponible |

```jsonc
// Request
{ "vehiculo_id": 12 }
```

### GET `/api/ordenes`

Lista solamente las órdenes visibles para la identidad autenticada:

- Administrador: todas las órdenes;
- Cliente: órdenes de vehículos cuyo perfil Cliente le pertenece;
- Mecánico: órdenes cuyo responsable actual coincide con su usuario;
- multirol Cliente + Mecánico: unión de ambos alcances, sin duplicados;
- multirol con Administrador: visibilidad global.

| Atributo | Descripción |
|---|---|
| Auth | `Authorization: Bearer <token>` |
| Body | — |
| Respuesta OK | `200` con lista de `OrdenRespuesta` |
| Errores | `401` JWT ausente/inválido · `500` consulta · `502` MS2 no disponible |

### GET `/api/ordenes/vehiculo/{vehiculo_id}/historial`

Consulta en MS2 el historial de órdenes de un vehículo con paginación en el
servidor. Ordena por `creado_en` descendente y usa `orden_id` descendente para
desempatar. `limit` acepta de 1 a 100 (por defecto 20) y `offset` desde 0
(por defecto 0). La respuesta incluye `items`, `total`, `limit` y `offset`.

- Administrador: consulta cualquier vehículo existente.
- Cliente: consulta un vehículo propio; si no tiene órdenes recibe `items: []`.
- Mecánico: consulta únicamente órdenes actualmente asignadas a él; el vehículo
  debe tener al menos una orden asignada para ser visible.
- Multirol: combina los alcances existentes; Administrador conserva visibilidad
  global.

Un vehículo inexistente o fuera del alcance responde `404`, igual que el
detalle de vehículo.

| Atributo | Descripción |
|---|---|
| Auth | `Authorization: Bearer <token>` |
| Parámetros | `vehiculo_id` en ruta; `limit` y `offset` opcionales |
| Respuesta OK | `200` con `{ "items": [OrdenRespuesta], "total": 3, "limit": 20, "offset": 0 }` |
| Errores | `401` JWT ausente/inválido · `404` vehículo inexistente o no visible · `422` parámetros inválidos · `500` consulta · `502` MS2 no disponible |

### GET `/api/ordenes/{orden_id}`

Devuelve una orden solo si es visible conforme a las mismas reglas del listado.
Una orden ajena y una inexistente se responden de manera indistinguible.
El parámetro opcional `solo_propietario=true` exige rol Cliente y propiedad,
incluso si el JWT también incluye roles de personal. MS3 lo usa antes de guardar
una decisión del cliente; la visibilidad administrativa no permite decidir por otro.
Cuando MS2 confirma propiedad incluye `X-Orden-Propiedad-Verificada: true`.
MS3 exige esa confirmación: un `200` de una versión anterior que ignore la query
no autoriza a guardar una decisión.

| Atributo | Descripción |
|---|---|
| Auth | `Authorization: Bearer <token>` |
| Body | — |
| Respuesta OK | `200` con `OrdenRespuesta` |
| Errores | `401` JWT ausente/inválido · `404` orden inexistente o no visible · `422` ID o query inválidos · `500` consulta · `502` MS2 no disponible |

### PUT `/api/ordenes/{orden_id}/mecanico`

Asigna o reasigna el responsable actual. Solo un Administrador puede ejecutar
la operación y un usuario que además tiene rol Mecánico no puede asignarse a sí
mismo.

En la primera asignación de una orden `Recibido`, MS2 actualiza la orden a
`Esperando diagnóstico` (`estado_codigo=2`) y registra `HistorialAsignacion` e
`HistorialEstado` en la misma transacción. Una reasignación posterior conserva
el estado y registra únicamente el cambio de responsable. Repetir el mismo
`mecanico_id` es idempotente. `Entregado` y `Cancelado` rechazan asignaciones y
reasignaciones.

| Atributo | Descripción |
|---|---|
| Auth | `Authorization: Bearer <token>` con rol Administrador |
| Body | `{"mecanico_id": int positivo, "observacion"?: string no vacío}` |
| Respuesta OK | `200` con `OrdenRespuesta` |
| Errores | `401` JWT ausente/inválido · `403` sin rol Administrador · `404` orden inexistente · `409` autoasignación, estado terminal, capacidad no configurada o límite alcanzado · `422` body inválido o destino inválido · `500` persistencia · `502` MS2 no disponible · `503` MS2 no pudo validar el destino con MS1 |

```jsonc
// Request
{ "mecanico_id": 50, "observacion": "Asignación inicial" }
// Response 200 en primera asignación
{
  "orden_id": 31,
  "vehiculo_id": 12,
  "ingreso_id": 18,
  "estado_codigo": 2,
  "mecanico_actual_id": 50,
  "creado_por_id": 99,
  "creado_en": "2026-09-28T10:30:00-03:00",
  "actualizado_en": "2026-09-28T10:35:00-03:00",
  "devuelto_en": null,
  "devuelto_por_id": null
}
```

`mecanico_id` sigue siendo una referencia lógica a MS1. Antes de cualquier
escritura se valida su existencia, actividad y rol mediante la API de MS1 con el
JWT del Administrador: `422` si el destino no cumple, `503` si no puede validarse.
Los rechazos conservan el responsable, el estado, los historiales de cambio
y el outbox. Un rechazo por capacidad puede dejar un registro de validación.
Antes de cambiar el responsable, MS2 valida el máximo configurable de órdenes
activas del mecánico de destino. Se cuentan sus órdenes asignadas cuyo estado no
sea `Entregado` ni `Cancelado`; una orden `Recibido` sin asignar no consume
capacidad. La reasignación solo se confirma si el destino tiene cupo y el cambio
se serializa junto con las demás asignaciones mediante la fila de configuración.
Cada validación aceptada o rechazada queda registrada en el historial de MS2.

### Solicitudes de nueva atención (Entrega B)

La solicitud es una entidad propia de MS2, distinta de los ocho estados de una
orden. No reserva hora ni crea una orden o ingreso, no ocupa capacidad de un
mecánico y no consume cupo diario. Puede solicitarse antes o después de devolver
el vehículo. Backend y web integrados localmente en 3.0.0, pendientes de publicación.

El portal Cliente exige `solo_propietario=true` al cargar el antecedente, incluso
en cuentas multirrol. No ofrece el formulario basándose solo en una copia en caché.

| Operación | Contrato |
|---|---|
| `POST /api/ordenes/{orden_id}/nueva-atencion` | Cliente propietario, incluso multirrol. Body `{"descripcion":"..."}`, recortado, no vacío, máximo 2000 caracteres, sin extras. `201` nueva; `200` pendiente con idéntica descripción; `403` sin Cliente; `404` inexistente/ajena; `409` antecedente no Cancelado u otra pendiente/aceptada; `422` datos inválidos. |
| `GET /api/ordenes/nuevas-atenciones` | Cliente propias; Administrador todas, incluso multirrol; Mecánico sin esos roles recibe `403`. Filtros opcionales `situacion`, `orden_cancelada_id`, `orden_generada_id`. `limit` 1–100 (20 por defecto), `offset` no negativo (0). `200` con `{items,total,limit,offset}`, fecha e ID descendentes. Lista vacía válida; filtros inválidos `422`. |
| `GET /api/ordenes/nuevas-atenciones/{solicitud_id}` | Cliente propietario o Administrador. `200` entidad; `403` sin esos roles; `404` inexistente/ajena; ID inválido `422`. |

Todas requieren JWT (`401` inválido) y pueden responder `500` de persistencia,
con rollback completo en el alta. Errores de Gateway conservan su formato.
Las referencias de usuario y las fechas no se aceptan en el body.

La entidad siempre serializa: `solicitud_id`, `orden_cancelada_id`, `vehiculo_id`,
`cliente_usuario_id`, `descripcion`, `solicitada_en`, `situacion`, `respuesta`,
`revisor_id`, `revisada_en`, `orden_generada_id`. Situaciones: `pendiente`,
`aceptada`, `rechazada`. Los últimos cuatro campos son nulos al crear.

Una pendiente o aceptada bloquea otra sobre el mismo antecedente, aunque la
aceptada ya tenga orden generada (índice A). Tras un rechazo se permite una
nueva conservando la anterior. Si una orden generada se cancela, la siguiente
solicitud corresponde a esa orden, sin reabrir la anterior. La revisión y la
generación se agregan en C, descrita a continuación.

Tabla nueva: `solicitud_nueva_atencion`, migración `0014_nueva_atencion_ms2`.
FK físicas solo a orden/vehículo de MS2, `ON DELETE RESTRICT`, con índices.
Cliente y revisor son IDs lógicos de MS1. Restricciones de descripción, situación,
revisión y vínculo coherentes; índice único parcial para no rechazadas. El alta
bloquea vehículo antes que orden para coordinarse con devoluciones y altas.
La migración no corrige datos existentes y se prueba en bases descartables.

### Revisión y generación administrativa (Entrega C)

Backend local en 3.0.0, pendiente de integración web y publicación. Ambas
operaciones exigen Administrador, incluso multirrol, y un ID positivo. Admiten
autorrevisión de Cliente+Administrador. Cliente/Mecánico sin Administrador
reciben `403`; JWT inválido `401`; solicitud inexistente `404`; datos inválidos
`422`; fallo de persistencia `500` con rollback.

| Operación | Contrato |
|---|---|
| `POST /api/ordenes/nuevas-atenciones/{solicitud_id}/revision` | Body `{"decision":"aceptada","respuesta":"..."}`; también admite `decision: "rechazada"`. Respuesta recortada y no vacía, sin máximo adicional ni campos extra. `200` con la solicitud. Repetición idéntica conserva fecha y revisor; otro contenido confirmado responde `409`. |
| `POST /api/ordenes/nuevas-atenciones/{solicitud_id}/orden` | Body `{}` obligatorio. `201` con `{solicitud,orden}` guardadas juntas. Reintento `200` con la misma asociación y estado actual de la orden. `409` sin aceptación, antecedente incompatible, otra orden activa o rechazo de cupo. |

La orden nueva nace Recibido y sin mecánico. Se reutiliza el ingreso abierto o
se valida el cupo para uno nuevo; no se exige devolución previa. Se guardan
ingreso cuando corresponde, orden, historial inicial, outbox y vínculo en un
commit. Un rechazo de cupo revierte todo y luego conserva su validación original
en una transacción propia. No reabre la orden anterior ni asigna mecánico.
El GET de la solicitud permite comprobar el vínculo ante una respuesta perdida.

La revisión confirma su auditoría del JWT/servidor y un evento de outbox juntos.
El worker envía `nueva_atencion.revisada` al receptor interno de MS1
`/interno/eventos/nuevas-atenciones/revision`, con secreto de servicio y UUID de
idempotencia. MS1 valida Cliente activo y guarda un aviso en su bandeja. La
respuesta pública de `/api/notificaciones` no cambia; el título informa aceptada
o rechazada y el mensaje indica la solicitud. No se publica una transición de
estado ficticia. Si MS1 falla, el worker reintenta sin revertir la revisión ni
duplicar el aviso lógico. Requiere worker habilitado y despliegue del receptor.
Correo y push quedan fuera de esta entrega. No hay migraciones nuevas en C.

### POST `/api/ordenes/{orden_id}/entrega`

Registra la entrega física de una orden que se encuentra en `Listo`. Solo un
Administrador puede confirmarla. MS2 obtiene el usuario responsable desde el
JWT y la fecha/hora desde la base de datos; actualiza `OrdenTrabajo`, completa
`entregado_en` y `entregado_por_id`, cierra el ingreso con la misma fecha en
`IngresoVehiculo.salida_en` y agrega `HistorialEstado` en una sola
transacción. Si la respuesta se pierde y se repite la petición, devuelve el
registro original sin cambiar la fecha ni duplicar el historial.

| Atributo | Descripción |
|---|---|
| Auth | `Authorization: Bearer <token>` con rol Administrador |
| Body | Opcional: `{ "observacion": "Entregado al cliente" }`; rechaza texto vacío |
| Respuesta OK | `200` con los campos de `OrdenRespuesta`, `entregado_en`, `entregado_por_id` e `historial_id` |
| Errores | `401` JWT ausente/inválido · `403` sin rol Administrador · `404` orden inexistente · `409` estado distinto de `Listo` o ingreso incompatible con la salida · `422` observación vacía · `500` persistencia o auditoría inconsistente |

Una repetición válida devuelve la misma respuesta de entrega. El `PATCH`
genérico sigue rechazando `Listo → Entregado`; tampoco permite registrar como
entregada la devolución física de una orden cancelada.

Una entrega histórica con auditoría válida se devuelve tal como está. Si le
falta `salida_en`, el reintento no inventa una fecha ni repara ese dato: requiere
un diagnóstico y una corrección histórica acordada por separado.

### POST `/api/ordenes/{orden_id}/devolucion`

Administrador, incluido multirrol; body obligatorio `{}` sin campos extra.
La orden debe estar Cancelada (8) y su ingreso abierto sin otra orden activa.
Guarda `devuelto_en`, `devuelto_por_id` y `IngresoVehiculo.salida_en` en una
transacción, con la misma fecha de base de datos y la identidad del JWT.
Conserva Cancelado: no escribe historial de transición ni publica un cambio
de estado ficticio. Cancelar por sí solo no cierra el ingreso.

`200` devuelve `DevolucionOrdenRespuesta`: todos los campos de `OrdenRespuesta`,
con `devuelto_en` y `devuelto_por_id` no nulos. El reintento devuelve la fecha
y responsable originales, incluso si después se creó otra atención en un
ingreso nuevo. Los GET de detalle, listado e historial por vehículo siempre
incluyen esos dos campos (nulos cuando no hay devolución).

Errores: `401` JWT inválido; `403` sin Administrador; `404` orden inexistente;
`409` estado/ingreso incompatible, ingreso cerrado o devolución histórica
incompleta; `422` identificador no positivo o body inválido; `500` persistencia
con rollback completo. Si otra orden del mismo ingreso sigue activa, el `409`
indica su número. Su posterior entrega cierra el ingreso; no se atribuye una
devolución a las órdenes canceladas que lo compartían.

Alta y salida bloquean primero el vehículo. Así, si gana la salida, la siguiente
alta crea otro ingreso y valida el cupo; si gana un alta sobre una cancelada,
reutiliza el ingreso y la devolución queda impedida por la nueva orden activa.
El cupo cuenta ingresos registrados por jornada: una salida no lo descuenta.
No se corrigen datos históricos automáticamente.

### GET y PUT `/api/ordenes/configuracion/capacidad/mecanicos`

Permiten consultar y modificar el límite de órdenes activas por mecánico. Ambas
operaciones requieren JWT con rol Administrador. El `PUT` acepta un entero
positivo y conserva valor anterior, nuevo, administrador y fecha/hora. Si el
límite se reduce por debajo de la carga actual, la respuesta informa los
mecánicos sobre el nuevo límite; sus órdenes existentes no se cancelan ni se
desasignan, y las operaciones que aumenten una carga ya excedida se rechazan.

```http
PUT /api/ordenes/configuracion/capacidad/mecanicos
{ "max_ordenes_activas": 5 }
```

La respuesta incluye `max_ordenes_activas`, `actualizado_por_id`,
`actualizado_en` y `mecanicos_sobre_limite` (`mecanico_id` y `ordenes_activas`).
Si el límite aún no se configuró, el valor es `null` y las asignaciones o
reasignaciones se rechazan con `409` hasta que un Administrador lo establezca.
Un valor igual al actual no genera una nueva fila de historial. GET y PUT
responden `200` al tener éxito, `401` por JWT ausente o inválido y `403` si
falta el rol Administrador. El PUT responde `422` ante valores como `0`,
`1.5` o `"5"`: el límite es un entero estricto positivo.

### GET y PUT `/api/ordenes/configuracion/capacidad/ingresos-diarios`

Permiten consultar y modificar el máximo de ingresos físicos del taller por
jornada. Ambas operaciones requieren JWT con rol Administrador. El `PUT` acepta
un entero positivo en `max_ingresos_diarios` y conserva valor anterior, nuevo,
administrador y fecha/hora. La respuesta incluye la jornada local actual, los
ingresos ya registrados y `sobre_limite`; si el límite se reduce por debajo del
uso actual, no elimina ingresos y rechaza nuevas entradas físicas.

```http
PUT /api/ordenes/configuracion/capacidad/ingresos-diarios
{ "max_ingresos_diarios": 12 }
```

El conteo usa `MS2_TIMEZONE` (`America/Santiago` por defecto) y abarca todos los
ingresos físicos registrados en esa jornada, aunque el vehículo haya salido o
su orden se haya cancelado. Crear otra orden mientras el vehículo conserva un
ingreso abierto reutiliza esa estancia y no consume un cupo adicional. Antes
del primer ingreso, el Administrador debe configurar el límite; de lo
contrario, `POST /api/ordenes` responde `409` si debe abrir un ingreso.
Las validaciones de cupo aceptadas y rechazadas quedan auditadas en MS2. GET y
PUT devuelven `200` al tener éxito, `401` por JWT inválido o ausente y `403`
sin Administrador. Un límite distinto de un entero estricto positivo devuelve
`422` en el PUT.

### GET `/api/ordenes/{orden_id}/historial`

Devuelve el historial completo de estados con el actor, origen y observación.
Reutiliza la visibilidad del detalle: Administrador ve todas las órdenes,
Cliente las de sus vehículos y Mecánico las actualmente asignadas; multirol
combina los alcances. Una orden ajena y una inexistente responden el mismo `404`.

Ordena por `fecha_hora ASC` y, si coinciden las fechas, por `historial_id ASC`.
Incluye el registro inicial (`estado_anterior=null`). Una orden visible sin
registros devuelve `[]`; la consulta no crea ni modifica datos.

Cada registro contiene `historial_id`, `orden_id`, `estado_anterior` (código o
`null`), `estado_nuevo` (código), `actor_usuario_id` (referencia lógica a MS1 o
`null` para origen `sistema`), `fecha_hora`, `origen` (`usuario` o `sistema`) y
`observacion` (texto o `null`). El actor es quien originó el cambio, no
necesariamente el mecánico asignado. No se consultan nombres en MS1.

| Atributo | Descripción |
|---|---|
| Auth | `Authorization: Bearer <token>` |
| Body | — |
| Respuesta OK | `200` con lista de `HistorialEstadoRespuesta` |
| Errores | `401` JWT ausente/inválido · `404` orden inexistente o no visible · `422` identificador inválido · `500` consulta · `502` MS2 no disponible |

```jsonc
// Response 200
[
  { "historial_id": 40, "orden_id": 31, "estado_anterior": null, "estado_nuevo": 1,
    "actor_usuario_id": 99, "origen": "usuario", "fecha_hora": "2026-09-28T10:30:00-03:00",
    "observacion": null },
  { "historial_id": 41, "orden_id": 31, "estado_anterior": 1, "estado_nuevo": 2,
    "actor_usuario_id": 99, "origen": "usuario", "fecha_hora": "2026-09-28T11:00:00-03:00",
    "observacion": "Asignación inicial" }
]
```

### GET `/api/ordenes/{orden_id}/bitacora`

Devuelve la bitácora de trabajo del mecánico: las observaciones y acciones
registradas para la orden, cada una con su autor y, en las acciones, los
repuestos utilizados. A diferencia del historial, una entrada **no** exige un
cambio de estado (RF-11).

Reutiliza la visibilidad del detalle: Administrador ve todas las órdenes,
Cliente las de sus vehículos y Mecánico las actualmente asignadas; una orden
ajena y una inexistente responden el mismo `404`. Ordena por `creado_en ASC` y,
si coinciden las fechas, por `bitacora_id ASC`. Una orden visible sin entradas
devuelve `[]`.

Cada entrada contiene `bitacora_id`, `orden_id`, `autor_usuario_id` (referencia
lógica a MS1), `tipo` (`observacion` o `accion`), `descripcion`, `creado_en` y
`repuestos` (lista, `[]` en observaciones). Cada repuesto trae `nombre` y
`cantidad`; son texto libre: MS2 **no** referencia el catálogo de MS3 (§8).

| Atributo | Descripción |
|---|---|
| Auth | `Authorization: Bearer <token>` |
| Body | — |
| Respuesta OK | `200` con lista de `BitacoraRespuesta` |
| Errores | `401` JWT ausente/inválido · `404` orden inexistente o no visible · `422` identificador inválido · `500` consulta · `502` MS2 no disponible |

```json
// Response 200
[
  { "bitacora_id": 77, "orden_id": 31, "autor_usuario_id": 50, "tipo": "accion",
    "descripcion": "Se reemplazaron las pastillas delanteras",
    "creado_en": "2026-09-28T12:15:00-03:00",
    "repuestos": [ { "nombre": "Pastillas de freno", "cantidad": 2 } ] }
]
```

### POST `/api/ordenes/{orden_id}/bitacora`

Registra una entrada de la bitácora del mecánico responsable. `tipo` es
`observacion` (nota libre) o `accion` (trabajo realizado). Solo una acción puede
declarar `repuestos`; enviarlos con `tipo=observacion` responde `422`. El
`autor_usuario_id` y `creado_en` los fija el servidor desde el JWT.

| Atributo | Descripción |
|---|---|
| Auth | `Authorization: Bearer <token>` con rol Mecánico asignado |
| Body | `{"tipo": "observacion"\|"accion", "descripcion": string no vacío, "repuestos"?: [{"nombre": string 1..120, "cantidad": int > 0}]}` (máx. 50 repuestos) |
| Respuesta OK | `201` con `BitacoraRespuesta` |
| Errores | `401` JWT ausente/inválido · `403` sin rol Mecánico o no asignado · `404` orden inexistente · `422` body inválido (repuestos en una observación, cantidad ≤ 0, etc.) · `500` persistencia · `502` MS2 no disponible |

```json
// Request
{ "tipo": "accion", "descripcion": "Se reemplazaron las pastillas delanteras",
  "repuestos": [ { "nombre": "Pastillas de freno", "cantidad": 2 } ] }
// Response 201
{ "bitacora_id": 77, "orden_id": 31, "autor_usuario_id": 50, "tipo": "accion",
  "descripcion": "Se reemplazaron las pastillas delanteras",
  "creado_en": "2026-09-28T12:15:00-03:00",
  "repuestos": [ { "nombre": "Pastillas de freno", "cantidad": 2 } ] }
```

### Coordinación de decisiones de presupuesto (SCRUM-438)

Las tres rutas requieren JWT con rol Cliente. La solicitud de aplicación solo
admite una referencia; MS2 obtiene los hechos directamente de MS3 y también
comprueba el propietario actual de la orden. El actor procede del JWT y debe
coincidir con el cliente que decidió.

| Método y ruta | Contrato |
|---|---|
| `GET /api/presupuestos/decisiones/{decision_id}` | Solo el cliente responsable: `decision_id`, `orden_id`, `cliente_usuario_id`, `decision`, `primera_decision`, `repuestos_disponibles` y `motivo`. Disponibilidad guardada al decidir; `null` en rechazos. |
| `POST /api/ordenes/{orden_id}/decisiones-presupuesto` | Body `{"decision_id": int positivo}`. Verifica en MS3 y deriva el evento en MS2. No acepta actor, destino ni stock. |
| `POST /api/presupuestos/decisiones/{decision_id}/aplicacion` | Sin body. Reintenta la aplicación de la decisión existente, sin decidir otra vez. |

La aplicación y su reintento responden `200` con `decision_id`, `orden_id`,
`estado_aplicado` e `historial_id`. Repetir la misma decisión devuelve su
aplicación original, aunque el estado actual de la orden sea posterior.
El historial público mantiene sus campos actuales; la referencia de idempotencia
no agrega un campo al endpoint de historial.

El `POST .../versiones/{numero}/decision` de MS3 persiste primero la decisión y
solicita aplicar su efecto inicial en MS2. En éxito (`201`), incorpora
`decision_id` y `aplicacion_en_orden` al resultado. Para la primera aprobación,
MS3 evalúa el stock libre y guarda el resultado. Con stock suficiente,
registra los compromisos necesarios en la misma transacción que la decisión
y MS2 aplica `En reparación`. Si falta stock, MS3 no crea una reserva parcial
y MS2 aplica `Esperando repuestos`. El rechazo inicial
antes de cualquier aprobación lleva a `Cancelado`, guardando decisión, motivo e
historial. La aplicación/reintento no vuelve a decidir ni duplica el historial.

Las modificaciones posteriores son independientes de esa transición inicial:
enviar o rechazar una modificación no cancela la orden ni invalida el alcance ya
autorizado; aprobar otra versión tampoco vuelve a aplicar el evento inicial. La
modificación y su decisión quedan en MS3. Cuando la nueva aprobación cuenta
con stock para su alcance pendiente, MS3 ajusta la reserva a lo aprobado.
Con stock insuficiente conserva la reserva anterior. La decisión posterior
no vuelve a ejecutar la transición inicial de MS2.

Si el efecto no se confirma, MS3 responde `503`: la decisión queda guardada.
El body contiene `detail`, `decision_id`, `orden_id`, `decision_registrada=true`,
`aplicacion_confirmada=false`, `reintento`, `estado_ms2` y `detalle_ms2` (los dos
últimos pueden ser `null` cuando no se recibió una respuesta). Un timeout puede
ocurrir después del commit de MS2; se reintenta la misma ID, nunca otra decisión.

Errores comunes: `401` JWT ausente/inválido, `403` sin rol Cliente, `404` recurso
inexistente/ajeno y `422` datos inválidos. MS2 agrega `409` por estado/evento
incompatible o modificación y `503` por verificación fallida de MS3. Consultar
una aprobación histórica sin evaluación de stock devuelve `409`.
Cada servicio escribe en su propia transacción. Reintentar solo la aplicación
en MS2 conserva la evaluación y los compromisos ya registrados por MS3.

### PATCH `/api/ordenes/{orden_id}/estado`

Cambia el estado de una orden validando rol, catálogo oficial (1 a 8) y la
transición declarada por el dominio. Solo permite `5 → 6` al Mecánico asignado;
esta llamada registra el cambio y el historial, pero todavía no comprueba el
término del alcance autorizado. Una identidad que también sea Administrador
solo puede finalizar si tiene rol Mecánico y es el responsable asignado.

Las transiciones `1 → 2`, `2 → 3` y `3 → 4/5/8` requieren las operaciones
específicas de asignación, envío inicial y decisión verificada. El `PATCH`
devuelve `409` para esos pares, incluso si el usuario tiene varios roles.
También devuelve `409` para `4 → 5`, `6 → 7` y los cambios genéricos a
`Cancelado`. Usa los endpoints específicos de disponibilidad, entrega,
decisión de rechazo o confirmación de solicitud, según el hecho que corresponda.
Los rechazos conservan estado e historial. `Entregado` y `Cancelado` son
terminales. El cambio válido guarda estado e historial en una transacción.

Para un par estructuralmente válido hacia `Cancelado`, la validación devuelve
`422` si falta la observación y `409` si se aporta un motivo válido. Para
`Listo` la observación es opcional, admite `null` y, si se envía como texto,
debe contener caracteres distintos de espacios.

| Atributo | Descripción |
|---|---|
| Auth | `Authorization: Bearer <token>` con rol Administrador o Mecánico asignado; para `5 → 6` se exige el segundo |
| Body | `{"estado_destino": int positivo, "observacion"?: string no vacío}`; obligatoria si el destino es `Cancelado` |
| Respuesta OK | `200` con `OrdenRespuesta` |
| Errores | `401` JWT ausente/inválido · `403` actor sin autorización para el recurso o finalización por alguien distinto del Mecánico asignado · `404` orden inexistente · `409` transición no permitida, terminal, protegida por operación específica o sin precondición funcional verificable · `422` estado de destino desconocido o body inválido (incluido motivo de cancelación ausente) · `500` persistencia · `502` MS2 no disponible |

```jsonc
// Request
{ "estado_destino": 6, "observacion": "Trabajo autorizado finalizado" }
// Response 200
{ "orden_id": 31, "vehiculo_id": 12, "ingreso_id": 18, "estado_codigo": 6,
  "mecanico_actual_id": 50, "creado_por_id": 99,
  "creado_en": "2026-09-28T10:30:00-03:00", "actualizado_en": "2026-09-28T11:00:00-03:00",
  "devuelto_en": null, "devuelto_por_id": null }
```

### POST `/api/ordenes/{orden_id}/cancelacion`

El Cliente propietario solicita la cancelación antes de la primera aprobación.
MS2 valida propiedad y estado `Recibido`, `Esperando diagnóstico` o `Esperando
aprobación de presupuesto`, consulta MS3 para descartar una aprobación inicial
persistida y crea una solicitud pendiente. El estado e historial de la orden no
cambian en esta operación. Repetir el mismo motivo devuelve la solicitud
existente (`200`); un motivo distinto para la misma orden responde `409`.

| Atributo | Descripción |
|---|---|
| Auth | `Authorization: Bearer <token>` con rol Cliente propietario |
| Body | `{"motivo": string no vacío}` |
| Respuesta OK | `201` con `SolicitudCancelacionRespuesta`; `200` si ya existía la misma solicitud |
| Errores | `401` JWT ausente/inválido · `403` sin rol Cliente · `404` orden inexistente o ajena · `409` estado no cancelable, solicitud distinta ya registrada o aprobación inicial existente · `422` motivo vacío · `500` persistencia · `503` MS3 no disponible |

La respuesta contiene `solicitud_id`, `orden_id`, `cliente_usuario_id`,
`estado_al_solicitar`, `motivo`, `estado` (`pendiente` al crear),
`solicitada_en`, `administrador_id` y `confirmada_en`. Un reintento con
el mismo motivo después de confirmar devuelve la misma solicitud en
`confirmada`, con los datos de revisión conservados.

### GET `/api/ordenes/cancelaciones/pendientes`

Solo Administrador. Devuelve las solicitudes pendientes ordenadas por fecha para
su revisión. No modifica la orden.

| Atributo | Descripción |
|---|---|
| Auth | `Authorization: Bearer <token>` con rol Administrador |
| Respuesta OK | `200` con lista de `SolicitudCancelacionRespuesta` |
| Errores | `401` JWT ausente/inválido · `403` sin rol Administrador |

### POST `/api/ordenes/{orden_id}/cancelacion/confirmacion`

Solo Administrador. Requiere una solicitud pendiente, que la orden continúe en
uno de los estados cancelables y que MS3 todavía no registre una aprobación
inicial. La comprobación se repite al confirmar para cubrir aprobaciones
registradas mientras la solicitud esperaba revisión. Estado, solicitante,
Administrador confirmante y el historial se guardan en una transacción local.
Repetir una confirmación ya aplicada devuelve la orden sin duplicar historial.

| Atributo | Descripción |
|---|---|
| Auth | `Authorization: Bearer <token>` con rol Administrador |
| Body | Sin body |
| Respuesta OK | `200` con `OrdenRespuesta` en estado `Cancelado` |
| Errores | `401` JWT ausente/inválido · `403` sin rol Administrador · `404` orden inexistente · `409` sin solicitud pendiente, orden ya avanzada o aprobación inicial registrada · `500` persistencia · `503` MS3 no disponible |

El rechazo de un presupuesto inicial sigue su propio endpoint de decisión: el
Cliente confirma el rechazo y la integración MS3–MS2 lo aplica sin usar este
flujo administrativo. En ambas rutas, la transición deja el motivo como
`historial_estado.observacion`. La procedencia se conserva en la decisión
de MS3 o en la solicitud de MS2. Para compromisos manuales previos, véase
[el caso de inventario del ciclo completo](ciclo-completo-orden.md#rechazo-inicial-y-cancelación-independiente).

Una ruta con un ID no numérico, como
`POST /api/ordenes/invalido/cancelacion/confirmacion`, devuelve `422` con
`detail[0].loc = ["path", "orden_id"]`. Esta respuesta falta en el OpenAPI
3.1.0 para esa operación. Ver
[registro de diferencias](diferencias-contrato-consumo-real.md#revisión-del-contrato-310-scrum-728).

## Evidencias multimedia (MS4)

Fotos y videos asociados a una orden de trabajo (diagnóstico, presupuesto,
reparación y entrega). El archivo vive en el almacenamiento de objetos
(MinIO/S3, bucket privado) y sus datos en la base de MS4. Todos los endpoints
requieren `Authorization: Bearer <token>`; MS4 valida el JWT y, antes de leer
o guardar nada, pregunta a MS2 si la orden es visible para ese usuario
reenviando el **mismo** token.

```json
// EvidenciaRespuesta
{
  "evidencia_id": "3f2b8c1e-5d4a-4e6b-9c7d-1a2b3c4d5e6f",
  "orden_id": 31,
  "presupuesto_id": null,
  "contexto": "diagnostico",
  "tipo_archivo": "foto",
  "visible_cliente": false,
  "estado": "confirmada",
  "nombre_original": "frenos delanteros.jpg",
  "content_type": "image/jpeg",
  "tamano_bytes": 482133,
  "creada_en": "2026-10-07T10:15:00-03:00"
}
```

La respuesta **nunca** incluye la clave del objeto en el almacenamiento, el
SHA-256 ni el autor: son datos internos. Para mostrar o bajar el archivo se pide
una URL de descarga (ver más abajo).

Quién ve qué (resumen de `matriz-autorizacion-roles.md` §4.5):

| Rol | Subir | Consultar y descargar |
|---|---|---|
| Cliente | ❌ `403` | Solo de sus órdenes y solo las `visible_cliente=true`, confirmadas y no eliminadas |
| Mecánico | ✅ solo en órdenes que atiende | Todas las no eliminadas de las órdenes que atiende |
| Administrador | ✅ | Todas, incluidas las eliminadas (auditoría) |
| Multirol | Por unión: rige el alcance más amplio | Ídem |

Visibilidad por defecto según `contexto` (si no se envía `visible_cliente`):
`diagnostico` y `reparacion` ocultas; `presupuesto` y `resultado_final`
visibles. En `presupuesto` es obligatorio `presupuesto_id` y la evidencia
siempre es visible.

### POST `/api/evidencias`

Sube una foto o video de una orden. Es `multipart/form-data`, **no** JSON.

| Atributo | Descripción |
|---|---|
| Auth | `Authorization: Bearer <token>` con rol Mecánico (orden asignada) o Administrador |
| Body (multipart) | `archivo` (binario: `image/jpeg`, `image/png`, `image/webp`, `video/mp4` o `video/quicktime`; foto ≤ 10 MiB) · `orden_id` (int > 0) · `contexto` (`diagnostico` \| `presupuesto` \| `reparacion` \| `resultado_final`) · `presupuesto_id`? (solo con `presupuesto`) · `visible_cliente`? (`true`/`false`) |
| Cabeceras opcionales | `X-Request-ID` (queda guardado con la evidencia para rastrearla) |
| Respuesta OK | `201` con `EvidenciaRespuesta` |
| Errores | `400` `"No se pudo leer el archivo enviado"` · `401` JWT ausente/inválido · `403` rol Cliente (se rechaza antes de procesar el archivo) · `404` `"Orden no encontrada"` (inexistente o no visible) · `409` `"La orden está entregada o cancelada y no admite nuevas evidencias"` · `413` body > 12 MiB (Gateway) o `"La foto supera el tamaño máximo permitido (10 MB)"` (MS4) · `415` `"Tipo de archivo no permitido. Formatos aceptados: JPG, PNG, WEBP, MP4 y MOV"` o `"El contenido del archivo no corresponde al formato declarado"` · `422` `"El archivo no puede estar vacío"`, `"El archivo está dañado o incompleto"`, `"El presupuesto indicado no existe"`, `"El presupuesto indicado no pertenece a la orden"` o formulario inválido · `503` `"El almacenamiento de evidencias no está disponible"`, `"El servicio de órdenes no está disponible"` , `"El servicio de presupuestos no está disponible"` o `"No se pudo guardar la evidencia, intenta nuevamente"` (falla de la base; el archivo se borra) · `500` `"Error interno del servicio de evidencias"` (error no previsto, sin detalles) |

El servidor decide el nombre y la extensión del objeto a partir del
`Content-Type` de la parte `archivo`; el nombre original solo se guarda para
mostrarlo, sin rutas. Si la base falla después de subir, el archivo se borra
(no quedan archivos huérfanos).

Lista blanca y tamaños (Semana 6, checklist 1.1 y 1.3): MS4 solo acepta JPG,
PNG, WEBP, MP4 y MOV; cualquier otro formato (SVG, HTML, PDF, ZIP, GIF, HEIC,
ejecutables) responde `415`. Las fotos pesan hasta `MS4_MAX_BYTES_FOTO`
(10 MiB) y los videos hasta `MS4_MAX_BYTES_VIDEO` (100 MiB); al superar el
límite MS4 corta la lectura y responde `413`. Por la Gateway nunca pasa más de
12 MiB.

Validación por contenido (checklist 1.2 y 1.6): MS4 lee la firma del archivo
(*magic bytes*) y exige que coincida con el `Content-Type` declarado; un HTML
renombrado a `.jpg` o un PNG enviado como `image/jpeg` responde `415`. MP4 y
MOV se aceptan indistintamente (misma estructura) y se guarda el tipo real
detectado, que es el que se usa al firmar la descarga. Un archivo con la firma
correcta pero incompleto (JPEG sin marcador de fin, PNG sin `IEND`, WEBP o
video truncado, video sin caja `moov`) responde `422`.

Asociación con la orden: además de existir y ser visible (MS2), la orden no
puede estar `Entregado` ni `Cancelado` (`409`). Con `contexto=presupuesto`, MS4
consulta a MS3 (`GET /presupuestos/{presupuesto_id}` con el mismo JWT) y exige
que el presupuesto sea de la misma `orden_id` (`422` si no existe o es de otra
orden; `503` si MS3 no responde). Todas estas validaciones ocurren antes de
subir el archivo o crear filas.

Tratamiento de errores en la carga (Semana 6): ninguna falla deja archivos ni
filas a medias ni filtra datos internos. Si la base falla después de subir el
archivo, MS4 hace rollback, borra el objeto y responde `503` (se puede
reintentar); si el archivo recibido no se puede leer responde `400`; y
cualquier error no previsto responde `500` con un mensaje genérico, sin el
traceback, el bucket, la clave del objeto ni el endpoint del almacenamiento.
Orden en que se evalúan los rechazos: `401` → `403` → orden (`404`/`409`/`503`)
→ formulario y presupuesto (`422`/`503`) → archivo (`415`/`413`/`422`/`400`) →
almacenamiento (`503`) → base (`503`).

```bash
curl -X POST "$GATEWAY/api/evidencias" \
  -H "Authorization: Bearer $TOKEN" \
  -H "X-Request-ID: subida-orden-31" \
  -F "archivo=@frenos.jpg;type=image/jpeg" \
  -F "orden_id=31" \
  -F "contexto=diagnostico"
```

```js
// Frontend (fetch): NO fijar Content-Type a mano; el navegador agrega el boundary.
const form = new FormData();
form.append("archivo", archivoSeleccionado);        // File de un <input type="file">
form.append("orden_id", String(ordenId));
form.append("contexto", "resultado_final");
const resp = await fetch(`${API}/api/evidencias`, {
  method: "POST",
  headers: { Authorization: `Bearer ${token}` },
  body: form,
});
if (resp.status === 201) {
  const evidencia = await resp.json();               // EvidenciaRespuesta
}
```

### GET `/api/evidencias?orden_id={orden_id}`

Lista las evidencias de una orden, en orden de creación, filtradas por rol.

| Atributo | Descripción |
|---|---|
| Auth | `Authorization: Bearer <token>` |
| Query | `orden_id` (obligatorio, int > 0) |
| Respuesta OK | `200` con lista de `EvidenciaRespuesta` (puede ser `[]`) |
| Errores | `401` JWT ausente/inválido · `404` `"Orden no encontrada"` · `422` falta `orden_id` o no es positivo · `503` MS2 no disponible |

```bash
curl "$GATEWAY/api/evidencias?orden_id=31" -H "Authorization: Bearer $TOKEN"
```

### GET `/api/evidencias/{evidencia_id}`

Devuelve una evidencia con la misma visibilidad del listado. Inexistente,
eliminada (para quien no es Administrador) o fuera de alcance responden el
**mismo** `404`, sin revelar si existe.

| Atributo | Descripción |
|---|---|
| Auth | `Authorization: Bearer <token>` |
| Path | `evidencia_id` (UUID) |
| Respuesta OK | `200` con `EvidenciaRespuesta` |
| Errores | `401` JWT ausente/inválido · `404` `"Evidencia no encontrada"` · `422` el id no es UUID · `503` MS2 no disponible |

### GET `/api/evidencias/{evidencia_id}/descarga`

Entrega una **URL prefirmada** del almacenamiento para descargar el archivo.

| Atributo | Descripción |
|---|---|
| Auth | `Authorization: Bearer <token>` |
| Path | `evidencia_id` (UUID) |
| Respuesta OK | `200` con `{"url": string, "expira_en": int}` y cabeceras `Cache-Control: no-store`, `X-Content-Type-Options: nosniff` |
| Errores | `401` · `404` `"Evidencia no encontrada"` · `422` · `503` (igual que el detalle) |

```json
// Response 200
{
  "url": "https://almacenamiento.taller.example/evidencias/ordenes/31/3f2b8c1e5d4a4e6b9c7d1a2b3c4d5e6f.jpg?X-Amz-Algorithm=AWS4-HMAC-SHA256&X-Amz-Expires=300&X-Amz-Signature=...",
  "expira_en": 300
}
```

Cómo usarla:

- La URL apunta al almacenamiento, **no** a la Gateway: se abre tal cual, sin
  `Authorization` (la firma ya autoriza esa única descarga).
- Vence en `expira_en` segundos (5 minutos por defecto, configurable con
  `MS4_URL_DESCARGA_TTL_SECONDS`). Vencida, alterada o con otro nombre de
  archivo responde `403` del almacenamiento: se pide una nueva a este endpoint.
- No se guarda en la base ni en `localStorage`, ni se cachea: se pide cada vez
  que el usuario va a ver o bajar el archivo.
- El almacenamiento responde con el `Content-Type` validado y
  `Content-Disposition: attachment; filename="..."` (con `filename*` UTF-8 para
  tildes y ñ), así que el navegador lo descarga en vez de interpretarlo.

```js
// Frontend: botón "Descargar"
const r = await fetch(`${API}/api/evidencias/${id}/descarga`, {
  headers: { Authorization: `Bearer ${token}` },
});
if (r.ok) {
  const { url } = await r.json();
  window.location.assign(url);   // o <a href={url}> recién obtenida
}
```

Para mostrar una miniatura en un `<img>`, también se usa esta URL recién
pedida; si la imagen falla con `403` por vencimiento, se vuelve a pedir.

### Flujo completo (ejemplo)

1. El mecánico inicia sesión (`POST /api/auth/login`) y ve sus órdenes
   (`GET /api/ordenes`).
2. Sube una foto de diagnóstico: `POST /api/evidencias` con
   `contexto=diagnostico` → queda oculta para el cliente.
3. Al entregar, sube la foto final con `contexto=resultado_final` → visible.
4. El cliente lista `GET /api/evidencias?orden_id=31` y solo ve la foto final.
5. Para verla pide `GET /api/evidencias/{id}/descarga` y abre la `url`.

Configuración en el despliegue: `MS4_S3_PUBLIC_ENDPOINT` debe ser la URL
pública HTTPS del almacenamiento (la que verá el navegador); la firma incluye
el host, así que una URL firmada con el nombre interno de la red Docker no
funciona fuera de ella. Detalle en `estudio-urls-firmadas.md`.

Videos: por ahora entran por este mismo endpoint dentro del límite de 12 MiB.
La subida directa de videos grandes al almacenamiento (flujo C, POST
prefirmado) está planificada para una semana posterior.

Pruebas que respaldan este contrato: `tests/test_ms4_api_evidencias.py`,
`tests/test_ms4_autorizacion_evidencias.py`, `tests/test_ms4_ciclo_archivos.py`,
`tests/test_gateway_evidencias.py` y `tests/test_gateway_openapi_evidencias.py`
(los ejemplos del Swagger se comparan con las respuestas reales de MS4).

## Presupuestos, repuestos, proveedores e inventario (MS3)

### Validación al crear presupuestos (contrato 2.0.0)

`POST /api/presupuestos` exige Mecánico o Administrador. Antes de guardar,
MS3 consulta `GET {MS3_MS2_URL}/ordenes/{orden_id}` con el JWT original y exige
una respuesta válida con el identificador solicitado. Un Mecánico debe coincidir
con `mecanico_actual_id`, aunque además sea Cliente propietario; Administrador
puede crear para cualquier orden existente. Orden inexistente, ajena o sin
asignación correspondiente: `404`. MS2 no verificable, timeout, error o respuesta
incompatible: `503`. En ambos rechazos no se crea presupuesto, versión ni ítems.
La validación no cambia los permisos de otros endpoints de MS3 y no es una
transacción distribuida ni bloquea una reasignación posterior en MS2.


Todas exigen `Authorization: Bearer <jwt>`. Los esquemas completos, ejemplos y
errores de cada operación están en `/docs` (tags **Presupuestos**,
**Repuestos**, **Proveedores** e **Inventario**); la documentación vive en
`gateway/documentation/openapi_ms3.py`. Dinero y cantidades de ítems viajan como texto
(`"38990.00"`) para no perder precisión.

| Método | Ruta | Quién | Qué hace |
|---|---|---|---|
| `POST` | `/api/presupuestos` | Mecánico, Administrador | Crea el presupuesto de una orden con su versión 1 en borrador |
| `GET` | `/api/presupuestos` | Todos (Cliente con `orden_id` propia) | Lista paginada o búsqueda por `orden_id` |
| `GET` | `/api/presupuestos/ordenes/{orden_id}/primera-aprobacion` | Administrador, Cliente propietario | ¿La orden tiene aprobación inicial persistida? |
| `GET` | `/api/presupuestos/{presupuesto_id}` | Todos (Cliente: solo versiones enviadas) | Detalle con versiones |
| `GET` | `/api/presupuestos/{presupuesto_id}/versiones/{numero}` | Todos | Una versión con ítems y decisión |
| `POST` | `/api/presupuestos/{presupuesto_id}/versiones` | Mecánico, Administrador | Nueva versión sin tocar las anteriores |
| `PUT` | `/api/presupuestos/{presupuesto_id}/versiones/{numero}/items` | Mecánico, Administrador | Reemplaza los ítems de un borrador |
| `POST` | `/api/presupuestos/{presupuesto_id}/versiones/{numero}/envio` | Administrador | Envía al cliente (congela la versión; coordina con MS2) |
| `GET` | `/api/presupuestos/{presupuesto_id}/envio-inicial` | MS2 con el JWT original | Verifica el envío inicial |
| `POST` | `/api/presupuestos/{presupuesto_id}/envio-inicial/aplicacion` | Administrador | Reintenta aplicar el envío inicial en MS2 |
| `POST` | `/api/presupuestos/{presupuesto_id}/versiones/{numero}/decision` | Cliente dueño | Aprueba o rechaza la versión enviada |
| `GET` | `/api/presupuestos/decisiones/{decision_id}` | Cliente responsable | Hecho persistido de una decisión |
| `POST` | `/api/presupuestos/decisiones/{decision_id}/aplicacion` | Cliente responsable | Reintenta aplicar la decisión en MS2 |
| `GET`, `POST` | `/api/repuestos` | Consulta: Mecánico, Administrador · Alta: Administrador | Catálogo con stock y umbral |
| `GET`, `PATCH`, `DELETE` | `/api/repuestos/{repuesto_id}` | Ídem | Detalle, cambio de nombre/proveedor/umbral, baja sin historial |
| `GET` | `/api/repuestos/{repuesto_id}/trazabilidad` | Mecánico, Administrador | Proveedores, ingresos y uso por orden |
| `GET`, `POST` | `/api/proveedores` | Consulta: Mecánico, Administrador · Alta: Administrador | Proveedores |
| `GET`, `PATCH`, `DELETE` | `/api/proveedores/{proveedor_id}` | Ídem | Detalle con repuestos, cambios, baja sin repuestos |
| `GET` | `/api/proveedores/{proveedor_id}/trazabilidad` | Mecánico, Administrador | Repuestos abastecidos y unidades |
| `POST`, `GET` | `/api/inventario/movimientos` | Ingreso/ajuste: Administrador · compromiso/consumo/liberación: Mecánico, Administrador | Movimiento idempotente por `clave_operacion` y listado |
| `GET` | `/api/inventario/stock/{repuesto_id}` | Mecánico, Administrador | Stock, comprometido y disponible |
| `GET` | `/api/inventario/alertas` | Mecánico, Administrador | Repuestos bajo su umbral |
| `GET`, `PUT` | `/api/inventario/umbral-general` | Consulta: Mecánico, Administrador · cambio: Administrador | Umbral general |
| `GET` | `/api/inventario/historial-umbral` | Mecánico, Administrador | Cambios de umbral |
| `POST` | `/api/inventario/disponibilidad` | Mecánico, Administrador | ¿Alcanza el stock? (no mueve stock) |
| `GET` | `/api/inventario/ordenes/{orden_id}/disponibilidad` | Mecánico, Administrador | Stock para lo pendiente del presupuesto aprobado |
| `POST` | `/api/inventario/ordenes/{orden_id}/reserva` | Mecánico, Administrador | Reserva todo o nada |
| `POST` | `/api/inventario/ordenes/{orden_id}/consumos` | Mecánico, Administrador | Descuenta repuestos usados (todo o nada, idempotente) |
| `POST` | `/api/inventario/ordenes/{orden_id}/liberacion` | Mecánico, Administrador | Libera lo reservado |

El `503` de las operaciones que validan la orden en MS2 (listado, detalle,
versiones, primera aprobación, envío y decisión) puede venir de MS3
(`{"detail": ...}` o el cuerpo de aplicación pendiente con su ruta de
reintento) o de la Gateway (`GATEWAY_SATURADA`); el OpenAPI publica ambos. El
`409` por stock insuficiente trae `faltantes` por repuesto (`RechazoStock`).

## Contratos todavía no publicados

Las siguientes capacidades no tienen un endpoint implementado y no deben ser
consumidas como parte del contrato actual:

| Capacidad | Situación actual |
|---|---|
| Máximo de órdenes activas por mecánico | Implementado en MS2; GET/PUT de configuración y validación en asignación |
| Cupo diario de ingresos físicos | Implementado en MS2; GET/PUT de configuración diaria y validación concurrente al registrar un ingreso nuevo |
| Presupuestos, repuestos e inventario | Publicados en la Semana 7 (sección MS3 y `/docs`) |

El frontend web y la aplicación móvil deben consumir exclusivamente las rutas
publicadas por la API Gateway con prefijo `/api`. La existencia de una llamada o
una interfaz provisional en un cliente no convierte una ruta futura en contrato
implementado.
