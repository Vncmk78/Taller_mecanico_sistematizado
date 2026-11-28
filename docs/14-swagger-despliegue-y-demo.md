# 14 — Swagger, documentación de despliegue y demo

Semana 12 · Completar Swagger y la documentación de despliegue, y preparar la
demo.

Registro: 28-11-2026 (America/Santiago). Versión desplegada: `sha-5bf7401`,
contrato OpenAPI `3.1.0`.

## 1. Swagger

URL: <https://api-tallerconnect.inf.uct.cl/docs> · contrato:
<https://api-tallerconnect.inf.uct.cl/openapi.json> · copia congelada:
`backend/docs/openapi/sgtm-gateway-3.1.0.json`.

### Revisión de completitud

Se recorrieron las 94 operaciones de las 75 rutas del contrato:

| Criterio | Resultado |
| --- | --- |
| `summary` y `description` | 94/94 |
| Tag | 94/94 (11 grupos de negocio: Autenticación, Usuarios, Clientes, Vehículos, Órdenes, Evidencias, Notificaciones, Presupuestos, Repuestos, Proveedores, Inventario; más `health` e `info`, ver S-01) |
| Esquema de seguridad | `bearerAuth` en todas las rutas protegidas; botón *Authorize* operativo |
| Errores 4xx documentados | 91/94 (las 3 restantes son `/`, `/api/health` y `/api/health/servicios`, que no tienen errores de cliente) |
| Ejemplo explícito en la respuesta 2xx | 82/94 |
| Publicado = desplegado | Sí ([verificación](evidencia/2026-11-28-verificacion-openapi.md)) |

### Detalles cosméticos (no se corrigen antes de la demo)

| # | Detalle | Archivo | Por qué se deja |
| --- | --- | --- | --- |
| S-01 | Las rutas de salud usan los tags `health` e `info` en minúscula, mientras el contrato declara un tag `Gateway` que queda vacío en la UI | `backend/gateway/routers/health.py` | Cambiar tags modifica el contrato: obliga a publicar `3.1.1`, reexportar y desplegar ([versionado](../backend/docs/versionado-contrato-openapi.md)). No vale el riesgo antes de presentar |
| S-02 | 11 operaciones de Órdenes (capacidad, nuevas atenciones, entrega, devolución, cancelaciones, historial por vehículo) no traen `example` propio en la respuesta 2xx | `backend/shared/openapi_ordenes.py` | Tienen esquema (`$ref`), así que Swagger UI genera el ejemplo solo. El archivo es de MS2 |

Ambos quedan para el Sprint 4 o para después de la entrega.

### Cómo mostrarlo en la demo

1. Abrir `/docs` y mostrar la descripción general y los grupos por tag.
2. `POST /api/auth/login` → *Try it out* con una cuenta demo
   ([04](04-datos-de-prueba.md)) → copiar `access_token`.
3. *Authorize* → pegar el token.
4. `GET /api/ordenes` → 200 con la lista del rol.
5. Mostrar un error documentado: `GET /api/ordenes/999999` → 404, o sin token → 401.

## 2. Documentación de despliegue

La documentación vigente está repartida así:

| Tema | Documento |
| --- | --- |
| Cómo está montado y cómo reconstruirlo | [02 — Despliegue en Kubero](02-despliegue-kubero.md) |
| Variables por app | [03 — Variables de entorno](03-variables-entorno.md) |
| Operar, reiniciar, logs, respaldos | [06 — Runbook](06-runbook-operacion.md) |
| Salud | [09 — Health checks](09-health-checks.md) |
| Secretos por ambiente | [11](11-verificacion-secretos-configuracion.md) |
| Endpoints públicos | [12](12-endpoints-y-evidencia-despliegue.md) |
| Estado final | [13 — Checklist final](13-checklist-final-despliegue.md) |
| Volver atrás | [Estudio de rollback](../backend/docs/estudio-rollback-despliegue.md) |
| Incidencias abiertas | [Triage final](evidencia/2026-11-28-triage-final-incidencias.md) |

### Complementos que faltan en 02 (propuestos a su responsable)

Hallados en la semana 12; no se editó 02 para no tocar el documento de otro
integrante:

