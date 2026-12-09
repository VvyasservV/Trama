"""Las Lambdas responden bien a eventos de API Gateway (payload 2.0)."""
import json
import time

from trama_wc import handlers
from trama_wc.firma import firmar

from .conftest import SECRETO_WH


def _evento(ruta, cuerpo=None, token=None, params=None, headers=None):
    h = dict(headers or {})
    if token:
        h["authorization"] = f"Bearer {token}"
    return {"routeKey": ruta, "headers": h, "pathParameters": params or {},
            "body": json.dumps(cuerpo) if isinstance(cuerpo, dict) else cuerpo, "isBase64Encoded": False}


def test_api_de_punta_a_punta(servicio, pey, monkeypatch):
    monkeypatch.setattr(handlers, "_servicio", servicio)
    r = handlers.api(_evento("POST /v1/tiendas", {"nombre": "Tienda", "pey_api_key": "sk_x",
                                                   "webhook_secret": SECRETO_WH}))
    assert r["statusCode"] == 201
    reg = json.loads(r["body"])
    assert reg["webhook_url"].endswith(f"/v1/webhooks/{reg['tienda_id']}")
    tok = reg["token"]

    assert handlers.api(_evento("GET /v1/tienda"))["statusCode"] == 401
    r = handlers.api(_evento("POST /v1/pedidos", {"ref": "55", "total": "1000",
                                                  "etapas": [{"nombre": "Anticipo", "monto": "300"},
                                                             {"nombre": "Resto", "monto": "700"}]}, tok))
    assert r["statusCode"] == 201
    r = handlers.api(_evento("POST /v1/pedidos/{ref}/cobros", {"metodo": "qr"}, tok, {"ref": "55"}))
    cobro = json.loads(r["body"])
    assert r["statusCode"] == 201 and cobro["monto"] == "300.00"

    evento = pey.pagar(servicio.d.cobro(cobro["id"])["pey_id"])
    cuerpo = json.dumps(evento).encode()
    ts = int(time.time())
    h = {"webhook-id": "msg_h", "webhook-timestamp": str(ts), "webhook-signature": firmar(SECRETO_WH, "msg_h", ts, cuerpo)}
    r = handlers.webhook({"pathParameters": {"tienda": reg["tienda_id"]}, "headers": h, "body": cuerpo.decode()})
    assert r["statusCode"] == 200 and json.loads(r["body"])["resultado"] == "pagado"

    h["webhook-signature"] = "v1,AAAA"
    r = handlers.webhook({"pathParameters": {"tienda": reg["tienda_id"]}, "headers": h, "body": cuerpo.decode()})
    assert r["statusCode"] == 401

    r = handlers.api(_evento("GET /v1/pedidos/{ref}", None, tok, {"ref": "55"}))
    p = json.loads(r["body"])
    assert p["etapas"][0]["estado"] == "pagada" and p["pagado"] == "300.00"


def test_cuerpo_invalido_da_400(servicio, monkeypatch):
    monkeypatch.setattr(handlers, "_servicio", servicio)
    assert handlers.api(_evento("POST /v1/tiendas", "no es json"))["statusCode"] == 400


def test_alta_de_tiendas_con_codigo_de_registro(servicio, monkeypatch):
    monkeypatch.setattr(handlers, "_servicio", servicio)
    monkeypatch.setenv("CODIGO_REGISTRO", "solo-yo")
    alta = {"nombre": "Tienda", "pey_api_key": "sk_x"}
    assert handlers.api(_evento("POST /v1/tiendas", alta))["statusCode"] == 403
    assert handlers.api(_evento("POST /v1/tiendas", alta, headers={"X-Trama-Registro": "otro"}))["statusCode"] == 403
    assert handlers.api(_evento("POST /v1/tiendas", alta, headers={"X-Trama-Registro": "solo-yo"}))["statusCode"] == 201
