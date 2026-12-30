"""Lo que hace falta para operar: saber si la base responde, seguir una petición en los registros y recibir avisos."""
import asyncio
import json
import logging
import sys
from datetime import timedelta

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.exc import OperationalError

from app import avisos
from app.conciliar import conciliar
from app.db import CorridaConciliacion, PagoSinAsignar, ahora
from app.main import create_app, limpiar
from app.pey import PeyError
from app.registro import Formato, contexto

from .test_conciliar import MESA, NEG, nuevo_pedido, pedir_cobro
from .test_negocios import registrar

URL = "https://avisos.example/secreto"


# ---------------------------------------------------------------- listo

def test_listo_cuando_la_base_responde(client):
    assert client.get("/api/listo").json() == {"ok": True}


def test_listo_da_503_con_la_base_caida_y_salud_sigue_en_200(client, app, monkeypatch):
    def caida(*_, **__):
        raise OperationalError("SELECT 1", {}, Exception("no hay conexión con db.interna"))
    monkeypatch.setattr(app.state.estado.motor, "connect", caida)
    r = client.get("/api/listo")
    assert r.status_code == 503
    assert "interna" not in r.text
    assert client.get("/api/salud").status_code == 200


# ---------------------------------------------------------------- registros

@pytest.fixture
def registros():
    """Las líneas JSON tal como salen en producción."""
    lineas = []

    class Guardar(logging.Handler):
        def emit(self, record):
            lineas.append(json.loads(self.format(record)))
    h = Guardar()
    h.setFormatter(Formato(como_json=True))
    logging.getLogger().addHandler(h)
    yield lineas
    logging.getLogger().removeHandler(h)


def test_registro_de_cada_peticion_sin_el_token_del_enlace(client, registros):
    p = nuevo_pedido(client)
    r = client.get(f"/api/p/{p['token']}")
    [linea] = [x for x in registros if x.get("ruta") == "/api/p/***"]
    assert linea["request_id"] == r.headers["x-request-id"]
    assert (linea["metodo"], linea["estado"]) == ("GET", 200)
    assert linea["ms"] >= 0
    assert p["token"] not in json.dumps(registros)


def test_registro_dice_de_que_negocio_cobro_y_webhook_se_trata(client, registros):
    lupita = registrar(client)
    p = client.post("/api/negocio/pedidos", json=MESA, headers=lupita).json()
    cobro = pedir_cobro(client, p).json()["etapas"][0]["cobro"]
    [linea] = [x for x in registros if x.get("ruta", "").endswith("/cobro")]
    assert linea["cobro_id"] == cobro["id"]
    client.post(f"/api/simulador/pagar/{cobro['id']}")
    [linea] = [x for x in registros if x.get("ruta", "").startswith("/api/simulador")]
    assert linea["webhook_id"].startswith("msg_") and linea["cobro_id"] == cobro["id"]
    client.get("/api/negocio/pedidos", headers=lupita)
    negocio = client.get("/api/negocio/cuenta", headers=lupita).json()["webhook_ruta"].rsplit("/", 1)[1]
    assert [x for x in registros if x.get("ruta") == "/api/negocio/pedidos"][-1]["negocio_id"] == int(negocio)
    client.get("/api/negocio/pedidos", headers=NEG)
    assert registros[-1]["negocio_id"] == "principal"


def test_registro_no_mezcla_los_datos_de_dos_peticiones(client, registros):
    p = nuevo_pedido(client)
    pedir_cobro(client, p)
    client.get("/api/config")
    assert "cobro_id" not in registros[-1] and "negocio_id" not in registros[-1]


def test_registro_calla_las_revisiones_de_salud(client, registros):
    client.get("/api/salud")
    client.get("/api/listo")
    assert not [x for x in registros if x.get("ruta") in ("/api/salud", "/api/listo")]


def test_registro_tapa_datos_delicados_tambien_en_los_errores():
    clabe, token = "012345678901234567", "AbC_dEf-123456789012"
    try:
        raise ValueError(f"falló {clabe} en /api/p/{token}/estado con whsec_abcdef123456 y Bearer {token}")
    except ValueError:
        rec = logging.LogRecord("x", logging.ERROR, "", 0, "CLABE %s", (clabe,), sys.exc_info())
    for como_json in (True, False):
        salida = Formato(como_json=como_json).format(rec)
        assert "ValueError" in salida
        for secreto in (clabe, token, "abcdef123456"):
            assert secreto not in salida


def test_un_error_de_la_base_no_trae_los_parametros(app):
    with app.state.estado.Sesion() as db, pytest.raises(Exception) as e:
        db.execute(text("SELECT :t FROM no_existe"), {"t": "token-del-cliente"})
    assert "token-del-cliente" not in str(e.value)


def test_registro_de_una_peticion_que_falla(app, registros):
    @app.get("/api/falla")
    def falla():
        contexto(cobro_id=9)
        raise RuntimeError("algo salió mal")
    # La ruta comodín del frontend no existe en las pruebas, así que se puede agregar después
    with TestClient(app, raise_server_exceptions=False) as c:
        assert c.get("/api/falla").status_code == 500
    [linea] = [x for x in registros if x.get("ruta") == "/api/falla"]
    assert (linea["estado"], linea["cobro_id"], linea["nivel"]) == (500, 9, "ERROR")


# ---------------------------------------------------------------- conciliación y avisos

@pytest.fixture
def mandados(app, monkeypatch):
    app.state.estado.cfg.avisos_url = URL
    mensajes = []

    async def mandar(url, texto):
        assert url == URL
        mensajes.append(texto)
    monkeypatch.setattr(avisos, "mandar", mandar)
    return mensajes