1. **Anotación del ingress (obligatoria).** En las apps `gateway` y `web`,
   sección *Redes* → *Anotación*:
   `nginx.ingress.kubernetes.io/proxy-body-size` = `13m`. Sin ella el ingress
   corta toda subida mayor a 1 MB
   ([regresión §4](evidencia/2026-11-28-regresion/regresion-semana12.md)).
   Debe sumarse a §3.1/§3.2 y a «Orden recomendado para reconstruir todo» (§9).
2. **No usar «Tamaño del búfer de proxy»** del mismo formulario para esto: es
   `proxy-buffer-size` (encabezados de respuesta), no el tamaño de subida.
3. **App ajena en la fase:** `frontend-movil` es de Integra IV; no borrarla.
4. **Tokens:** `github-actions-deploy` vence el 11-01-2027 (renovar según 06
   §4.2).

## 3. Demo

### Antes de presentar (el mismo día)

| # | Paso | Cómo |
| --- | --- | --- |
| 1 | Salud 6/6 | `python scripts/verificar_salud.py --base https://api-tallerconnect.inf.uct.cl` |
| 2 | Login de los tres roles | `python scripts/prueba_integracion_app.py` (0 fallos) |
| 3 | App móvil apunta a la API correcta | El equipo de Integra IV confirma `https://api-tallerconnect.inf.uct.cl/api` ([triage T-01](evidencia/2026-11-28-triage-final-incidencias.md)) |
| 4 | Nadie publica en `main` durante la presentación | Avisar en el grupo: un push redepliega las seis apps |
| 5 | Pestañas abiertas | Web, `/docs`, panel de Kubero (logs de `gateway`) |

### Recorrido sugerido

1. **Arquitectura (1 min):** web y app móvil → Gateway → MS1–MS4, una base por
   servicio, MinIO para evidencias ([01](01-arquitectura.md)).
2. **Web, como cliente:** vehículos y órdenes propias, historial.
3. **Web, como mecánico:** orden asignada, subir una evidencia (foto real).
4. **Web, como cliente:** ver la evidencia en su orden.
5. **App móvil:** login, vehículos y órdenes contra la misma API.
6. **Swagger:** sección 1 de este documento.
7. **Operación:** health, `X-Request-ID` buscado en los logs de Kubero.

### «¿Qué pasa si…?» — respuestas con evidencia

| Pregunta | Qué pasa | Evidencia |
| --- | --- | --- |
| …un usuario entra sin token? | 401 del microservicio, no de la Gateway: cada servicio valida el JWT | Smoke de prefijos, 4.3 del checklist |
| …un cliente pide algo de un mecánico? | 403 | Integración por rol: `/vehiculos/asignados` → 403 al cliente |
| …se sube un archivo demasiado grande? | 413 JSON `CUERPO_DEMASIADO_GRANDE` de la Gateway, con `request_id` | Prueba de 12,5 MiB, regresión §4 |
| …se cae un microservicio? | La Gateway responde un error JSON propio (p. ej. `MICROSERVICIO_INALCANZABLE`, `TIEMPO_AGOTADO`) y el resto sigue funcionando | [Escenarios de error](../backend/docs/escenarios-error-gateway.md), `simular_fallos_gateway.py` |
| …una web ajena llama a la API? | CORS la rechaza (400, sin `allow-origin`) | Checklist 4.2 |
| …un deploy sale mal? | Rollback por tag en Kubero y `git revert` en `main` | Estudio de rollback §5 |
| …se borran datos? | Hoy no hay respaldo automático: es la mayor deuda y objetivo del Sprint 4 | Checklist 5.2, triage |
| …hay un error que el usuario reporta? | Se pide la «Referencia» (`X-Request-ID`) y se busca en los logs | Regresión, tutorial de logs |

### Plan B si producción falla durante la demo

1. Revisar `/api/health/servicios` para saber qué servicio cayó y reiniciar
   solo esa app desde Kubero (06 §2).
2. Si fue un deploy reciente: rollback por tag al `sha` anterior (estudio de
   rollback §5.A). Las cuatro últimas imágenes existen en GHCR.
3. Si no se recupera a tiempo: levantar el ambiente local con
   `python scripts/demo_final.py` (requiere Docker; preparar antes) y presentar
   ahí, explicando la caída con la evidencia de los health checks.
