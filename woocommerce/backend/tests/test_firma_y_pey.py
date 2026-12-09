"""Firma de webhooks y armado de peticiones a pey."""
import base64
import json
import os
import time
from decimal import Decimal

import pytest

from trama_wc.firma import FirmaInvalida, firmar, verificar
from trama_wc.pey import Pey, PeyError

from .conftest import SECRETO_WH


def _headers(cuerpo, ts=None, msg="msg_1", secreto=SECRETO_WH):
    ts = int(time.time()) if ts is None else ts
    return {"webhook-id": msg, "webhook-timestamp": str(ts), "webhook-signature": firmar(secreto, msg, ts, cuerpo)}


def test_firma_valida():
    cuerpo = b'{"type":"codi.qr.payment_received"}'
    assert verificar(SECRETO_WH, cuerpo, _headers(cuerpo))["type"] == "codi.qr.payment_received"


def test_firma_compatible_con_standardwebhooks():
    sw = pytest.importorskip("standardwebhooks.webhooks")
    cuerpo = b'{"a":1}'
    from datetime import datetime, timezone
    momento = datetime.now(timezone.utc)
    h = {"webhook-id": "m", "webhook-timestamp": str(int(momento.timestamp())),
         "webhook-signature": sw.Webhook(SECRETO_WH).sign("m", momento, cuerpo.decode())}
    assert verificar(SECRETO_WH, cuerpo, h) == {"a": 1}


@pytest.mark.parametrize("cambio", ["cuerpo", "viejo", "secreto", "sin_headers"])
def test_firma_invalida(cambio):
    cuerpo = b'{"a":1}'
    h = _headers(cuerpo)
    if cambio == "cuerpo":
        cuerpo = b'{"a":2}'
    elif cambio == "viejo":
        h = _headers(cuerpo, ts=int(time.time()) - 3600)
    elif cambio == "secreto":
        h = _headers(cuerpo, secreto="whsec_" + base64.b64encode(os.urandom(24)).decode())
    else:
        h = {}
    with pytest.raises(FirmaInvalida):
        verificar(SECRETO_WH, cuerpo, h)


def test_pey_arma_el_qr_como_pide_la_api():
    reqs = []

    def transporte(metodo, url, headers, cuerpo):
        reqs.append((metodo, url, headers, json.loads(cuerpo)))
        return 201, b'{"id":"abc","qrString":"{}"}'

    r = Pey("sk_prueba", bank_account_id="01JB", transporte=transporte).crear_qr(
        Decimal("5.00"), "Un concepto que sobrepasa por mucho los cuarenta caracteres", "42", 60, {"etapa": 1})
    assert r["id"] == "abc"
    metodo, url, headers, cuerpo = reqs[0]
    assert (metodo, url) == ("POST", "https://api.pey.mx/codi/qr")
    assert headers["Authorization"] == "Bearer sk_prueba"
    assert cuerpo["expiration"] == 360 and len(cuerpo["concept"]) == 40
    assert cuerpo["bankAccountId"] == "01JB" and cuerpo["generateImage"] is True
    assert cuerpo["metadata"] == {"etapa": "1"}


def test_pey_traduce_errores():
    def transporte(*_):
        return 400, b'{"error":{"type":"INVALID_STATE","message":"API key does not have CoDi enabled","requestId":"r1"}}'
    with pytest.raises(PeyError) as exc:
        Pey("sk", transporte=transporte).transaccion("tx")
    assert exc.value.tipo == "INVALID_STATE" and exc.value.request_id == "r1" and exc.value.status == 400


def test_lista_de_transacciones_con_paginacion():
    def transporte(*_):
        return 200, b'{"items":[{"id":"t1"}],"nextToken":null}'
    assert Pey("sk", transporte=transporte).transacciones_qr("idc") == [{"id": "t1"}]
