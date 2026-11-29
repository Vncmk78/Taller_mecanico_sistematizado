# Evidencia: regresión final de autenticación y autorización

Fecha: 2026-11-29 · Rama `DerisA`, base `32f9cf5` · Gateway:
`https://api-tallerconnect.inf.uct.cl` (Kubero UCT).

Objetivo: cerrar la verificación de autenticación/autorización con la suite
completa del backend y los smokes en vivo del ambiente desplegado. Solo se
ejecutaron logins y `GET`: **no se crearon, modificaron ni borraron datos de
negocio**, no se asignaron roles y no se tocó frontend.

## 0. Dependencias de otras tareas

Se revisaron los commits de `origin/main` y `origin/Develop` ausentes en
`DerisA` (`b149b05`, `bb46fb7`, `65092fd7`, `1de1e915`, `c40baa3c`): son de
persistencia, respaldo, migraciones y documentación de despliegue. Ninguno
modifica `backend/shared/auth.py`, el gateway, los guards de los servicios ni
las pruebas de autenticación/autorización. Por lo tanto **la tarea no depende de
otras tareas pendientes** y se ejecutó sobre `DerisA` tal cual.

`docs/08-pendientes-y-deuda.md` §3 registra un redeploy pendiente en `Vicente`
para una corrección de `backend/services/__init__.py`. No bloquea esta
regresión: todos los smokes en vivo de auth pasaron con el despliegue actual.

## 1. Suite completa del backend

Comando ejecutado en `backend/`:

```powershell
.\.venv\Scripts\python.exe -m pytest tests -q --durations=10
```

Resultado: **2483 passed, 133 skipped, 1 warning en 581.78 s (9:41)**. El
`StarletteDeprecationWarning` de `TestClient` es el habitual y ajeno a esta
tarea. Los `skipped` son grupos condicionales del propio suite (no fallos).

Diez pruebas más lentas:

| Tiempo | Prueba |
|---|---|
| 33.93 s | `tests/test_ambiente_pruebas.py::test_rotar_dos_veces_da_claves_distintas` |
| 30.11 s | `tests/test_ambiente_pruebas.py::test_rotar_clave_firma_actualiza_las_cuatro_y_no_muestra_claves` |
| 13.73 s | `tests/test_ambiente_pruebas.py::test_rotar_invalida_tokens_firmados_con_la_clave_anterior` |
| 9.94 s | `tests/test_ambiente_pruebas.py::test_la_configuracion_generada_apunta_solo_al_ambiente_de_pruebas` |
| 9.21 s | `tests/test_gateway_openapi_ejemplos.py::test_openapi_cumple_el_especificador` |
| 9.02 s | `tests/test_gateway_openapi_version_estable.py::test_archivo_congelado_es_openapi_valido` |
| 7.29 s | `tests/test_ambiente_pruebas.py::test_rotar_rechaza_configuracion_invalida_sin_modificar` |
| 7.02 s | `tests/test_ambiente_pruebas.py::test_rechaza_destinos_ajenos[cambios0-MS2_DATABASE_URL debe ser 127.0.0.1:5444/taller_ms2_pruebas]` |
| 7.00 s | `tests/test_ambiente_pruebas.py::test_rechaza_destinos_ajenos[cambios6-SGTM_AMBIENTE debe ser 'pruebas']` |
| 6.86 s | `tests/test_ambiente_pruebas.py::test_rechaza_destinos_ajenos[cambios1-GATEWAY_MS2_URL debe apuntar]` |

Tres de las cuatro pruebas más lentas cubren rotación de claves de firma, una
parte directa de la regresión de autenticación; todas pasaron.

Nota: el primer intento con timeout de 600 s se cortó al 96 % sin resultado
final. Se relanzó el mismo comando en segundo plano con `--durations=10` y
terminó normalmente.

## 2. Salud del despliegue

```powershell
.\.venv\Scripts\python.exe scripts/verificar_salud.py --base https://api-tallerconnect.inf.uct.cl --sin-color --json <ruta-temporal>\salud-regresion-final.json
```

Resultado: **6/6 comprobaciones OK** a las `2026-11-29T16:38:32Z`: gateway,
salud agregada de bases, y MS1–MS4 con proceso y base en `ok`; MS4 también con
almacenamiento en `ok` (2452 ms).

## 3. Smoke de prefijos y autenticación

```powershell
.\.venv\Scripts\python.exe scripts/smoke_prefijos_gateway.py --gateway https://api-tallerconnect.inf.uct.cl --email cliente@pruebas.cl --password '<clave>' --timeout 30 --json <ruta-temporal>\smoke-auth-regresion.json
```

