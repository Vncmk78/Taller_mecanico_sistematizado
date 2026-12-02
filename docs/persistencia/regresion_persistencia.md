# Regresión final de persistencia y reglas de integridad

SCRUM-692. Ejecutada el 2026-11-29 con PostgreSQL 16.15 del ambiente aislado
`sgtm_pruebas`.

## Pruebas nuevas

`backend/tests/test_regresion_persistencia.py` (23 casos). Cada servicio se
migra con **sus** migraciones (`alembic upgrade head`) en una base descartable
`regresion_persistencia_<servicio>_<uuid>`, que se borra al terminar. Las reglas
se comprueban con SQL directo, sin pasar por el ORM: así se verifica que es la
**base** la que las hace cumplir, aunque la aplicación tuviera un error. Cada
prueba trabaja en una transacción que se revierte, y cada rechazo esperado
ocurre dentro de un savepoint. Además se comprueba la clase exacta del error
de psycopg: `UniqueViolation`, `ForeignKeyViolation`, `NotNullViolation` o
`CheckViolation`.

| Regla | MS1 | MS2 | MS3 | MS4 |
|---|---|---|---|---|
| CRUD | `usuario` | `cliente`, `vehiculo`, `orden_trabajo` (estado por defecto 1) | `proveedor`, `repuesto`, `presupuesto`, `version_presupuesto`, `item_presupuesto` | `evidencia` (pendiente → confirmada) |
| FK, referencia inexistente | `usuario_rol.rol_id` | `vehiculo.cliente_id`, `orden_trabajo.ingreso_id`, `orden_trabajo.estado_codigo` | `repuesto.proveedor_id` | — (no tiene FK) |
| UNIQUE | `usuario.correo`, `rol.nombre` | `cliente.usuario_id`, `vehiculo.patente`, una orden activa por vehículo (índice parcial) | `proveedor.nombre`, `presupuesto.orden_id` | `evidencia.clave_objeto` |
| NOT NULL | `usuario.correo` | `vehiculo.marca` | `proveedor.contacto` | `evidencia.clave_objeto` |
| CHECK | `historial_rol.accion` | `usuario_id > 0`, patente no vacía | `orden_id > 0`, `stock >= 0`, ítem: tipo, cantidad y repuesto según tipo | tamaño, referencias positivas, contexto, presupuesto coherente, confirmada con `sha256` |
| ON DELETE CASCADE | usuario → `usuario_rol` | cliente sin historial → `vehiculo` | repuesto → `historial_proveedor_repuesto` | — |
| ON DELETE RESTRICT | `rol` en uso | vehículo con ingreso u orden (también desde la cascada de cliente) | proveedor con repuestos, repuesto en un presupuesto, presupuesto con versiones | — |
| ON DELETE SET NULL | `usuario_rol.asignado_por_id` | — | — | — |
| Trigger | — | — | `fn_version_proteger`: no se modifica una versión enviada | — |

Transacciones (MS1/MS2):

- `test_rollback_descarta_todo`: lo insertado dentro de una transacción
  revertida no queda.
- `test_error_a_mitad_de_transaccion_no_deja_nada`: tras un error, la
  transacción queda abortada (`InFailedSqlTransaction`), no acepta más
  sentencias y el rollback descarta también las inserciones válidas anteriores.
- `test_savepoint_revierte_solo_lo_suyo`: un savepoint revertido no afecta a lo
  anterior.
- `test_commit_es_visible_desde_otra_conexion`: lo confirmado es durable y otra
  conexión lo ve.

Migraciones (SCRUM-693):

- `test_cadena_de_migraciones_sin_heads_multiples_ni_revisiones_rotas`: MS1-MS4.
  Un solo head, una sola base y ningún `down_revision` roto. La evidencia de esta
  página incluye el caso histórico de `presupuestos-service/`, retirado después.
- `test_migraciones_bajan_a_base_y_vuelven_a_head`: MS1-MS4. `downgrade base`
  deja solo `alembic_version` y `upgrade head` vuelve al head del código.

También se agregó `backend/tests/test_respaldo_restauracion.py` (4 casos), que
cubre las protecciones del script de SCRUM-691.

