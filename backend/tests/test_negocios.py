"""Negocios registrados: cada uno ve solo sus pedidos y recibe su propio webhook."""
import base64
import json
import os
from datetime import datetime, timezone

from fastapi.testclient import TestClient
from standardwebhooks.webhooks import Webhook

from app.db import Cobro, Negocio
from app.main import create_app
from app.pey import PeyHttp

from .conftest import SECRETO
from .test_trama import MESA, NEG, cobrar, nuevo_pedido

DATOS = {"nombre": "Floristería Lupita", "giro": "Eventos", "correo": "Lupita@Ejemplo.mx",
         "clave": "flores-2026", "pey_api_key": ""}


def registrar(client, **cambios):
    r = client.post("/api/negocios/registro", json={**DATOS, **cambios})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def test_registro_y_entrar(client):
    auth = registrar(client)
    cuenta = client.get("/api/negocio/cuenta", headers=auth).json()
    assert cuenta["nombre"] == "Floristería Lupita" and not cuenta["principal"]
    assert cuenta["webhook_ruta"].startswith("/api/webhooks/pey/") and not cuenta["webhook_listo"]
    # El correo no distingue mayúsculas
    r = client.post("/api/negocios/entrar", json={"correo": "lupita@ejemplo.mx", "clave": "flores-2026"})
    assert r.status_code == 200 and r.json()["nombre"] == "Floristería Lupita"
    r = client.post("/api/negocios/entrar", json={"correo": "lupita@ejemplo.mx", "clave": "otra-cosa"})
    assert r.status_code == 400


def test_registro_valida_datos(client):
    assert client.post("/api/negocios/registro", json={**DATOS, "clave": "corta"}).status_code == 400
    assert client.post("/api/negocios/registro", json={**DATOS, "correo": "sin-arroba"}).status_code == 400
    registrar(client)
    assert client.post("/api/negocios/registro", json=DATOS).status_code == 400  # correo repetido


def test_sesion_falsa_no_entra(client):
    assert client.get("/api/negocio/pedidos", headers={"Authorization": "Bearer inventado"}).status_code == 401
    assert client.get("/api/negocio/pedidos").status_code == 401


def test_cada_negocio_ve_solo_lo_suyo(client):
    lupita = registrar(client)
    otro = registrar(client, nombre="Carpintería Ruiz", correo="ruiz@ejemplo.mx")
    del_taller = nuevo_pedido(client)
    de_lupita = client.post("/api/negocio/pedidos", json=MESA, headers=lupita).json()

    def ids(auth):
        return {p["id"] for p in client.get("/api/negocio/pedidos", headers=auth).json()}

    assert ids(lupita) == {de_lupita["id"]}
    assert ids(NEG) == {del_taller["id"]}
    assert ids(otro) == set()
    assert client.get(f"/api/negocio/pedidos/{del_taller['id']}", headers=lupita).status_code == 404
    assert client.post(f"/api/negocio/pedidos/{de_lupita['id']}/cancelar", headers=otro).status_code == 404
    # El cliente ve el nombre del negocio dueño del pedido
    assert client.get(f"/api/p/{de_lupita['token']}").json()["negocio"] == "Floristería Lupita"
    assert client.get("/api/negocio/metricas", headers=otro).json()["pedidos"] == 0
    assert client.get("/api/negocio/exportar.xlsx", headers=lupita).status_code == 200


def test_webhook_por_negocio(client, app):
    lupita = registrar(client)
    cuenta = client.get("/api/negocio/cuenta", headers=lupita).json()
    secreto = "whsec_" + base64.b64encode(os.urandom(24)).decode()
    assert client.post("/api/negocio/cuenta/webhook", json={"secreto": "basura"}, headers=lupita).status_code == 400
    assert client.post("/api/negocio/cuenta/webhook", json={"secreto": secreto}, headers=lupita).status_code == 200
    assert client.get("/api/negocio/cuenta", headers=lupita).json()["webhook_listo"]

    p = client.post("/api/negocio/pedidos", json=MESA, headers=lupita).json()
    cobro = cobrar(client, p["token"], 1)
    with app.state.estado.Sesion() as db:
        evento = app.state.estado.pey.simular_pago(db.get(Cobro, cobro["id"]).pey_id)
    cuerpo, cuando = json.dumps(evento), datetime.now(timezone.utc)
    base = {"webhook-id": "msg_lupita", "webhook-timestamp": str(int(cuando.timestamp())),
            "content-type": "application/json"}
    # Firmado con el secreto del taller principal: no pasa en la ruta de Lupita
    malo = {**base, "webhook-signature": Webhook(SECRETO).sign("msg_lupita", cuando, cuerpo)}
    assert client.post(cuenta["webhook_ruta"], content=cuerpo, headers=malo).status_code == 401
    bueno = {**base, "webhook-signature": Webhook(secreto).sign("msg_lupita", cuando, cuerpo)}
    r = client.post(cuenta["webhook_ruta"], content=cuerpo, headers=bueno)
    assert r.status_code == 200, r.text
    assert client.get(f"/api/negocio/pedidos/{p['id']}", headers=lupita).json()["etapas"][0]["estado"] == "pagada"
    assert len(client.get("/api/negocio/pagos", headers=lupita).json()) == 1
    assert client.get("/api/negocio/pagos", headers=NEG).json() == []



