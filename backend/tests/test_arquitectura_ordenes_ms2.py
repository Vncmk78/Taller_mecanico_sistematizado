"""Pruebas de los casos de uso de órdenes a través de sus puertos."""
from contextlib import nullcontext
from pathlib import Path
import subprocess
import sys
from unittest.mock import Mock

import pytest

from services.ms2_taller.application.use_cases.ordenes.cambiar_estado import cambiar_estado
from services.ms2_taller.application.use_cases.ordenes.confirmaciones_ms3 import aplicar_decision_presupuesto
from services.ms2_taller.application.use_cases.ordenes.consultar_ordenes import (
    ConsultasOrdenes,
    obtener_historial_orden,
)
from services.ms2_taller.application.use_cases.ordenes.errores import (
    OrdenEstadoNoAutorizadoError,
    OrdenNoEncontradaError,
)
from services.ms2_taller.application.ports.ordenes import (
    OrdenParaTransicion,
    PersistenciaTransiciones,
    ReferenciaTransicion,
    TipoReferenciaTransicion,
    TransicionAplicada,
    VerificadorDecisiones,
)
from services.ms2_taller.application.use_cases.ordenes.registrar_orden import (
    PersistenciaAltaOrden,
    crear_orden,
)
from shared.domain.estados_orden import EN_REPARACION, LISTO, RECIBIDO
from shared.domain.identidad import NombreRol, PrincipalAutenticado


def test_nucleo_importa_sin_dependencias_de_terceros():
    subprocess.run(
        [
            sys.executable, "-S", "-c",
            """
from importlib import import_module
from pkgutil import iter_modules

for nombre in ("domain", "application.use_cases.ordenes"):
    paquete = import_module(f"services.ms2_taller.{nombre}")
    for modulo in iter_modules(paquete.__path__, paquete.__name__ + "."):
        import_module(modulo.name)
""",
        ],
        cwd=Path(__file__).resolve().parents[1],
        check=True,
    )


def test_alta_reutiliza_ingreso_sin_consumir_cupo():
    puerto = Mock(spec=PersistenciaAltaOrden)
    puerto.transaccion_alta.return_value = nullcontext()
    puerto.bloquear_vehiculo.return_value = True
    puerto.buscar_orden_activa.return_value = None
    puerto.buscar_ingreso_abierto.return_value = 34

    crear_orden(puerto, vehiculo_id=11, administrador_id=99)

    puerto.guardar_orden_recibida.assert_called_once_with(11, 34, RECIBIDO, 99)
    puerto.abrir_ingreso.assert_not_called()


def test_finalizar_trabajo_usa_el_puerto_y_exige_al_mecanico_asignado():
    puerto = Mock(spec=PersistenciaTransiciones)
    puerto.transaccion.return_value = nullcontext()
    orden = OrdenParaTransicion(19, EN_REPARACION, 50)
    puerto.bloquear_orden.return_value = orden

    with pytest.raises(OrdenEstadoNoAutorizadoError):
        cambiar_estado(
            puerto, orden_id=19, estado_destino=LISTO,
            actor_id=51, roles={NombreRol.MECANICO}, observacion=None,
        )
    puerto.registrar_cambio.assert_not_called()

    cambiar_estado(
        puerto, orden_id=19, estado_destino=LISTO,
        actor_id=50, roles={NombreRol.MECANICO}, observacion=None,
    )
    puerto.registrar_cambio.assert_called_once_with(orden, LISTO, 50, None)


def test_reintento_de_decision_lee_el_historial_sin_volver_a_ms3():
    puerto = Mock(spec=PersistenciaTransiciones)
    puerto.transaccion.return_value = nullcontext()
    puerto.bloquear_orden.return_value = OrdenParaTransicion(19, LISTO, 50)
    puerto.obtener_propietario.return_value = 10
    aplicado = TransicionAplicada(19, EN_REPARACION, 87, 10)
    puerto.buscar_transicion.return_value = aplicado
    verificador = Mock(spec=VerificadorDecisiones)

    resultado = aplicar_decision_presupuesto(
        puerto, verificador, orden_id=19, decision_id=33,
        actor_id=10, roles={NombreRol.CLIENTE}, token="jwt-de-prueba",
    )

    assert resultado == aplicado
    puerto.buscar_transicion.assert_called_once_with(
        ReferenciaTransicion(TipoReferenciaTransicion.DECISION, 33)
    )
    puerto.registrar_cambio.assert_not_called()
    verificador.consultar.assert_not_called()


def test_historial_de_orden_ajena_no_expone_sus_cambios():
    puerto = Mock(spec=ConsultasOrdenes)
    puerto.buscar.return_value = None
    principal = PrincipalAutenticado(10, frozenset({NombreRol.CLIENTE, NombreRol.MECANICO}))

    with pytest.raises(OrdenNoEncontradaError):
        obtener_historial_orden(puerto, principal, orden_id=19)

    alcance, orden_id = puerto.buscar.call_args.args
    assert orden_id == 19
    assert alcance.cliente_usuario_id == alcance.mecanico_usuario_id == 10
    assert not alcance.administrador
    puerto.listar_historial.assert_not_called()
