# Revisión del historial de migraciones y aplicación desde cero

SCRUM-693. Revisado el 2026-11-29 sobre `MartinL`, al día con `main` (`4de9c03`).

La sección de `presupuestos-service/` documenta una comprobación histórica.
La prueba actual de cadenas de Alembic cubre los cuatro servicios activos.

## 1. Cadenas de Alembic (`alembic history` / `heads` / `branches`)

```powershell
cd backend
python -m alembic -c services/<servicio>/alembic.ini history
python -m alembic -c services/<servicio>/alembic.ini heads
python -m alembic -c services/<servicio>/alembic.ini branches
```

| Servicio | Revisiones | Head | Bifurcaciones y merges | ¿Hay `down_revision` roto? |
|---|---|---|---|---|
| MS1 | 9 | `0008_contexto_avisos_ms1` | `0003_auditoria_roles_ms1` se bifurca en `0004_intentos_login_ms1` y `0004_notificaciones_ms1`; se unen en `0005_integracion_ms1` | No |
| MS2 | 17 | `0014_nueva_atencion_ms2` | `0006_ms2` se bifurca en `0007_ms2` y `0007_envio_ms2` y se une en `0008_ms2`; `0009_ms2` se bifurca en `0010_ms2` → `0011_ms2` y `0010_outbox_eventos_ms2` → `0011_disponibilidad_repuestos_ms2`, que se unen en `0012_integracion_ms2` | No |
| MS3 | 11 | `0011_avisos_ms3` | Lineal | No |
| MS4 | 1 | `0001_ms4` | Lineal | No |
| presupuestos-service (legado) | 1 (antes 2) | `0001_ms3` | — | **Sí, corregido** (PER-02) |

Observaciones:

- Todos los servicios tienen **un solo head**. Las ramas paralelas que dejó el
  trabajo en equipo ya tienen su migración de merge.
- Los **nombres de archivo** con el mismo número (`0004_*` en MS1, `0007_*`,
  `0010_*` y `0011_*` en MS2) no son un problema: Alembic encadena por
  `revision` y `down_revision`, no por el nombre del archivo.
- Los **identificadores de revisión** no siempre coinciden con el nombre del
  archivo (por ejemplo, `0005_unir_login_notificaciones_ms1.py` tiene la
  revisión `0005_integracion_ms1`). Funciona, pero conviene buscar por
  `revision:` y no por el nombre del archivo.
- **presupuestos-service:** `alembic history` fallaba con `KeyError: '0001_ms1'`.
  `alembic/versions/0002_roles_iniciales_ms1.py` era una copia idéntica de la
  migración de roles de MS1: apuntaba a `0001_ms1`, que no existe en esa cadena,
  e insertaba en `rol`, una tabla que ese servicio no tiene. Como la cadena
  nunca se pudo resolver, la migración **no se aplicó en ninguna base**, y
  eliminar el archivo no reescribe nada ya aplicado. La copia huérfana de MS2 en
  `presupuestos-service/services/ms2_taller/alembic/` queda documentada (PER-03).

## 2. Prueba en una base vacía: upgrade → downgrade → upgrade

Con `scripts/diagnosticar_migraciones.py`. Cada servicio usa una base nueva
`diag_migraciones_<servicio>_<id>` en el PostgreSQL de pruebas (16.15), que se
borra al terminar.

### Antes de corregir

```
== ms1_auth          heads: 0008_contexto_avisos_ms1
  upgrade head: OK   drift: ninguno   alembic check: OK   downgrade base: OK   upgrade head (de nuevo): OK
== ms2_taller        heads: 0014_nueva_atencion_ms2
  upgrade head: OK   drift: ninguno   alembic check: OK   downgrade base: FALLA
== ms3_presupuestos  heads: 0011_avisos_ms3
  upgrade head: OK   drift aceptado: remove_index ix_proveedor_contacto_trgm / ix_proveedor_nombre_trgm / ix_repuesto_nombre_trgm
  alembic check: propone cambios (ver drift)   downgrade base: OK   upgrade head (de nuevo): OK
== ms4_evidencias    heads: 0001_ms4
  upgrade head: OK   drift: ninguno   alembic check: OK   downgrade base: OK   upgrade head (de nuevo): OK

Hallazgos:
  - ms2_taller: downgrade base falla: sqlalchemy.exc.ProgrammingError: (psycopg.errors.UndefinedObject)
    constraint "ck_cliente_ck_cliente_usuario_id_positivo" of relation "cliente" does not exist
```

**Causa:** `0002_restricciones_ms2.py`, en `downgrade()`, borra las CHECK con el
nombre final (`ck_cliente_usuario_id_positivo`). La convención de nombres de
MS2 (`ck_%(table_name)s_%(constraint_name)s`) lo vuelve a prefijar y Alembic
busca `ck_cliente_ck_cliente_...`.

**Corrección:** los cuatro nombres se envuelven en `op.f(...)` (`conv`), que le
indica a la convención que el nombre ya es final.

- Solo cambia `downgrade()`. El `upgrade()` que se aplicó en las bases desplegadas
  queda igual y no hay que tocar las bases existentes.
- No sirve una migración nueva: el error ocurre al bajar por la propia 0002.

### Después de corregir

```
== ms2_taller
  heads: 0014_nueva_atencion_ms2
  upgrade head: OK
  drift: ninguno
  alembic check: OK
  downgrade base: OK
  upgrade head (de nuevo): OK

Sin hallazgos.
```

presupuestos-service, en una base vacía del puerto 5445:

```
heads -> OK ['0001_ms3 (head)']
upgrade head -> OK   Running upgrade  -> 0001_ms3, Inicial MS3: proveedor, repuesto, presupuesto, parametro_inventario
downgrade base -> OK Running downgrade 0001_ms3 -> , Inicial MS3 ...
upgrade head -> OK   Running upgrade  -> 0001_ms3, Inicial MS3 ...
```

Bases del ambiente de pruebas migradas desde cero (`ambiente_pruebas.py migrar`)
y verificadas con `verificar_migraciones.py`: MS1-MS4 en estado `OK` y en su
head.

## 3. Drift pendiente (no se corrige aquí)

En MS3, los índices GIN `pg_trgm` de `0006_ms3` no están en el modelo ORM
(PER-04). Como `alembic check` los propone para borrar, **hay que revisar a mano
cualquier `revision --autogenerate` de MS3** antes de confirmarla. La tarea de
pasarlos al modelo pertenece a otro integrante y está bloqueada.

## 4. Regresión automática

En `backend/tests/test_regresion_persistencia.py`:

- `test_cadena_de_migraciones_sin_heads_multiples_ni_revisiones_rotas`
  (MS1-MS4).
- `test_migraciones_bajan_a_base_y_vuelven_a_head` (MS1-MS4).

Las dos fallan con los archivos anteriores y pasan con la corrección. Corren en
`scripts/verificar_backend.py`.

## 5. Reglas para las próximas migraciones

1. Una migración nueva por cambio. No edites el `upgrade()` de una revisión ya
   desplegada; si hace falta, crea otra encima.
2. Con dos ramas que agregan migraciones en paralelo, crea un merge
   (`alembic merge -m "unir ..." <head1> <head2>`) antes de subir a `develop`.
3. En `drop_constraint` o `create_*` con un nombre que ya trae el prefijo de la
   convención, usa `op.f("nombre_final")`.
4. Antes de subir, corre `python scripts/diagnosticar_migraciones.py <servicio>`
   en el ambiente de pruebas.
