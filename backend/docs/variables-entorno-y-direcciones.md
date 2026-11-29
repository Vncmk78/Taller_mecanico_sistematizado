# Variables de entorno y direcciones internas de los servicios

Semana 7 · Bastián Liempi · Taller de Integración II (Grupo 10)

Referencia única de **qué variable configura qué** en el SGTM y **cómo se
encuentran los servicios entre sí**, en local, con Docker y en Kubero. Los
valores por defecto salen del código (`*/config.py`); `backend/.env.example`
trae una copia lista para usar en desarrollo.

> `.env` nunca se sube al repositorio. Las claves (`*_JWT_SECRET_KEY`,
> `*_S3_SECRET_KEY`, DSN con contraseña) solo viven en `.env` local o en las
> variables de entorno del panel de Kubero.

---

## 1. Mapa de direcciones

### 1.1 Local (desarrollo)

| Componente | Dirección | Arranque (desde `backend/`, salvo el frontend) |
|---|---|---|
| Frontend (Vite) | `http://localhost:5173` | `cd frontend && npm run dev` (proxy `/api` → `:8000`) |
| API Gateway | `http://localhost:8000` | `uvicorn gateway.main:app --reload --port 8000` |
| MS1 Autenticación y Usuarios | `http://localhost:8001` | `uvicorn services.ms1_auth.main:app --reload --port 8001` |
| MS2 Vehículos y Órdenes | `http://localhost:8002` | `uvicorn services.ms2_taller.main:app --reload --port 8002` |
| MS3 Presupuestos e Inventario | `http://localhost:8003` | `uvicorn services.ms3_presupuestos.main:app --reload --port 8003` |
| MS4 Evidencia Multimedia | `http://localhost:8004` | `uvicorn services.ms4_evidencias.main:app --reload --port 8004` |
| PostgreSQL MS1..MS4 (Docker) | `localhost:5433` .. `localhost:5436` | `docker compose up -d db_ms1 db_ms2 db_ms3 db_ms4` |
| MinIO API S3 / consola | `http://localhost:9000` / `http://localhost:9001` | `docker compose up -d minio minio_init` |

### 1.2 Quién llama a quién

```
Web / Móvil ──► Gateway :8000 ──GATEWAY_MS1_URL──► MS1 :8001
                              ├─GATEWAY_MS2_URL──► MS2 :8002 ──MS2_MS3_URL──► MS3
                              ├─GATEWAY_MS3_URL──► MS3 :8003 ──MS3_MS2_URL──► MS2
                              └─GATEWAY_MS4_URL──► MS4 :8004 ──MS4_MS2_URL──► MS2
                                                             ├─MS4_MS3_URL──► MS3
                                                             └─MS4_S3_ENDPOINT─► MinIO :9000
```

| Origen → destino | Variable | Por defecto | Para qué |
|---|---|---|---|
| Gateway → MS1 | `GATEWAY_MS1_URL` | `http://localhost:8001` | Prefijo `/api/auth` |
| Gateway → MS2 | `GATEWAY_MS2_URL` | `http://localhost:8002` | `/api/vehiculos`, `/api/ordenes` (+ alias) |
| Gateway → MS3 | `GATEWAY_MS3_URL` | `http://localhost:8003` | `/api/presupuestos`, `/api/repuestos`, `/api/proveedores`, `/api/inventario` |
| Gateway → MS4 | `GATEWAY_MS4_URL` | `http://localhost:8004` | `/api/evidencias` |
| MS2 → MS3 | `MS2_MS3_URL` | `http://localhost:8003` | Verificar envío inicial, decisión y primera aprobación de presupuesto |
| MS3 → MS2 | `MS3_MS2_URL` | `http://localhost:8002` | Visibilidad de la orden; aplicar decisión y envío inicial |
| MS4 → MS2 | `MS4_MS2_URL` | `http://localhost:8002` | Visibilidad de la orden antes de guardar evidencia |
| MS4 → MS3 | `MS4_MS3_URL` | `http://localhost:8003` | Orden a la que pertenece un presupuesto |
| MS4 → almacenamiento | `MS4_S3_ENDPOINT` | `http://localhost:9000` | Subida y verificación del bucket |

Las llamadas entre microservicios reenvían el **mismo JWT** del usuario
(`Authorization: Bearer ...`); no hay credenciales de servicio a servicio.

### 1.3 Kubero (producción, `https://api-tallerconnect.inf.uct.cl`)

