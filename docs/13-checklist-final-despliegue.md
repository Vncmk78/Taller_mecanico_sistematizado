# 13 — Checklist final de despliegue

Semana 12 · Checklist final de despliegue del ambiente público (Kubero UCT).

Revisión: 28-11-2026, 16:50 (America/Santiago).
Versión desplegada: `sha-5bf7401` (`main`).

Leyenda: ✅ cumple · ⚠️ cumple con observación · ❌ pendiente.

## 1. Versión e imágenes

| # | Ítem | Estado | Evidencia |
| --- | --- | --- | --- |
| 1.1 | `gateway`, `ms1`–`ms4` y `web` en el mismo `sha-<commit>`, no `latest` | ✅ | Panel de Kubero: las seis en `sha-5bf7401` |
| 1.2 | `minio` en `latest` | ⚠️ | Decisión documentada ([08 §2.7](08-pendientes-y-deuda.md)) |
| 1.3 | El deploy automático terminó bien | ✅ | Runs de `main` en `success`, incluido «Actualizar Kubero al sha publicado» |
| 1.4 | Imágenes anteriores disponibles para rollback | ✅ | GHCR responde 200 para 4 versiones × 2 imágenes ([estudio de rollback](../backend/docs/estudio-rollback-despliegue.md)) |
| 1.5 | Apps ajenas en la fase de producción identificadas | ⚠️ | `frontend-movil` (imagen `ghcr.io/victor-agsp/...`) es del equipo de la app móvil; el CI no la modifica. No borrarla |

## 2. Salud

| # | Ítem | Estado | Evidencia |
| --- | --- | --- | --- |
| 2.1 | Gateway, MS1–MS4, sus 4 bases y MinIO responden | ✅ | `verificar_salud.py`: 6/6 OK ([09](09-health-checks.md)) |
| 2.2 | Pods con consumo estable en Kubero | ✅ | Panel: un pod por app, más `ms1`–`ms4-postgres-0` |
| 2.3 | Web y proxy `/api` | ✅ | `GET /` y `/api/health` de la web → 200 |

## 3. Contrato y pruebas

| # | Ítem | Estado | Evidencia |
| --- | --- | --- | --- |
| 3.1 | OpenAPI desplegado igual al publicado | ✅ | [Verificación OpenAPI](evidencia/2026-11-28-verificacion-openapi.md): 3.1.0, 75 rutas, documento idéntico |
| 3.2 | Pruebas en CI del commit desplegado | ✅ | «Verificación SGTM» en `success` (frontend y backend con PostgreSQL y MinIO reales) |
| 3.3 | Regresión en producción | ✅ | [Regresión semana 12](evidencia/2026-11-28-regresion/regresion-semana12.md) |

## 4. Red y seguridad

| # | Ítem | Estado | Evidencia |
| --- | --- | --- | --- |
| 4.1 | HTTPS con HSTS | ✅ | 17/17 respuestas de la API y 2/2 de la web con `Strict-Transport-Security` |
| 4.2 | CORS solo para la web | ✅ | Preflight desde `tallerconnect.inf.uct.cl` → 200 con `allow-origin`; desde un origen ajeno → 400 sin `allow-origin` |
| 4.3 | Rutas protegidas exigen JWT | ✅ | 401 del microservicio en cada prefijo sin token (smoke de prefijos) |
| 4.4 | Límite de subida del ingress | ✅ | Anotación `nginx.ingress.kubernetes.io/proxy-body-size: 13m` en `gateway` y `web`; 1,1–11 MB pasan |
| 4.5 | Sin secretos en el repositorio público | ✅ | `verificar_config_ambiente.py --repo`: 0 fallas y 0 avisos tras la limpieza del árbol ([verificación](11-verificacion-secretos-configuracion.md#repositorio)) |
| 4.6 | Consola de MinIO no pública | ✅ | `https://ms4-tallerconnect.inf.uct.cl:36553` rechaza la conexión (`ERR_CONNECTION_REFUSED`) desde una red externa: el puerto no está abierto. [08 §2.6](08-pendientes-y-deuda.md) quedó desactualizado en este punto |

## 5. Operación

| # | Ítem | Estado | Evidencia |
| --- | --- | --- | --- |
| 5.1 | Procedimiento de rollback | ✅ | [Estudio de rollback](../backend/docs/estudio-rollback-despliegue.md) |
| 5.2 | Respaldo reciente de las bases y de MinIO | ❌ | No hay registro de respaldos; son manuales ([06 §6](06-runbook-operacion.md), [08 §2.3](08-pendientes-y-deuda.md)). No se pudo revisar `evidencias/respaldos/` porque la consola de MinIO no es accesible desde fuera (4.6) |
| 5.3 | Vencimiento de `KUBERO_TOKEN` | ⚠️ | Token `github-actions-deploy` vence el **11-01-2027, 19:30** (Kubero → Perfil → Tokens de API). Al vencer fallan los deploys, no el sitio; renovar antes según [06 §4.2](06-runbook-operacion.md). El token `cli` de la misma cuenta vence el 29-11-2026: si alguien lo usa, debe crear otro |
| 5.4 | Réplicas y monitoreo | ⚠️ | Una réplica por app y sin alertas ([08 §2.4–2.5](08-pendientes-y-deuda.md)); un 503 aislado de MS4 en la regresión |

## Resultado

**Listo para la demo.** No hay ítems que la bloqueen. El único ❌ es el
respaldo (5.2): antes de cualquier migración en producción hay que respaldar
según 06 §6.

## Cómo repetir

Desde `backend/`:

```bash
python scripts/verificar_salud.py --base https://api-tallerconnect.inf.uct.cl
python scripts/verificar_config_ambiente.py --repo
python scripts/exportar_openapi.py --verificar
curl -s -o /dev/null -D - -X OPTIONS -H "Origin: https://evil.example.com" \
  -H "Access-Control-Request-Method: GET" \
  https://api-tallerconnect.inf.uct.cl/api/ordenes | grep -iE '^HTTP|access-control-allow-origin'
```

En Kubero: revisar el tag de las seis apps y la anotación del ingress de
`gateway` y `web`.
