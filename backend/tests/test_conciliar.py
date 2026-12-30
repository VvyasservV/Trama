"""Ningún pago se pierde: pey caído, respuestas que no llegan, webhooks perdidos y cobros reemplazados."""
import asyncio
from datetime import timedelta
from decimal import Decimal

import httpx
import pytest
from sqlalchemy import select

from app import pagos
from app.conciliar import conciliar
from app.db import Cobro, PagoSinAsignar, ahora
from app.pey import PeyError, PeyHttp

from .test_carreras import TELEFONO, a_la_vez, aviso, cuentas, pago_en_pey, pedido_de, pey_lento, vencer
from .test_negocios import registrar
from .test_trama import MESA, NEG, cobrar, nuevo_pedido, webhook

OTRO_TELEFONO = "5587654321"


def correr_conciliacion(app):
    return asyncio.run(conciliar(app.state.estado))


def pedir_cobro(client, pedido, **cuerpo):
    return client.post(f"/api/p/{pedido['token']}/etapas/1/cobro", json=cuerpo)


def etapa1(client, pedido):
    return client.get(f"/api/p/{pedido['token']}").json()["etapas"][0]


def estados(app):
    with app.state.estado.Sesion() as db:
        return list(db.scalars(select(Cobro.estado).order_by(Cobro.id)))


def sin_asignar(client, headers=NEG):
    return client.get("/api/negocio/pagos-sin-asignar", headers=headers).json()


def perder_respuesta(app, metodo):
    """pey crea el cobro, pero la respuesta no llega."""
    pey = app.state.estado.pey
    original = getattr(pey, metodo)

    async def crear(*args):
        await original(*args)
        setattr(pey, metodo, original)  # solo falla la primera vez
        raise PeyError("pey no respondió", "NETWORK")
    setattr(pey, metodo, crear)


# ---------------------------------------------------------------- respuesta perdida al crear

def test_huerfano_push_sin_respuesta_se_registra_al_llegar_el_webhook(client, app):
    p = nuevo_pedido(client)
    perder_respuesta(app, "crear_push")
    r = pedir_cobro(client, p, metodo="push", telefono=TELEFONO)
    assert r.status_code == 400 and "Si te llegó la solicitud" in r.json()["detail"]
    [pey_id] = app.state.estado.pey.cobros
    assert webhook(client, app.state.estado.pey.simular_pago(pey_id), "m1").json()["resultado"] == "pagado"
    assert etapa1(client, p)["estado"] == "pagada"
    assert cuentas(client, p)[:3] == (3600, 0, 3600)


@pytest.mark.parametrize("metodo", ["qr", "push"])
def test_huerfano_sin_respuesta_ni_webhook_lo_encuentra_conciliar(client, app, metodo):
    p = nuevo_pedido(client)
    perder_respuesta(app, f"crear_{metodo}")
    assert pedir_cobro(client, p, metodo=metodo, telefono=TELEFONO).status_code == 400
    [pey_id] = app.state.estado.pey.cobros
    app.state.estado.pey.simular_pago(pey_id)
    correr_conciliacion(app)
    assert etapa1(client, p)["estado"] == "pagada"


def test_huerfano_se_puede_reintentar_y_si_paga_los_dos_se_aparta_uno(client, app):
    p = nuevo_pedido(client)
    perder_respuesta(app, "crear_push")
    pedir_cobro(client, p, metodo="push", telefono=TELEFONO)
    assert pedir_cobro(client, p, metodo="push", telefono=TELEFONO).status_code == 200
    assert estados(app) == ["sin_respuesta", "pendiente"]
    for pey_id in list(app.state.estado.pey.cobros):
        app.state.estado.pey.simular_pago(pey_id)
    correr_conciliacion(app)
    assert cuentas(client, p)[:3] == (3600, 3600, 7200)


def test_huerfano_si_el_proceso_muere_a_medias_el_cobro_no_bloquea_la_etapa(client, app):
    p = nuevo_pedido(client)
    c = cobrar(client, p["token"], 1)
    with app.state.estado.Sesion() as db:
        cobro = db.get(Cobro, c["id"])
        cobro.estado, cobro.pey_id, cobro.expira = "creando", None, ahora() - timedelta(seconds=1)
        db.commit()
    assert pedir_cobro(client, p, metodo="qr").status_code == 200
    assert estados(app) == ["sin_respuesta", "pendiente"]


