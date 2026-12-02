# Clasificación de errores de persistencia

Fecha: 2026-11-29. Rama `MartinL` al día con `main` (`4de9c03`).

Las reproducciones y resultados de `presupuestos-service/` corresponden al
código anterior a su retiro. Para consultarlo, usar la revisión `6994c7e` de Git.

## Alcance y fuentes revisadas

- Servicios: `backend/services/ms1_auth`, `ms2_taller`, `ms3_presupuestos`,
  `ms4_evidencias` y el servicio legado `presupuestos-service/`.
- Commits del equipo sobre persistencia: SCRUM-649, SCRUM-650 y SCRUM-651
  (revertido el 24-11 hasta que terminara el trabajo de otro integrante),
  `c934918` (revertido, tarea bloqueada) y `b2aa510`, `50c182d`, `3e5e2f2`.
- Documentos: `backend/docs/semana11-migraciones-integracion.md`,
  `docs/08-pendientes-y-deuda.md` y
  `docs/evidencia/2026-11-28-triage-final-incidencias.md`.
- No hay TODO/FIXME en `alembic/`, `db.py` ni `models/` de ningún servicio.

## Ambiente de reproducción

PostgreSQL 16.15 ×4 + MinIO del ambiente aislado `sgtm_pruebas` (puertos
5443-5446), Python 3.14, desde `backend/`:

```powershell
.\.venv\Scripts\Activate.ps1
python scripts/ambiente_pruebas.py infra
python scripts/diagnosticar_migraciones.py   # heads, drift, check, downgrade/upgrade de MS1-MS4
python scripts/verificar_backend.py          # suite completa con PostgreSQL real
```

`scripts/diagnosticar_migraciones.py` se recupera del commit `e8d9f53`: migra
cada servicio en una base descartable `diag_migraciones_*`, compara modelo y
migraciones (`compare_type`, `compare_server_default`), corre `alembic check` y
hace `downgrade base` y `upgrade head` de nuevo. Al terminar borra la base.

## Tabla de errores

| ID | Tipo | Severidad | Servicio | Error | Archivo | Estado |
|---|---|---|---|---|---|---|
| PER-01 (MIG-1) | Migración | Media | MS2 | `downgrade base` falla con `constraint "ck_cliente_ck_cliente_usuario_id_positivo" does not exist`. El `downgrade()` recibe el nombre ya prefijado (`ck_cliente_...`) y la convención `ck_%(table_name)s_%(constraint_name)s` lo prefija otra vez. Las cuatro CHECK de esa función tienen el mismo defecto. No afecta a `upgrade`, pero impide revertir MS2. | `backend/services/ms2_taller/alembic/versions/0002_restricciones_ms2.py:70-75` | **Corregido** |
| PER-02 | Migración (cadena rota) | Media | presupuestos-service | Cualquier comando de `alembic` falla con `KeyError: '0001_ms1'`. `0002_roles_iniciales_ms1.py` es una copia idéntica de la migración de MS1 (`down_revision = "0001_ms1"`, inserta en `rol`, una tabla que este servicio no tiene). La cadena nunca se resolvió, así que la migración no se aplicó en ninguna base. | `presupuestos-service/alembic/versions/0002_roles_iniciales_ms1.py` | **Corregido** (archivo eliminado) |
| PER-03 | Migración (huérfana) | Baja | presupuestos-service | `services/ms2_taller/alembic/versions/0002_restricciones_ms2.py` es una copia de MS2 sin `env.py` ni `alembic.ini`. No se ejecuta, pero confunde y conserva el defecto de PER-01. | `presupuestos-service/services/ms2_taller/alembic/versions/` | Retirado del árbol activo (08 §3.1–3.2) |
| PER-04 (MIG-2) | Migración / modelo ORM (drift) | Media | MS3 | Los índices GIN `ix_repuesto_nombre_trgm`, `ix_proveedor_nombre_trgm` e `ix_proveedor_contacto_trgm` existen en la migración y no en el modelo. `alembic check` propone borrarlos y un `revision --autogenerate` los eliminaría. Hoy se aceptan en `DIFERENCIAS_ACEPTADAS`. | `ms3_presupuestos/alembic/versions/0006_indices_busqueda_ms3.py` · `models/proveedor.py` | Reproducido. Documentado: pertenece a una tarea bloqueada de otro integrante y no se toca |
| PER-05 (MIG-3) | Herramienta de verificación / codificación | Media | Pruebas MS1-MS4 | `UnicodeDecodeError: 'charmap'` al leer la salida de Alembic con cp1252 en Windows. Si una migración fallaba, su mensaje se perdía. | `backend/tests/test_integridad_referencial_servicios.py` | Corregido en SCRUM-649. Verificado: la suite ya no lo emite |
| PER-06 (SES-1) | Sesión ORM | Baja | MS3 | `SAWarning: Object of type <MovimientoInventario> not in session`: backref sin `cascade_backrefs` en las pruebas. | `ms3_presupuestos/tests/test_persistencia_orm.py` | Corregido en SCRUM-649. Verificado: 0 `SAWarning` en la suite |
| PER-07 (SES-2) | Transacción / rendimiento | Baja | MS3 | Al aprobar, el `SELECT ... FOR UPDATE` de los repuestos y la lectura de lo comprometido se repetían en la misma transacción. | `ms3_presupuestos/services/presupuestos.py`, `disponibilidad.py`, `reservas.py` | Corregido en SCRUM-649 (`test_consultas_reserva.py`) |
| PER-08 | Operación (respaldo) | Alta | MS1-MS4 | No hay respaldos automáticos de PostgreSQL y nunca se había probado una restauración. | `docs/08-pendientes-y-deuda.md` §2.3 | Mitigado: script y ensayo controlado en SCRUM-691 ([prueba](prueba_respaldo_restauracion.md)). La programación automática sigue pendiente (Sprint 4) |
| PER-09 | Documentación | Baja | MS1-MS4 | `backend/scripts/migrar_neon.ps1` se eliminó en `main`. El procedimiento vigente es `inicializar_bd.py` / `migrar.py`. | — | Corregido: el [procedimiento](procedimiento_inicializacion_migracion.md) ya no lo cita |

