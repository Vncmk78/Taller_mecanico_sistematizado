"""Respaldo y restauración controlada de las bases de SGTM (pg_dump / pg_restore).

Pensado para el ambiente de pruebas aislado (`ambiente_pruebas.py`, proyecto
Compose `sgtm_pruebas`) o para una rama de prueba de Neon. NUNCA contra
producción: el script se niega a trabajar si el destino no pasa las comprobaciones
de `exigir_destino_de_prueba`.

Uso, desde backend/ (lee .env.pruebas; SGTM_ENV_FILE cambia el archivo):

    python scripts/respaldo_restauracion.py conteos MS2
    python scripts/respaldo_restauracion.py respaldar MS2 [--archivo ruta.dump]
    python scripts/respaldo_restauracion.py restaurar MS2 --archivo ruta.dump
    python scripts/respaldo_restauracion.py ensayo MS1 MS2 MS3 MS4

`ensayo` hace la prueba completa por servicio: conteos y huellas por tabla →
respaldo → borra (TRUNCATE ... CASCADE) las dos tablas con más filas y altera una
fila de otra → conteos (deben diferir) → restauración → conteos y huellas (deben
coincidir con los originales) → integridad (FK sin huérfanos, restricciones
validadas, revisión Alembic). Código de salida 0 si todo coincide.

Herramientas: por omisión usa `pg_dump`/`pg_restore` DENTRO del contenedor de
la base (`docker exec`, misma versión que el servidor). Con `--local` usa los
binarios del PATH (o de `--bin-dir`), útil para una rama de Neon.

Seguridad:
- Destinos permitidos: 127.0.0.1/localhost en los puertos del ambiente de
  pruebas (5443-5446) con la marca `sgtm-ambiente-pruebas`, o un host remoto solo
  con `--rama-neon-prueba <nombre_base>` y si ese DSN no coincide con el de
  backend/.env (el ambiente de trabajo / despliegue).
- La clave se pasa por la variable PGPASSWORD; nunca se imprime ni va en la
  línea de comandos.
- Detener los procesos que usan la base antes de restaurar
  (`ambiente_pruebas.py detener` y luego `infra`).
"""
from __future__ import annotations

import argparse
import datetime as dt
import os
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from dotenv import dotenv_values
from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL, make_url
from sqlalchemy.pool import NullPool

BACKEND_DIR = Path(__file__).resolve().parents[1]
CARPETA_RESPALDOS = BACKEND_DIR / ".pruebas" / "respaldos"  # ignorada por Git
SERVICIOS = ("MS1", "MS2", "MS3", "MS4")
PUERTOS_PRUEBAS = {"MS1": 5443, "MS2": 5444, "MS3": 5445, "MS4": 5446}
CONTENEDORES = {s: f"sgtm_pruebas_db_{s.lower()}" for s in SERVICIOS}
MARCA_BASE = "sgtm-ambiente-pruebas"
HOSTS_LOCALES = {"127.0.0.1", "localhost", "::1"}


class DestinoNoPermitido(RuntimeError):
    pass


# ── Configuración y destino ────────────────────────────────────────────────


def cargar_entorno() -> dict[str, str]:
    archivo = os.environ.get("SGTM_ENV_FILE") or str(BACKEND_DIR / ".env.pruebas")
    return {**dotenv_values(archivo), **os.environ}


def url_servicio(entorno: dict[str, str], servicio: str) -> URL:
    dsn = entorno.get(f"{servicio}_DATABASE_URL")
    if not dsn:
        raise DestinoNoPermitido(f"{servicio}: falta {servicio}_DATABASE_URL")
    return make_url(dsn)


def _mismo_destino(a: URL, b: URL) -> bool:
    return (a.host, a.port or 5432, a.database) == (b.host, b.port or 5432, b.database)


