"""Registra en MS3 las cancelaciones confirmadas por MS2."""
from alembic import op
import sqlalchemy as sa


revision = "0012_orden_cancelada_ms3"
down_revision = "0011_avisos_ms3"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "orden_cancelada",
        sa.Column("orden_id", sa.Integer(), autoincrement=False, nullable=False),
        sa.PrimaryKeyConstraint("orden_id", name=op.f("pk_orden_cancelada")),
    )


def downgrade() -> None:
    op.drop_table("orden_cancelada")
