"""Cabeceras, tamaño de las peticiones y registros sin enlaces de pago."""
import asyncio
import logging

import httpx
import pytest
from fastapi.testclient import TestClient

from app.main import create_app

from .test_trama import NEG, nuevo_pedido


@pytest.mark.parametrize("ruta", ["/", "/api/config", "/api/p/no-existe"])
def test_cabeceras_de_seguridad(cfg, tmp_path, ruta):
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "index.html").write_text("<!doctype html>")
    with TestClient(create_app(cfg.model_copy(update={"frontend_dist": dist}))) as c:
        h = c.get(ruta).headers
    assert "frame-ancestors 'self'" in h["content-security-policy"]
    assert h["x-content-type-options"] == "nosniff" and h["referrer-policy"] == "no-referrer"
    assert "strict-transport-security" not in h


def test_cabeceras_hsts_solo_en_live(cfg):
    with TestClient(create_app(cfg.model_copy(update={"pey_mode": "live", "pey_api_key": "k"}))) as c:
        assert "max-age" in c.get("/api/salud").headers["strict-transport-security"]


def test_limite_de_tamano(client):
    r = client.post("/api/webhooks/pey", content=b"x" * 100_000)
    assert r.status_code == 413 and "nosniff" in r.headers["x-content-type-options"]
    assert client.post("/api/webhooks/pey", content=b"x" * 60_000).status_code == 401
    p = nuevo_pedido(client)
    ruta = f"/api/negocio/pedidos/{p['id']}/factura"
    # Una factura puede pesar más que el resto, pero también tiene tope
    assert client.post(ruta, files={"archivo": ("f.xml", b"x" * 200_000)}, headers=NEG).status_code == 400
    assert client.post(ruta, files={"archivo": ("f.xml", b"x" * 1_700_000)}, headers=NEG).status_code == 413


def test_limite_de_tamano_sin_content_length(app):
    enviados = []

    async def por_partes():
        for _ in range(1000):
            enviados.append(1)
            yield b"x" * 10_000

    async def correr():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://prueba") as c:
            return await c.post("/api/webhooks/pey", content=por_partes())
    assert asyncio.run(correr()).status_code == 413
    assert len(enviados) < 20  # deja de leer al pasarse


def test_uvicorn_no_registra_los_accesos_por_su_cuenta(app):
    """Su registro trae la ruta con el token. Lo reemplaza app/registro.py, que lo tapa."""
    log = logging.getLogger("uvicorn.access")
    # pytest agrega los suyos para capturar
    propios = [h for h in log.handlers if not type(h).__module__.startswith("_pytest")]
    assert (propios, log.propagate) == ([], False)