## Cómo ejecutar

```powershell
cd backend
python scripts/ambiente_pruebas.py infra
python scripts/verificar_backend.py tests/test_regresion_persistencia.py tests/test_respaldo_restauracion.py
python scripts/verificar_backend.py          # suite completa
```

`verificar_backend.py` define `INTEGRIDAD_PG_ADMIN_URL`. Si esa variable no está
definida, las pruebas con base de datos se omiten (`skip`) y no fallan.

## Resultados

### Pruebas nuevas

```
tests/test_regresion_persistencia.py::test_ms1_crud_usuario PASSED
tests/test_regresion_persistencia.py::test_ms1_unique_not_null_check PASSED
tests/test_regresion_persistencia.py::test_ms1_fk_cascade_restrict_set_null PASSED
tests/test_regresion_persistencia.py::test_ms2_crud_cliente_vehiculo_orden PASSED
tests/test_regresion_persistencia.py::test_ms2_unique_not_null_check PASSED
tests/test_regresion_persistencia.py::test_ms2_fk_cascade_restrict PASSED
tests/test_regresion_persistencia.py::test_ms3_crud_proveedor_repuesto_presupuesto PASSED
tests/test_regresion_persistencia.py::test_ms3_unique_not_null_check PASSED
tests/test_regresion_persistencia.py::test_ms3_fk_cascade_restrict_y_trigger PASSED
tests/test_regresion_persistencia.py::test_ms4_crud_y_reglas_evidencia PASSED
tests/test_regresion_persistencia.py::test_rollback_descarta_todo PASSED
tests/test_regresion_persistencia.py::test_error_a_mitad_de_transaccion_no_deja_nada PASSED
tests/test_regresion_persistencia.py::test_savepoint_revierte_solo_lo_suyo PASSED
tests/test_regresion_persistencia.py::test_commit_es_visible_desde_otra_conexion PASSED
tests/test_regresion_persistencia.py::test_cadena_..._rotas[backend/services/ms1_auth/alembic] PASSED
tests/test_regresion_persistencia.py::test_cadena_..._rotas[backend/services/ms2_taller/alembic] PASSED
tests/test_regresion_persistencia.py::test_cadena_..._rotas[backend/services/ms3_presupuestos/alembic] PASSED
tests/test_regresion_persistencia.py::test_cadena_..._rotas[backend/services/ms4_evidencias/alembic] PASSED
tests/test_regresion_persistencia.py::test_cadena_..._rotas[presupuestos-service/alembic] PASSED
tests/test_regresion_persistencia.py::test_migraciones_bajan_a_base_y_vuelven_a_head[ms1_auth] PASSED
tests/test_regresion_persistencia.py::test_migraciones_bajan_a_base_y_vuelven_a_head[ms2_taller] PASSED
tests/test_regresion_persistencia.py::test_migraciones_bajan_a_base_y_vuelven_a_head[ms3_presupuestos] PASSED
tests/test_regresion_persistencia.py::test_migraciones_bajan_a_base_y_vuelven_a_head[ms4_evidencias] PASSED
23 passed in 44.29s
tests/test_respaldo_restauracion.py  4 passed
```

**Las pruebas detectan los defectos.** Con los dos archivos de migración en su
versión anterior (PER-01 y PER-02):

```
FAILED test_cadena_de_migraciones_sin_heads_multiples_ni_revisiones_rotas[presupuestos-service/alembic]  KeyError: '0001_ms1'
FAILED test_migraciones_bajan_a_base_y_vuelven_a_head[ms2_taller]
2 failed, 7 passed
```

### Suite completa

| Ejecución | Resultado |
|---|---|
| Antes de los cambios (rama al día con `main`) | 3115 passed, 2 warnings (8 min 37 s) |
| Con los cambios de este sprint | **3142 passed, 2 warnings** (8 min 31 s): 3115 anteriores + 27 nuevas, 0 fallos |

Las 2 advertencias son deprecaciones de Starlette/AnyIO
(`httpx` + `starlette.testclient`, `anyio.abc.BlockingPortal`). No hay
`SAWarning` ni `UnicodeDecodeError`.