El pipeline `tallerconnect` despliega `web`, `gateway`, `ms1`, `ms2`, `ms3` y
`ms4`; `minio` presta el almacenamiento de evidencias. La Gateway publica
`/api/*`, `/docs` y `/openapi.json`. Cada microservicio expone su `/health` y
las imágenes se publican en GHCR con el tag `sha-*`.

Las URLs internas se configuran en el panel de Kubero: la Gateway usa
`GATEWAY_MS1_URL` … `GATEWAY_MS4_URL`, y los servicios se coordinan con
`MS2_MS3_URL`, `MS3_MS2_URL`, `MS4_MS2_URL` y `MS4_MS3_URL`. El JWT del usuario
se reenvía en cada llamada y los hechos se verifican en el servicio dueño del
dato: si MS3 no responde, MS2 devuelve `503` sin guardar cambios.

Los secretos (`*_JWT_SECRET_KEY`, `*_S3_SECRET_KEY` y DSN con contraseña) se
administran en el panel de Kubero, nunca en el repositorio.

---


#### Rastrear la cancelación en un Preview

1. Publicar manualmente el commit de trazabilidad en un Preview con bases de
   prueba. Registrar el ID del despliegue y la hora en UTC. Usar una orden del
   Cliente de prueba en estado Recibido, Esperando diagnóstico o Esperando
   aprobación de presupuesto, sin aprobación inicial ni solicitud pendiente.
2. En la web del Preview, abrir la pestaña Red y solicitar la cancelación como
   Cliente. Guardar método, ruta, código HTTP, detalle público y `X-Request-ID` del
   `POST /api/ordenes/{id}/cancelacion`. Si devuelve `201`, comprobar el
   pendiente como Administrador y repetir la captura al confirmar. Cada POST
   tiene su propio ID de correlación.
3. En **Runtime Logs** del mismo despliegue, buscar el ID en los mensajes de
   `ms-taller` y `ms-presupuestos`. Para un intento sano aparecen los eventos
   `cancelacion_peticion_recibida` y `cancelacion_respuesta_servicio` del POST en
   MS2 y de los dos GET. Cada salto genera `cancelacion_llamada_iniciada` antes
   de enviar y `cancelacion_llamada_interna` al terminar. Ambos muestran
   `ms2 → ms3 / primera_aprobacion` y `ms3 → ms2 / verificar_propiedad` (Cliente)
   o `verificar_acceso` (Administrador). El registro del salto de vuelta puede
   aparecer antes del de salida, porque la salida sigue esperando a MS3.

| Evidencia en la traza | Cómo interpretarla |
|---|---|
| `sin_aprobacion` o `aprobacion_registrada` | MS3 devolvió un booleano válido para el ID solicitado. Una orden sin presupuesto da `sin_aprobacion`. El `404` de `/inventario/ordenes/{id}/disponibilidad` es una consulta diferente. |
| `destino_confirmado: true` | El middleware del destino devolvió su señal de servicio y el mismo `X-Request-ID`. Confirma que la solicitud llegó al servicio, incluso si luego falló la autorización. `null` significa que la respuesta no permite determinarlo. Buscar también `cancelacion_peticion_recibida`, especialmente si hubo timeout. |
| `error_autorizacion`, `orden_no_visible` | El destino respondió. Revisar el código original y el salto. En el regreso del Cliente, `propiedad_no_confirmada` indica que faltó `X-Orden-Propiedad-Verificada: true` en la respuesta. |
| `ruta_no_encontrada`, `ruta_o_recurso_no_visible` | Un `404` genérico de ruta o sin confirmación del destino. Revisar host, prefijo y rewrite. El `404` público de MS2 conserva la ambigüedad existente. |
| `posible_proteccion_plataforma`, `redireccion_inesperada` | Revisar el enrutamiento y los registros de Kubero. Una respuesta HTML `401/403` sin señal del servicio requiere comprobar qué componente respondió. |
| `fallo_verificacion_en_ms2` | MS3 llegó al endpoint y respondió que no pudo verificar la orden. Buscar en el mismo ID la llamada `ms3 → ms2`. |
| `timeout`, `error_conexion`, `error_transporte` | Falló el cliente HTTP. Comparar `duracion_ms`, `timeout_s` y los eventos de llegada del destino. Un timeout del primer salto puede ocurrir mientras MS3 todavía espera a MS2. |
| `error_servicio`, `error_servidor_sin_confirmar`, `cancelacion_excepcion_servicio` | Revisar el código y los registros del servicio en ese intervalo. El evento de excepción acredita llegada a la aplicación aunque falte la señal en el `500`. |
| `html_inesperado`, `json_invalido`, `contrato_invalido`, `orden_discordante` | La respuesta se apartó del contrato esperado. En MS2 → MS3 esos casos impiden usar la respuesta como verificación de aprobación. |

