"""Conserva el bloqueo de solicitud y el alta de orden en una transacción."""

from collections.abc import Callable
from contextlib import contextmanager

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from services.ms2_taller.adapters.outbound.persistence.models.orden_trabajo import OrdenTrabajo
from services.ms2_taller.adapters.outbound.persistence.models.solicitud_nueva_atencion import SolicitudNuevaAtencion
from services.ms2_taller.application.ports.repositorio_nuevas_atenciones import ContextoGeneracion, PersistenciaNuevaAtencionError
from services.ms2_taller.application.use_cases.ordenes.errores import VehiculoConOrdenActivaError, VehiculoNoEncontradoError
from services.ms2_taller.domain.rules.cupo_ingresos import CupoDiarioExcedidoError, CupoDiarioNoConfiguradoError
from services.ms2_taller.domain.rules.nuevas_atenciones import NuevaAtencionConflictoError, NuevaAtencionNoEncontradaError
from services.ms2_taller.services.cupo_ingresos import PersistenciaCupoIngresosError


class GeneracionAtencionSQL:
    def __init__(
        self, db: Session,
        bloquear: Callable[[Session, int], tuple[SolicitudNuevaAtencion, OrdenTrabajo]],
        alta: Callable[[Session, int, int], OrdenTrabajo],
        auditar_rechazo: Callable,
    ):
        self.db = db
        self.bloquear = bloquear
        self.alta = alta
        self.auditar_rechazo = auditar_rechazo

    @contextmanager
    def transaccion(self):
        try:
            yield
            self.db.commit()
        except (NuevaAtencionNoEncontradaError, NuevaAtencionConflictoError):
            self.db.rollback()
            raise
        except (VehiculoConOrdenActivaError, VehiculoNoEncontradoError) as exc:
            self.db.rollback()
            raise NuevaAtencionConflictoError(str(exc)) from exc
        except (CupoDiarioNoConfiguradoError, CupoDiarioExcedidoError) as exc:
            self.db.rollback()
            if exc.rechazo is not None:
                try:
                    self.auditar_rechazo(self.db, exc.rechazo)
                except PersistenciaCupoIngresosError as auditoria:
                    raise PersistenciaNuevaAtencionError("No fue posible guardar la auditoría del rechazo de cupo") from auditoria
            raise NuevaAtencionConflictoError(str(exc)) from exc
        except PersistenciaCupoIngresosError as exc:
            self.db.rollback()
            raise PersistenciaNuevaAtencionError("No fue posible validar el cupo diario") from exc
        except SQLAlchemyError as exc:
            self.db.rollback()
            raise PersistenciaNuevaAtencionError("No fue posible generar la orden de nueva atención") from exc

    def bloquear_solicitud(self, solicitud_id: int) -> ContextoGeneracion[SolicitudNuevaAtencion]:
        self.solicitud, antecedente = self.bloquear(self.db, solicitud_id)
        return ContextoGeneracion(
            self.solicitud, self.solicitud.vehiculo_id, self.solicitud.situacion,
            self.solicitud.orden_generada_id, antecedente.estado_codigo,
        )

    def recuperar_orden(self, orden_id: int, vehiculo_id: int) -> OrdenTrabajo | None:
        orden = self.db.get(OrdenTrabajo, orden_id, populate_existing=True)
        return orden if orden is not None and orden.vehiculo_id == vehiculo_id else None

    def crear_y_vincular_orden(self, vehiculo_id: int, administrador_id: int) -> OrdenTrabajo:
        orden = self.alta(self.db, vehiculo_id, administrador_id)
        self.solicitud.orden_generada_id = orden.orden_id
        self.db.flush()
        return orden