def corridas(app):
    with app.state.estado.Sesion() as db:
        return list(db.scalars(select(CorridaConciliacion).order_by(CorridaConciliacion.id)))


def pey_caido(app, monkeypatch):
    async def caido(*_):
        raise PeyError("pey no respondió", "NETWORK")
    monkeypatch.setattr(app.state.estado.pey, "transacciones_desde", caido)


def envejecer(app, minutos):
    with app.state.estado.Sesion() as db:
        for c in db.scalars(select(CorridaConciliacion)):
            c.fin -= timedelta(minutes=minutos)
        db.commit()


def vuelta(app):
    asyncio.run(conciliar(app.state.estado))
    asyncio.run(avisos.revisar(app.state.estado))


def test_corrida_queda_guardada(app, monkeypatch):
    asyncio.run(conciliar(app.state.estado))
    pey_caido(app, monkeypatch)
    asyncio.run(conciliar(app.state.estado))
    assert [(c.negocio_id, c.ok) for c in corridas(app)] == [(None, True), (None, False)]


def test_avisa_una_sola_vez_si_lleva_15_minutos_sin_conciliar(app, monkeypatch, mandados):
    pey_caido(app, monkeypatch)
    vuelta(app)
    assert mandados == []  # una falla suelta no molesta a nadie
    envejecer(app, 16)
    vuelta(app)
    vuelta(app)
    assert len(mandados) == 1 and "negocio principal" in mandados[0]


def test_vuelve_a_avisar_si_se_recupera_y_falla_otra_vez(app, monkeypatch, mandados):
    bien = app.state.estado.pey.transacciones_desde
    for _ in range(2):
        pey_caido(app, monkeypatch)
        vuelta(app)
        envejecer(app, 16)
        vuelta(app)
        monkeypatch.setattr(app.state.estado.pey, "transacciones_desde", bien)
        vuelta(app)
    assert len(mandados) == 2


def test_dormir_no_cuenta_como_falla(app, monkeypatch, mandados):
    """El plan gratis duerme la app: al despertar, la última corrida es vieja pero nada falló."""
    vuelta(app)
    envejecer(app, 600)
    pey_caido(app, monkeypatch)
    vuelta(app)
    assert mandados == []


def apartar(app, tx="tx_1"):
    with app.state.estado.Sesion() as db:
        db.add(PagoSinAsignar(transaction_id=tx, monto=150, moneda="MXN", pagado=ahora(), concepto="Ana Ruiz"))
        db.commit()


def test_avisa_de_un_pago_sin_pedido_sin_mandar_sus_datos(app, mandados):
    apartar(app)
    vuelta(app)
    vuelta(app)
    assert len(mandados) == 1
    assert "sin pedido" in mandados[0]
    assert "150" not in mandados[0] and "Ana" not in mandados[0]


def test_si_el_aviso_no_sale_lo_intenta_en_la_siguiente_vuelta(app, monkeypatch, mandados, caplog):
    apartar(app)
    bien = avisos.mandar

    async def falla(*_):
        raise httpx.ConnectError(f"no se pudo abrir {URL}")
    monkeypatch.setattr(avisos, "mandar", falla)
    vuelta(app)
    assert "secreto" not in caplog.text  # con esa URL cualquiera podría mandar avisos
    monkeypatch.setattr(avisos, "mandar", bien)
    vuelta(app)
    assert len(mandados) == 1


def test_sin_url_el_aviso_queda_en_el_registro(app, caplog):
    apartar(app)
    vuelta(app)
    vuelta(app)
    assert caplog.text.count("sin pedido.") == 1


def test_mandar_sirve_para_slack_y_discord(monkeypatch):
    pedidas = []
    real = httpx.AsyncClient
    monkeypatch.setattr(avisos.httpx, "AsyncClient", lambda **kw: real(
        transport=httpx.MockTransport(lambda r: pedidas.append(r) or httpx.Response(200)), **kw))
    asyncio.run(avisos.mandar(URL, "Hola"))
    assert json.loads(pedidas[0].content) == {"text": "Hola", "content": "Hola"}


def test_las_corridas_viejas_se_borran(app):
    asyncio.run(conciliar(app.state.estado))
    envejecer(app, 60 * 24 * 31)
    asyncio.run(conciliar(app.state.estado))
    limpiar(app.state.estado)
    assert len(corridas(app)) == 1


# ---------------------------------------------------------------- archivos y contacto

@pytest.fixture
def con_frontend(cfg, tmp_path):
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<html>")
    (dist / "assets" / "index-abc123.js").write_text("1")
    cfg.frontend_dist = dist
    with TestClient(create_app(cfg)) as c:
        yield c


def test_los_archivos_con_huella_se_guardan_un_ano_y_el_index_no(con_frontend):
    assert con_frontend.get("/assets/index-abc123.js").headers["cache-control"] == "public, max-age=31536000, immutable"
    for ruta in ("/", "/index.html", "/cualquier-cosa"):
        assert con_frontend.get(ruta).headers["cache-control"] == "no-cache"


def test_un_archivo_de_una_version_anterior_da_404_y_no_la_portada(con_frontend):
    assert con_frontend.get("/assets/index-viejo.js").status_code == 404


def test_el_contacto_de_privacidad_sale_de_la_configuracion(client, app):
    assert client.get("/api/config").json()["contacto_privacidad"] == ""
    app.state.estado.cfg.contacto_privacidad = "datos@example.com"
    assert client.get("/api/config").json()["contacto_privacidad"] == "datos@example.com"
