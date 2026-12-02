"""Adaptador de alta de órdenes e ingresos sobre la base propia de MS2."""
from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from sqlalchemy.sql import Select

from services.ms2_taller.adapters.outbound.persistence import historial_ordenes
from services.ms2_taller.application.use_cases.ordenes.errores import (
    PersistenciaOrdenError,
    VehiculoConOrdenActivaError,
    VehiculoNoEncontradoError,
)
from services.ms2_taller.adapters.outbound.persistence.models.ingreso_vehiculo import IngresoVehiculo
from services.ms2_taller.adapters.outbound.persistence.models.orden_trabajo import OrdenTrabajo
from services.ms2_taller.adapters.outbound.persistence.models.vehiculo import Vehiculo
from services.ms2_taller.services.cupo_ingresos import (
    CupoDiarioExcedidoError,
    CupoDiarioNoConfiguradoError,
    PersistenciaCupoIngresosError,
    registrar_rechazo_cupo,
    registrar_validacion_cupo_aceptada,
    validar_cupo_para_nuevo_ingreso,
)
from shared.domain.estados_orden import CANCELADO, ENTREGADO


def consulta_vehiculo_para_actualizacion(vehiculo_id: int) -> Select[tuple[Vehiculo]]:
    """Serializa las decisiones sobre la estancia del mismo vehículo."""
    return select(Vehiculo).where(Vehiculo.vehiculo_id == vehiculo_id).with_for_update()


class RegistroOrdenSQL:
    orden_persistida: OrdenTrabajo

    def __init__(self, db: Session) -> None:
        self.db = db

    @contextmanager
    def transaccion_alta(self) -> Iterator[None]:
        try:
            yield
            self.db.commit()
        except (VehiculoNoEncontradoError, VehiculoConOrdenActivaError):
            self.db.rollback()
            raise
        except (CupoDiarioNoConfiguradoError, CupoDiarioExcedidoError) as exc:
            self.db.rollback()
            if exc.rechazo is not None:
                try:
                    registrar_rechazo_cupo(self.db, exc.rechazo)
                except PersistenciaCupoIngresosError as error_auditoria:
                    raise PersistenciaOrdenError(
                        "No fue posible validar el cupo diario"
                    ) from error_auditoria
            raise
        except PersistenciaCupoIngresosError as exc:
            self.db.rollback()
            raise PersistenciaOrdenError("No fue posible validar el cupo diario") from exc
        except SQLAlchemyError as exc:
            self.db.rollback()
            raise PersistenciaOrdenError("No fue posible crear la orden") from exc

    def bloquear_vehiculo(self, vehiculo_id: int) -> bool:
        return self.db.scalar(consulta_vehiculo_para_actualizacion(vehiculo_id)) is not None

    def buscar_orden_activa(self, vehiculo_id: int) -> int | None:
        return self.db.scalar(
            select(OrdenTrabajo.orden_id)
            .where(
                OrdenTrabajo.vehiculo_id == vehiculo_id,
                OrdenTrabajo.estado_codigo.not_in((ENTREGADO, CANCELADO)),
            )
            .order_by(OrdenTrabajo.orden_id)
            .limit(1)
        )

    def buscar_ingreso_abierto(self, vehiculo_id: int) -> int | None:
        return self.db.scalar(
            select(IngresoVehiculo.ingreso_id)
            .where(
                IngresoVehiculo.vehiculo_id == vehiculo_id,
                IngresoVehiculo.salida_en.is_(None),
            )
            .order_by(IngresoVehiculo.fecha_hora.desc(), IngresoVehiculo.ingreso_id.desc())
            .limit(1)
        )

    def abrir_ingreso(self, vehiculo_id: int, administrador_id: int) -> int:
        validacion_cupo = validar_cupo_para_nuevo_ingreso(
            self.db, vehiculo_id=vehiculo_id, administrador_id=administrador_id,
        )
        ingreso = IngresoVehiculo(vehiculo_id=vehiculo_id, registrado_por_id=administrador_id)
        self.db.add(ingreso)
        self.db.flush()
        registrar_validacion_cupo_aceptada(
            self.db, validacion=validacion_cupo, ingreso_id=ingreso.ingreso_id,
        )
        return ingreso.ingreso_id

    def guardar_orden_recibida(
        self, vehiculo_id: int, ingreso_id: int, estado: int, administrador_id: int,
    ) -> None:
        orden = OrdenTrabajo(
            vehiculo_id=vehiculo_id,
            ingreso_id=ingreso_id,
            estado_codigo=estado,
            mecanico_actual_id=None,
            creado_por_id=administrador_id,
        )
        self.db.add(orden)
        self.db.flush()
        historial_ordenes.registrar_historial_estado(
            self.db,
            orden_id=orden.orden_id,
            estado_anterior=None,
            estado_nuevo=estado,
            actor_usuario_id=administrador_id,
            origen="usuario",
        )
        self.db.flush()
        self.db.refresh(orden)
        self.orden_persistida = orden
