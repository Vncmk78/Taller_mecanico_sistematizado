# Procedimiento final de inicialización y migración de las bases de datos

SCRUM-690. Vigente desde 2026-11-29 (`main` `4de9c03` o posterior).

SGTM usa **cuatro bases PostgreSQL independientes**, una por microservicio y
cada una con su propio historial de Alembic. No hay claves foráneas entre bases;
las referencias entre servicios son lógicas.

| Servicio | Paquete | Alembic | Head actual |
|---|---|---|---|
| MS1 Autenticación | `services/ms1_auth` | `services/ms1_auth/alembic.ini` | `0008_contexto_avisos_ms1` |
| MS2 Taller | `services/ms2_taller` | `services/ms2_taller/alembic.ini` | `0014_nueva_atencion_ms2` |
| MS3 Presupuestos | `services/ms3_presupuestos` | `services/ms3_presupuestos/alembic.ini` | `0011_avisos_ms3` |
| MS4 Evidencias | `services/ms4_evidencias` | `services/ms4_evidencias/alembic.ini` | `0001_ms4` |

> `presupuestos-service/` es una implementación histórica y no forma parte del
> sistema vigente. Su cadena de Alembic se reparó (PER-02), pero no se migra en
> ningún ambiente.
>
> `scripts/migrar_neon.ps1` ya no existe. El procedimiento vigente es
> `inicializar_bd.py` (o `migrar.py` / `migrar.ps1`).

Todos los comandos se ejecutan desde `backend/` con el entorno virtual activo:

```powershell
cd backend
python -m venv .venv ; .\.venv\Scripts\Activate.ps1
pip install -r requirements.txt -r requirements-dev.txt
```

## 1. Variables de entorno

Los servicios leen `backend/.env`, o el archivo que indique `SGTM_ENV_FILE`. Las
variables del proceso (por ejemplo, las que inyecta Kubero) tienen prioridad.

| Variable | Obligatoria | Uso |
|---|---|---|
| `MS1_DATABASE_URL` … `MS4_DATABASE_URL` | Sí | DSN `postgresql+psycopg://usuario:clave@host:puerto/base`. Debe ser una base **distinta** por servicio; `verificar_migraciones.py` rechaza dos servicios en la misma base |
| `MS1_JWT_SECRET_KEY` … `MS4_JWT_SECRET_KEY` | Sí (la configuración de cada servicio la exige al importar) | Firma JWT; no interviene en las migraciones |
| `SGTM_ENV_FILE` | No | Archivo de entorno alternativo (`.env.pruebas`, `despliegue/.env.despliegue`) |
| `sslmode=require` en el DSN | En despliegue o Neon | `inicializar_bd.py --perfil despliegue` exige `require`, `verify-ca` o `verify-full` para hosts remotos |

Plantillas: `backend/.env.example` (local), `backend/.env.pruebas.example`
(ambiente aislado de pruebas) y `backend/despliegue/env.despliegue.example`.
Nunca subas al repositorio archivos con claves reales.

## 2. Creación de las bases

Las migraciones **no crean bases ni roles**. Según el ambiente:

| Ambiente | Cómo se crean |
|---|---|
| Local de desarrollo | `docker compose up -d` (4 contenedores `postgres:16`, puertos 5433-5436) |
| Ambiente aislado de pruebas | `python scripts/ambiente_pruebas.py configurar` (una vez) y `python scripts/ambiente_pruebas.py infra` (puertos 5443-5446, cada base con la marca `sgtm-ambiente-pruebas`) |
| Despliegue local o Kubero | `python scripts/inicializar_bd.py configurar` y `docker compose -f despliegue/compose.bd.yml --env-file despliegue/.env.despliegue up -d --wait postgres`. `despliegue/initdb/10-crear-bases-servicios.sql` crea `sgtm_ms1..4`, cada una con su rol dueño y sin acceso cruzado. En Kubero, un addon PostgreSQL por servicio |
| Neon | Una base por servicio en el proyecto (o rama) que corresponda. Para pruebas, usa siempre una **rama** de Neon, nunca la rama de producción |

Requisitos del servidor: PostgreSQL 13 o superior (se usa 16). MS3 necesita las
extensiones `pg_trgm` y `unaccent`. La migración `0006_ms3` las crea, así que el
rol debe tener permiso para hacerlo o un administrador debe crearlas antes.

## 3. Migrar: `alembic upgrade head` por servicio

### Opción recomendada: `inicializar_bd.py`

```powershell
python scripts/inicializar_bd.py verificar --perfil local   # pasos 1-4 y 6, no escribe nada
python scripts/inicializar_bd.py --perfil local             # migra MS1 → MS2 → MS3 → MS4
# en despliegue: python scripts/inicializar_bd.py  (perfil despliegue, rechaza claves débiles)
```

