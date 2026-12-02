"""Persistencia de repuestos, stock inicial e historiales."""

from uuid import uuid4

from services.ms3_presupuestos.adapters.outbound.persistence import UnidadDeTrabajo
from services.ms3_presupuestos.adapters.outbound.persistence.models import (
    HistorialUmbral, MovimientoInventario, Repuesto,
)
from services.ms3_presupuestos.application.ports.repositorio_repuestos import AltaRepuesto
from services.ms3_presupuestos.domain.entities.repuesto import FichaRepuesto
from services.ms3_presupuestos.services.avisos import registrar_alerta


class RegistroRepuestosSQL:
    def __init__(self, uow: UnidadDeTrabajo):
        self.uow = uow

    def transaccion(self):
        return self.uow.transaccion()

    def verificar_proveedor(self, proveedor_id: int) -> None:
        self.proveedor = self.uow.proveedores.obtener_o_error(proveedor_id)

    def nombre_existente(
        self, proveedor_id: int, nombre: str, excepto: int | None = None,
    ) -> tuple[str, int] | None:
        existente = self.uow.repuestos.con_nombre_similar(proveedor_id, nombre, excepto=excepto)
        return (existente.nombre, existente.repuesto_id) if existente is not None else None

    def crear(self, datos: AltaRepuesto, administrador_id: int) -> Repuesto:
        nuevo = Repuesto(
            proveedor=self.proveedor, nombre=datos.nombre, stock=datos.stock_inicial,
            umbral_particular=datos.umbral_particular,
        )
        nuevo.registrado_por_id_traza = administrador_id
        nuevo.observacion_traza = "Alta del repuesto"
        self.repuesto = self.uow.repuestos.agregar(nuevo)
        if datos.stock_inicial > 0:
            self.uow.movimientos.agregar(MovimientoInventario(
                clave_operacion=f"alta-{self.repuesto.repuesto_id}-{uuid4().hex[:12]}",
                repuesto=self.repuesto, tipo="ingreso", cantidad=datos.stock_inicial,
                registrado_por_id=administrador_id,
            ))
        if datos.umbral_particular is not None:
            self.uow.sesion.add(HistorialUmbral(
                repuesto_id=self.repuesto.repuesto_id, valor_anterior=None,
                valor_nuevo=datos.umbral_particular, administrador_id=administrador_id,
                observacion="Umbral particular inicial",
            ))
            self.uow.sesion.flush()
        return self.repuesto

    def bloquear(self, repuesto_id: int) -> FichaRepuesto:
        self.repuesto = self.uow.repuestos.obtener_para_actualizar(repuesto_id)
        return FichaRepuesto(
            self.repuesto.proveedor_id, self.repuesto.nombre, self.repuesto.stock,
            self.repuesto.umbral_particular,
        )

    def umbral_general(self) -> int | None:
        vigente = self.uow.parametros.vigente()
        return vigente.umbral_general if vigente is not None else None

    def cambiar_identidad(
        self, proveedor_id: int, nombre: str, administrador_id: int, observacion: str | None,
    ) -> None:
        self.repuesto.registrado_por_id_traza = administrador_id
        self.repuesto.observacion_traza = observacion
        self.repuesto.proveedor_id = proveedor_id
        self.repuesto.nombre = nombre

    def cambiar_umbral(
        self, umbral: int | None, administrador_id: int, observacion: str | None,
    ) -> None:
        self.uow.sesion.add(HistorialUmbral(
            repuesto_id=self.repuesto.repuesto_id, valor_anterior=self.repuesto.umbral_particular,
            valor_nuevo=umbral, administrador_id=administrador_id, observacion=observacion,
        ))
        self.repuesto.umbral_particular = umbral

    def confirmar_cambios(self) -> Repuesto:
        self.uow.sesion.flush()
        self.uow.sesion.refresh(self.repuesto)
        return self.repuesto

    def alertar(self, umbral: int) -> None:
        registrar_alerta(self.uow, self.repuesto, umbral)

    def tiene_historial(self, repuesto_id: int) -> bool:
        return self.uow.repuestos.tiene_historial(repuesto_id)

    def eliminar(self) -> None:
        proveedor = self.repuesto.proveedor
        self.uow.sesion.delete(self.repuesto)
        self.uow.sesion.flush()
        self.uow.sesion.expire(proveedor, ["repuestos"])
