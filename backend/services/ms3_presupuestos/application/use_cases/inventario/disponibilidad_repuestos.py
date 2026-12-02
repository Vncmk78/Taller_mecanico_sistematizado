"""Reserva el alcance aprobado y coordina su confirmación con MS2."""

from collections import defaultdict
from decimal import Decimal

from services.ms3_presupuestos.application.ports.disponibilidad_repuestos import (
    AplicadorDisponibilidad, ReservaDisponibilidad, ReservaRepuestosNoAplicableError, VersionParaReserva,
)
from services.ms3_presupuestos.application.ports.errores import ConflictoDeDatos, ReglaDeDatosViolada


class RepuestosInsuficientesError(ConflictoDeDatos):
    def __init__(self, faltantes: list[dict[str, int | str]]) -> None:
        super().__init__("El stock libre no cubre los repuestos aprobados")
        self.faltantes = faltantes


def clave_operacion_disponibilidad(orden_id: int, version_id: int) -> str:
    return f"disp:{orden_id}:{version_id}"


def reservar_repuestos_aprobados(
    repositorio: ReservaDisponibilidad, *, orden_id: int, actor_usuario_id: int,
) -> dict[str, object]:
    """Compromete el alcance aprobado usando stock físico menos otras reservas.

    Los bloqueos se toman en orden de ID para serializar dos reservas que
    compiten por cualquier repuesto común. La transacción registra las
    liberaciones de la versión anterior y los nuevos compromisos en conjunto.
    """
    with repositorio.transaccion():
        repositorio.bloquear_presupuesto(orden_id)
        repositorio.bloquear_orden(orden_id)
        repositorio.exigir_orden_no_cancelada(orden_id)
        version = repositorio.version_vigente()
        if version is None or not version.aprobada:
            raise ConflictoDeDatos("La orden no tiene una versión aprobada vigente")

        requeridos_decimal = _cantidades_por_repuesto(version)
        if not requeridos_decimal:
            raise ConflictoDeDatos("La versión aprobada no contiene repuestos")
        if any(cantidad != cantidad.to_integral_value() for cantidad in requeridos_decimal.values()):
            raise ReglaDeDatosViolada(
                "Las cantidades de repuestos de inventario deben ser unidades enteras"
            )
        requeridos = {rid: int(cantidad) for rid, cantidad in requeridos_decimal.items()}
        clave = clave_operacion_disponibilidad(orden_id, version.version_id)
        prefijo = f"{clave}:reserva:"

        # El registro actual hace idempotentes las llamadas de MS3 incluso si
        # perdió la respuesta de MS2 después de que este confirmó la transición.
        movimientos_actuales = repositorio.movimientos_por_prefijo(prefijo)
        if movimientos_actuales:
            reservas_por_repuesto = {
                m.repuesto_id: m.cantidad for m in movimientos_actuales if m.tipo == "compromiso"
            }
            if reservas_por_repuesto != requeridos:
                raise ConflictoDeDatos("La reserva registrada no coincide con la versión aprobada")
            if (
                repositorio.movimientos_por_prefijo(f"{clave}:liberacion:")
                or repositorio.movimientos_por_prefijo(f"{clave}:reversa:")
            ):
                raise ConflictoDeDatos("La reserva de esta versión ya fue liberada")
            return _respuesta_reserva(orden_id, version.numero, clave, requeridos)

        # Lock each stock row in stable order before reading any reservation
        # balances. Every operation that changes commitments must use the same
        # lock order to prevent overselling under concurrency.
        repuestos = {
            repuesto_id: repositorio.bloquear_stock(repuesto_id)
            for repuesto_id in sorted(set(requeridos) | set(repositorio.repuestos_de_orden(orden_id)))
        }

        # Misma regla que `RepositorioMovimientos.comprometido_por_ordenes`:
        # saldo = max(0, saldo − cantidad) en orden de movimiento. Un consumo
        # mayor que la reserva toma stock libre y no deja "deuda" que se coma
        # una reserva posterior; sumar/restar en ciego daba un falso 409/500.
        compromisos = repositorio.compromisos(repuestos)
        comprometido_orden: dict[int, int] = defaultdict(int)
        comprometido_total: dict[int, int] = defaultdict(int)
        for repuesto_id, por_orden in compromisos.items():
            for reserva_orden_id, cantidad in por_orden.items():
                comprometido_total[repuesto_id] += cantidad
                if reserva_orden_id == orden_id:
                    comprometido_orden[repuesto_id] += cantidad

        faltantes = []
        for repuesto_id, requerido in sorted(requeridos.items()):
            disponible = repuestos[repuesto_id] - (
                comprometido_total[repuesto_id] - comprometido_orden[repuesto_id]
            )
            if disponible < requerido:
                faltantes.append({
                    "repuesto_id": repuesto_id,
                    "requerido": requerido,
                    "disponible": max(0, disponible),
                })
        if faltantes:
            raise RepuestosInsuficientesError(faltantes)

        # Release this order's older reservation, if an approved version changed,
        # then reserve the current approved quantities without erasing history.
        for repuesto_id, cantidad in sorted(comprometido_orden.items()):
            if cantidad:
                repositorio.agregar_movimiento(
                    clave_operacion=f"{clave}:liberacion:{repuesto_id}",
                    repuesto_id=repuesto_id,
                    orden_id=orden_id,
                    tipo="liberacion",
                    cantidad=cantidad,
                    registrado_por_id=actor_usuario_id,
                )
        for repuesto_id, cantidad in sorted(requeridos.items()):
            repositorio.agregar_movimiento(
                clave_operacion=f"{clave}:reserva:{repuesto_id}",
                repuesto_id=repuesto_id,
                orden_id=orden_id,
                tipo="compromiso",
                cantidad=cantidad,
                registrado_por_id=actor_usuario_id,
            )
        return _respuesta_reserva(orden_id, version.numero, clave, requeridos)


