# Apoyo para demostración final (backend)

Guía breve de apoyo para preparar y acompañar la demostración final desde el
lado backend. Consolida los artefactos ya existentes; no reemplaza la
documentación operativa detallada.

## Alcance y dependencias

- **Alcance:** backend/API, datos de demostración, verificaciones previas y
  contingencias. No cubre cambios de frontend.
- **Se puede preparar ahora:** revisión de guion, cuentas, comandos, smoke tests
  y documentación.
- **Depende de otros/equipo para ejecutar la demo en vivo:**
  - **Infraestructura/despliegue (Kubero/UCT):** que el ambiente desplegado esté
    arriba y con la versión esperada (`docs/06-runbook-operacion.md`,
    `docs/12-endpoints-y-evidencia-despliegue.md`).
  - **Datos/BD/MinIO:** acceso al `.env` o variables del ambiente si se requiere
    cargar/limpiar datos; credenciales de MinIO para evidencias.
  - **Frontend/app móvil:** disponibilidad de la interfaz que se va a mostrar.
  - **Coordinación con Vicente:** antes de limpiar datos, confirmar qué datos
    UAT/conservados deben mantenerse. La limpieza de datos de prueba quedó en
    standby por falta de DSN/MinIO en esta máquina y confirmación de alcance.

## Ambientes y artefactos relevantes

| Opción | Cuándo usarla | Referencia |
|---|---|---|
| Despliegue Kubero (actual) | Demo con ambiente público compartido | `docs/README.md`, `docs/04-datos-de-prueba.md`, `docs/06-runbook-operacion.md` |
| Perfil local demo final | Demo local aislada, con datos nuevos/reproducibles | `backend/docs/ambiente-pruebas.md`, `backend/scripts/demo_final.py` |
| Datos demo controlados en BD | Cargar/verificar/limpiar/reiniciar escenarios DEMO | `backend/docs/datos-demostracion.md`, `backend/scripts/datos_demo.py` |

URLs de despliegue (verificar antes de la demo):
- Web: `https://tallerconnect.inf.uct.cl`
- API Gateway: `https://api-tallerconnect.inf.uct.cl`
- Salud: `GET /api/health`, `GET /api/health/servicios`

## Cuentas de demostración

Usar solo cuentas sintéticas de prueba. No exponer secretos de infraestructura.

| Rol | Correo | Contraseña |
|---|---|---|
| Cliente | `cliente@pruebas.cl` | `ClientePrueba123!` |
| Mecánico | `mecanico@pruebas.cl` | `MecanicoPrueba123!` |
| Administrador | `administrador@pruebas.cl` | `AdminPrueba123!` |

Fuente: `backend/scripts/seed_usuarios_prueba.py` y `docs/04-datos-de-prueba.md`.
Existen también cuentas con combinaciones de roles para pruebas específicas.

## Preparación rápida antes de la demo

### 1) Verificar salud del backend

```bash
curl -s https://api-tallerconnect.inf.uct.cl/api/health
curl -s https://api-tallerconnect.inf.uct.cl/api/health/servicios
```

Esperado: Gateway `ok` y servicios MS1–MS4 en estado `ok` (MS4 puede aparecer
`degradado` si el almacenamiento no está disponible; revisar antes de mostrar
evidencias).

### 2) Smoke de prefijos Gateway (solo lectura)

Desde `backend/`:

```bash
.\.venv\Scripts\python.exe scripts/smoke_prefijos_gateway.py --gateway https://api-tallerconnect.inf.uct.cl --email administrador@pruebas.cl --password AdminPrueba123! --timeout 20
```

Esperado: todas las comprobaciones aplicables en `PASA`, sin `502/503/504` de
Gateway por ruta publicada.

### 3) Smoke de seguridad rápido (opcional, antes de demo)

Ejecutar la suite automatizada focalizada desde `backend/`:

```bash
.\.venv\Scripts\python.exe -m pytest tests/test_gateway_smoke_prefijos.py tests/test_acceso_indebido_roles.py tests/test_acceso_recursos_ajenos_mismo_rol.py tests/test_seguridad_autenticacion.py tests/test_credenciales_vacias_y_multirol.py -q
```

