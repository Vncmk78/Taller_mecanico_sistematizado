"""Referencia local al cierre confirmado por MS2 para proteger el inventario."""
from sqlalchemy.orm import Mapped, mapped_column

from services.ms3_presupuestos.infrastructure.database import Base


class OrdenCancelada(Base):
    __tablename__ = "orden_cancelada"

    orden_id: Mapped[int] = mapped_column(primary_key=True, autoincrement=False)
