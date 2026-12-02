# Prueba controlada de respaldo y restauración

SCRUM-691. Ejecutada el 2026-11-29 sobre el **ambiente aislado de pruebas**
(`sgtm_pruebas`: PostgreSQL 16.15 ×4 en 127.0.0.1:5443-5446, con datos
sintéticos). **No se usó producción ni ninguna base de Neon.**

Script: [`backend/scripts/respaldo_restauracion.py`](../../backend/scripts/respaldo_restauracion.py).
Pruebas de sus protecciones: `backend/tests/test_respaldo_restauracion.py`.

## 1. El script

```powershell
cd backend
python scripts/respaldo_restauracion.py conteos   MS2                      # filas, huella e integridad
python scripts/respaldo_restauracion.py respaldar MS2 [--archivo x.dump]   # pg_dump -Fc
python scripts/respaldo_restauracion.py restaurar MS2 --archivo x.dump     # pg_restore --clean --single-transaction
python scripts/respaldo_restauracion.py ensayo    MS1 MS2 MS3 MS4          # prueba completa
```

- **Herramientas:** por omisión ejecuta `pg_dump` y `pg_restore` **dentro del
  contenedor** de cada base (`docker exec sgtm_pruebas_db_msN`), con la misma
  versión que el servidor. Con `--local [--bin-dir ...]` usa los binarios
  instalados; también se probó un `respaldar` con `pg_dump` 18 local.
- **Formato:** custom (`-Fc`), `--no-owner --no-privileges`. Los archivos quedan
  en `backend/.pruebas/respaldos/`, que Git ignora.
- **Restauración:** `--clean --if-exists --single-transaction --exit-on-error`.
  Si algo falla, la base queda como estaba.
- **Protecciones (código de salida 3 si rechaza):**
  - Host local: solo los puertos del ambiente de pruebas, y la base debe tener la
    marca `sgtm-ambiente-pruebas`.
  - Host remoto, por ejemplo una rama de Neon: exige `--rama-neon-prueba <base>`
    con el nombre exacto de la base, y rechaza el destino si coincide con
    `backend/.env`.
  - La clave viaja en `PGPASSWORD` y nunca aparece en la línea de comandos ni en
    la salida.
- **`ensayo`:** toma una foto (filas y `md5` del contenido ordenado de cada tabla),
  respalda, daña los datos, comprueba que cambiaron, restaura, vuelve a tomar la
  foto y la compara con la original. Después revisa la integridad: FK sin
  huérfanos, restricciones validadas (`convalidated`) y `alembic_version`
  presente.
  - Daño aplicado: `TRUNCATE ... CASCADE` de las dos tablas con más filas y el
    `UPDATE` de un timestamp, dentro de un savepoint.

## 2. Preparación

```powershell
python scripts/ambiente_pruebas.py infra      # PostgreSQL ×4 + MinIO
python scripts/ambiente_pruebas.py migrar
python scripts/ambiente_pruebas.py iniciar
python scripts/ambiente_pruebas.py sembrar    # usuarios, catálogo MS3 y escenarios de demostración
python scripts/ambiente_pruebas.py detener    # detiene procesos y contenedores (compose stop, conserva volúmenes)
python scripts/ambiente_pruebas.py infra      # solo las bases: nadie más usa la base al restaurar
```

La demostración no sube evidencias, así que para MS4 se insertaron **8 filas
sintéticas** (`request_id = 'ensayo-respaldo-scrum691'`, 6 confirmadas y 2
pendientes). Se borraron al terminar (`DELETE 8`).

## 3. Ejecución y evidencia

```powershell
python scripts/respaldo_restauracion.py ensayo MS1 MS2 MS3 MS4
```

### Resumen

| Servicio | Tablas | Filas antes | Tamaño del respaldo | Daño aplicado | Filas tras el daño | Filas restauradas | Conteos y huellas = originales | Integridad |
|---|---|---|---|---|---|---|---|---|
| MS1 | 9 | 167 | 34 751 B | TRUNCATE `entrega_notificacion`, `notificacion`; UPDATE `usuario.bloqueado_hasta` | 23 | 167 | SÍ | OK |
| MS2 | 19 | 118 | 80 063 B | TRUNCATE `evento_outbox`, `historial_estado`; UPDATE `ingreso_vehiculo.salida_en` | 64 | 118 | SÍ | OK |
| MS3 | 12 | 55 | 62 197 B | TRUNCATE `item_presupuesto`, `evento_aviso_outbox`; UPDATE `parametro_inventario.vigente_hasta` | 36 | 55 | SÍ | OK |
| MS4 | 2 | 9 | 6 725 B | TRUNCATE `evidencia` | 1 | 9 | SÍ | OK |

Restricciones antes y después de restaurar (son idénticas):

| Servicio | PK | FK | UNIQUE | CHECK |
|---|---|---|---|---|
| MS1 | 9 | 11 | 6 | 5 |
| MS2 | 19 | 18 | 8 | 50 |
| MS3 | 12 | 11 | 6 | 34 |
| MS4 | 2 | 0 | 1 | 10 |

### Salida (MS3, completa)