Resultado de referencia (2026-12-03, DerisA): 102 passed, 1 warning.

### 4) Datos

- Si se usa despliegue existente, validar con `docs/04-datos-de-prueba.md` que
  existan vehículos/órdenes/presupuestos esperados.
- Si se usa perfil local demo final, seguir
  `backend/docs/ambiente-pruebas.md` (`demo_final.py configurar/infra/migrar/iniciar/sembrar`).
- No usar `datos_demo.py reiniciar/limpiar` en producción sin confirmación
  explícita y sin la marca de ambiente correcta.

## Guion sugerido de demostración (backend/API)

Guion mínimo (adaptar según el frente que se muestre):

1. **Autenticación:** login como cliente/admin; mostrar `/api/auth/me`.
2. **Vehículos y órdenes:** listar vehículos del cliente y órdenes visibles por rol.
3. **Flujo de orden:** crear/ingresar orden, asignar mecánico, avanzar estados según permisos.
4. **Presupuesto:** mecánico/admin crea presupuesto, admin envía, cliente aprueba/rechaza.
5. **Evidencias:** mecánico/admin sube evidencia; cliente ve solo las visibles/confirmadas.
6. **Notificaciones:** revisar bandeja por usuario tras cambios de estado/presupuesto.
7. **Controles de seguridad (si se pide):** ruta sin token → 401; rol sin permiso → 403; recurso ajeno/no asignado → 404 sin enumeración.

Detalle base de datos y escenarios: `docs/04-datos-de-prueba.md` y
`backend/docs/datos-demostracion.md`.

## Contingencias rápidas

| Problema | Qué revisar | Acción segura |
|---|---|---|
| Gateway o MS caído | `/api/health/servicios`, logs del servicio | Ver `docs/06-runbook-operacion.md`; no reiniciar todo sin revisar logs |
| 401 inesperado | token vencido/inválido, reloj, login | Volver a autenticar; confirmar credenciales demo |
| 403 esperado/inesperado | rol del usuario y matriz | Confirmar con `backend/docs/matriz-autorizacion-roles.md` |
| 404 en recurso | visibilidad/propiedad/asignación | Puede ser protección anti-enumeración; validar con usuario/rol correcto |
| Evidencias fallan | estado de MinIO/S3, MS4 health storage | Evitar mostrar subida si almacenamiento está degradado; tener capturas/evidencia previa |
| Correos no llegan | SMTP/Mailpit/canal | En demo local usar Mailpit del perfil demo final; en despliegue confirmar canal habilitado |
| Datos inconsistentes | ambiente equivocado, semillas parciales | No limpiar en caliente durante demo; usar ambiente de respaldo o guion con datos existentes |

## Evidencia y verificaciones realizadas (esta preparación)

- Revisión de artefactos existentes: `backend/docs/datos-demonstracion.md`,
  `backend/docs/ambiente-pruebas.md`, `docs/04-datos-de-prueba.md`,
  `docs/06-runbook-operacion.md`, scripts `demo_final.py` y `datos_demo.py`.
- No se ejecutaron pruebas adicionales en esta tarea de documentación; se
  referencian smoke tests ya ejecutados el 2026-12-03 en `DerisA` (ver
  conversación/evidencia previa: pytest seguridad 102 passed, smoke gateway
  desplegado 33/33 PASS, smoke ad-hoc seguridad 13/13 PASS).

## Pendientes

- Confirmar con el equipo el **ambiente objetivo** de la demostración final
  (Kubero desplegado o perfil local `demo_final`).
- Confirmar con Vicente si se requiere limpiar/cargar datos antes de la demo y
  qué datos UAT deben conservarse.
- Si se necesita demo de evidencias/correo en despliegue, validar previamente
  MinIO/S3 y canal SMTP/FCM según ambiente.
- Si el equipo quiere, se puede convertir esta guía en un checklist imprimible
  con responsables y horario, pero no se creó para evitar alcance extra no
  solicitado.