Comparar el destino efectivo con las direcciones de `MS2_MS3_URL` y
`MS3_MS2_URL` en Kubero, los timeouts y la configuración JWT entre servicios.
Los prefijos de URL desconocidos se omiten y `autorizacion_enviada` indica
solo si se adjuntó la cabecera.

## 2. Variables por componente

Convención: cada componente lee solo las variables con **su prefijo**
(`GATEWAY_`, `MS1_` … `MS4_`), vía `pydantic-settings`, desde el entorno o desde
`backend/.env`. Una variable de otro prefijo se ignora.

### 2.1 API Gateway (`gateway/config.py`, prefijo `GATEWAY_`)

| Variable | Por defecto | Uso |
|---|---|---|
| `GATEWAY_MS1_URL` … `GATEWAY_MS4_URL` | `http://localhost:8001` … `8004` | Dirección interna de cada microservicio |
| `GATEWAY_TIMEOUT_CONNECT_SECONDS` | `3.0` | Conectar a un servicio (si no, `502`) |
| `GATEWAY_TIMEOUT_READ_SECONDS` | `15.0` | Esperar la respuesta (si no, `504`) |
| `GATEWAY_TIMEOUT_WRITE_SECONDS` | `15.0` | Enviar el body (si no, `504`) |
| `GATEWAY_TIMEOUT_POOL_SECONDS` | `5.0` | Esperar conexión libre del pool (si no, `503`) |
| `GATEWAY_TIMEOUT_ARCHIVOS_SECONDS` | `60.0` | read/write del prefijo `evidencias` |
| `GATEWAY_MS1_TIMEOUT_SECONDS` … `GATEWAY_MS4_TIMEOUT_SECONDS` | vacío | read/write propio del servicio; prioridad sobre los anteriores (recomendado 10 / 15 / 15 / 60) |
| `GATEWAY_RETRY_AFTER_SECONDS` | `5` | Cabecera `Retry-After` de los `502/503/504` de la Gateway |
| `GATEWAY_HEALTH_TIMEOUT_SECONDS` | `5.0` | Timeout por comprobación en `/api/health/servicios*` |
| `GATEWAY_MAX_BODY_BYTES` | `1048576` | Límite de body de los prefijos JSON (1 MiB) |
| `GATEWAY_MAX_BODY_ARCHIVOS_BYTES` | `12582912` | Límite de body de `evidencias` (12 MiB) |
| `GATEWAY_CORS_ORIGINS` | `http://localhost:5173,http://localhost:8000` | Orígenes permitidos (CSV o JSON) |
| `GATEWAY_CORS_ORIGIN_REGEX` | vacío | Regex adicional de orígenes; vacío la desactiva |
| `GATEWAY_CORS_ALLOW_CREDENTIALS` | `true` | Cookies/Authorization cross-origin |
| `GATEWAY_SERVICE_NAME` | `gateway` | Nombre en logs y en `/api/health` |

### 2.2 Comunes a MS1..MS4 (`shared/config.py`, con el prefijo de cada servicio)

| Variable (ej. MS1) | Por defecto | Uso |
|---|---|---|
| `MS1_DATABASE_URL` | `postgresql+psycopg://taller:taller@localhost:5433/taller_ms1` (MS2 `:5434/taller_ms2`, MS3 `:5435/taller_ms3`, MS4 `:5436/taller_ms4`) | Base propia del servicio; agregar `?sslmode=require` si el servidor ofrece TLS |
| `MS1_DB_ECHO` | `false` | Imprime el SQL (solo depurar) |
| `MS1_DB_POOL_SIZE` / `MS1_DB_MAX_OVERFLOW` | `5` / `10` | Pool de conexiones |
| `MS1_SERVICE_NAME` | nombre del servicio | Logs y `/health` |
| `MS1_JWT_SECRET_KEY` | **obligatoria** (≥ 32 caracteres) | Firma HS256. **La misma** en MS1, MS2, MS3 y MS4 |
| `MS1_JWT_ALGORITHM` | `HS256` | Único algoritmo admitido |

### 2.3 Propias de cada microservicio

