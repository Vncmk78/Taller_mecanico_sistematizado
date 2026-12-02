"""Reservar, descontar y liberar existencias en una operación indivisible."""

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from uuid import UUID, uuid4

from services.ms3_presupuestos.application.ports.errores import ConflictoDeDatos, RecursoNoEncontrado
from services.ms3_presupuestos.application.ports.reservas import Faltante, RegistroReservas


@dataclass(frozen=True)
class Resultado[Movimiento]:
    movimientos: list[Movimiento]
    repetido: bool = False


class ConsumoSinStock(Exception):
    def __init__(self, orden_id: int, faltantes: list[Faltante]):
        super().__init__(
            f"Stock insuficiente para descontar los repuestos de la orden {orden_id}; no se descontó ninguno"
        )
        self.faltantes = faltantes


def ajustar[Movimiento](
    registro: RegistroReservas[Movimiento], orden_id: int, objetivo: Mapping[int, int], usuario_id: int,
) -> tuple[list[Faltante], list[Movimiento]]:
    repuestos = registro.bloquear_repuestos(objetivo.keys())
    compromisos = registro.compromisos(objetivo.keys())
    faltantes: list[Faltante] = []
    cambios: list[tuple[int, int]] = []
    for repuesto_id, solicitado in sorted(objetivo.items()):
        repuesto = repuestos[repuesto_id]
        por_orden = compromisos.get(repuesto_id, {})
        reservado = por_orden.get(orden_id, 0)
        libre = repuesto.stock - sum(por_orden.values())
        diferencia = solicitado - reservado
        if diferencia > libre:
            faltantes.append(Faltante(
                repuesto_id, repuesto.nombre, solicitado, reservado + max(0, libre),
                diferencia - max(0, libre),
            ))
        elif diferencia:
            cambios.append((repuesto_id, diferencia))
    if faltantes:
        return faltantes, []
    lote = uuid4().hex[:12]
    return [], [
        registro.mover(
            repuesto_id, "compromiso" if diferencia > 0 else "liberacion", abs(diferencia),
            orden_id, usuario_id, f"reserva:{orden_id}:{repuesto_id}:{lote}",
        )
        for repuesto_id, diferencia in cambios
    ]


def reservar[Movimiento, Salida](
    registro: RegistroReservas[Movimiento], orden_id: int, usuario_id: int,
    presentar: Callable[[list[Faltante], list[Movimiento]], Salida],
) -> Salida:
    with registro.transaccion():
        registro.bloquear_orden(orden_id)
        registro.exigir_orden_activa(orden_id)
        return presentar(*ajustar(registro, orden_id, registro.pendientes(orden_id), usuario_id))


def consumir[Movimiento, Salida](
    registro: RegistroReservas[Movimiento], orden_id: int, requeridos: Mapping[int, int],
    usuario_id: int, clave: str, presentar: Callable[[Resultado[Movimiento]], Salida],
) -> Salida:
    with registro.transaccion():
        repuestos = registro.bloquear_repuestos(requeridos.keys())
        inexistentes = sorted(requeridos.keys() - repuestos.keys())
        if inexistentes:
            raise RecursoNoEncontrado(
                "No existen los repuestos: " + ", ".join(str(i) for i in inexistentes)
            )
        claves = {repuesto_id: f"{clave}:{repuesto_id}" for repuesto_id in requeridos}
        previos = {repuesto_id: registro.por_clave(c) for repuesto_id, c in claves.items()}
        recuperados = [previo.registro for previo in previos.values() if previo is not None]
        if recuperados:
            coinciden = all(
                previo is not None and (previo.tipo, previo.orden_id, previo.cantidad)
                == ("consumo", orden_id, requeridos[repuesto_id])
                for repuesto_id, previo in previos.items()
            )
            if not coinciden:
                raise ConflictoDeDatos(f"La clave_operacion {clave!r} ya se usó para otro descuento")
            return presentar(Resultado(recuperados, repetido=True))

        compromisos = registro.compromisos(requeridos.keys())
        faltantes = []
        for repuesto_id, cantidad in sorted(requeridos.items()):
            repuesto = repuestos[repuesto_id]
            reservas = compromisos.get(repuesto_id, {})
            disponible = repuesto.stock - (sum(reservas.values()) - reservas.get(orden_id, 0))
            if cantidad > disponible:
                faltantes.append(Faltante(
                    repuesto_id, repuesto.nombre, cantidad, max(0, disponible), cantidad - disponible,
                ))
        if faltantes:
            raise ConsumoSinStock(orden_id, faltantes)
        return presentar(Resultado([
            registro.mover(repuesto_id, "consumo", cantidad, orden_id, usuario_id, claves[repuesto_id])
            for repuesto_id, cantidad in sorted(requeridos.items())
        ]))


def liberar[Movimiento, Salida](
    registro: RegistroReservas[Movimiento], orden_id: int, usuario_id: int, clave: str,
    presentar: Callable[[Resultado[Movimiento]], Salida],
) -> Salida:
    with registro.transaccion():
        anteriores = registro.movimientos_orden(orden_id)
        repetidos = [m.registro for m in anteriores if m.clave.startswith(f"{clave}:")]
        if repetidos:
            return presentar(Resultado(repetidos, repetido=True))
        reservados = {m.repuesto_id for m in registro.movimientos_orden(orden_id) if m.tipo == "compromiso"}
        repuestos = registro.bloquear_repuestos(reservados)
        compromisos = registro.compromisos(repuestos.keys())
        movimientos = []
        for repuesto_id in sorted(repuestos):
            saldo = compromisos.get(repuesto_id, {}).get(orden_id, 0)
            if saldo:
                movimientos.append(registro.mover(
                    repuesto_id, "liberacion", saldo, orden_id, usuario_id, f"{clave}:{repuesto_id}",
                ))
        return presentar(Resultado(movimientos))


def cancelar[Movimiento](
    registro: RegistroReservas[Movimiento], orden_id: int, evento_id: UUID, usuario_id: int,
    presentar: Callable[[Resultado[Movimiento]], object],
) -> None:
    with registro.transaccion():
        registro.bloquear_orden(orden_id)
        if registro.marcar_cancelada(orden_id):
            liberar(registro, orden_id, usuario_id, f"cancelacion:{evento_id}", presentar)
