"""Consulta corta que hace la página del cliente mientras espera el pago, y el botón «Ya pagué»."""
import httpx
import pytest

from app import pagos
from app.db import Cobro
from app.pey import PeyError

from .test_carreras import vencer
from .test_pey_http import SIN_LISTA, cliente_con
from .test_trama import NEG, nuevo_pedido


def cobrar(client, p, metodo="qr"):
    r = client.post(f"/api/p/{p['token']}/etapas/1/cobro",
                    json={"metodo": metodo, "telefono": "5512345678" if metodo == "push" else None})
    assert r.status_code == 200, r.text
    return r.json()["etapas"][0]["cobro"]


def version(client, p):
    r = client.get(f"/api/p/{p['token']}/estado")
    assert r.status_code == 200
    assert len(r.content) < 300
    assert r.json()["version"] == client.get(f"/api/p/{p['token']}").json()["version"]
    return r.json()["version"]


def test_estado_solo_cambia_cuando_cambia_el_pedido(client, app):
    p = nuevo_pedido(client)
    vistas = [version(client, p)]
    assert version(client, p) == vistas[0]
    cobro = cobrar(client, p)
    vistas.append(version(client, p))
    client.post(f"/api/negocio/pedidos/{p['id']}/notas", json={"texto": "Ya cortamos la madera"}, headers=NEG)
    vistas.append(version(client, p))
    client.post(f"/api/simulador/pagar/{cobro['id']}")
    vistas.append(version(client, p))
    assert len(set(vistas)) == 4


def test_estado_de_un_pedido_que_no_existe(client):
    assert client.get("/api/p/no-existe/estado").status_code == 404


def pagar_sin_webhook(app, cobro_id):
    with app.state.estado.Sesion() as db:
        app.state.estado.pey.simular_pago(db.get(Cobro, cobro_id).pey_id)


def test_ya_pague_registra_el_pago_aunque_no_llegue_el_webhook(client, app):
    for metodo in ("qr", "push"):
        p = nuevo_pedido(client)
        pagar_sin_webhook(app, cobrar(client, p, metodo)["id"])
        r = client.post(f"/api/p/{p['token']}/etapas/1/comprobar")
        assert r.status_code == 200, r.text
        assert r.json()["etapas"][0]["estado"] == "pagada"


def test_ya_pague_sin_pago_deja_el_cobro_vigente(client, app):
    p = nuevo_pedido(client)
    cobro = cobrar(client, p)
    etapa = client.post(f"/api/p/{p['token']}/etapas/1/comprobar").json()["etapas"][0]
    assert etapa["cobro"]["id"] == cobro["id"] and etapa["cobro"]["estado"] == "pendiente"


def test_ya_pague_tiene_limite(client, app):
    p = nuevo_pedido(client)
    cobrar(client, p)
    ruta = f"/api/p/{p['token']}/etapas/1/comprobar"
    assert [client.post(ruta).status_code for _ in range(pagos.MAX_COMPROBAR + 1)] == [200] * pagos.MAX_COMPROBAR + [429]


def test_ya_pague_avisa_si_pey_no_contesta(client, app):
    p = nuevo_pedido(client)
    cobrar(client, p)

    async def caida(*args):
        raise PeyError("sin respuesta", "NETWORK")
    app.state.estado.pey.transacciones_qr = caida
    r = client.post(f"/api/p/{p['token']}/etapas/1/comprobar")
    assert r.status_code == 503 and "consultar" in r.json()["detail"]


def test_ya_pague_sin_cobro_no_consulta(client):
    p = nuevo_pedido(client)
    assert client.post(f"/api/p/{p['token']}/etapas/1/comprobar").status_code == 200
    assert client.post(f"/api/p/{p['token']}/etapas/9/comprobar").status_code == 404


# ---------------------------------------------------------------- pey contesta, pero no se entiende

ILEGIBLES = [None, "texto", ["x"], {}, {"id": "t1"}, {"id": None, "status": "PAID"}]


def contestar(app, *registros):
    async def lote(idc):
        return list(registros)
    app.state.estado.pey.transacciones_qr = lote


