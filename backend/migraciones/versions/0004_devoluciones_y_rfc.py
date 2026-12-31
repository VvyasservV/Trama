"""Devoluciones de cada pago y RFC del negocio.

Revision ID: 0004
Revises: 0003
"""
import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # El valor por defecto permite que la versión anterior de la app siga registrando negocios
    op.add_column("negocios", sa.Column("rfc", sa.String(length=13), nullable=False, server_default=""))
    op.create_table(
        "devoluciones",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("pago_id", sa.Integer(), nullable=False),
        sa.Column("monto", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("clave_rastreo", sa.String(length=30), nullable=True),
        sa.Column("fecha", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["pago_id"], ["pagos.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("pago_id", "clave_rastreo", name="uq_devolucion_por_clave"),
    )
    op.create_index("ix_devoluciones_pago_id", "devoluciones", ["pago_id"])
    # Las que ya estaban marcadas. No se sabe cuándo se hicieron, así que quedan sin fecha
    op.execute("""
        INSERT INTO devoluciones (pago_id, monto)
        SELECT id, CASE WHEN extra THEN monto ELSE excedente END FROM pagos
        WHERE devuelto AND (extra OR excedente > 0)""")


def downgrade() -> None:
    raise NotImplementedError("Revertir borraría las devoluciones. La versión anterior de la app funciona con este "
                              "esquema.")
