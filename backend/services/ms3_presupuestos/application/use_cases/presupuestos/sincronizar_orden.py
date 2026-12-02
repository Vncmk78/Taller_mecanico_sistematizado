"""Coordina autorización, persistencia local y el efecto confirmado en MS2."""

from collections.abc import Callable

from services.ms3_presupuestos.application.ports.coordinacion_presupuestos import ConsultasCoordinacion
from services.ms3_presupuestos.application.ports.servicio_ordenes import OrdenNoVisible, VerificadorOrdenes
from services.ms3_presupuestos.application.ports.errores import ConflictoDeDatos, RecursoNoEncontrado
from services.ms3_presupuestos.domain.rules.orden_presupuestable import (
    OrdenEnConflicto, exigir_estado_para_decidir, exigir_orden_abierta, orden_cerrada,
)
from shared.domain.identidad import PrincipalAutenticado


class CoordinacionPresupuestos:
    def __init__(self, consultas: ConsultasCoordinacion, verificador: VerificadorOrdenes):
        self.consultas = consultas
        self.verificador = verificador

    def acceso_cliente(
        self, orden_id: int, presupuesto_id: int | None, token: str, *, solo_propietario: bool = False,
    ) -> int | None:
        self.consultas.liberar_conexion()
        try:
            orden = (
                self.verificador.verificar_propiedad(orden_id, token)
                if solo_propietario else self.verificador.verificar_acceso(orden_id, token)
            )
        except OrdenNoVisible as exc:
            raise _no_encontrado(orden_id, presupuesto_id) from exc
        return orden.estado_codigo if orden is not None else None

    def acceso_personal(
        self, orden_id: int, presupuesto_id: int | None,
        token: str, principal: PrincipalAutenticado,
    ) -> None:
        if presupuesto_id is not None:
            self.consultas.liberar_conexion()
        try:
            orden = self.verificador.verificar_creacion_presupuesto(orden_id, token, principal)
        except OrdenNoVisible as exc:
            raise _no_encontrado(orden_id, presupuesto_id) from exc
        estado = orden.estado_codigo if orden is not None else None
        self._validar_orden_abierta(orden_id, estado, principal.usuario_id)

    def enviar[Resultado, Aplicacion](
        self, presupuesto_id: int, token: str, principal: PrincipalAutenticado,
        registrar_envio: Callable[[], tuple[Resultado, int, bool]],
        aplicar: Callable[[int, int, str], Aplicacion],
    ) -> tuple[Resultado, Aplicacion | None]:
        presupuesto = self.consultas.cabecera(presupuesto_id)
        self.acceso_personal(presupuesto.orden_id, presupuesto_id, token, principal)
        resultado, orden_id, requiere_aplicacion = registrar_envio()
        if not requiere_aplicacion:
            return resultado, None
        return resultado, _aplicar(self.consultas, orden_id, presupuesto_id, token, aplicar)

    def decidir[Resultado, Aplicacion](
        self, presupuesto_id: int, numero: int, token: str, usuario_id: int,
        registrar_decision: Callable[[], tuple[Resultado, int]],
        aplicar: Callable[[int, int, str], Aplicacion],
    ) -> tuple[Resultado, Aplicacion | None]:
        presupuesto = self.consultas.cabecera(presupuesto_id)
        orden_id = presupuesto.orden_id
        estado = self.acceso_cliente(orden_id, presupuesto_id, token, solo_propietario=True)
        self.consultas.exigir_version_enviada(presupuesto_id, numero)
        self._validar_orden_abierta(orden_id, estado, usuario_id)
        try:
            exigir_estado_para_decidir(orden_id, estado, primera=not presupuesto.con_aprobacion)
        except OrdenEnConflicto as exc:
            raise ConflictoDeDatos(str(exc)) from exc

        resultado, decision_id = registrar_decision()
        decision = self.consultas.decision(decision_id, usuario_id)
        if not decision.primera_decision:
            return resultado, None
        return resultado, _aplicar(self.consultas, decision.orden_id, decision_id, token, aplicar)

    def _validar_orden_abierta(self, orden_id: int, estado: int | None, usuario_id: int) -> None:
        if orden_cerrada(estado):
            self.consultas.liberar_reservas(orden_id, usuario_id)
        try:
            exigir_orden_abierta(orden_id, estado)
        except OrdenEnConflicto as exc:
            raise ConflictoDeDatos(str(exc)) from exc


def _no_encontrado(orden_id: int, presupuesto_id: int | None) -> RecursoNoEncontrado:
    recurso = f"Presupuesto {presupuesto_id}" if presupuesto_id else f"Orden {orden_id}"
    return RecursoNoEncontrado(f"{recurso} no existe")

def reintentar_envio[Aplicacion](
    consultas: ConsultasCoordinacion, presupuesto_id: int, token: str,
    aplicar: Callable[[int, int, str], Aplicacion],
) -> Aplicacion:
    orden_id = consultas.envio_inicial(presupuesto_id)
    return _aplicar(consultas, orden_id, presupuesto_id, token, aplicar)


def reintentar_decision[Aplicacion](
    consultas: ConsultasCoordinacion, decision_id: int, usuario_id: int, token: str,
    aplicar: Callable[[int, int, str], Aplicacion],
) -> Aplicacion:
    decision = consultas.decision(decision_id, usuario_id)
    if not decision.primera_decision:
        raise ConflictoDeDatos("Una modificación no produce la transición inicial")
    return _aplicar(consultas, decision.orden_id, decision.decision_id, token, aplicar)


def _aplicar[Aplicacion](
    consultas: ConsultasCoordinacion, orden_id: int, referencia: int, token: str,
    aplicar: Callable[[int, int, str], Aplicacion],
) -> Aplicacion:
    consultas.liberar_conexion()
    return aplicar(orden_id, referencia, token)