@pytest.mark.parametrize("raro", ILEGIBLES)
def test_un_registro_ilegible_no_impide_registrar_el_pago(client, app, raro):
    p = nuevo_pedido(client)
    pagar_sin_webhook(app, cobrar(client, p)["id"])
    [buena] = app.state.estado.pey.transacciones.values()
    contestar(app, raro, buena, raro)
    r = client.post(f"/api/p/{p['token']}/etapas/1/comprobar")
    assert r.status_code == 200 and r.json()["etapas"][0]["estado"] == "pagada"


@pytest.mark.parametrize("cambio", [{"amount": "no es un número"}, {"datePaid": "ayer"}, {"metadata": "x"}])
def test_un_pago_con_datos_raros_no_impide_registrar_el_siguiente(client, app, cambio):
    p = nuevo_pedido(client)
    pagar_sin_webhook(app, cobrar(client, p)["id"])
    [buena] = app.state.estado.pey.transacciones.values()
    contestar(app, {**buena, "id": "rara", **cambio}, buena)
    r = client.post(f"/api/p/{p['token']}/etapas/1/comprobar")
    assert r.status_code == 200 and r.json()["etapas"][0]["estado"] == "pagada"


@pytest.mark.parametrize("metodo", ["qr", "push"])
@pytest.mark.parametrize("raro", ILEGIBLES)
def test_si_la_respuesta_no_se_entiende_el_cobro_no_se_da_por_vencido(client, app, caplog, metodo, raro):
    p = nuevo_pedido(client)
    cobro = cobrar(client, p, metodo)
    vencer(app, cobro["id"])
    original = app.state.estado.pey.transaccion

    async def rara(tx):
        return raro
    contestar(app, raro)
    app.state.estado.pey.transaccion = rara
    assert client.get(f"/api/p/{p['token']}").status_code == 200
    r = client.post(f"/api/p/{p['token']}/etapas/1/comprobar")
    assert r.status_code == 503 and "consultar" in r.json()["detail"]
    with app.state.estado.Sesion() as db:
        assert db.get(Cobro, cobro["id"]).estado == "pendiente"
    assert "no se pudieron leer" in caplog.text

    # Cuando pey vuelve a contestar bien y no hay pago, ahora sí vence
    contestar(app)
    app.state.estado.pey.transaccion = original
    client.get(f"/api/p/{p['token']}")
    with app.state.estado.Sesion() as db:
        assert db.get(Cobro, cobro["id"]).estado == "expirado"


def test_un_pago_que_no_se_pudo_registrar_no_da_el_cobro_por_vencido(client, app):
    p = nuevo_pedido(client)
    cobro = cobrar(client, p)
    pagar_sin_webhook(app, cobro["id"])
    [buena] = app.state.estado.pey.transacciones.values()
    vencer(app, cobro["id"])
    contestar(app, {**buena, "amount": "no es un número"})
    assert client.post(f"/api/p/{p['token']}/etapas/1/comprobar").status_code == 503
    with app.state.estado.Sesion() as db:
        assert db.get(Cobro, cobro["id"]).estado == "pendiente"


@pytest.mark.parametrize("cuerpo", SIN_LISTA)
def test_sin_la_lista_de_pagos_el_cobro_no_se_da_por_vencido(client, app, cuerpo):
    p = nuevo_pedido(client)
    cobro = cobrar(client, p)
    vencer(app, cobro["id"])

    def estado_tras_visitar(respuesta):
        pey = cliente_con(lambda r: httpx.Response(200, json=respuesta), [])
        app.state.estado.pey.transacciones_qr = pey.transacciones_qr
        assert client.get(f"/api/p/{p['token']}").status_code == 200
        with app.state.estado.Sesion() as db:
            return db.get(Cobro, cobro["id"]).estado
    assert estado_tras_visitar(cuerpo) == "pendiente"
    assert client.post(f"/api/p/{p['token']}/etapas/1/comprobar").status_code == 503
    assert estado_tras_visitar({"items": [], "nextToken": None}) == "expirado"


def test_con_un_cobro_sin_confirmar_el_cliente_puede_generar_otro(client, app):
    p = nuevo_pedido(client)
    cobro = cobrar(client, p)
    vencer(app, cobro["id"])
    contestar(app, None)
    assert cobrar(client, p)["id"] != cobro["id"]
