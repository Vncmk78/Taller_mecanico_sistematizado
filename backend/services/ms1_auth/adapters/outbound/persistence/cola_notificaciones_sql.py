"""Conserva el reclamo, orden de bloqueos y registro de intentos antes y después de la red."""
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from services.ms1_auth.adapters.outbound.persistence.models import (
    DispositivoPush, EntregaNotificacion, IntentoEntrega, Notificacion, Usuario,
)
from services.ms1_auth.domain.entities.entrega_notificacion import EntregaReclamada, ResultadoEntrega


class ColaEntregasSQL:
    def __init__(self, abrir_sesion: Callable[[], Session]):
        self.abrir_sesion = abrir_sesion

    def reclamar(self) -> EntregaReclamada | None:
        ahora = datetime.now(timezone.utc)
        lease = uuid4()
        with self.abrir_sesion() as db:
            e = db.scalar(
                select(EntregaNotificacion)
                .where(
                    or_(
                        EntregaNotificacion.estado.in_(["pendiente", "fallida"]),
                        (EntregaNotificacion.estado == "procesando")
                        & (EntregaNotificacion.lease_hasta < ahora),
                    ),
                    EntregaNotificacion.proxima_tentativa_en <= ahora,
                )
                .order_by(EntregaNotificacion.entrega_id)
                .with_for_update(skip_locked=True)
            )
            if e is None:
                return None
            if e.estado == "procesando":
                anterior = db.scalar(
                    select(IntentoEntrega).where(
                        IntentoEntrega.entrega_id == e.entrega_id, IntentoEntrega.numero == e.intentos
                    )
                )
                if anterior is not None:
                    anterior.resultado = "interrumpida"
                    anterior.codigo_error = "lease_expirada"
                    anterior.finalizado_en = ahora
            e.estado = "procesando"
            e.intentos += 1
            e.lease_token = lease
            e.lease_hasta = ahora + timedelta(seconds=90)
            intento = IntentoEntrega(entrega_id=e.entrega_id, numero=e.intentos)
            db.add(intento)
            db.flush()
            entrega_id, intento_id = e.entrega_id, intento.intento_id
            n = db.get(Notificacion, e.notificacion_id)
            u = db.get(Usuario, n.destinatario_id)
            d = db.get(DispositivoPush, e.dispositivo_id) if e.dispositivo_id else None
            permitido = (
                u is not None
                and u.activo
                and (
                    e.canal == "correo"
                    or (d is not None and d.activo and d.usuario_id == n.destinatario_id)
                )
            )
            canal = e.canal
            destino = u.correo if canal == "correo" and u else (d.token if d else "")
            titulo, mensaje, evento, orden, notificacion_id = (
                n.titulo,
                n.mensaje,
                str(n.evento_id),
                n.orden_id,
                n.notificacion_id,
            )
            db.commit()
        return EntregaReclamada(
            entrega_id, intento_id, lease, permitido, canal, destino, titulo, mensaje,
            evento, orden, notificacion_id,
        )

    def finalizar(self, entrega: EntregaReclamada, resultado: ResultadoEntrega) -> None:
        with self.abrir_sesion() as db:
            e = db.scalar(
                select(EntregaNotificacion)
                .where(
                    EntregaNotificacion.entrega_id == entrega.entrega_id,
                    EntregaNotificacion.lease_token == entrega.lease,
                )
                .with_for_update()
            )
            if e is None:
                return  # la concesión venció y otro worker ya la reclamó
            if resultado.desactivar_dispositivo and e.dispositivo_id:
                d = db.get(DispositivoPush, e.dispositivo_id)
                if d is not None and d.token == entrega.destino:
                    d.activo = False
            e.estado = resultado.estado
            e.ultimo_error = resultado.codigo
            e.proveedor_id = resultado.proveedor
            e.lease_token = None
            e.lease_hasta = None
            e.proxima_tentativa_en = datetime.now(timezone.utc) + timedelta(
                seconds=min(3600, 2 ** min(e.intentos, 11))
            )
            if resultado.estado == "aceptada":
                e.aceptada_en = datetime.now(timezone.utc)
            intento = db.get(IntentoEntrega, entrega.intento_id)
            intento.resultado = resultado.estado
            intento.codigo_error = resultado.codigo
            intento.finalizado_en = datetime.now(timezone.utc)
            db.commit()
