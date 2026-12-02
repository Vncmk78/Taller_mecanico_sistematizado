"""Persiste borradores conservando el bloqueo común de las versiones."""

from collections.abc import Sequence

from services.ms3_presupuestos.adapters.outbound.persistence import UnidadDeTrabajo
from services.ms3_presupuestos.adapters.outbound.persistence.models import (
    ItemPresupuesto, Presupuesto, VersionPresupuesto,
)
from services.ms3_presupuestos.adapters.outbound.persistence.presupuestos_sql import version_de
from services.ms3_presupuestos.application.ports.repositorio_presupuestos import Partida
from services.ms3_presupuestos.domain.entities.version_presupuesto import HistorialVersiones
from services.ms3_presupuestos.application.ports.errores import ReglaDeDatosViolada


class RegistroBorradoresSQL:
    def __init__(self, uow: UnidadDeTrabajo):
        self.uow = uow

    def transaccion(self):
        return self.uow.transaccion()

    def existe_para_orden(self, orden_id: int) -> bool:
        return self.uow.presupuestos.de_orden(orden_id) is not None

    def crear_presupuesto(self, orden_id: int, autor: int, items: Sequence[Partida]) -> Presupuesto:
        version = VersionPresupuesto(numero=1, creado_por_id=autor)
        version.items = _construir_items(self.uow, items)
        presupuesto = Presupuesto(orden_id=orden_id)
        presupuesto.versiones.append(version)
        self.uow.presupuestos.agregar(presupuesto)
        return presupuesto

    def bloquear_version(self, presupuesto_id: int, numero: int) -> tuple[bool, bool]:
        self.uow.presupuestos.obtener_para_actualizar(presupuesto_id)
        self.version = self.uow.presupuestos.version(presupuesto_id, numero)
        self.uow.sesion.refresh(self.version)
        return self.version.bloqueada, self.version.editable

    def reemplazar_partidas(self, items: Sequence[Partida]) -> VersionPresupuesto:
        self.version.items.clear()
        self.uow.sesion.flush()
        self.version.items.extend(_construir_items(self.uow, items))
        self.uow.sesion.flush()
        return self.version

    def bloquear_presupuesto(self, presupuesto_id: int) -> HistorialVersiones:
        self.presupuesto = self.uow.presupuestos.obtener_para_actualizar(presupuesto_id)
        ultima = self.presupuesto.versiones[-1]
        vigente = self.presupuesto.version_vigente
        return HistorialVersiones(
            ultima.numero, ultima.enviada,
            ultima.decision is not None and ultima.decision.decision == "rechazado",
            vigente.numero if vigente is not None else None, self.presupuesto.siguiente_numero,
        )

    def vigente(self, presupuesto_id: int) -> int | None:
        version = self.uow.presupuestos.obtener_o_error(presupuesto_id).version_vigente
        return version.numero if version is not None else None

    def crear_version(
        self, *, numero: int, autor: int, es_modificacion: bool, items: Sequence[Partida] | None,
        copiar_de: int | None, copia_explicita: bool,
    ) -> VersionPresupuesto:
        if items is not None:
            partidas = _construir_items(self.uow, items)
        else:
            assert copiar_de is not None
            if copia_explicita:
                base = self.uow.presupuestos.version(self.presupuesto.presupuesto_id, copiar_de)
            else:
                base = version_de(self.presupuesto, copiar_de)
            partidas = [_copiar_item(item) for item in sorted(base.items, key=lambda item: item.item_id)]
        nueva = VersionPresupuesto(numero=numero, creado_por_id=autor, es_modificacion=es_modificacion)
        nueva.items = partidas
        self.presupuesto.versiones.append(nueva)
        self.uow.sesion.flush()
        return nueva


def _copiar_item(item: ItemPresupuesto) -> ItemPresupuesto:
    """Fila NUEVA con los mismos datos (la original queda intacta en su versión)."""
    return ItemPresupuesto(
        tipo=item.tipo, descripcion=item.descripcion, cantidad=item.cantidad,
        precio_unitario=item.precio_unitario, repuesto_id=item.repuesto_id,
        repuesto=item.repuesto,
    )


def _construir_items(uow: UnidadDeTrabajo, items: Sequence[Partida]) -> list[ItemPresupuesto]:
    construidos = []
    for item in items:
        repuesto = None
        if item.repuesto_id is not None:
            repuesto = uow.repuestos.obtener(item.repuesto_id)
            if repuesto is None:
                raise ReglaDeDatosViolada(f"El repuesto {item.repuesto_id} no existe")
        construidos.append(ItemPresupuesto(
            tipo=item.tipo, descripcion=item.descripcion, cantidad=item.cantidad,
            precio_unitario=item.precio_unitario, repuesto=repuesto,
        ))
    return construidos