| Servicio | Variable | Por defecto | Uso |
|---|---|---|---|
| MS1 | `MS1_JWT_EXPIRE_MINUTES` | `60` | Vigencia del token |
| MS1 | `MS1_LOGIN_MAX_INTENTOS` | `5` | Fallos seguidos antes del bloqueo |
| MS1 | `MS1_LOGIN_BLOQUEO_MINUTOS` | `15` | Duración del bloqueo |
| MS2 | `MS2_MS3_URL` | `http://localhost:8003` | Dirección de MS3 |
| MS2 | `MS2_MS3_TIMEOUT_SEGUNDOS` | `3.0` (máx. 30) | Timeout MS2 → MS3 |
| MS2 | `MS2_TIMEZONE` | `America/Santiago` | Día calendario del cupo diario de ingresos |
| MS3 | `MS3_MS2_URL` | `http://localhost:8002` | Dirección de MS2 |
| MS3 | `MS3_MS2_TIMEOUT_SEGUNDOS` | `3.0` (máx. 30) | Timeout MS3 → MS2 |
| MS4 | `MS4_MS2_URL` / `MS4_MS3_URL` | `:8002` / `:8003` | Direcciones de MS2 y MS3 |
| MS4 | `MS4_MS2_TIMEOUT_SEGUNDOS` / `MS4_MS3_TIMEOUT_SEGUNDOS` | `3.0` | Timeouts MS4 → MS2/MS3 |
| MS4 | `MS4_S3_ENDPOINT` | `http://localhost:9000` | API S3 (MinIO) interna |
| MS4 | `MS4_S3_PUBLIC_ENDPOINT` | vacío (= `S3_ENDPOINT`) | Host con el que se firman las URLs de descarga; en producción el dominio público |
| MS4 | `MS4_S3_ACCESS_KEY` / `MS4_S3_SECRET_KEY` | `ms4-evidencias` / (desarrollo) | Usuario S3 con permisos solo sobre el bucket |
| MS4 | `MS4_S3_BUCKET` / `MS4_S3_REGION` / `MS4_S3_SECURE` | `evidencias` / `us-east-1` / `false` | Bucket, región y HTTPS |
| MS4 | `MS4_URL_DESCARGA_TTL_SECONDS` | `300` (30–3600) | Vigencia de la URL prefirmada |
| MS4 | `MS4_TIPOS_PERMITIDOS` | JPG, PNG, WEBP, MP4, MOV | Lista blanca (JSON) |
| MS4 | `MS4_MAX_BYTES_FOTO` / `MS4_MAX_BYTES_VIDEO` | 10 MiB / 100 MiB | Tamaño máximo por tipo |
| MS4 | `MS4_LOG_LEVEL` | `INFO` | Nivel de logs (nunca registran JWT ni URLs firmadas) |

### 2.4 Infraestructura local (Docker Compose)

| Variable | Por defecto | Uso |
|---|---|---|
| `MINIO_ROOT_USER` / `MINIO_ROOT_PASSWORD` | `admin-local` / `cambia-esta-clave-local` | Administrador de MinIO (solo `minio_init`) |
| Usuario/clave PostgreSQL | `taller` / `taller` | Fijos en `docker-compose.yml` (solo desarrollo) |

### 2.5 Frontend (`frontend/.env`)

| Variable | Por defecto | Uso |
|---|---|---|
| `VITE_API_URL` | `/api` | Base de las llamadas. En local el proxy de Vite reenvía `/api` a `:8000`; en Kubero el proxy de la app web llega a la Gateway |

---

## 3. Qué configurar en cada entorno

| Entorno | Obligatorio | Recomendado |
|---|---|---|
| Local | `MS1..MS4_JWT_SECRET_KEY` (la misma), DSN locales si no usas los puertos 5433–5436 | Copiar `backend/.env.example` a `backend/.env` |
| Kubero | `MS1..MS4_DATABASE_URL`, `MS1..MS4_JWT_SECRET_KEY` (la misma), `MS4_S3_*`, URLs internas de los servicios | `GATEWAY_CORS_ORIGINS` con el origen HTTPS de la web |
| Pruebas (pytest) | Ninguna: `tests/conftest.py` fija claves y SQLite de prueba | — |

## 4. Cómo comprobar la configuración

- `GET /api/health/servicios`: los cuatro deben estar `ok` (Gateway bien
  apuntada y bases accesibles).
- `GET /api/health/servicios/{servicio}`: si uno falla, dice si es el proceso,
  la base o (MS4) el almacenamiento, y qué timeouts le aplica la Gateway.
- `python scripts/smoke_prefijos_gateway.py --gateway <url>`: recorre todos los
  prefijos (ver `docs/smoke-tests-gateway.md`).
- Un `401` en todo MS2/MS3/MS4 con un token recién emitido indica
  `*_JWT_SECRET_KEY` distintas entre servicios.