def verificar_reserva_confirmada(
    repositorio: ReservaDisponibilidad, *, orden_id: int, clave_operacion: str,
) -> dict[str, object]:
    partes = clave_operacion.split(":")
    if len(partes) != 3 or partes[0] != "disp" or partes[1] != str(orden_id):
        raise ConflictoDeDatos("La clave de reserva no corresponde a la orden")
    try:
        version_id = int(partes[2])
    except ValueError as exc:
        raise ConflictoDeDatos("La clave de reserva no es válida") from exc
    version = repositorio.consultar_version(version_id)
    if (
        version is None or version.orden_id != orden_id
        or not version.bloqueada or not version.aprobada or not version.vigente
    ):
        raise ConflictoDeDatos("La versión aprobada no corresponde a la reserva")
    requeridos = _cantidades_por_repuesto(version)
    if any(cantidad != cantidad.to_integral_value() for cantidad in requeridos.values()):
        raise ConflictoDeDatos("La versión aprobada contiene cantidades fraccionarias")
    esperado = {rid: int(cantidad) for rid, cantidad in requeridos.items()}
    prefijo = f"{clave_operacion}:reserva:"
    reservas = repositorio.movimientos_por_prefijo(prefijo)
    comprometido = {
        m.repuesto_id: m.cantidad for m in reservas if m.tipo == "compromiso"
    }
    if (
        not reservas
        or any(m.orden_id != orden_id or m.tipo != "compromiso" for m in reservas)
        or comprometido != esperado
    ):
        raise ConflictoDeDatos("La reserva no está confirmada para esta orden")
    if (
        repositorio.movimientos_por_prefijo(f"{clave_operacion}:liberacion:")
        or repositorio.movimientos_por_prefijo(f"{clave_operacion}:reversa:")
    ):
        raise ConflictoDeDatos("La reserva ya fue liberada")
    return {
        "clave_operacion": clave_operacion,
        "orden_id": orden_id,
        "reserva_confirmada": True,
    }


def revertir_reserva_rechazada(
    repositorio: ReservaDisponibilidad, *, orden_id: int, clave_operacion: str, actor_usuario_id: int,
) -> None:
    """Libera una reserva cuando MS2 respondió un rechazo definitivo pre-commit."""
    prefijo = f"{clave_operacion}:reserva:"
    with repositorio.transaccion():
        reservas = repositorio.movimientos_por_prefijo(prefijo)
        if not reservas:
            return
        if any(m.orden_id != orden_id or m.tipo != "compromiso" for m in reservas):
            raise ConflictoDeDatos("No se puede compensar una reserva inconsistente")
        if repositorio.movimientos_por_prefijo(f"{clave_operacion}:reversa:"):
            return
        ids_repuestos = sorted({m.repuesto_id for m in reservas})
        for repuesto_id in ids_repuestos:
            repositorio.bloquear_stock(repuesto_id)
        saldos = repositorio.compromisos(ids_repuestos)
        for repuesto_id in ids_repuestos:
            cantidad = saldos.get(repuesto_id, {}).get(orden_id, 0)
            if cantidad:
                repositorio.agregar_movimiento(
                    clave_operacion=f"{clave_operacion}:reversa:{repuesto_id}",
                    repuesto_id=repuesto_id,
                    orden_id=orden_id,
                    tipo="liberacion",
                    cantidad=cantidad,
                    registrado_por_id=actor_usuario_id,
                )


def aplicar_reserva_en_ms2(
    repositorio: ReservaDisponibilidad, aplicador: AplicadorDisponibilidad, *,
    orden_id: int, clave_operacion: str, actor_usuario_id: int, token: str,
) -> None:
    """Aplica el estado tras el commit local y compensa solo rechazos definitivos."""
    repositorio.liberar_conexion()
    try:
        aplicador.aplicar(orden_id, clave_operacion, token)
    except ReservaRepuestosNoAplicableError:
        revertir_reserva_rechazada(
            repositorio, orden_id=orden_id, clave_operacion=clave_operacion,
            actor_usuario_id=actor_usuario_id,
        )
        raise


def _cantidades_por_repuesto(version: VersionParaReserva) -> dict[int, Decimal]:
    cantidades: dict[int, Decimal] = defaultdict(Decimal)
    for repuesto_id, cantidad in version.repuestos:
        cantidades[repuesto_id] += cantidad
    return cantidades


def _respuesta_reserva(
    orden_id: int, version_numero: int, clave: str, requeridos: dict[int, int],
) -> dict[str, object]:
    return {
        "clave_operacion": clave,
        "orden_id": orden_id,
        "version_presupuesto": version_numero,
        "repuestos": [
            {"repuesto_id": repuesto_id, "cantidad": cantidad}
            for repuesto_id, cantidad in sorted(requeridos.items())
        ],
        "aplicacion_confirmada": True,
    }
