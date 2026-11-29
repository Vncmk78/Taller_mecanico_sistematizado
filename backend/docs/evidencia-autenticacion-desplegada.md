# Evidencia: autenticación en ambiente desplegado

Fecha: 2026-11-28 · Rama `DerisA`, commit base `5bf74012` ·
Gateway: `https://api-tallerconnect.inf.uct.cl` (Kubero UCT).

Objetivo: comprobar contra el ambiente real que el login emite un JWT válido,
que los endpoints protegidos rechazan peticiones sin token y que el token emitido
es aceptado por los cuatro microservicios con los permisos del rol. Solo se
hicieron `GET` y login: **no se crearon, modificaron ni borraron datos de
negocio**.

Las cuentas demo salen de `docs/04-datos-de-prueba.md`. En los comandos se
reemplaza la clave por `<clave>` para no repetirla. La URL anterior de Vercel
fue retirada del repo (ver `docs/07-pruebas-realizadas.md` §24), por lo que no se
usa en esta validación.

## Comprobaciones ejecutadas

Todas se ejecutaron desde `backend/` con el entorno virtual del proyecto.

### 1. Salud del despliegue

```powershell
.\.venv\Scripts\python.exe scripts/verificar_salud.py --base https://api-tallerconnect.inf.uct.cl --sin-color --json <ruta-temporal>\salud-auth-kubero.json
```

Resultado: `6/6 comprobaciones OK` (gateway, salud agregada, MS1–MS4 con base y
almacenamiento de MS4). Comprobado a las `2026-11-29T02:21:23+00:00` UTC.

### 2. Smoke de autenticación y prefijos

```powershell
.\.venv\Scripts\python.exe scripts/smoke_prefijos_gateway.py --gateway https://api-tallerconnect.inf.uct.cl --email cliente@pruebas.cl --password '<clave>' --timeout 30 --json <ruta-temporal>\smoke-auth-kubero.json
```

Resultado final: `33 pasan, 0 fallan, 0 omitidos de 33`.

Detalle relevante:

- `POST /api/auth/login` → `200` con `access_token`.
- Los diez endpoints protegidos representativos devuelven `401` del
  microservicio cuando no se envía token.
- Con el token de cliente, los diez prefijos responden desde el microservicio:
  `200` en autenticación, notificaciones, vehículos, órdenes, perfil de cliente
  y evidencias; `422` en presupuestos (falta parámetro); `403` en repuestos,
  proveedores e inventario. No aparece ningún `502/503/504` de la Gateway.
- Los alias heredados devuelven `404` del microservicio y el prefijo inexistente
  devuelve `404 RUTA_NO_ENCONTRADA` de la Gateway.

### 3. Contrato del JWT y control por roles

Se ejecutó un script temporal fuera del repo (no versionado) contra la misma
Gateway. Resultado: `21/21 comprobaciones OK`.

- Login de cliente (`id 1`) y de administrador (`id 3`): `200`,
  `token_type=bearer`, JWT de tres segmentos, cabecera `alg=HS256`.
- Claims presentes en ambos tokens: `sub`, `roles` y `exp`, con `exp` en el
  futuro. Roles declarados: `['cliente']` y `['administrador']`.
- `GET /api/auth/me` con cada token devuelve el mismo correo y el mismo `id`
  que el claim `sub`.
- Cliente: `GET /api/vehiculos` → `200`; `GET /api/repuestos` → `403`.
- Administrador: `GET /api/repuestos` → `200`.
- Token alterado → `401`; petición sin token → `401`.

La firma HS256 no se verificó localmente porque el secreto vive solo en el panel
de Kubero. La evidencia en vivo es que MS1–MS4 aceptan el token emitido y
rechazan el token alterado, además del barrido de tokens inválidos documentado
en `verificacion-jwt-independiente.md`.

## Observación

La primera ejecución del smoke dio `/api/health/servicios` → `503` mientras los
cuatro diagnósticos individuales respondían `200`. La repetición inmediata y
`verificar_salud.py` dieron `200` y `6/6 OK`. Es el arranque en frío/timeout del
health check ya descrito en `smoke-tests-gateway.md`; no se cambió código ni
configuración y no afecta a los resultados de autenticación.

No se probó el login con contraseña incorrecta ni el bloqueo tras cinco
intentos, para no disparar un `429` sobre una cuenta demo compartida.

## No validado

- Secretos configurados en el panel de Kubero.
- Envío de correo SMTP ni push FCM.
- Dominios directos `msN-tallerconnect...` (toda la validación entró por la
  Gateway).
- Mutaciones de datos, subida de evidencias ni flujos de negocio.
- Renovación de token: el diseño no tiene refresh token.

## Conclusión

La autenticación quedó validada en el ambiente desplegado: login, JWT, claims,
rechazo sin token, rechazo de token alterado y autorización por roles responden
como se espera. No se modificó frontend, no se hicieron cambios de código y no
se ejecutaron commit ni push.