def exigir_destino_de_prueba(servicio: str, url: URL, rama_neon: str | None) -> None:
    """Rechaza cualquier destino que no sea claramente de prueba."""
    if url.host in HOSTS_LOCALES:
        if url.port != PUERTOS_PRUEBAS[servicio]:
            raise DestinoNoPermitido(
                f"{servicio}: puerto {url.port} no es el del ambiente de pruebas "
                f"({PUERTOS_PRUEBAS[servicio]})")
        with _motor(url).connect() as c:
            marca = c.execute(text(
                "select shobj_description(oid, 'pg_database') from pg_database "
                "where datname = current_database()")).scalar()
        if marca != MARCA_BASE:
            raise DestinoNoPermitido(f"{servicio}: la base no tiene la marca {MARCA_BASE}")
        return
    if not rama_neon or rama_neon != url.database:
        raise DestinoNoPermitido(
            f"{servicio}: host remoto; se exige --rama-neon-prueba con el nombre exacto de la base")
    trabajo = dotenv_values(BACKEND_DIR / ".env").get(f"{servicio}_DATABASE_URL")
    if trabajo and _mismo_destino(make_url(trabajo), url):
        raise DestinoNoPermitido(f"{servicio}: el destino coincide con backend/.env; no se toca")


def _motor(url: URL):
    return create_engine(url, poolclass=NullPool, connect_args={"connect_timeout": 10})


# ── pg_dump / pg_restore ───────────────────────────────────────────────────


@dataclass
class Herramientas:
    local: bool
    bin_dir: str | None = None

    def _comando(self, servicio: str, url: URL, programa: str, args: list[str],
                 entrada: bool = False) -> tuple[list[str], dict[str, str]]:
        entorno = dict(os.environ, PGPASSWORD=url.password or "")
        if self.local:
            ejecutable = (str(Path(self.bin_dir) / programa) if self.bin_dir
                          else shutil.which(programa) or programa)
            conexion = ["-h", url.host, "-p", str(url.port or 5432), "-U", url.username,
                        "-d", url.database]
            return [ejecutable, *conexion, *args], entorno
        # Dentro del contenedor la base escucha en localhost:5432.
        conexion = ["-h", "localhost", "-p", "5432", "-U", url.username, "-d", url.database]
        docker = ["docker", "exec", *(["-i"] if entrada else []), "-e", "PGPASSWORD",
                  CONTENEDORES[servicio], programa]
        return [*docker, *conexion, *args], entorno

    def respaldar(self, servicio: str, url: URL, archivo: Path) -> None:
        cmd, entorno = self._comando(
            servicio, url, "pg_dump", ["-Fc", "--no-owner", "--no-privileges"])
        archivo.parent.mkdir(parents=True, exist_ok=True)
        with archivo.open("wb") as salida:
            r = subprocess.run(cmd, env=entorno, stdout=salida, stderr=subprocess.PIPE)
        if r.returncode != 0:
            raise RuntimeError(f"pg_dump falló: {r.stderr.decode(errors='replace')[-400:]}")

    def restaurar(self, servicio: str, url: URL, archivo: Path) -> None:
        args = ["--clean", "--if-exists", "--no-owner", "--no-privileges",
                "--single-transaction", "--exit-on-error"]
        cmd, entorno = self._comando(servicio, url, "pg_restore", args, entrada=True)
        with archivo.open("rb") as entrada:
            r = subprocess.run(cmd, env=entorno, stdin=entrada, capture_output=True)
        if r.returncode != 0:
            raise RuntimeError(f"pg_restore falló: {r.stderr.decode(errors='replace')[-400:]}")


# ── Conteos, huellas e integridad ──────────────────────────────────────────


def tablas(conexion) -> list[str]:
    return list(conexion.execute(text(
        "select tablename from pg_tables where schemaname = 'public' order by tablename")).scalars())


def foto(url: URL) -> dict[str, tuple[int, str]]:
    """{tabla: (filas, md5 del contenido ordenado)} del esquema public."""
    resultado: dict[str, tuple[int, str]] = {}
    with _motor(url).connect() as c:
        for tabla in tablas(c):
            filas, huella = c.execute(text(
                f'select count(*), coalesce(md5(string_agg(t::text, \'|\' order by t::text)), \'-\') '
                f'from public."{tabla}" t')).one()
            resultado[tabla] = (filas, huella)
    return resultado


