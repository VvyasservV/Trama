import base64
import os

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app

SECRETO = "whsec_" + base64.b64encode(os.urandom(24)).decode()


@pytest.fixture
def cfg(tmp_path):
    return Settings(
        _env_file=None,
        pey_mode="mock",
        pey_webhook_secret=SECRETO,
        database_url=f"sqlite:///{tmp_path}/test.db",
        fernet_key=Fernet.generate_key().decode(),
        negocio_token="clave-del-taller",
        codigo_jurado="JURADO2026",
        frontend_dist=tmp_path / "no-hay-frontend",
    )


@pytest.fixture
def app(cfg):
    return create_app(cfg)


@pytest.fixture
def client(app):
    with TestClient(app) as c:
        yield c