def test_huerfano_webhook_antes_que_la_respuesta(client, app):
    """El cliente autoriza tan rápido que el webhook llega antes de que pey conteste al crear."""
    p, pey = nuevo_pedido(client), app.state.estado.pey
    original, resultados = pey.crear_push, []

    async def crear(*args):
        r = await original(*args)
        metodo, ruta, kw = aviso(pey.simular_pago(r["transactionId"]), "m1")
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://prueba") as c:
            resultados.append((await c.request(metodo, ruta, **kw)).json()["resultado"])
        return r
    pey.crear_push = crear
    r = pedir_cobro(client, p, metodo="push", telefono=TELEFONO)
    assert resultados == ["pagado"] and r.status_code == 200
    assert r.json()["etapas"][0]["estado"] == "pagada" and estados(app) == ["pagado"]


def test_cobro_rechazado_por_pey_queda_fallido_y_se_puede_reintentar(client, app):
    p, pey = nuevo_pedido(client), app.state.estado.pey
    original = pey.crear_qr

    async def rechazar(*args):
        pey.crear_qr = original
        raise PeyError("bad", "INVALID_AMOUNT", "req-1", 400)
    pey.crear_qr = rechazar
    assert pedir_cobro(client, p, metodo="qr").status_code == 400
    assert pedir_cobro(client, p, metodo="qr").status_code == 200
    assert estados(app) == ["fallido", "pendiente"]


# ---------------------------------------------------------------- webhook perdido

def test_conciliar_encuentra_el_pago_de_un_cobro_reemplazado(client, app):
    p = nuevo_pedido(client)
    qr = cobrar(client, p["token"], 1)
    cobrar(client, p["token"], 1, metodo="push", telefono=TELEFONO)
    pago_en_pey(app, qr["id"])
    resumen = correr_conciliacion(app)
    assert resumen["pagado"] == 1
    assert etapa1(client, p)["estado"] == "pagada"


def test_conciliar_encuentra_un_pago_despues_de_expirar(client, app):
    p = nuevo_pedido(client)
    qr = cobrar(client, p["token"], 1)
    vencer(app, qr["id"])
    assert etapa1(client, p)["cobro"]["estado"] == "expirado"
    pago_en_pey(app, qr["id"])
    correr_conciliacion(app)
    assert etapa1(client, p)["estado"] == "pagada"


def test_conciliar_dos_veces_no_cambia_nada(client, app):
    p = nuevo_pedido(client)
    pago_en_pey(app, cobrar(client, p["token"], 1)["id"])
    correr_conciliacion(app)
    antes = cuentas(client, p), len(etapa1(client, p)), estados(app)
    assert correr_conciliacion(app) == {}
    assert (cuentas(client, p), len(etapa1(client, p)), estados(app)) == antes


def test_conciliar_a_la_vez_que_el_webhook_registra_un_solo_pago(client, app):
    p = nuevo_pedido(client)
    evento = pago_en_pey(app, cobrar(client, p["token"], 1)["id"])
    pey_lento(app, 0.05)

    async def juntos():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://prueba") as c:
            metodo, ruta, kw = aviso(evento, "m1")
            return await asyncio.gather(c.request(metodo, ruta, **kw), conciliar(app.state.estado),
                                        conciliar(app.state.estado))
    asyncio.run(juntos())
    assert cuentas(client, p)[:3] == (3600, 0, 3600)


def test_conciliar_no_mezcla_negocios(client, app):
    lupita = registrar(client)
    p = client.post("/api/negocio/pedidos", json=MESA, headers=lupita).json()
    pago_en_pey(app, cobrar(client, p["token"], 1)["id"])
    correr_conciliacion(app)
    assert len(client.get("/api/negocio/pagos", headers=lupita).json()) == 1
    assert sin_asignar(client) == [] and sin_asignar(client, lupita) == []


