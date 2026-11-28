# Regresión general — Gateway + 4 MS + web + móvil

Semana 12 · Regresión general del sistema desplegado.

Registro: 28-11-2026, 15:20–16:30 (America/Santiago).
Versión: `main` en `fa8f980`, desplegada por el run `46110688775`. A las 15:59
se desplegó `5bf7401` (merge de otro integrante); las pruebas desde las 16:15
corren sobre esa versión.

## Resumen

| Componente | Cómo se probó | Resultado |
| --- | --- | --- |
| Backend (Gateway + MS1–MS4) | CI «Verificación SGTM», suite completa con PostgreSQL y MinIO reales | ✅ |
| Contrato OpenAPI | `exportar_openapi.py --verificar` (CI y local) + comparación con producción | ✅ ([evidencia](../2026-11-28-verificacion-openapi.md)) |
| Frontend | CI: `lint`, Vitest y `build` | ✅ |
| Gateway → 4 MS en producción | `smoke_prefijos_gateway.py` | ✅ 22/22 (1 falla intermitente en el primer intento, ver §3) |
| Endpoints públicos web y API | `registrar_evidencia_despliegue.py` | ✅ 19/19 |
| Consultas por rol (lo que usa la app móvil) | `prueba_integracion_app.py` | ✅ 0 fallos |
| Flujos con escritura | UAT en producción con cuentas demo | ✅ ([07 §25](../../07-pruebas-realizadas.md)) |
| Subida de evidencias real | Web, mecánico, foto de 1,8 MB | ❌ → ✅ después del arreglo (§4) |

Resultado: **sin fallas abiertas en el sistema.** Se encontró y corrigió una
incidencia crítica de infraestructura (§4); quedan dos incidencias menores del
frontend informadas al equipo (§5).

## 1. Pruebas automáticas (CI)

Run `46110688854` de «Verificación SGTM» sobre `fa8f980`, conclusión `success`:

| Job | Pasos |
| --- | --- |
| frontend | `npm ci`, `npm run lint`, `npm test`, `npm run build` |
| backend | ambiente propio del runner (PostgreSQL + MinIO), `exportar_openapi.py --verificar`, suite completa (`verificar_backend.py`) |

Se toma como evidencia de la regresión local porque corre en un ambiente limpio
y con infraestructura real.

## 2. Producción, solo lectura

Ninguna de estas pruebas crea datos de negocio.

**Smoke de prefijos** — [`smoke-prefijos.json`](smoke-prefijos.json) (21/22) y
[`smoke-prefijos-reintento.json`](smoke-prefijos-reintento.json) (22/22):
salud de la Gateway y de los 4 MS, diagnóstico por servicio, 401 del
microservicio correcto en cada prefijo sin token, alias heredados y 404
`RUTA_NO_ENCONTRADA` de la Gateway.

**Endpoints públicos** — [`endpoints.json`](endpoints.json): 19/19 como se
esperaba, con `X-Request-ID` y HSTS.

**Integración por rol** (`prueba_integracion_app.py`, cuentas demo en `.env`):

| Rol | Login | Propios | Rechazos esperados |
| --- | --- | --- | --- |
| Cliente | 200 | vehículos, órdenes, detalle, historial, evidencias → 200 | `/vehiculos/asignados` → 403 |
| Mecánico | 200 | asignados, órdenes, detalle, historial, evidencias → 200 | `/vehiculos` → 403 |
| Administrador | 200 | vehículos, órdenes, detalle, historial, evidencias → 200 | `/vehiculos/asignados` → 403 |

Sin token, `/auth/me`, `/vehiculos` y `/ordenes` responden 401 con desafío
`Bearer`. Resultado: 0 fallos.

El primer intento dio 401 en el login del administrador: la clave del `.env`
local estaba mal copiada. Corregida según [04](../../04-datos-de-prueba.md), pasó.

## 3. Diagnóstico de MS4 intermitente

En el primer smoke, `GET /api/health/servicios/ms4_evidencias` respondió 503;
un minuto después respondió 200 en 541 ms. Se sondeó 40 veces (cada 2 s):

- **40/40 `ok`**. Lo normal es 30–110 ms por comprobación (timeout: 2 s).
- Un solo pico de ≈ 800–900 ms en el que subieron las **tres** comprobaciones
  a la vez (proceso, base y almacenamiento). Como `proceso` no toca MinIO, el
  retraso está en el tramo Gateway → pod de MS4, no en el almacenamiento.