def test_webhook_de_un_negocio_no_toca_cobros_de_otro(client, app):
    lupita = registrar(client)
    cuenta = client.get("/api/negocio/cuenta", headers=lupita).json()
    secreto = "whsec_" + base64.b64encode(os.urandom(24)).decode()
    client.post("/api/negocio/cuenta/webhook", json={"secreto": secreto}, headers=lupita)
    # Cobro del taller principal, pero el aviso llega firmado por Lupita a su ruta
    p = client.post("/api/negocio/pedidos", json=MESA, headers=NEG).json()
    cobro = cobrar(client, p["token"], 1)
    with app.state.estado.Sesion() as db:
        evento = app.state.estado.pey.simular_pago(db.get(Cobro, cobro["id"]).pey_id)
    cuerpo, cuando = json.dumps(evento), datetime.now(timezone.utc)
    headers = {"webhook-id": "msg_cruzado", "webhook-timestamp": str(int(cuando.timestamp())),
               "content-type": "application/json",
               "webhook-signature": Webhook(secreto).sign("msg_cruzado", cuando, cuerpo)}
    r = client.post(cuenta["webhook_ruta"], content=cuerpo, headers=headers)
    assert r.json()["resultado"] == "cobro de otro negocio"
    assert client.get(f"/api/negocio/pedidos/{p['id']}", headers=NEG).json()["etapas"][0]["estado"] != "pagada"


def test_webhook_de_negocio_sin_secreto(client):
    registrar(client)
    assert client.post("/api/webhooks/pey/1", content="{}").status_code == 404


def en_vivo(cfg, tmp_path):
    return create_app(cfg.model_copy(update={"pey_mode": "live", "pey_api_key": "k_principal",
                                             "database_url": f"sqlite:///{tmp_path}/vivo.db"}))


def test_live_guarda_la_llave_cifrada(cfg, tmp_path):
    vivo = en_vivo(cfg, tmp_path)
    with TestClient(vivo) as c:
        assert c.post("/api/negocios/registro", json={**DATOS, "pey_api_key": "k_live_de_lupita"}).status_code == 200
        estado = vivo.state.estado
        with estado.Sesion() as db:
            n = db.query(Negocio).one()
            assert "k_live_de_lupita" not in n.pey_api_key_cifrada
            assert estado.cifrador.descifrar_texto(n.pey_api_key_cifrada) == "k_live_de_lupita"
            assert isinstance(estado.pey_de(n), PeyHttp) and estado.pey_de(n) is not estado.pey


def test_live_sin_llave_prepara_pedidos_pero_no_cobra(cfg, tmp_path):
    """El negocio nuevo puede conocer Trama antes de tramitar su llave. Nunca se cobra con la del taller."""
    vivo = en_vivo(cfg, tmp_path)
    with TestClient(vivo) as c:
        lupita = registrar(c)
        assert not c.get("/api/negocio/cuenta", headers=lupita).json()["llave_lista"]
        p = c.post("/api/negocio/pedidos", json=MESA, headers=lupita).json()
        assert p["puede_cobrar"] is False
        assert c.get(f"/api/p/{p['token']}").json()["puede_cobrar"] is False
        r = c.post(f"/api/p/{p['token']}/etapas/1/cobro", json={"metodo": "qr"})
        assert r.status_code == 400 and "llave" in r.json()["detail"]
        with vivo.state.estado.Sesion() as db:
            assert db.query(Cobro).count() == 0
        c.put("/api/negocio/cuenta/llave", json={"clave_actual": DATOS["clave"], "pey_api_key": "k_lupita"}, headers=lupita)
        assert c.get(f"/api/p/{p['token']}").json()["puede_cobrar"] is True


def test_el_taller_siempre_puede_cobrar(client):
    assert client.get(f"/api/p/{nuevo_pedido(client)['token']}").json()["puede_cobrar"] is True
