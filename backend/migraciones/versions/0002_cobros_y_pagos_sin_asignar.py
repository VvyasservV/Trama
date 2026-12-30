"""Referencia propia en los cobros, un solo cobro vivo por etapa y pagos sin asignar.

Revision ID: 0002
Revises: 0001
"""
import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

VIVO = sa.text("estado IN ('creando', 'pendiente')")


def upgrade() -> None:
    with op.batch_alter_table("cobros") as tabla:
        tabla.alter_column("pey_id", existing_type=sa.String(length=64), nullable=True)
        tabla.add_column(sa.Column("referencia", sa.String(length=32), nullable=True))
        tabla.add_column(sa.Column("telefono_ultimos4", sa.String(length=4), nullable=True))
    op.create_index("ix_cobros_referencia", "cobros", ["referencia"], unique=True)

    # Antes podía haber un QR y un push vivos en la misma etapa: queda vivo el último
    op.execute("""
        UPDATE cobros SET estado = 'reemplazado'
        WHERE estado = 'pendiente' AND id NOT IN (
            SELECT ultimo FROM (SELECT max(id) AS ultimo FROM cobros WHERE estado = 'pendiente' GROUP BY etapa_id) AS v
        )""")
    op.create_index("uq_cobro_vivo_por_etapa", "cobros", ["etapa_id"], unique=True,
                    postgresql_where=VIVO, sqlite_where=VIVO)

    op.create_table(
        "pagos_sin_asignar",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("transaction_id", sa.String(length=64), nullable=False),
        sa.Column("negocio_id", sa.Integer(), nullable=True),
        sa.Column("monto", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("moneda", sa.String(length=8), nullable=False),
        sa.Column("pagado", sa.DateTime(timezone=True), nullable=False),
        sa.Column("concepto", sa.String(length=120), nullable=False),
        sa.Column("clabe_cifrada", sa.Text(), nullable=True),
        sa.Column("clabe_ultimos4", sa.String(length=4), nullable=True),
        sa.Column("clave_rastreo", sa.String(length=64), nullable=True),
        sa.Column("resuelto", sa.Boolean(), nullable=False),
        sa.ForeignKeyConstraint(["negocio_id"], ["negocios.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_pagos_sin_asignar_transaction_id", "pagos_sin_asignar", ["transaction_id"], unique=True)
    op.create_index("ix_pagos_sin_asignar_negocio_id", "pagos_sin_asignar", ["negocio_id"])


def downgrade() -> None:
    raise NotImplementedError("Revertir borraría pagos sin asignar. Para volver a la versión anterior de la app, "
                              "quita antes el índice uq_cobro_vivo_por_etapa: esa versión crea dos cobros vivos.")
