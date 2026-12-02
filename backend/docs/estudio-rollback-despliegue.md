# ↩️ Estudio: Rollback del despliegue en Kubero

**Ámbito:** volver a una versión anterior de la Gateway, los cuatro
microservicios y la web en el ambiente público (Kubero UCT), y qué pasa con las
bases PostgreSQL y las evidencias en MinIO.

**Estado:** estudio sobre el despliegue vigente (28-11-2026, `main` en
`5bf7401`). No se ejecutó un rollback en producción porque el equipo y la app
móvil usan el ambiente; cada condición del procedimiento se verificó por
separado (sección 6). No cambia código ni configuración.

---

## 1. Por qué este estudio

El runbook ([06 §4.3](../../docs/06-runbook-operacion.md)) resume el rollback en
tres pasos: cambiar el tag, redeploy y, si hubo migraciones, restaurar el
respaldo. Es correcto, pero deja abiertas las preguntas que importan cuando algo
se rompe justo antes de una demo:

1. ¿A qué versiones se puede volver realmente?
2. ¿Hay que tocar las bases o basta con la imagen?
3. ¿Qué pasa con el próximo push a `main`?
4. ¿Qué se pierde si hay que revertir una migración?

---

## 2. Qué se puede revertir y qué no

| Componente | ¿Se revierte con el tag? | Notas |
| --- | --- | --- |
| `gateway`, `ms1`–`ms4` | Sí | Misma imagen `tallerconnect-backend`, cambia `SGTM_SERVICIO` |
| `web` | Sí | Imagen `tallerconnect-frontend` |
| Bases PostgreSQL (4 addons) | **No** | El esquema queda como lo dejó la última migración aplicada |
| MinIO (evidencias) | **No** | Los objetos no dependen de la versión del código |
| Configuración de Kubero | No aplica | Variables, secretos y anotaciones del ingress no viven en la imagen |

Consecuencia: un rollback de imagen es seguro **solo si la versión anterior
funciona con el esquema actual de las bases**.

---

## 3. Versiones disponibles para volver

Comprobado contra GHCR (28-11-2026). Las imágenes son públicas y responden 200:

| Commit | Fecha | Backend | Frontend | Contrato OpenAPI | Migraciones |
| --- | --- | --- | --- | --- | --- |
| `5bf7401` (desplegada) | 28-11 | ✅ | ✅ | 3.1.0 | 38 |
| `fa8f980` | 28-11 | ✅ | ✅ | 3.1.0 | 38 |
| `ee84ed4` | 24-11 | ✅ | ✅ | 3.1.0 | 38 |
| `40106f5` | 23-11 | ✅ | ✅ | 3.1.0 | 38 |

La última migración entró el **08-11-2026**. Todas estas versiones comparten el
mismo esquema y el mismo contrato, así que entre ellas el rollback es **solo de
imagen**: no se tocan las bases y la app móvil no nota cambios de contrato.

Este es el caso más probable en lo que queda del semestre: un cambio de código
(frontend o lógica) que se publica y sale mal.

---

## 4. Las migraciones: el caso difícil

Se revisó la función `downgrade()` de las 38 migraciones:

| `downgrade()` | Cantidad | Efecto |
| --- | --- | --- |
| Borra tablas o columnas (`drop_table` / `drop_column`) | 25 | **Pierde los datos** guardados en ellas |
| Solo índices o restricciones | 10 | Seguro |
| Vacío (migraciones que unen ramas) | 3 | No hace nada |
| Se detiene a propósito | 1 | MS1 `0008_contexto_avisos_ms1`: aborta si hay avisos sin orden o vehículo, en vez de borrarlos |

Por eso **no se recomienda `alembic downgrade` en producción**. Si una versión
nueva aplicó migraciones y hay que volver atrás:

1. Si la migración solo **agregó** cosas (tablas nuevas, columnas que aceptan
   nulo), el código anterior normalmente sigue funcionando con el esquema nuevo:
   se revierte solo la imagen y la migración se deja aplicada.
