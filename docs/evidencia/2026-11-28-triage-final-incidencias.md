# Triage final de incidencias

Semana 12 · Triage final de incidencias antes de la presentación.

Registro: 28-11-2026 (America/Santiago). Versión desplegada: `sha-5bf7401`.

## Fuentes revisadas

- [Regresión semana 12](2026-11-28-regresion/regresion-semana12.md) (§5, R-01 a R-04)
- [13 — Checklist final de despliegue](../13-checklist-final-despliegue.md)
- [08 — Pendientes y deuda](../08-pendientes-y-deuda.md)
- Hallazgos de [07 §22.3](../07-pruebas-realizadas.md) (H1 a H4)
- Issues abiertos en GitHub: **0**

## Criterio

| Decisión | Significa |
| --- | --- |
| **Demo** | Puede romper lo que se muestra en la presentación: se resuelve o se verifica antes |
| **Cerrada** | Resuelta y verificada |
| **Se documenta** | Limitación conocida que no afecta la demo; queda explicada |
| **Sprint 4** | Mejora que se propone como objetivo del siguiente sprint |

## 1. Antes de la demo

| # | Incidencia | Riesgo para la demo | Responsable | Acción |
| --- | --- | --- | --- | --- |
| T-01 | **H3** — la app móvil usa por defecto `https://tallerconect.vercel.app/api`, que ya no existe | **Alto.** Si se muestra una build nativa (Expo Go/APK) sin `EXPO_PUBLIC_API_URL`, fallan login, vehículos y órdenes desde el celular | Integra IV | Confirmar con el equipo móvil qué build se presenta y que apunte a `https://api-tallerconnect.inf.uct.cl/api`. Probar login desde el celular antes de la presentación |
| T-02 | Subida de evidencias desde el celular, después del arreglo del ingress | Medio. El límite de 1 MB afectaba también a la app | Integra IV | Ya se avisó al equipo móvil; falta que confirmen una subida con foto real |
| T-03 | No hay respaldo de las bases ni de MinIO | Bajo para la demo, alto si algo sale mal | Despliegue (Bastián) con el equipo | Recomendado: un respaldo manual antes de la presentación (06 §6), acordado con el equipo porque es una operación en producción |

## 2. Cerradas

| # | Incidencia | Cierre |
| --- | --- | --- |
| R-01 | El ingress cortaba en 1 MB las subidas (web y app) | Anotación `proxy-body-size: 13m` en `gateway` y `web`; verificado de 0,9 a 11 MB y foto real de 1,8 MB |
| 08 §3.8 | CrashLoopBackOff de MS1–MS3 por `services/__init__.py` | La corrección (`c5740eb`) está en `sha-5bf7401`; salud 6/6 |
| H1 | 404 de disponibilidad mostrado como error en órdenes sin presupuesto | `ConsumoRepuestosPanel.tsx` ya distingue el 404 de «sin presupuesto» |
| 08 §2.6 | Consola de MinIO expuesta | `:36553` rechaza conexiones desde fuera (checklist 4.6) |
| 08 §3.3 | Tests no ejecutados en CI | El workflow «Verificación SGTM» ya corre frontend y backend en cada push a `main` |
| — | `docs/12` atribuía el corte del ingress a 12 MiB | Corregido (`e9b96e7`) |

Las tres últimas filas de `08` siguen escritas como pendientes en ese
documento; queda en manos de quien lo mantiene actualizarlas.

## 3. Se documentan (no afectan la demo)

| # | Incidencia | Severidad | Responsable | Nota |
| --- | --- | --- | --- | --- |
| R-02 | Nginx de la web (`12m`) responde HTML entre 12 y 13 MiB | Menor | Frontend | Arreglo propuesto: `client_max_body_size 13m`. Informado al equipo |
| R-03 | Ante un 413 la web dice «Sin conexión» | Media | Frontend | Informado al equipo, con archivos y prueba sugerida |
| R-04 | Diagnóstico de MS4 dio 503 una vez por latencia | Menor | — | 40/40 sondeos posteriores en `ok` |
| H2 | La app móvil no muestra notificaciones (el endpoint funciona) | Media | Integra IV | No es parte del contrato que exige la demo (login, vehículos, órdenes) |
| 08 §1.1 | Correo desactivado (sin SMTP) | Alta | MS1 | La bandeja interna cubre la demo |
| 08 §1.2 | Push FCM sin proyecto | Alta | MS1 / Integra IV | Igual que el anterior |
| 08 §2.1 | DNS de evidencias con nombres poco intuitivos | Media | Despliegue | Funciona; solo es nomenclatura |
| 08 §3.1–3.2 | `auth-service/` y `presupuestos-service/` legados | Baja | Equipo | `verificar_config_ambiente.py --repo` avisa de claves de desarrollo en `presupuestos-service/` |
| 08 §3.4–3.5 | README raíz y tabla de responsables | Baja | Equipo | Antes de la entrega final |
| Checklist 5.3 | `KUBERO_TOKEN` vence el 11-01-2027 | Media | Despliegue | Renovar antes (06 §4.2). El token `cli` vence el 29-11-2026 |
| Checklist 1.5 | App `frontend-movil` (Integra IV) en la misma fase de producción | — | — | No borrar; el CI no la modifica |

## 4. Propuestas para el Sprint 4

| Origen | Objetivo propuesto |
| --- | --- |
| 08 §1.1, §1.2, H2 | Notificaciones reales por correo y push |
| 08 §1.3, R-02, R-03 | Política de tamaño de archivos acordada con el equipo móvil (subida por partes o límite mayor) y errores claros en web y app |
| 08 §2.3, T-03, [estudio de rollback](../../backend/docs/estudio-rollback-despliegue.md) | Respaldos automáticos y ensayo de restauración |
| 08 §2.4, §2.5, R-04 | Réplicas y monitoreo con alertas |
| Estudio de rollback §7 | Workflow manual para desplegar un `sha` elegido |

## Resumen

- **0 incidencias de nuestro sistema que bloqueen la demo.** La única crítica
  (R-01) se corrigió y verificó hoy.
- **1 riesgo externo alto (T-01):** la URL por defecto de la app móvil. Hay que
  confirmarlo con Integra IV antes de presentar.
- 6 cerradas, 11 documentadas y 5 propuestas para el Sprint 4.
