"""Consulta corta que hace la página del cliente mientras espera el pago, y el botón «Ya pagué»."""
from app import pagos
from app.pey import PeyError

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
    from app.db import Cobro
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