Resultado: **33 pasan, 0 fallan, 0 omitidos de 33**.

- `GET /api/health` y `/api/health/servicios`, más los cuatro diagnósticos
  individuales: `200`.
- Los diez endpoints protegidos representativos devuelven `401` del
  microservicio sin token; ninguno responde `502/503/504` ni un error de la
  Gateway.
- Los alias heredados llegan al microservicio (`404` propio) y un prefijo
  inexistente devuelve `404 RUTA_NO_ENCONTRADA` de la Gateway.
- Con el token de cliente: `200` en auth, notificaciones, vehículos, órdenes,
  perfil de cliente y evidencias; `422` en presupuestos (falta parámetro);
  `403` en repuestos, proveedores e inventario.
- `POST /api/auth/login` → `200` con `access_token`.

## 4. Prueba HTTP por rol

```powershell
$env:APP_TEST_CLIENTE_EMAIL='cliente@pruebas.cl'; $env:APP_TEST_CLIENTE_PASSWORD='<clave>'
$env:APP_TEST_MECANICO_EMAIL='mecanico@pruebas.cl'; $env:APP_TEST_MECANICO_PASSWORD='<clave>'
$env:APP_TEST_ADMINISTRADOR_EMAIL='administrador@pruebas.cl'; $env:APP_TEST_ADMINISTRADOR_PASSWORD='<clave>'
.\.venv\Scripts\python.exe scripts/prueba_integracion_app.py --gateway https://api-tallerconnect.inf.uct.cl --salida <directorio-temporal-nuevo>
```

Resultado: **0 fallos, 0 grupos omitidos** (24 respuestas anonimizadas).

- Sin token: `401` con desafío `Bearer` en `/api/auth/me`, `/api/vehiculos` y
  `/api/ordenes`.
- Cliente: login `200`, `/me` con un único rol, `/vehiculos` `200`,
  `/vehiculos/asignados` `403`, `/ordenes` y detalle/historial/vehículo/evidencias
  de la orden 1 `200`.
- Mecánico: `/vehiculos` `403`, `/vehiculos/asignados` `200`, el resto de
  consultas de orden `200`.
- Administrador: `/vehiculos` `200`, `/vehiculos/asignados` `403`, el resto de
  consultas de orden `200`.

## 5. Evidencias complementarias ya publicadas

Estas verificaciones se ejecutaron antes de esta regresión y se reutilizan como
entrada, sin repetir mutaciones sobre cuentas compartidas:

- [`evidencia-autenticacion-desplegada.md`](evidencia-autenticacion-desplegada.md):
  JWT, claims, rechazo sin token y con token alterado; 21/21 comprobaciones.
- [`evidencia-expiracion-y-reloj-desplegada.md`](evidencia-expiracion-y-reloj-desplegada.md):
  expiración real (`200` antes de `exp`, `401` 120 s después) y reloj sin desfase.
- [`evidencia-cuentas-multirol-staging.md`](evidencia-cuentas-multirol-staging.md):
  76 comprobaciones, 0 fallos; unión de roles en MS1, MS2 y MS3.

## 6. Observación

Se mantiene la desalineación documental ya reportada y no corregida por estar
fuera de alcance: los mensajes 403 de `/vehiculos` son propios de MS2
(`Se requiere rol Cliente o Administrador`, `Se requiere rol Mecánico`) mientras
`backend/shared/errores_auth.py` describe un mensaje normalizado, y
`backend/docs/estudio-rbac-multiples-roles.md` §5.2 aún afirma que
`administrador` solo no ve vehículos, lo cual el código vigente y el despliegue
desmienten.

## No validado

- Secretos del panel de Kubero, SMTP/FCM, escrituras, subidas a S3 ni flujos de
  negocio.
- Dominios directos `msN-tallerconnect...`: toda la validación entró por la
  Gateway.
- Asignación/retirada de roles en staging: habría mutado cuentas compartidas.
- Contraseña incorrecta y bloqueo por intentos, para no disparar un `429` sobre
  cuentas demo compartidas.

## Conclusión

Regresión final: **2483 passed y 133 skipped** en la suite completa, más los
tres smokes en vivo sin fallos (salud 6/6, prefijos 33/33, prueba por rol 0
fallos). La autenticación y la autorización responden según el contrato en el
despliegue actual. No se modificó código, no se tocó frontend y no se hicieron
commit ni push para esta tarea.
