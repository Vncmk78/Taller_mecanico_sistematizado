# Evidencia: validación de flujos de autenticación para web y móvil

Fecha: 2026-12-02 · Rama `DerisA` · Gateway:
`https://api-tallerconnect.inf.uct.cl`.

Objetivo: validar los flujos de autenticación usados por web y app móvil a
través de la Gateway, sin modificar frontend ni realizar escrituras de negocio.

## 1. Dependencias

No se identificó dependencia bloqueante de otras tareas. La validación usó el
contrato vigente (`/api/auth/register`, `/api/auth/login`, `/api/auth/me`,
Bearer JWT), los smokes existentes y el despliegue público actual. Se revisó el
historial reciente y no hay cambios ajenos en `DerisA` que afecten auth.

## 2. Pruebas automatizadas locales (backend)

Se ejecutó el conjunto focalizado de pruebas de autenticación/autorización:

```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest tests/test_auth_api.py tests/test_credenciales_vacias_y_multirol.py tests/test_integracion_jwt_gateway_ms2.py tests/test_integridad_token_jwt.py tests/test_jwt.py tests/test_login_intentos_fallidos.py tests/test_validacion_jwt_independiente.py tests/test_autenticacion_canales.py tests/test_normalizacion_401_403.py tests/test_swagger_autenticacion.py -q
```

Resultado: **226 passed, 1 warning** en 84.52 s.

Cobertura relevante validada por estos tests:
- Registro público asigna solo rol `cliente`; login emite JWT; `/auth/me` exige
  Bearer y devuelve identidad/roles.
- Validación JWT: firma, expiración, claims obligatorios, algoritmo, formato.
- Validación independiente por microservicio (no depende de que la Gateway
  autentique).
- Canales web/móvil: CORS/preflight para web, peticiones móviles sin Origin,
  reenvío de Authorization, 401 consistente.
- Normalización de respuestas 401/403 y desafío `WWW-Authenticate`.
- Intentos fallidos/bloqueo de login; credenciales vacías/inválidas; multirol.
- Swagger expone esquema bearer y flujos protegidos responden 401 sin authorize.

## 3. Smoke en vivo por Gateway (solo lectura)

### 3.1 Smoke de prefijos/auth

```powershell
.\.venv\Scripts\python.exe scripts/smoke_prefijos_gateway.py --gateway https://api-tallerconnect.inf.uct.cl --email cliente@pruebas.cl --password <demo> --timeout 30 --json <tmp>\smoke.json
```

Resultado: **33 pasan, 0 fallan, 0 omitidos**.

Verificado: health gateway/servicios/MS1-MS4; 401 sin token en endpoints
protegidos representativos; 404 propio en alias heredados; 404
`RUTA_NO_ENCONTRADA` en prefijo inexistente; login 200 con `access_token`;
con token de cliente: 200 en auth/notificaciones/vehículos/órdenes/perfil/
evidencias, 422 esperado en presupuestos sin parámetro, 403 esperado en
repuestos/proveedores/inventario.

### 3.2 Prueba de integración por rol (web/móvil)

```powershell
$env:APP_TEST_CLIENTE_EMAIL='cliente@pruebas.cl'; $env:APP_TEST_CLIENTE_PASSWORD='<demo>'
$env:APP_TEST_MECANICO_EMAIL='mecanico@pruebas.cl'; $env:APP_TEST_MECANICO_PASSWORD='<demo>'
$env:APP_TEST_ADMINISTRADOR_EMAIL='administrador@pruebas.cl'; $env:APP_TEST_ADMINISTRADOR_PASSWORD='<demo>'
.\.venv\Scripts\python.exe scripts/prueba_integracion_app.py --gateway https://api-tallerconnect.inf.uct.cl --salida <tmp>\integracion-run2
```

Resultado: **0 fallos; 0 grupos de consultas omitidos**.

Verificado:
- Sin token: `401` con desafío Bearer en `/api/auth/me`, `/api/vehiculos`,
  `/api/ordenes`.
- Cliente: login 200, `/me` activo con rol único, acceso permitido a
  vehículos/órdenes/detalle/historial/vehículo/evidencias; `/vehiculos/asignados`
  403.
- Mecánico: login 200, `/vehiculos` 403, `/vehiculos/asignados` 200, consultas
  de orden/vehículo/evidencias permitidas.
- Administrador: login 200, `/vehiculos` 200, `/vehiculos/asignados` 403,
  consultas de orden/vehículo/evidencias permitidas.

## 4. No validado / límites

- No se ejecutó la suite completa del backend (solo subconjunto auth); la
  regresión completa previa está en
  `evidencia-regresion-final-autenticacion.md`.
- No se hicieron escrituras: no registro de nuevas cuentas de prueba, no
  asignación/retiro de roles, no cambio de contraseña, no bloqueo por intentos
  en vivo contra cuentas demo.
- No se validó FCM/SMTP real (correo está desactivado por configuración;
  verificación de correo de registro ya reportada por separado).
- No se validó app móvil nativa instalada; se validó el contrato HTTP usado por
  web y móvil vía Gateway.

## 5. Conclusión

Los flujos de autenticación usados por web y móvil pasan la validación
ejecutada: **226 tests locales de auth pasaron** y los smokes en vivo por
Gateway dieron **33/33** y **0 fallos** por rol, sin escrituras de negocio.