El script valida la configuración, espera la conexión (hasta 60 s), revisa
permisos y extensiones y compara el estado previo con los heads. Migra cada
servicio con un **candado consultivo**, para que dos procesos no migren a la vez,
y al final comprueba los heads y que estén todas las tablas de los modelos.

| Código de salida | Significado |
|---|---|
| 0 | Correcto |
| 1 | Configuración, conexión o permisos; no se modificó nada |
| 2 | Falló la migración o la verificación final |

### Alternativas

```powershell
python scripts/migrar.py          # preverifica, upgrade heads en las cuatro bases, verifica
.\scripts\migrar.ps1              # el mismo script, para Kubero o PowerShell sin .env
python scripts/ambiente_pruebas.py migrar   # solo el ambiente aislado; antes verifica las marcas

# Manual, servicio por servicio (por ejemplo, para diagnosticar):
python -m alembic -c services/ms1_auth/alembic.ini upgrade head
python -m alembic -c services/ms2_taller/alembic.ini upgrade head
python -m alembic -c services/ms3_presupuestos/alembic.ini upgrade head
python -m alembic -c services/ms4_evidencias/alembic.ini upgrade head
```

En contenedores: `docker compose -f despliegue/compose.bd.yml --env-file
despliegue/.env.despliegue run --rm migraciones`. En Kubero, la imagen del
backend corre las migraciones al desplegar (ver
[02 — Despliegue](../02-despliegue-kubero.md)).

> No uses `alembic stamp` ni `downgrade` en bases con datos reales sin un
> respaldo verificado (ver [prueba de respaldo](prueba_respaldo_restauracion.md)).

## 4. Datos iniciales (seeds)

Las migraciones ya cargan los catálogos indispensables: los roles de MS1
(`0002_roles_ms1`) y los 8 estados de orden de MS2. Los datos de prueba son
opcionales y **nunca se cargan en producción**:

```powershell
python scripts/seed_usuarios_prueba.py                                # usuarios cliente, mecánico y administrador (MS1/MS2)
python scripts/seed_datos_ms3.py --admin-id <id> --mecanico-id <id>   # proveedores, repuestos y stock (MS3)
python scripts/seed_datos_ms3.py --verificar                          # solo verifica stock = movimientos
# Ambiente aislado: todo junto, con escenarios de demostración por la Gateway
python scripts/ambiente_pruebas.py iniciar
python scripts/ambiente_pruebas.py sembrar
```

## 5. Verificación

```powershell
python verificar_conexion.py              # las cuatro bases responden (versión de PostgreSQL)
python scripts/verificar_migraciones.py   # revisión de cada base frente al head (solo lectura)
python scripts/inicializar_bd.py verificar --perfil local
python scripts/diagnosticar_migraciones.py   # opcional, solo en el ambiente de pruebas
```

Salida esperada, ejecutada el 2026-11-29 con `SGTM_ENV_FILE=.env.pruebas`:

```
[OK]    MS1 — Autenticación y Usuarios  ->  PostgreSQL 16.15 (Debian 16.15-1.pgdg13+2)
[OK]    MS2 — Vehículos y Órdenes de Trabajo  ->  PostgreSQL 16.15 ...
[OK]    MS3 — Presupuestos, Repuestos y Proveedores  ->  PostgreSQL 16.15 ...
[OK]    MS4 — Evidencia Multimedia  ->  PostgreSQL 16.15 ...
Las cuatro conexiones responden.

MS1: OK | BD: 0008_contexto_avisos_ms1 | código: 0008_contexto_avisos_ms1
MS2: OK | BD: 0014_nueva_atencion_ms2 | código: 0014_nueva_atencion_ms2
MS3: OK | BD: 0011_avisos_ms3 | código: 0011_avisos_ms3
MS4: OK | BD: 0001_ms4 | código: 0001_ms4
Base de datos lista: las cuatro bases coinciden con el código.
```

`verificar_migraciones.py` devuelve 0 si todas las bases están al día, 1 si
faltan migraciones (`ATRASADA`) y 2 ante un error o una revisión desconocida
(`INCOMPATIBLE`: la base tiene una revisión que no existe en este checkout).

## 6. Problemas frecuentes

| Síntoma | Causa | Solución |
|---|---|---|
| `INCOMPATIBLE` en `verificar_migraciones.py` | La base se migró desde otra rama | Hacer checkout de la rama que la migró o restaurar un respaldo; nunca usar `stamp` a ciegas |
| `Dos servicios apuntan a la misma base` | Se copió el DSN equivocado | Corregir `MSn_DATABASE_URL` |
| `permission denied to create extension "pg_trgm"` | El rol de MS3 no tiene permiso | Un administrador crea las extensiones antes de migrar |
| `could not obtain lock` o espera larga | Otro proceso está migrando | Esperar; `inicializar_bd.py` usa un candado consultivo por servicio |
| `ck_..._ck_...` no existe al hacer downgrade de MS2 | PER-01 en un checkout antiguo | Actualizar a `main`; ya está corregido |