2. Si la migración **cambió o borró** algo que el código anterior necesita, se
   restaura el respaldo de esa base tomado antes de migrar
   ([06 §6](../../docs/06-runbook-operacion.md)) y después se arranca la imagen
   anterior.

El paso 2 depende de que **exista ese respaldo**. Hoy los respaldos son manuales
([08 §2.3](../../docs/08-pendientes-y-deuda.md)): este es el riesgo principal
del rollback.

A favor: el CI no despliega solo cuando un commit trae migraciones nuevas
(`.github/scripts/actualizar-kubero.sh`), así que siempre hay un momento manual
para respaldar antes de migrar.

---

## 5. Dos formas de volver atrás

### A. Cambiar el tag en Kubero (rápido, temporal)

1. Anotar el `sha` desplegado y el de destino (sección 3).
2. En Kubero, en `ms1`–`ms4` y `gateway`: tag `sha-<destino>` de
   `tallerconnect-backend`. En `web`: el mismo tag de `tallerconnect-frontend`.
3. Redeploy en orden `ms1`–`ms4`, `gateway`, `web` (06 §4.2).
4. Verificar: `/api/health/servicios` en 200 y `smoke_prefijos_gateway.py`.

Tarda unos minutos y no depende de GitHub.

**Limitación importante:** el próximo push a `main` vuelve a desplegar la última
versión, porque el job `deploy-kubero` fija `sha-<commit nuevo>` en las seis
apps. El rollback por tag es una medida de emergencia, no la solución.

### B. Revertir el commit en `main` (permanente)

1. `git revert <commit>` en una rama, merge por el flujo normal
   (`→ Develop → main`).
2. El CI corre las pruebas, publica la imagen y la despliega solo.
3. Verificar igual que en A.

El build y el deploy de un commit tardan del orden de 1,5 minutos (run
`46110688775`: 05:07:56 → 05:09:16 UTC), más el tiempo de las pruebas y de
revisión.

**Recomendación:** A para recuperar el servicio de inmediato y B enseguida para
que el arreglo no se pierda con el siguiente push. Avisar en el grupo antes de
A, para que nadie publique en `main` mientras tanto.

---

## 6. Qué se verificó para este estudio

| Condición | Cómo | Resultado |
| --- | --- | --- |
| Las imágenes anteriores existen | Manifiestos de GHCR para 4 commits × 2 imágenes | 8/8 → 200 |
| Mismo esquema entre versiones | Migraciones en el árbol de cada commit | 38 en las cuatro |
| Mismo contrato | `_VERSION` de `gateway/documentation/openapi.py` en cada commit | 3.1.0 en las cuatro |
| Reversibilidad de migraciones | Lectura de cada `downgrade()` | Tabla de la sección 4 |
| El deploy automático conserva la configuración | Lectura de `actualizar-kubero.sh` | Solo cambia `image.repository` e `image.tag` |
| Duración de un deploy | Run `46110688775` | ≈ 80 s |

No se verificó: un rollback real ni una restauración real de respaldo
(pendiente también en [07](../../docs/07-pruebas-realizadas.md), «recuperación
ante desastre»).

---

## 7. Recomendaciones

1. **Respaldar antes de toda migración en producción** (06 §6.1), y guardar en
   el resumen del deploy el nombre del respaldo.
2. **Escribir migraciones aditivas** cuando se pueda (agregar columnas con nulo,
   no renombrar ni borrar en el mismo paso), para que el rollback siga siendo
   solo de imagen.
3. **Ensayar una restauración** de una base en un ambiente de pruebas
   (`scripts/demo_final.py`) antes de la entrega final.
4. **No borrar imágenes viejas de GHCR**: son el punto de retorno.
5. Para el Sprint 4: respaldos automáticos (08 §2.3) y un workflow manual
   (`workflow_dispatch`) que despliegue un `sha` elegido, para no editar seis
   apps a mano.
