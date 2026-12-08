"""El cliente real arma las peticiones como pide la API de pey."""
import json
from decimal import Decimal

import httpx
import pytest

from app.pey import PeyError, PeyHttp


def cliente_con(respuesta, capturadas):
    def manejar(req: httpx.Request):
        capturadas.append(req)
        return respuesta(req)
    c = PeyHttp("sk_prueba", "https://api.pey.mx", bank_account_id="01JTEST")
    c._http = httpx.AsyncClient(base_url="https://api.pey.mx", transport=httpx.MockTransport(manejar),
                                headers=c._http.headers)
    return c


@pytest.mark.anyio
async def test_crear_qr_arma_el_cuerpo_correcto():
    reqs = []
    c = cliente_con(lambda r: httpx.Response(201, json={"id": "abc123", "qrString": "{}", "qrImage": None}), reqs)
    r = await c.crear_qr(Decimal("5.00"), "Revision de CFDI con un concepto demasiado largo", "42", 100, {"loteId": "x"})
    assert r["id"] == "abc123"
    req = reqs[0]
    assert req.method == "POST" and req.url.path == "/codi/qr"
    assert req.headers["authorization"] == "Bearer sk_prueba"
    cuerpo = json.loads(req.content)
    assert cuerpo["amount"] == 5.0
    assert cuerpo["expiration"] == 360          # mínimo de pey
    assert len(cuerpo["concept"]) <= 40
    assert cuerpo["numRef"] == "42"
    assert cuerpo["bankAccountId"] == "01JTEST"
    assert cuerpo["generateImage"] is True


@pytest.mark.anyio
async def test_push_manda_telefono():
    reqs = []
    c = cliente_con(lambda r: httpx.Response(200, json={"transactionId": "T", "codiId": "1" * 20}), reqs)
    await c.crear_push(Decimal("1"), "5512345678", "x", "1", 600, {})
    cuerpo = json.loads(reqs[0].content)
    assert reqs[0].url.path == "/codi/pn" and cuerpo["phoneNumber"] == "5512345678"


@pytest.mark.anyio
async def test_error_de_pey_trae_tipo_y_request_id():
    c = cliente_con(lambda r: httpx.Response(
        400, json={"error": {"message": "bad", "type": "INVALID_AMOUNT", "requestId": "req-1"}}), [])
    with pytest.raises(PeyError) as e:
        await c.crear_qr(Decimal("0"), "x", "1", 600, {})
    assert e.value.tipo == "INVALID_AMOUNT" and e.value.request_id == "req-1"


@pytest.mark.anyio
async def test_transacciones_qr_acepta_lista_paginada():
    c = cliente_con(lambda r: httpx.Response(200, json={"items": [{"id": "t", "status": "PAID"}], "nextToken": None}), [])
    assert (await c.transacciones_qr("abc"))[0]["status"] == "PAID"


@pytest.fixture
def anyio_backend():
    return "asyncio"
