import base64
import os
import secrets

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from app.config import Settings
from app.cuentas import abrir_sesion
from app.main import create_app

SECRETO = "whsec_" + base64.b64encode(os.urandom(24)).decode()
SESION = "sesion-de-prueba"


@pytest.fixture
def url_db(tmp_path):
    """SQLite por defecto. Con TEST_DATABASE_URL, cada test usa su propio esquema de Postgres."""
    base = os.environ.get("TEST_DATABASE_URL")
    if not base:
        yield f"sqlite:///{tmp_path}/test.db"
        return
    esquema = f"test_{secrets.token_hex(6)}"
    url = make_url(base).set(drivername="postgresql+psycopg")
    admin = create_engine(url, isolation_level="AUTOCOMMIT")
    with admin.connect() as con:
        con.execute(text(f"CREATE SCHEMA {esquema}"))
    propia = url.update_query_dict({"options": f"-csearch_path={esquema}", "application_name": esquema})
    yield propia.render_as_string(hide_password=False)
    with admin.connect() as con:
        # Las apps del test dejan conexiones abiertas en su pool y bloquearían el DROP
        con.execute(text("SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE application_name = :e"),
                    {"e": esquema})
        con.execute(text(f"DROP SCHEMA {esquema} CASCADE"))
    admin.dispose()


@pytest.fixture
def cfg(tmp_path, url_db):
    return Settings(
        _env_file=None,
        pey_mode="mock",
        pey_webhook_secret=SECRETO,
        database_url=url_db,
        fernet_key=Fernet.generate_key().decode(),
        permitir_simulador=True,  # las pruebas también corren en Postgres
        negocio_token="clave-del-taller",
        negocio_rfc="EKU9003173C9",  # el emisor de las facturas de prueba
        codigo_jurado="JURADO2026",
        frontend_dist=tmp_path / "no-hay-frontend",
    )


@pytest.fixture
def app(cfg):
    app = create_app(cfg)
    with app.state.estado.Sesion() as db:
        abrir_sesion(db, cfg, None, SESION)  # el negocio principal ya entró
    return app


@pytest.fixture
def client(app):
    with TestClient(app) as c:
        yield c
