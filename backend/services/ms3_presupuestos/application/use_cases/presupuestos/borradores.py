"""Alta de presupuestos y manejo de su versión editable."""

from collections.abc import Sequence

from services.ms3_presupuestos.application.ports.borradores import Partida, RegistroBorradores
from services.ms3_presupuestos.application.ports.errores import ConflictoDeDatos


def crear[Presupuesto](
    registro: RegistroBorradores[Presupuesto, object],
    orden_id: int, autor: int, items: Sequence[Partida],
) -> Presupuesto:
    with registro.transaccion():
        if registro.existe_para_orden(orden_id):
            raise ConflictoDeDatos(
                f"La orden {orden_id} ya tiene presupuesto; las correcciones se "
                "registran como una nueva versión"
            )
        return registro.crear_presupuesto(orden_id, autor, items)


def reemplazar[Version](
    registro: RegistroBorradores[object, Version],
    presupuesto_id: int, numero: int, items: Sequence[Partida],
) -> Version:
    with registro.transaccion():
        bloqueada, editable = registro.bloquear_version(presupuesto_id, numero)
        if bloqueada:
            raise ConflictoDeDatos(
                f"La versión {numero} está aprobada y bloqueada; para modificarla cree una "
                f"nueva versión (POST /presupuestos/{presupuesto_id}/modificacion)"
            )
        if not editable:
            raise ConflictoDeDatos(
                f"La versión {numero} ya fue enviada y no se puede modificar; "
                "las correcciones se registran como una nueva versión"
            )
        return registro.reemplazar_partidas(items)


def versionar[Version](
    registro: RegistroBorradores[object, Version], presupuesto_id: int, autor: int,
    items: Sequence[Partida] | None = None, copiar_de: int | None = None,
) -> Version:
    with registro.transaccion():
        historial = registro.bloquear_presupuesto(presupuesto_id)
        if not historial.ultima_enviada:
            raise ConflictoDeDatos(
                f"La versión {historial.ultima} sigue en borrador; modifique esa versión "
                "en lugar de crear otra"
            )
        vigente = historial.vigente
        if vigente is None and historial.ultima_rechazada:
            raise ConflictoDeDatos(
                "El cliente rechazó el presupuesto y el servicio quedó cancelado; "
                "una nueva atención genera una nueva orden con su propio presupuesto"
            )

        origen = copiar_de
        if origen is None:
            origen = vigente if historial.ultima_rechazada else historial.ultima
        return registro.crear_version(
            numero=historial.siguiente, autor=autor, es_modificacion=vigente is not None,
            items=items, copiar_de=origen if items is None else None,
            copia_explicita=copiar_de is not None,
        )


def modificar[Version](
    registro: RegistroBorradores[object, Version], presupuesto_id: int, autor: int,
    items: Sequence[Partida] | None = None,
) -> Version:
    vigente = registro.vigente(presupuesto_id)
    if vigente is None:
        raise ConflictoDeDatos(
            f"El presupuesto {presupuesto_id} no tiene una versión aprobada; las correcciones "
            f"se hacen con una nueva versión (POST /presupuestos/{presupuesto_id}/versiones)"
        )
    return versionar(registro, presupuesto_id, autor, items, vigente if items is None else None)