Clasificación: menor, no bloquea. Con una sola réplica por app
([08 §2.4](../../08-pendientes-y-deuda.md)) cualquier pausa del pod se nota.

## 4. Incidencia crítica: subidas mayores a 1 MB rechazadas

### Qué pasó

Al subir una foto de 1,8 MB como mecánico, la web mostró «Sin conexión: no se
pudo subir la evidencia» y el navegador registró `POST /api/evidencias` → 413.
La UAT no lo detectó porque usó un PNG de 70 B.

### Causa

Se probó sin token con archivos de distinto tamaño. Si el archivo pasa la
infraestructura, responde la Gateway con 401; si no, 413:

| Tamaño | `api-tallerconnect` | `tallerconnect` |
| --- | --- | --- |
| 0,5 MB | 401 | 401 |
| 0,9 MB | 401 | 401 |
| 1,1 MB | **413** | **413** |
| 2 / 5 / 11 MB | **413** | **413** |

El corte en 1 MB es el `proxy-body-size` por defecto de ingress-nginx, el
Ingress de Kubero que está delante de la Gateway y de la web. No era la Gateway
(12 MiB) ni el Nginx de la web (`client_max_body_size 12m`). Afectaba también a
la app móvil, que entra por `api-tallerconnect`.

### Arreglo

En Kubero, apps `gateway` y `web` → Redes → Anotación:

```
nginx.ingress.kubernetes.io/proxy-body-size: 13m
```

Se dejó en 13m y no en 12m para que, con el margen del multipart, quien rechace
lo que sobra sea siempre la Gateway, con su error JSON.

El deploy automático no borra la anotación: `.github/scripts/actualizar-kubero.sh`
lee la configuración de cada app y solo cambia `image.repository` e `image.tag`.

### Verificación

| Prueba | `api-tallerconnect` | `tallerconnect` |
| --- | --- | --- |
| 0,9 a 11 MB, sin token | 401 | 401 |
| 12,5 MiB, sin token | 413 JSON `CUERPO_DEMASIADO_GRANDE` (Gateway) | 413 HTML `nginx/1.30.8` (Nginx del contenedor web, ver §5) |
| Foto real de 1,8 MB desde la web (mecánico) | — | Subida correcta |

Cómo saber quién respondió un 413: HTML con `nginx` sin versión es el Ingress;
`nginx/1.30.8` es el Nginx del contenedor `web`; JSON con `codigo` es la Gateway.

## 5. Incidencias para el triage

| # | Incidencia | Severidad | Estado |
| --- | --- | --- | --- |
| R-01 | Ingress cortaba en 1 MB las subidas (§4) | Crítica | **Corregida** en Kubero |
| R-02 | El Nginx de la web (`12m`) responde HTML entre 12 y 13 MiB, en vez del JSON de la Gateway. Arreglo propuesto: `client_max_body_size 13m` en `frontend/nginx.conf.template` | Menor | Informada al equipo de frontend |
| R-03 | Ante un 413 la web muestra «Sin conexión», en vez de «archivo demasiado grande» (`EvidenciaService.ts`, `EvidenceUploadForm.tsx`) | Media | Informada al equipo de frontend |
| R-04 | Diagnóstico de MS4 dio 503 una vez por latencia (§3) | Menor | Se documenta; relacionada con 08 §2.4 |

Además se informó al equipo de la app móvil (Integración IV) que las subidas
mayores a 1 MB fallaban y que ya están corregidas, sin cambios de contrato.

## Cómo repetir

Desde `backend/`:

```bash
python scripts/smoke_prefijos_gateway.py --gateway https://api-tallerconnect.inf.uct.cl --json ../docs/evidencia/$(date +%F)-regresion/smoke-prefijos.json
python scripts/registrar_evidencia_despliegue.py --json ../docs/evidencia/$(date +%F)-regresion/endpoints.json
python scripts/prueba_integracion_app.py   # requiere APP_TEST_* en .env
```

Límites de subida (sin token, no crea datos):

```bash
for mb in 0.9 1.1 2 5 11; do
  python -c "import sys;open('prueba.bin','wb').write(b'0'*int(float(sys.argv[1])*1024*1024))" $mb
  for host in api-tallerconnect.inf.uct.cl tallerconnect.inf.uct.cl; do
    echo "$mb MB $host -> $(curl -s -o /dev/null -w '%{http_code}' -m 60 -F archivo=@prueba.bin -F orden_id=1 -F contexto=diagnostico https://$host/api/evidencias)"
  done
done; rm -f prueba.bin
```

Todo debe dar 401.
