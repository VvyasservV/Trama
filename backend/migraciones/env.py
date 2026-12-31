"""Entorno de Alembic. La app pasa su propia conexión; desde la terminal se usa DATABASE_URL."""
from alembic import context

from app.config import get_settings
from app.db import Base, UTCDateTime, conectar


def render_item(tipo, objeto, autogen):
    """Las migraciones no deben depender de los tipos de la app."""
    return "sa.DateTime(timezone=True)" if tipo == "type" and isinstance(objeto, UTCDateTime) else False


def correr(conexion) -> None:
    context.configure(connection=conexion, target_metadata=Base.metadata, render_item=render_item,
                      render_as_batch=True)
    with context.begin_transaction():
        context.run_migrations()


conexion = context.config.attributes.get("connection")
if conexion is not None:
    correr(conexion)
else:
    with conectar(get_settings().database_url).begin() as con:
        correr(con)
