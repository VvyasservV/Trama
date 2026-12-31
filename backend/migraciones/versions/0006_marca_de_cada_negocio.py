"""El aspecto de cada negocio y sus imágenes.

Revision ID: 0006
Revises: 0005
"""
import sqlalchemy as sa
from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "marcas",
        sa.Column("dueno", sa.Integer(), autoincrement=False, nullable=False),
        sa.Column("datos", sa.JSON(), nullable=False),
        sa.PrimaryKeyConstraint("dueno"),
    )
    op.create_table(
        "imagenes",
        sa.Column("id", sa.String(length=32), nullable=False),
        sa.Column("dueno", sa.Integer(), nullable=False),
        sa.Column("tipo", sa.String(length=20), nullable=False),
        sa.Column("datos", sa.LargeBinary(), nullable=False),
        sa.Column("creado", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_imagenes_dueno", "imagenes", ["dueno"])


def downgrade() -> None:
    raise NotImplementedError("No hace falta revertir: la versión anterior de la app funciona con este esquema.")
