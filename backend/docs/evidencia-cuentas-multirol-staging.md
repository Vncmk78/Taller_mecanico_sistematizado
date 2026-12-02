# Evidencia: cuentas con múltiples roles en staging

Fecha: 2026-11-29 · Rama `DerisA` · Gateway:
`https://api-tallerconnect.inf.uct.cl` (Kubero UCT, ambiente de staging/pruebas).

Objetivo: comprobar en vivo que las cuentas con más de un rol emiten un JWT con
todos sus roles y que la autorización responde por **unión** de roles en MS1,
MS2 y MS3. Solo se hicieron logins y `GET`: **no se asignaron ni retiraron
roles, no se crearon ni modificaron datos**.

Las cuentas y credenciales salen de `docs/04-datos-de-prueba.md` (índices 1, 2 y
4–7). El script usado es temporal, está fuera del repo y no versiona
credenciales.

## Resultado general

**76 comprobaciones, 0 fallos**, ejecutadas a las `2026-11-29T03:29:34Z`.

Se incluyeron dos cuentas de un solo rol como control (`cliente`, `mecánico`) y
las cuatro multirol sembradas (`cliente+mecánico`, `cliente+administrador`,
`mecánico+administrador`, las tres a la vez).

## 1. Identidad y claims del JWT

Para las seis cuentas: login `200`, JWT de tres segmentos, `alg=HS256`, claims
exactos `{sub, roles, exp}`, `exp` en el futuro, `sub` igual al id de la cuenta y
`/api/auth/me` devolviendo el mismo id y los mismos roles.

| Cuenta | ID | Roles en el JWT y en `/me` |
|---|---|---|
| `cliente@pruebas.cl` | 1 | `cliente` |
| `mecanico@pruebas.cl` | 2 | `mecanico` |
| `cliente-mecanico@pruebas.cl` | 4 | `cliente`, `mecanico` |
| `cliente-administrador@pruebas.cl` | 5 | `administrador`, `cliente` |
| `mecanico-administrador@pruebas.cl` | 6 | `administrador`, `mecanico` |
| `cliente-mecanico-administrador@pruebas.cl` | 7 | `administrador`, `cliente`, `mecanico` |

Los roles llegan ordenados por nombre, como exige `crear_token_acceso` en
`backend/shared/auth.py`.

## 2. Autorización por rol (unión)

Códigos reales de respuesta con el token de cada cuenta:

| Cuenta | `/auth/usuarios` (admin) | `/vehiculos` | `/vehiculos/asignados` (mecánico) | `/repuestos` (mecánico o admin) | `/ordenes` |
|---|---|---|---|---|---|
| 1 cliente | 403 | 200 (7) | 403 | 403 | 200 (8) |
| 2 mecánico | 403 | 403 | 200 (6) | 200 | 200 (6) |
| 4 cliente+mecánico | 403 | 200 (0) | 200 (0) | 200 | 200 (0) |
| 5 cliente+admin | 200 (10) | 200 (8) | 403 | 200 | 200 (9) |
| 6 mecánico+admin | 200 (10) | 200 (8) | 200 (0) | 200 | 200 (9) |
| 7 cliente+mecánico+admin | 200 (10) | 200 (8) | 200 (0) | 200 | 200 (9) |

El número entre paréntesis es la cabecera `X-Total-Count` cuando la respuesta la
trae.

Hechos comprobados:

- **Unión, no intersección:** la cuenta 4 pasa a la vez los guard de `cliente` y
  de `mecánico`; la cuenta 6 pasa los de `administrador` y `mecánico`; la 7 pasa
  los tres. Ninguna cuenta multirol pierde un acceso que tendría con un solo rol.
- **Administrador absorbente en la visibilidad global:** las cuentas 5, 6 y 7 ven
  exactamente los mismos totales (10 usuarios, 8 vehículos, 9 órdenes), sin
  importar qué otros roles tengan. El total de órdenes global (9) es mayor que el
  de la cuenta cliente (8).
- La cuenta 4 ve 0 vehículos propios y 0 órdenes asignadas: en los datos actuales
  de staging no tiene vehículos ni órdenes a su nombre, así que la unión de
  alcances es vacía. No es un fallo del guard: ambas rutas responden `200`.

## 3. Observación sobre los mensajes 403

Los guard genéricos (`requerir_roles`, en MS1 y MS3) responden
`{"detail": "No tienes permiso para realizar esta operación"}`, pero las rutas de
vehículos de MS2 usan mensajes propios:

- `GET /api/vehiculos` → `Se requiere rol Cliente o Administrador`.
- `GET /api/vehiculos/asignados` → `Se requiere rol Mecánico`.

Eso coincide con el código vigente (`services/ms2_taller/adapters/inbound/http/rutas_vehiculos.py:118`
y `:150`). Queda documentado como desalineación documental, **sin corregir** por
estar fuera de esta tarea: `backend/shared/errores_auth.py` afirma que toda
respuesta 403 usa el mensaje normalizado, y
`backend/docs/estudio-rbac-multiples-roles.md` §5.2 todavía dice que el rol
administrador solo no da acceso a vehículos. En el despliegue actual sí lo da
(`consultar_vehiculos` consulta `NombreRol.ADMINISTRADOR` antes que al cliente).

## 4. Pruebas locales relacionadas

Comando ejecutado en `backend/`:

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_autorizacion.py tests/test_ordenes_api.py tests/test_vehiculos_api.py tests/test_asignacion_ordenes_api.py tests/test_ms3_estructura.py tests/test_credenciales_vacias_y_multirol.py -q
```

Resultado: **352 passed, 1 warning** (`StarletteDeprecationWarning` de
`TestClient`, ajeno a esta tarea).

## No validado

- Asignación o retirada de roles en staging: habría mutado cuentas compartidas.
  El comportamiento de "el token congela los roles hasta el re-login" queda
  cubierto por las pruebas locales y por
  `backend/docs/estudio-rbac-multiples-roles.md` §6, no por esta ejecución.
- Dominios directos `msN-tallerconnect...`: toda la validación entró por la
  Gateway.
- Frontend: no se tocó.

## Conclusión

Las cuentas multirol funcionan en staging: inician sesión, declaran todos sus
roles en el JWT y son autorizadas por unión de roles en los tres microservicios
consultados. No se modificó código, no se tocó frontend y no se ejecutaron
commit ni push para esta tarea.