def test_conciliar_sigue_con_los_demas_si_un_negocio_falla(client, app):
    lupita = registrar(client)
    p = client.post("/api/negocio/pedidos", json=MESA, headers=lupita).json()
    pago_en_pey(app, cobrar(client, p["token"], 1)["id"])
    estado, bueno = app.state.estado, app.state.estado.pey

    class Caido:
        async def transacciones_desde(self, desde):
            raise PeyError("pey no respondió", "NETWORK")
    estado.pey_de = lambda negocio: Caido() if negocio is None else bueno
    assert correr_conciliacion(app) == {"error": 1, "pagado": 1}


def test_conciliar_una_transaccion_rara_no_detiene_a_las_demas(client, app):
    p = nuevo_pedido(client)
    rara = pago_ajeno(app)
    app.state.estado.pey.transacciones[rara["transactionId"]]["amount"] = "no es un número"
    pago_en_pey(app, cobrar(client, p["token"], 1)["id"])
    assert correr_conciliacion(app) == {"error": 1, "pagado": 1}


@pytest.mark.parametrize("dato", [
    {"id": None}, {"id": ""}, {"id": "   "}, {"id": 123}, {"id": ["x"]}, {"id": "x" * 65}, {"id": "a\x00b"}, "sin id", "no es un objeto",
])
def test_conciliar_un_registro_sin_id_valido_no_detiene_a_los_demas(client, app, caplog, dato):
    p = nuevo_pedido(client)
    pago_en_pey(app, cobrar(client, p["token"], 1)["id"])
    [buena] = app.state.estado.pey.transacciones.values()
    rara = {**buena, "metadata": {"clabe": "999999999999999999"}}
    if isinstance(dato, dict):
        rara.update(dato)
    elif dato == "sin id":
        del rara["id"]
    else:
        rara = dato

    async def lote(desde):
        return [rara, buena, rara]
    app.state.estado.pey.transacciones_desde = lote
    assert correr_conciliacion(app) == {"error": 2, "pagado": 1}
    assert etapa1(client, p)["estado"] == "pagada"
    assert "2 transacciones" in caplog.text and "999999999999999999" not in caplog.text


def test_visita_un_registro_sin_id_no_rompe_la_pagina_del_pedido(client, app):
    p = nuevo_pedido(client)
    c = cobrar(client, p["token"], 1)
    pago_en_pey(app, c["id"])
    [buena] = app.state.estado.pey.transacciones.values()

    async def lote(idc):
        return [{k: v for k, v in buena.items() if k != "id"}, buena]
    app.state.estado.pey.transacciones_qr = lote
    vencer(app, c["id"])
    r = client.get(f"/api/p/{p['token']}")
    assert r.status_code == 200 and r.json()["etapas"][0]["estado"] == "pagada"


def test_conciliar_con_una_ventana_mayor_encuentra_lo_anterior_a_72_horas(client, app):
    p = nuevo_pedido(client)
    pago_en_pey(app, cobrar(client, p["token"], 1)["id"])
    for tx in app.state.estado.pey.transacciones.values():
        tx["dateCreated"] -= 5 * 24 * 3600
    assert correr_conciliacion(app) == {}
    assert asyncio.run(conciliar(app.state.estado, timedelta(days=7))) == {"pagado": 1}
    assert etapa1(client, p)["estado"] == "pagada"


# ---------------------------------------------------------------- pagos sin pedido

def pago_ajeno(app, monto=250.0):
    """Un pago que entró con la llave del negocio pero que Trama no generó."""
    pey = app.state.estado.pey
    r = asyncio.run(pey.crear_qr(Decimal(str(monto)), "Otro sistema", "9", 600, {}))
    return pey.simular_pago(r["id"])


