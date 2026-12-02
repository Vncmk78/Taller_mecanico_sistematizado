# Verificación OpenAPI publicada vs desplegada

Semana 12 · Verificar que el contrato OpenAPI publicado coincida con lo desplegado.

Registro: 28-11-2026, 15:13 (America/Santiago).
Rama: `main` en `fa8f980` (merge: publicar informe de UAT en main).

## Qué se comparó

| # | Comparación | Para qué sirve |
| --- | --- | --- |
| 1 | Código de la Gateway ↔ `backend/docs/openapi/sgtm-gateway-3.1.0.json` | Detectar un cambio de contrato en el código que no se exportó |
| 2 | `sgtm-gateway-3.1.0.json` ↔ `https://api-tallerconnect.inf.uct.cl/openapi.json` | Detectar que producción sirve otra versión que la documentada |
| 3 | Commit de `main` ↔ imagen desplegada en Kubero | Confirmar que producción corre el código revisado |

## 1. Código ↔ contrato congelado

```
$ python scripts/exportar_openapi.py --verificar
```

Resultado: al día (exit 0). `_VERSION` en `gateway/documentation/openapi.py` y `version` de
`FastAPI(...)` en `gateway/main.py` son `3.1.0`.

## 2. Contrato congelado ↔ producción

Se descargó `/openapi.json` de producción y se comparó contra el archivo del repo
con un script de Python (solo lectura, sin credenciales):

```
version  prod: 3.1.0 | repo: 3.1.0
rutas    prod: 75 | repo: 75
solo en prod: []
solo en repo: []
esquemas iguales: True
DOCUMENTO IDENTICO: True
```

El documento servido por la Gateway es idéntico al congelado: mismas rutas,
mismos esquemas en `components` y misma versión.

## 3. Versión desplegada

La Gateway no expone el commit en `/api/health`, así que se revisó el historial
de GitHub Actions (API pública del repositorio):

| Workflow | Commit | Run | Resultado |
| --- | --- | --- | --- |
| Docker Build | `fa8f980` | `46110688775` | `success` |
| Verificación SGTM | `fa8f980` | `46110688854` | `success` |

Jobs del run `46110688775` (28-11-2026, ~02:08 hora local):

| Job | Resultado |
| --- | --- |
| Solo ejecutable desde main | `success` |
| Frontend (React + Nginx) | `success` |
| Backend (Gateway + MS1-MS4) | `success` |
| Actualizar Kubero al sha publicado | `success` |

El job de deploy fija `sha-fa8f980` en las seis apps (ver
[08 §2.7](../08-pendientes-y-deuda.md)). No se revisó tag por tag en el panel de
Kubero; la evidencia es el job en `success` más el contrato idéntico del punto 2.

## Conclusión

Las tres comparaciones coinciden. El contrato `3.1.0` que consumen la web y la
app móvil es el mismo que está desplegado. **Sin incidencias.**