def integridad(url: URL) -> list[str]:
    """Problemas encontrados: FK con huérfanos, restricciones sin validar, sin versión."""
    problemas: list[str] = []
    with _motor(url).connect() as c:
        fks = c.execute(text("""
            select con.conname, src.relname, dst.relname,
                   array(select a.attname from unnest(con.conkey) with ordinality k(n, i)
                         join pg_attribute a on a.attrelid = con.conrelid and a.attnum = k.n
                         order by k.i),
                   array(select a.attname from unnest(con.confkey) with ordinality k(n, i)
                         join pg_attribute a on a.attrelid = con.confrelid and a.attnum = k.n
                         order by k.i)
            from pg_constraint con
            join pg_class src on src.oid = con.conrelid
            join pg_class dst on dst.oid = con.confrelid
            join pg_namespace n on n.oid = src.relnamespace
            where con.contype = 'f' and n.nspname = 'public'""")).all()
        for nombre, origen, destino, cols, refs in fks:
            union = " and ".join(f'd."{r}" = o."{l}"' for l, r in zip(cols, refs))
            no_nulos = " and ".join(f'o."{l}" is not null' for l in cols)
            huerfanos = c.execute(text(
                f'select count(*) from public."{origen}" o where {no_nulos} and not exists '
                f'(select 1 from public."{destino}" d where {union})')).scalar_one()
            if huerfanos:
                problemas.append(f"FK {nombre}: {huerfanos} filas huérfanas en {origen}")
        sin_validar = c.execute(text(
            "select conname from pg_constraint con join pg_namespace n on n.oid = con.connamespace "
            "where n.nspname = 'public' and not con.convalidated")).scalars().all()
        problemas += [f"restricción sin validar: {n}" for n in sin_validar]
        if "alembic_version" not in tablas(c):
            problemas.append("falta alembic_version")
        elif not c.execute(text("select count(*) from alembic_version")).scalar_one():
            problemas.append("alembic_version vacía")
    return problemas


def resumen_restricciones(url: URL) -> dict[str, int]:
    with _motor(url).connect() as c:
        filas = c.execute(text(
            "select contype, count(*) from pg_constraint con join pg_namespace n "
            "on n.oid = con.connamespace where n.nspname = 'public' group by contype")).all()
    nombres = {"p": "PK", "f": "FK", "u": "UNIQUE", "c": "CHECK", "x": "EXCLUDE"}
    return {nombres.get(t, t): n for t, n in filas}


def imprimir_foto(titulo: str, datos: dict[str, tuple[int, str]]) -> None:
    print(f"  {titulo}: {sum(f for f, _ in datos.values())} filas en {len(datos)} tablas")
    for tabla, (filas, huella) in datos.items():
        if filas:
            print(f"    {tabla:<40} {filas:>6}  {huella[:12]}")


# ── Ensayo ─────────────────────────────────────────────────────────────────


def alterar(url: URL, datos: dict[str, tuple[int, str]]) -> list[str]:
    """Daño controlado: TRUNCATE CASCADE de las 2 tablas con más filas y un UPDATE."""
    candidatas = sorted((t for t in datos if t != "alembic_version" and datos[t][0]),
                        key=lambda t: -datos[t][0])
    hechas: list[str] = []
    with _motor(url).begin() as c:
        for tabla in candidatas[:2]:
            c.execute(text(f'truncate table public."{tabla}" cascade'))
            hechas.append(f"TRUNCATE {tabla} CASCADE")
        for tabla in candidatas[2:]:
            columna = c.execute(text(
                "select column_name from information_schema.columns where table_schema='public' "
                "and table_name=:t and data_type in ('timestamp with time zone','timestamp without "
                "time zone') and is_nullable='YES' limit 1"), {"t": tabla}).scalar()
            if not columna or not c.execute(text(f'select count(*) from public."{tabla}"')).scalar_one():
                continue
            # Savepoint: algunos triggers (p. ej. fn_version_proteger en MS3) rechazan
            # la modificación; en ese caso se prueba la siguiente tabla.
            punto = c.begin_nested()
            try:
                c.execute(text(
                    f'update public."{tabla}" set "{columna}" = case when "{columna}" is null '
                    f'then now() else null end where ctid = '
                    f'(select ctid from public."{tabla}" limit 1)'))
                punto.commit()
            except Exception as error:  # noqa: BLE001
                punto.rollback()
                hechas.append(f"UPDATE {tabla}.{columna} rechazado por la base "
                              f"({type(getattr(error, 'orig', error)).__name__})")
                continue
            hechas.append(f"UPDATE {tabla}.{columna} (1 fila, NULL <-> now())")
            break
    return hechas


