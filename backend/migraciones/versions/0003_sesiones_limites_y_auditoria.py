"""Sesiones que se pueden cerrar, límites de uso y bitácora.

Revision ID: 0003
Revises: 0002
"""
import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "sesiones",
        sa.Column("huella", sa.String(length=64), nullable=False),
        sa.Column("negocio_id", sa.Integer(), nullable=True),
        sa.Column("expira", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["negocio_id"], ["negocios.id"]),
        sa.PrimaryKeyConstraint("huella"),
    )
    op.create_index("ix_sesiones_negocio_id", "sesiones", ["negocio_id"])
    op.create_table(
        "limites",
        sa.Column("clave", sa.String(length=100), nullable=False),
        sa.Column("n", sa.Integer(), nullable=False),
        sa.Column("vence", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("clave"),
    )
    op.create_table(
        "auditoria",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("fecha", sa.DateTime(timezone=True), nullable=False),
        sa.Column("negocio_id", sa.Integer(), nullable=True),
        sa.Column("accion", sa.String(length=40), nullable=False),
        sa.Column("objeto", sa.String(length=80), nullable=False),
        sa.ForeignKeyConstraint(["negocio_id"], ["negocios.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_auditoria_negocio_id", "auditoria", ["negocio_id"])


def downgrade() -> None:
    raise NotImplementedError("Revertir borraría la bitácora. La versión anterior de la app funciona con este esquema.")
