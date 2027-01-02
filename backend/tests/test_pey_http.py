"""El cliente real arma las peticiones como pide la API de pey."""
import json
from datetime import datetime, timezone
from decimal import Decimal

import httpx
import pytest

from app.pagos import separar_pagadas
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


def paginado(paginas):
    """Responde cada página según el nextToken que recibe."""
    def responder(req):
        n = int(req.url.params.get("nextToken", 0))
        return httpx.Response(200, json={"items": paginas[n], "nextToken": str(n + 1) if n + 1 < len(paginas) else None})
    return responder


@pytest.mark.anyio
async def test_conciliar_lee_todas_las_paginas_de_un_qr():
    c = cliente_con(paginado([[{"id": "a"}], [{"id": "b"}], [{"id": "c"}]]), [])
    assert [t["id"] for t in await c.transacciones_qr("abc")] == ["a", "b", "c"]


@pytest.mark.anyio
async def test_conciliar_deja_de_leer_al_pasar_la_fecha():
    reqs = []
    c = cliente_con(paginado([[{"id": "a", "dateCreated": 300}], [{"id": "b", "dateCreated": 200},
                               {"id": "c", "dateCreated": 50}], [{"id": "d", "dateCreated": 10}]]), reqs)
    txs = await c.transacciones_desde(datetime.fromtimestamp(100, tz=timezone.utc))
    assert [t["id"] for t in txs] == ["a", "b"]
    assert len(reqs) == 2 and reqs[0].url.path == "/transaction/api-key"


@pytest.mark.anyio
async def test_caido_reintenta_las_consultas_pero_no_la_creacion_de_cobros(monkeypatch):
    monkeypatch.setattr("app.pey.ESPERA_REINTENTO_SEG", 0)

    def sin_red(req):
        raise httpx.ConnectError("sin red")
    for llamada, intentos in ((lambda c: c.transaccion("t"), 3), (lambda c: c.crear_qr(Decimal(1), "x", "1", 600, {}), 1)):
        reqs = []
        c = cliente_con(sin_red, reqs)
        with pytest.raises(PeyError) as e:
            await llamada(c)
        assert e.value.tipo == "NETWORK" and len(reqs) == intentos


@pytest.mark.anyio
async def test_caido_no_repite_una_consulta_que_agoto_el_tiempo():
    def lento(req):
        raise httpx.ReadTimeout("tardó")
    reqs = []
    with pytest.raises(PeyError):
        await cliente_con(lento, reqs).transaccion("t")
    assert len(reqs) == 1


@pytest.mark.anyio
@pytest.mark.parametrize("raro", [{"id": "b"}, {"id": "b", "dateCreated": "ayer"}, {"id": "b", "dateCreated": True},
                                  {"id": "b", "dateCreated": False}, None])
async def test_un_registro_sin_fecha_valida_no_corta_la_busqueda(raro):
    """Antes contaba como antiguo: se perdía ese registro y todas las páginas siguientes."""
    paginas = [[{"id": "c", "dateCreated": 300}, raro],
               [{"id": "a", "dateCreated": 200}, {"id": "vieja", "dateCreated": 50}],
               [{"id": "no se pide", "dateCreated": 40}]]
    c = cliente_con(paginado(paginas), [])
    txs = await c.transacciones_desde(datetime.fromtimestamp(100, tz=timezone.utc))
    assert txs == [paginas[0][0], raro, paginas[1][0]]


@pytest.mark.anyio
@pytest.mark.parametrize("cuerpo", ["<html>mantenimiento</html>", "", "[]", "null", '"ok"'])
async def test_una_respuesta_que_no_se_entiende_es_un_error_y_no_una_lista_vacia(cuerpo):
    c = cliente_con(lambda r: httpx.Response(200, text=cuerpo), [])
    for consulta in (c.transaccion("t"), c.transacciones_qr("abc")):
        with pytest.raises(PeyError):
            await consulta


SIN_LISTA = [{}, *({"items": x} for x in (None, False, 0, "", {}, "x", {"id": "a"}, 3))]
PAGO = {"status": "PAID", "payableType": "API_CODI_QR", "dateCreated": 200}


@pytest.mark.anyio
@pytest.mark.parametrize("cuerpo", SIN_LISTA)
async def test_una_pagina_sin_lista_no_cuenta_como_sin_pagos(cuerpo):
    c = cliente_con(lambda r: httpx.Response(200, json={**cuerpo, "nextToken": None}), [])
    desde = datetime.fromtimestamp(100, tz=timezone.utc)
    for txs in (await c.transacciones_qr("abc"), await c.transacciones_desde(desde)):
        assert separar_pagadas(txs) == ([], 1)


@pytest.mark.anyio
async def test_una_lista_vacia_si_significa_sin_pagos():
    c = cliente_con(lambda r: httpx.Response(200, json={"items": [], "nextToken": None}), [])
    assert await c.transacciones_qr("abc") == []


@pytest.mark.anyio
@pytest.mark.parametrize("danada", [None, "x", {}])
async def test_una_pagina_danada_no_oculta_los_pagos_de_las_demas(danada):
    c = cliente_con(paginado([[{**PAGO, "id": "a"}], danada, [{**PAGO, "id": "c"}]]), [])
    desde = datetime.fromtimestamp(100, tz=timezone.utc)
    for txs in (await c.transacciones_qr("abc"), await c.transacciones_desde(desde)):
        pagadas, ilegibles = separar_pagadas(txs)
        assert ([t["id"] for t in pagadas], ilegibles) == (["a", "c"], 1)


@pytest.mark.anyio
@pytest.mark.parametrize("token", [False, 0, 7, ["x"], {"a": 1}])
async def test_si_no_se_sabe_si_hay_mas_paginas_no_se_da_por_completa(token):
    c = cliente_con(lambda r: httpx.Response(200, json={"items": [{**PAGO, "id": "a"}], "nextToken": token}), [])
    pagadas, ilegibles = separar_pagadas(await c.transacciones_qr("abc"))
    assert ([t["id"] for t in pagadas], ilegibles) == (["a"], 1)


@pytest.mark.anyio
async def test_si_hay_mas_paginas_que_el_limite_no_se_da_por_completa(monkeypatch):
    monkeypatch.setattr("app.pey.MAX_PAGINAS", 2)
    c = cliente_con(paginado([[{**PAGO, "id": "a"}], [{**PAGO, "id": "b"}], [{**PAGO, "id": "c"}]]), [])
    pagadas, ilegibles = separar_pagadas(await c.transacciones_qr("abc"))
    assert ([t["id"] for t in pagadas], ilegibles) == (["a", "b"], 1)