def ensayo(servicio: str, url: URL, herramientas: Herramientas) -> bool:
    print(f"\n== {servicio} ({url.host}:{url.port}/{url.database})")
    antes = foto(url)
    if not any(f for t, (f, _) in antes.items() if t != "alembic_version"):
        print("  La base no tiene datos de prueba; sembrar primero (ambiente_pruebas.py sembrar).")
        return False
    imprimir_foto("antes", antes)
    print(f"  restricciones: {resumen_restricciones(url)}")
    archivo = CARPETA_RESPALDOS / f"ensayo_{servicio.lower()}_{dt.datetime.now():%Y%m%d_%H%M%S}.dump"
    herramientas.respaldar(servicio, url, archivo)
    print(f"  respaldo: {archivo.relative_to(BACKEND_DIR)} ({archivo.stat().st_size} bytes)")
    for accion in alterar(url, antes):
        print(f"  alteración: {accion}")
    alterada = foto(url)
    distintas = [t for t in antes if antes[t] != alterada.get(t)]
    print(f"  después de alterar: {sum(f for f, _ in alterada.values())} filas; "
          f"tablas distintas: {', '.join(distintas) or 'ninguna'}")
    herramientas.restaurar(servicio, url, archivo)
    despues = foto(url)
    imprimir_foto("restaurada", despues)
    diferencias = [t for t in set(antes) | set(despues) if antes.get(t) != despues.get(t)]
    problemas = integridad(url)
    print(f"  restricciones: {resumen_restricciones(url)}")
    print(f"  conteos y huellas = originales: {'SÍ' if not diferencias else 'NO ' + str(diferencias)}")
    print(f"  integridad: {'OK' if not problemas else problemas}")
    return bool(distintas) and not diferencias and not problemas


# ── CLI ────────────────────────────────────────────────────────────────────


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("accion", choices=("conteos", "respaldar", "restaurar", "ensayo"))
    p.add_argument("servicios", nargs="+", choices=SERVICIOS)
    p.add_argument("--archivo", type=Path)
    p.add_argument("--local", action="store_true", help="usar pg_dump/pg_restore locales")
    p.add_argument("--bin-dir")
    p.add_argument("--rama-neon-prueba", metavar="BASE",
                   help="permite un host remoto cuyo nombre de base sea exactamente BASE")
    args = p.parse_args(argv)
    if args.accion in ("respaldar", "restaurar") and len(args.servicios) != 1 and args.archivo:
        p.error("--archivo admite un solo servicio")
    if args.accion == "restaurar" and not args.archivo:
        p.error("restaurar exige --archivo")

    entorno = cargar_entorno()
    herramientas = Herramientas(local=args.local or bool(args.rama_neon_prueba), bin_dir=args.bin_dir)
    correcto = True
    for servicio in args.servicios:
        url = url_servicio(entorno, servicio)
        try:
            exigir_destino_de_prueba(servicio, url, args.rama_neon_prueba)
        except DestinoNoPermitido as error:
            print(f"RECHAZADO {error}")
            return 3
        if args.accion == "conteos":
            print(f"== {servicio}")
            imprimir_foto("estado", foto(url))
            problemas = integridad(url)
            print(f"  integridad: {'OK' if not problemas else problemas}")
            correcto &= not problemas
        elif args.accion == "respaldar":
            archivo = args.archivo or CARPETA_RESPALDOS / (
                f"{servicio.lower()}_{dt.datetime.now():%Y%m%d_%H%M%S}.dump")
            herramientas.respaldar(servicio, url, archivo)
            print(f"{servicio}: respaldo en {archivo} ({archivo.stat().st_size} bytes)")
        elif args.accion == "restaurar":
            herramientas.restaurar(servicio, url, args.archivo)
            problemas = integridad(url)
            print(f"{servicio}: restaurado; integridad {'OK' if not problemas else problemas}")
            correcto &= not problemas
        else:
            correcto &= ensayo(servicio, url, herramientas)
    print("\nResultado:", "OK" if correcto else "CON DIFERENCIAS")
    return 0 if correcto else 1


if __name__ == "__main__":
    raise SystemExit(main())