def test_huerfano_pago_desconocido_se_aparta_y_se_ve_en_el_panel(client, app):
    lupita = registrar(client)
    evento = pago_ajeno(app)
    assert webhook(client, evento, "m1").json()["resultado"] == "sin asignar"
    correr_conciliacion(app)  # no lo duplica
    [pago] = sin_asignar(client)
    assert (pago["monto"], pago["moneda"], pago["clabe"]) == ("250.00", "MXN", "••••0019")
    assert sin_asignar(client, lupita) == []
    ruta = f"/api/negocio/pagos-sin-asignar/{pago['id']}"
    assert client.post(f"{ruta}/clabe", headers=lupita).status_code == 404
    assert client.post(f"{ruta}/resuelto", headers=lupita).status_code == 404
    assert len(client.post(f"{ruta}/clabe", headers=NEG).json()["clabe"]) == 18
    assert client.post(f"{ruta}/resuelto", headers=NEG).status_code == 200
    correr_conciliacion(app)  # y ya resuelto no vuelve a salir
    assert sin_asignar(client) == []
    with app.state.estado.Sesion() as db:
        assert db.scalar(select(PagoSinAsignar.clabe_cifrada)) is None


def test_conciliar_aparta_un_pago_desconocido_sin_webhook(client, app):
    pago_ajeno(app)
    assert correr_conciliacion(app) == {"sin asignar": 1}
    assert len(sin_asignar(client)) == 1


# ---------------------------------------------------------------- pey caído

def test_caido_la_pagina_del_pedido_muestra_lo_guardado(client, app):
    p = nuevo_pedido(client)
    vencer(app, cobrar(client, p["token"], 1)["id"])

    def sin_red(req):
        raise httpx.ConnectError("sin red")
    caido = PeyHttp("sk", "https://api.pey.mx")
    caido._http = httpx.AsyncClient(base_url="https://api.pey.mx", transport=httpx.MockTransport(sin_red))
    app.state.estado.pey = caido
    r = client.get(f"/api/p/{p['token']}")
    assert r.status_code == 200 and r.json()["etapas"][0]["cobro"]["estado"] == "pendiente"
    assert client.get(f"/api/negocio/pedidos/{p['id']}", headers=NEG).status_code == 200


def test_caido_la_visita_no_espera_mas_de_la_cuenta(client, app, monkeypatch):
    monkeypatch.setattr(pagos, "ESPERA_VISITA_SEG", 0.05)
    p = nuevo_pedido(client)
    vencer(app, cobrar(client, p["token"], 1)["id"])
    pey_lento(app, 5)
    r = client.get(f"/api/p/{p['token']}")
    assert r.status_code == 200 and r.elapsed.total_seconds() < 2


# ---------------------------------------------------------------- un cobro vivo por etapa

def test_reemplazo_clics_simultaneos_crean_un_solo_cobro(client, app):
    p = nuevo_pedido(client)
    pey_lento(app, 0.1)
    respuestas = a_la_vez(app, *[("POST", f"/api/p/{p['token']}/etapas/1/cobro", {"json": {"metodo": "qr"}})] * 5)
    assert [r.status_code for r in respuestas] == [200] * 5
    assert len(app.state.estado.pey.cobros) == 1 and estados(app) == ["pendiente"]


def test_reemplazo_cambiar_el_numero_manda_otra_solicitud(client, app):
    p = nuevo_pedido(client)
    cobrar(client, p["token"], 1, metodo="push", telefono=TELEFONO)
    igual = pedir_cobro(client, p, metodo="push", telefono=OTRO_TELEFONO).json()["etapas"][0]["cobro"]
    assert igual["telefono"] == TELEFONO[-4:] and estados(app) == ["pendiente"]
    nuevo = pedir_cobro(client, p, metodo="push", telefono=OTRO_TELEFONO, reemplazar=True).json()["etapas"][0]["cobro"]
    assert nuevo["telefono"] == OTRO_TELEFONO[-4:]
    assert estados(app) == ["reemplazado", "pendiente"]


def test_reemplazo_el_cobro_anterior_todavia_se_puede_pagar(client, app):
    p = pedido_de(client, "12000")
    qr = cobrar(client, p["token"], 1)
    push = cobrar(client, p["token"], 1, metodo="push", telefono=TELEFONO)
    for i, c in enumerate((qr, push)):
        webhook(client, pago_en_pey(app, c["id"]), f"m{i}")
    assert estados(app) == ["pagado", "pagado"]
    assert cuentas(client, p) == (12000, 4000, 16000, 0)
