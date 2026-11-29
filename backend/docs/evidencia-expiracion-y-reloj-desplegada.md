# Evidencia: expiración de JWT y diferencias de reloj en ambiente desplegado

Fecha: 2026-11-29 · Rama `DerisA` · Gateway:
`https://api-tallerconnect.inf.uct.cl` (Kubero UCT).

Objetivo: comprobar contra el ambiente real cuánto dura el JWT emitido, si los
relojes del despliegue y del cliente presentan un desfase relevante y si un token
deja de ser aceptado cuando vence. Solo se hicieron logins y `GET`: **no se
crearon, modificaron ni borraron datos de negocio**.

La cuenta demo sale de `docs/04-datos-de-prueba.md`; la clave se sustituye por
`<clave>` en los comandos. Los scripts usados son temporales, están fuera del
repo y no versionan credenciales ni secretos.

## Restricción de la prueba directa

La clave HS256 vive solo en el panel de Kubero (`docs/03-variables-entorno.md`).
Se comprobó que la clave de `backend/.env` **no** valida un token emitido por el
despliegue, así que falsificar un JWT con `exp` manipulado habría demostrado una
firma inválida, no una expiración. Por eso no se forjaron tokens: la expiración
se prueba esperando a que venza un token emitido por el propio MS1.

## 1. Emisión, vigencia y reloj

Se repitió el login cuatro veces con 3 s entre ellas y se comparó la cabecera
HTTP `Date` del despliegue con la hora UTC local. Resultados reales:

| # | `Date` servidor (UTC) | Local medio (UTC) | Servidor − local | `exp − Date` | Latencia |
|---|---|---|---|---|---|
| 1 | 03:02:17.000 | 03:02:18.470 | −1.470 s | 60.000 min | 1.952 s |
| 2 | 03:02:22.000 | 03:02:23.251 | −1.252 s | 60.000 min | 1.610 s |
| 3 | 03:02:27.000 | 03:02:28.013 | −1.014 s | 60.000 min | 1.912 s |
| 4 | 03:02:32.000 | 03:02:32.826 | −0.826 s | 60.000 min | 1.712 s |

- El desfase observado está entre **−1.470 s y −0.826 s**. La cabecera `Date`
  tiene resolución de 1 s y se genera al iniciar la respuesta, mientras que la
  latencia medida fue de 1.6 a 2.0 s: los valores son compatibles con un reloj
  sincronizado y **no permiten afirmar un desfase real del servidor**. Lo que sí
  se descarta es un desfase de minutos, que habría invalidado tokens vigentes.
- `exp` menos la hora del propio servidor dio exactamente **60.000 min** en las
  cuatro muestras, coherente con `MS1_JWT_EXPIRE_MINUTES=60`
  (`docs/03-variables-entorno.md`).
- Ejemplo concreto: login a las `03:00:45Z`, `exp = 1795924845`
  (`2026-11-29T04:00:45Z`), `ttl` según el servidor = 60.000 min.
- Claims recibidos: `sub`, `roles`, `exp`; `alg=HS256`. No aparecieron `iat` ni
  `nbf`, así que el reloj se comparó con `Date` y con el propio `exp`, no con
  claims de emisión.

El token recién emitido fue aceptado de inmediato:

| Endpoint | Resultado |
|---|---|
| `GET /api/auth/me` (MS1) | `200` |
| `GET /api/vehiculos` (MS2) | `200` |

## 2. Contrato de expiración en el código

`backend/shared/auth.py` valida con
`jwt.decode(..., options={"require_exp": True, "require_sub": True})` y no
configura `leeway`, por lo que no hay margen añadido para desfases de reloj; el
caso está registrado como J15 en
`backend/docs/estudio-fallos-jwt-ataques-credenciales.md`. Las pruebas locales
cubren tokens vencidos en MS1, MS3 y MS4.

Comando ejecutado en `backend/`:

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_jwt.py tests/test_seguridad_autenticacion.py tests/test_validacion_jwt_independiente.py tests/test_integridad_token_jwt.py -q
```

Resultado: **145 passed, 1 warning** (el `StarletteDeprecationWarning` habitual
de `TestClient`, ajeno a esta tarea).

## 3. Expiración real en el despliegue

Se emitió un token con el login demo a las `03:01:26Z`; su `exp` fue
`2026-11-29T04:01:24Z`, según la hora del propio servidor. Se envió la misma
petición `GET /api/auth/me` con ese token antes de vencer y 120 s después de su
`exp`. No se modificó el token ni la configuración entre ambas llamadas.

| Momento | Hora local (UTC) | `Date` servidor | Resultado real |
|---|---|---|---|
| Antes de expirar | `03:01:26.245Z` | `03:01:24Z` | `200`, id 1, roles `["cliente"]` |
| Después de expirar | `04:03:24.461Z` | `04:03:22Z` | `401`, `{"detail": "No autenticado"}`, `WWW-Authenticate: Bearer` |

El resultado fue `ok=true`: el mismo token que autenticó antes de vencer deja de
hacerlo después, con la `401` normalizada del contrato. Es una prueba de la
expiración real del despliegue, no de una firma inválida: el token fue emitido
por el propio MS1 y no se alteró.

## Observaciones

- La medición de reloj se hizo con la hora local del cliente (Windows) y la
  cabecera `Date` de la Gateway; no se accedió al reloj interno de los pods.
- No se probó el login con contraseña incorrecta para no arriesgar un `429`
  sobre una cuenta demo compartida.

## No validado

- Clave JWT configurada en Kubero ni firma local de tokens (no coincide con la
  del entorno local).
- Desfase sub-segundo ni comportamiento en el borde exacto de `exp` con un token
  firmado por el despliegue.
- Dominios directos `msN-tallerconnect...`: toda la validación entró por la
  Gateway.
- Mutaciones de datos ni renovación de token (el diseño no tiene *refresh*).

## Conclusión

La expiración quedó validada en el ambiente desplegado: el JWT se emite con 60
minutos de vigencia según el reloj del servidor, no muestra desfase de minutos
frente al cliente, es aceptado mientras está vigente y se rechaza con `401`
después de vencer. No se modificó código, no se tocó frontend y esta actualización
del documento aún no se subió a la rama.
