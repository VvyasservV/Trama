"""Corridas de la conciliación y qué se avisó ya.

Revision ID: 0005
Revises: 0004
"""
import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "corridas_conciliacion",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("negocio_id", sa.Integer(), nullable=True),
        sa.Column("fin", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ok", sa.Boolean(), nullable=False),
        sa.Column("encontrados", sa.Integer(), nullable=False),
        sa.Column("avisado", sa.Boolean(), nullable=False),
        sa.ForeignKeyConstraint(["negocio_id"], ["negocios.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_corridas_conciliacion_negocio_id", "corridas_conciliacion", ["negocio_id"])
    # El valor por defecto permite que la versión anterior de la app siga apartando pagos
    op.add_column("pagos_sin_asignar", sa.Column("avisado", sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade() -> None:
    raise NotImplementedError("No hace falta revertir: la versión anterior de la app funciona con este esquema.")