```
== MS3 (127.0.0.1:5445/taller_ms3_pruebas)
  antes: 55 filas en 12 tablas
    alembic_version                               1  06d4e2538a3d
    decision_presupuesto                          4  dfed301470b7
    evento_aviso_outbox                           9  b28a6e96420e
    historial_proveedor_repuesto                  4  370b82de9048
    historial_umbral                              3  0263a4bb0a31
    item_presupuesto                             10  b92c7b50e2a4
    movimiento_inventario                         7  e26086385fa5
    parametro_inventario                          1  7a025bba8355
    presupuesto                                   5  54714b490ab5
    proveedor                                     2  f39e65146564
    repuesto                                      4  037d417f3a95
    version_presupuesto                           5  3c79676f6b07
  restricciones: {'FK': 11, 'CHECK': 34, 'UNIQUE': 6, 'PK': 12}
  respaldo: .pruebas\respaldos\ensayo_ms3_20261129_003210.dump (62197 bytes)
  alteración: TRUNCATE item_presupuesto CASCADE
  alteración: TRUNCATE evento_aviso_outbox CASCADE
  alteración: UPDATE version_presupuesto.enviado_en rechazado por la base (CheckViolation)
  alteración: UPDATE parametro_inventario.vigente_hasta (1 fila, NULL <-> now())
  después de alterar: 36 filas; tablas distintas: evento_aviso_outbox, item_presupuesto, parametro_inventario
  restaurada: 55 filas en 12 tablas
    alembic_version                               1  06d4e2538a3d
    decision_presupuesto                          4  dfed301470b7
    ... (las 12 tablas con la misma huella que antes)
  restricciones: {'FK': 11, 'CHECK': 34, 'UNIQUE': 6, 'PK': 12}
  conteos y huellas = originales: SÍ
  integridad: OK
```

### Salida (MS1, MS2 y MS4, resumida)

```
== MS1 (127.0.0.1:5443/taller_ms1_pruebas)
  antes: 167 filas en 9 tablas
  respaldo: .pruebas\respaldos\ensayo_ms1_20261129_003208.dump (34751 bytes)
  alteración: TRUNCATE entrega_notificacion CASCADE
  alteración: TRUNCATE notificacion CASCADE
  alteración: UPDATE usuario.bloqueado_hasta (1 fila, NULL <-> now())
  después de alterar: 23 filas; tablas distintas: entrega_notificacion, notificacion, usuario
  restaurada: 167 filas en 9 tablas
  conteos y huellas = originales: SÍ
  integridad: OK

== MS2 (127.0.0.1:5444/taller_ms2_pruebas)
  antes: 118 filas en 19 tablas
  respaldo: .pruebas\respaldos\ensayo_ms2_20261129_003209.dump (80063 bytes)
  alteración: TRUNCATE evento_outbox CASCADE
  alteración: TRUNCATE historial_estado CASCADE
  alteración: UPDATE ingreso_vehiculo.salida_en (1 fila, NULL <-> now())
  después de alterar: 64 filas; tablas distintas: evento_outbox, historial_estado, ingreso_vehiculo
  restaurada: 118 filas en 19 tablas
  conteos y huellas = originales: SÍ
  integridad: OK

== MS4 (127.0.0.1:5446/taller_ms4_pruebas)
  antes: 9 filas en 2 tablas
  respaldo: .pruebas\respaldos\ensayo_ms4_20261129_003226.dump (6725 bytes)
  alteración: TRUNCATE evidencia CASCADE
  después de alterar: 1 filas; tablas distintas: evidencia
  restaurada: 9 filas en 2 tablas
  conteos y huellas = originales: SÍ
  integridad: OK

Resultado: OK
```

### Rechazo de destinos que no son de prueba

```
$ SGTM_ENV_FILE=.env python scripts/respaldo_restauracion.py conteos MS1
RECHAZADO MS1: puerto 5432 no es el del ambiente de pruebas (5443)          (exit 3)
$ MS2_DATABASE_URL=postgresql+psycopg://u:p@ep-ejemplo.neon.tech/neondb python scripts/respaldo_restauracion.py respaldar MS2
RECHAZADO MS2: host remoto; se exige --rama-neon-prueba con el nombre exacto de la base   (exit 3)
```

## 4. Observaciones

1. **Los triggers de MS3 también protegen frente a cambios manuales.** El primer
   intento de daño modificaba `version_presupuesto.enviado_en` y
   `fn_version_proteger` lo rechazó (*"La versión 1 ya fue enviada; las
   correcciones van en una nueva versión"*). La transacción completa se revirtió
   y no se perdió ningún dato. El script ahora aplica cada `UPDATE` en un
   savepoint y, si la base lo rechaza, prueba la siguiente tabla.
2. Al restaurar, **la secuencia de un `SERIAL` vuelve a su valor del
   respaldo**. Los datos creados después del respaldo se pierden; es el
   comportamiento esperado de una restauración completa.
3. Antes de restaurar, **detén los procesos que usan la base**. `pg_restore
   --clean` necesita bloquear las tablas para borrarlas.
4. **MinIO no forma parte de esta prueba.** Para restaurar evidencias completas,
   respalda también el bucket (`mc mirror`, ver
   [06 — Runbook §6.2](../06-runbook-operacion.md)). Sin eso, quedarían filas de
   `evidencia` sin su objeto.

## 5. Aplicación en producción o Kubero (fuera de esta prueba)

El procedimiento es el del [Runbook §6.1](../06-runbook-operacion.md): `pg_dump
-Fc` dentro del pod del addon y `pg_restore --clean --if-exists` con la app
detenida. Para ensayarlo contra Neon, crea antes una **rama de prueba** y pon su
DSN en un archivo aparte (por ejemplo `.env.neon-prueba`, que no se sube a Git).
Luego:

```powershell
$env:SGTM_ENV_FILE = ".env.neon-prueba"
python scripts/respaldo_restauracion.py ensayo MS2 --rama-neon-prueba <base_de_la_rama> --bin-dir "C:\Program Files\PostgreSQL\16\bin"
```

Los respaldos automáticos programados siguen pendientes (PER-08, Sprint 4).
