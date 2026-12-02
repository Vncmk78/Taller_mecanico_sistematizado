"""Límites del núcleo de los cuatro servicios, incluidos paquetes namespace."""
import ast
from pathlib import Path
import subprocess
import sys

import pytest

BACKEND = Path(__file__).resolve().parents[1]
SERVICIOS = sorted((BACKEND / "services").glob("ms[1-4]_*"))
COMPARTIDOS = {"shared.domain"}


def modulo(ruta: Path) -> str:
    return ".".join(ruta.relative_to(BACKEND).with_suffix("").parts).removesuffix(".__init__")


def destinos(nodo):
    if isinstance(nodo, ast.Import):
        yield from (alias.name for alias in nodo.names)
    if isinstance(nodo, ast.ImportFrom):
        assert not nodo.level, "Usar importación absoluta en el núcleo permite comprobar el límite"
        yield nodo.module
        for alias in nodo.names:
            yield f"{nodo.module}.{alias.name}"


@pytest.mark.parametrize("servicio", SERVICIOS, ids=lambda p: p.name)
def test_limites_del_nucleo(servicio):
    archivos = []
    for capa in ("domain", "application"):
        prefijo = f"services.{servicio.name}."
        permitidos = {prefijo + "domain"} | COMPARTIDOS
        if capa == "application":
            permitidos.add(prefijo + "application")
        for ruta in sorted((servicio / capa).rglob("*.py")):
            archivos.append(ruta)
            for nodo in ast.walk(ast.parse(ruta.read_text(), filename=str(ruta))):
                for destino in destinos(nodo):
                    assert (
                        destino.split(".")[0] in sys.stdlib_module_names
                        or any(destino == base or destino.startswith(base + ".") for base in permitidos)
                    ), f"{modulo(ruta)}:{nodo.lineno} depende de {destino}"
    assert archivos
    subprocess.run(
        [sys.executable, "-B", "-S", "-c",
         "import importlib, sys; [importlib.import_module(m) for m in sys.argv[1:]]",
         *map(modulo, archivos)],
        cwd=BACKEND,
        check=True,
    )



def test_compartido_puro_no_importa_capas_tecnicas():
    for ruta in sorted((BACKEND / "shared/domain").rglob("*.py")):
        for nodo in ast.walk(ast.parse(ruta.read_text(), filename=str(ruta))):
            for destino in destinos(nodo):
                assert destino.split(".")[0] in sys.stdlib_module_names or destino.startswith(
                    "shared.domain."
                ), f"{modulo(ruta)}:{nodo.lineno} depende de {destino}"


FACHADAS_SIN_PERSISTENCIA = {
    "ms1_auth": ("autenticacion", "notificaciones"),
    "ms2_taller": ("bitacora", "capacidad_mecanicos", "clientes", "cupo_ingresos", "nuevas_atenciones"),
    "ms3_presupuestos": ("catalogo", "disponibilidad", "disponibilidad_repuestos", "inventario", "presupuestos", "reservas"),
    "ms4_evidencias": ("huerfanos",),
}


@pytest.mark.parametrize(
    "ruta",
    [
        BACKEND / "services" / servicio / "services" / f"{nombre}.py"
        for servicio, nombres in FACHADAS_SIN_PERSISTENCIA.items() for nombre in nombres
    ],
    ids=modulo,
)
def test_fachada_delega_la_persistencia(ruta):
    """Protege módulos históricos que ahora componen los casos y sus adaptadores."""
    operaciones_sql = {"add", "commit", "execute", "flush", "query", "rollback", "scalar", "scalars"}
    for nodo in ast.walk(ast.parse(ruta.read_text(), filename=str(ruta))):
        for destino in destinos(nodo):
            assert not destino.startswith("sqlalchemy.") or destino in {"sqlalchemy.orm", "sqlalchemy.orm.Session"}, (
                f"{modulo(ruta)}:{nodo.lineno} usa SQLAlchemy fuera del adaptador"
            )
            assert destino != "sqlalchemy", f"{modulo(ruta)}:{nodo.lineno} importa SQLAlchemy"
        if isinstance(nodo, ast.Call) and isinstance(nodo.func, ast.Attribute):
            assert nodo.func.attr not in operaciones_sql, (
                f"{modulo(ruta)}:{nodo.lineno} llama a {nodo.func.attr} fuera del adaptador"
            )
