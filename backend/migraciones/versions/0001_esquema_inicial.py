"""Esquema inicial.

Las bases creadas antes de usar migraciones ya tienen estas tablas, así que solo crea lo que falte.

Revision ID: 0001
Revises:
"""
import sqlalchemy as sa
from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "eventos_webhook",
        sa.Column("webhook_id", sa.String(length=128), nullable=False),
        sa.Column("tipo", sa.String(length=64), nullable=False),
        sa.Column("recibido", sa.DateTime(timezone=True), nullable=False),
        sa.Column("procesado", sa.DateTime(timezone=True), nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint("webhook_id"),
        if_not_exists=True,
    )

    op.create_table(
        "negocios",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("nombre", sa.String(length=120), nullable=False),
        sa.Column("giro", sa.String(length=60), nullable=False),
        sa.Column("correo", sa.String(length=254), nullable=False),
        sa.Column("clave_hash", sa.String(length=200), nullable=False),
        sa.Column("pey_api_key_cifrada", sa.Text(), nullable=False),
        sa.Column("webhook_secreto_cifrado", sa.Text(), nullable=True),
        sa.Column("creado", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        if_not_exists=True,
    )
    op.create_index("ix_negocios_correo", "negocios", ["correo"], unique=True, if_not_exists=True)

    op.create_table(
        "pedidos",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("negocio_id", sa.Integer(), nullable=True),
        sa.Column("token", sa.String(length=64), nullable=False),
        sa.Column("cliente", sa.String(length=120), nullable=False),
        sa.Column("descripcion", sa.Text(), nullable=False),
        sa.Column("total", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("creado", sa.DateTime(timezone=True), nullable=False),
        sa.Column("cancelado", sa.Boolean(), nullable=False),
        sa.Column("demo", sa.Boolean(), nullable=False),
        sa.ForeignKeyConstraint(["negocio_id"], ["negocios.id"]),
        sa.PrimaryKeyConstraint("id"),
        if_not_exists=True,
    )
    # Las bases de antes de las cuentas de negocio no tienen esta columna
    if "negocio_id" not in {c["name"] for c in sa.inspect(op.get_bind()).get_columns("pedidos")}:
        with op.batch_alter_table("pedidos") as tabla:
            tabla.add_column(sa.Column("negocio_id", sa.Integer(), nullable=True))
            tabla.create_foreign_key("pedidos_negocio_id_fkey", "negocios", ["negocio_id"], ["id"])
    op.create_index("ix_pedidos_negocio_id", "pedidos", ["negocio_id"], unique=False, if_not_exists=True)
    op.create_index("ix_pedidos_token", "pedidos", ["token"], unique=True, if_not_exists=True)

    op.create_table(
        "avances",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("pedido_id", sa.Integer(), nullable=False),
        sa.Column("fecha", sa.DateTime(timezone=True), nullable=False),
        sa.Column("tipo", sa.String(length=20), nullable=False),
        sa.Column("texto", sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(["pedido_id"], ["pedidos.id"]),
        sa.PrimaryKeyConstraint("id"),
        if_not_exists=True,
    )
    op.create_index("ix_avances_pedido_id", "avances", ["pedido_id"], unique=False, if_not_exists=True)

    op.create_table(
        "etapas",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("pedido_id", sa.Integer(), nullable=False),
        sa.Column("orden", sa.Integer(), nullable=False),
        sa.Column("nombre", sa.String(length=80), nullable=False),
        sa.Column("al_pagar", sa.String(length=80), nullable=False),
        sa.Column("monto", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("pagado", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("estado", sa.String(length=20), nullable=False),
        sa.Column("habilitada", sa.DateTime(timezone=True), nullable=True),
        sa.Column("liquidada", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["pedido_id"], ["pedidos.id"]),
        sa.PrimaryKeyConstraint("id"),
        if_not_exists=True,
    )
    op.create_index("ix_etapas_pedido_id", "etapas", ["pedido_id"], unique=False, if_not_exists=True)

    op.create_table(
        "facturas",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("pedido_id", sa.Integer(), nullable=False),
        sa.Column("uuid", sa.String(length=36), nullable=False),
        sa.Column("serie_folio", sa.String(length=60), nullable=False),
        sa.Column("fecha", sa.String(length=25), nullable=False),
        sa.Column("metodo_pago", sa.String(length=3), nullable=False),
        sa.Column("moneda", sa.String(length=3), nullable=False),
        sa.Column("total", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("emisor_rfc", sa.String(length=13), nullable=False),
        sa.Column("receptor_rfc", sa.String(length=13), nullable=False),
        sa.Column("receptor_nombre", sa.String(length=255), nullable=False),
        sa.ForeignKeyConstraint(["pedido_id"], ["pedidos.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("pedido_id"),
        if_not_exists=True,
    )

    op.create_table(
        "cobros",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("etapa_id", sa.Integer(), nullable=False),
        sa.Column("metodo", sa.String(length=10), nullable=False),
        sa.Column("pey_id", sa.String(length=64), nullable=False),
        sa.Column("monto", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("estado", sa.String(length=20), nullable=False),
        sa.Column("creado", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expira", sa.DateTime(timezone=True), nullable=False),
        sa.Column("pagado", sa.DateTime(timezone=True), nullable=True),
        sa.Column("qr_string", sa.Text(), nullable=True),
        sa.Column("qr_image", sa.Text(), nullable=True),
        sa.Column("num_ref", sa.String(length=7), nullable=False),
        sa.ForeignKeyConstraint(["etapa_id"], ["etapas.id"]),
        sa.PrimaryKeyConstraint("id"),
        if_not_exists=True,
    )
    op.create_index("ix_cobros_etapa_id", "cobros", ["etapa_id"], unique=False, if_not_exists=True)
    op.create_index("ix_cobros_pey_id", "cobros", ["pey_id"], unique=True, if_not_exists=True)

    op.create_table(
        "pagos",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("transaction_id", sa.String(length=64), nullable=False),
        sa.Column("cobro_id", sa.Integer(), nullable=False),
        sa.Column("monto", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("pagado", sa.DateTime(timezone=True), nullable=False),
        sa.Column("extra", sa.Boolean(), nullable=False),
        sa.Column("excedente", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("motivo", sa.String(length=120), nullable=True),
        sa.Column("devuelto", sa.Boolean(), nullable=False),
        sa.Column("clabe_cifrada", sa.Text(), nullable=True),
        sa.Column("clabe_ultimos4", sa.String(length=4), nullable=True),
        sa.Column("clave_rastreo", sa.String(length=64), nullable=True),
        sa.ForeignKeyConstraint(["cobro_id"], ["cobros.id"]),
        sa.PrimaryKeyConstraint("id"),
        if_not_exists=True,
    )
    op.create_index("ix_pagos_cobro_id", "pagos", ["cobro_id"], unique=False, if_not_exists=True)
    op.create_index("ix_pagos_transaction_id", "pagos", ["transaction_id"], unique=True, if_not_exists=True)


def downgrade() -> None:
    raise NotImplementedError("Revertir el esquema inicial borraría los pagos. Restaura un respaldo.")