Sin hallazgos en estas categorías:

- **Heads múltiples:** cada servicio tiene un solo head. Las bifurcaciones de MS1
  (0003) y MS2 (0006, 0009) tienen su merge.
- **Drift** en MS1, MS2 y MS4.
- **Integridad, FK, UNIQUE, NOT NULL y CHECK:** la regresión de SCRUM-692 lo
  confirma.
- **Transacciones y concurrencia:** rollback, atomicidad, savepoints y bloqueos
  de reserva no mostraron errores.
- **Conexión:** `verificar_conexion.py` y `inicializar_bd.py verificar` responden
  OK en las cuatro bases.
- **Tipos de dato:** sin hallazgos.

Suite completa: **3115 passed, 2 warnings**. Las dos advertencias son
deprecaciones de Starlette/AnyIO y no tienen que ver con la persistencia.

## Pasos de reproducción

### PER-01: downgrade de MS2

```powershell
python scripts/diagnosticar_migraciones.py ms2_taller
# antes:   downgrade base: FALLA ... constraint "ck_cliente_ck_cliente_usuario_id_positivo" ... does not exist
# después: downgrade base: OK / upgrade head (de nuevo): OK / Sin hallazgos.
```

**Corrección:** en `downgrade()` los nombres se envuelven en `op.f(...)`, que los
marca como finales para que la convención no los prefije de nuevo. Solo cambia
`downgrade()`. El `upgrade()` que ya se aplicó en las bases desplegadas no se
modifica, y las bases existentes no notan el cambio. No sirve crear una
migración nueva, porque el defecto está en el camino de bajada de la 0002.

**Regresión:** `tests/test_regresion_persistencia.py::test_migraciones_bajan_a_base_y_vuelven_a_head[ms2_taller]`.

### PER-02: cadena rota en presupuestos-service

```powershell
cd ..\presupuestos-service
..\backend\.venv\Scripts\python.exe -m alembic history
# antes:   KeyError: '0001_ms1'
# después: 0001_ms3 (head)
```

Sobre una base descartable del puerto 5445, con la corrección: `upgrade head`,
`downgrade base` y `upgrade head` → OK.

**Regresión:** `test_cadena_de_migraciones_sin_heads_multiples_ni_revisiones_rotas[presupuestos-service/alembic]`.

### PER-04: drift de MS3

```powershell
python scripts/diagnosticar_migraciones.py ms3_presupuestos
#   drift aceptado: remove_index ix_proveedor_contacto_trgm   (y los otros dos)
#   alembic check: propone cambios (ver drift)
```

### PER-05 a PER-07

```powershell
python scripts/verificar_backend.py
# Revisar "warnings summary": no aparecen SAWarning ni UnicodeDecodeError.
python scripts/verificar_backend.py services/ms3_presupuestos/tests/test_consultas_reserva.py
```

## Verificación de las correcciones

Para confirmar que las pruebas detectan los defectos, se volvió temporalmente a
la versión anterior de los dos archivos:

```
FAILED test_cadena_de_migraciones_sin_heads_multiples_ni_revisiones_rotas[presupuestos-service/alembic]  (KeyError: '0001_ms1')
FAILED test_migraciones_bajan_a_base_y_vuelven_a_head[ms2_taller]
2 failed, 7 passed
```

Con las correcciones aplicadas: 23 passed.
