"""Devoluciones: registrar, deshacer y cancelar un pedido que ya tenía pagos."""
from datetime import timedelta

import pytest
from sqlalchemy import select, text

from app.db import Devolucion, Pago, ahora
from app.main import limpiar

from .test_accesos import acciones, registrar
from .test_carreras import TELEFONO, a_la_vez, pago_en_pey, pedido_de
from .test_migraciones import ANTES, base_previa, ejecutar
from .test_trama import NEG, cobrar, nuevo_pedido, pagar, subir_factura, webhook


def pagado(client, app, total="1000", monto=None):
    """Pedido de una etapa ya pagada. Regresa el pedido y su pago."""
    p = pedido_de(client, total)
    webhook(client, pago_en_pey(app, cobrar(client, p["token"], 1)["id"], float(monto or total)), f"m-{p['id']}")
    return p, pagos(client)[0]


def pagos(client):
    return client.get("/api/negocio/pagos", headers=NEG).json()


def devolver(client, pago, monto, clave=None, headers=NEG):
    return client.post(f"/api/negocio/pagos/{pago['id']}/devoluciones", headers=headers,
                       json={"monto": monto, "clave_rastreo": clave or ""})


def deshacer(client, devolucion_id, headers=NEG):
    return client.post(f"/api/negocio/devoluciones/{devolucion_id}/deshacer", headers=headers)


def detalle(client, p):
    return client.get(f"/api/negocio/pedidos/{p['id']}", headers=NEG).json()


def cancelar(client, p):
    return client.post(f"/api/negocio/pedidos/{p['id']}/cancelar", headers=NEG)


def metricas(client):
    return client.get("/api/negocio/metricas", headers=NEG).json()


def envejecer(app, **tiempo):
    with app.state.estado.Sesion() as db:
        for d in db.scalars(select(Devolucion)):
            d.fecha = ahora() - timedelta(**tiempo)
        db.commit()


# ---------------------------------------------------------------- dinero aplicado

def test_devolucion_total_permite_cancelar(client, app):
    p, pago = pagado(client, app)
    assert devolver(client, pago, "400", "RASTREO1").status_code == 200
    d = detalle(client, p)
    assert (d["cobrado"], d["por_cobrar"], d["etapas"][0]["estado"]) == ("600.00", "400.00", "pendiente")
    r = cancelar(client, p)
    assert r.status_code == 400 and "devolución" in r.json()["detail"]
    assert devolver(client, pago, "600", "RASTREO2").status_code == 200
    assert cancelar(client, p).status_code == 200
    m = metricas(client)
    assert (m["cobrado_mxn"], m["recibido_codi_mxn"], m["comision_tarjeta_evitada_est_mxn"]) == ("0", "0.00", "0")
    assert acciones(client)[:3] == ["pedido cancelado", "pago devuelto", "pago devuelto"]


def test_devolucion_la_ve_el_cliente_y_no_le_pide_pagar_otra_vez(client, app):
    p, pago = pagado(client, app)
    devolver(client, pago, "400", "RASTREO1")
    publico = client.get(f"/api/p/{p['token']}").json()
    assert "Devolución de $400.00" in publico["avances"][0]["texto"] and "RASTREO1" in publico["avances"][0]["texto"]
    assert publico["etapas"][0]["estado"] == "pendiente"
    r = client.post(f"/api/p/{p['token']}/etapas/1/cobro", json={"metodo": "qr"})
    assert r.status_code == 400
    # El negocio decide si lo vuelve a cobrar, y solo por lo que falta
    r = client.post(f"/api/negocio/pedidos/{p['id']}/etapas/1/habilitar", json={}, headers=NEG)
    assert "$400.00" in r.json()["avances"][0]["texto"]
    assert cobrar(client, p["token"], 1)["monto"] == "400.00"


def test_devolucion_retira_el_cobro_abierto(client, app):
    """El cobro abierto pedía lo que faltaba antes de devolver."""
    p = pedido_de(client, "12000")
    pagar(client, app, cobrar(client, p["token"], 1)["id"])
    abierto = cobrar(client, p["token"], 1)
    assert abierto["monto"] == "4000.00"
    devolver(client, pagos(client)[0], "8000")
    pagar(client, app, abierto["id"])  # alguien lo tenía en pantalla y lo pagó: no se pierde
    assert detalle(client, p)["cobrado"] == "4000.00"


@pytest.mark.parametrize("monto", ["0", "-5", "1000.01", "NaN", "Infinity", "1e30", "abc"])
def test_devolucion_con_monto_invalido(client, app, monto):
    p, pago = pagado(client, app)
    assert devolver(client, pago, monto).status_code == 400
    assert detalle(client, p)["cobrado"] == "1000.00"


@pytest.mark.parametrize("clave", ["con espacios", "=1+1", "x" * 31])
def test_devolucion_con_clave_de_rastreo_invalida(client, app, clave):
    _, pago = pagado(client, app)
    assert devolver(client, pago, "10", clave).status_code == 400


def test_devolucion_repetida_no_cuenta_doble(client, app):
    p, pago = pagado(client, app)
    cuerpo = {"headers": NEG, "json": {"monto": "400", "clave_rastreo": "RASTREO1"}}
    ruta = f"/api/negocio/pagos/{pago['id']}/devoluciones"
    estados = sorted(r.status_code for r in a_la_vez(app, ("POST", ruta, cuerpo), ("POST", ruta, cuerpo)))
    assert estados == [200, 409]
    assert detalle(client, p)["cobrado"] == "600.00"


def test_devolucion_de_otro_negocio(client, app):
    _, pago = pagado(client, app)
    lupita = registrar(client)
    assert devolver(client, pago, "10", headers=lupita).status_code == 404
    devolver(client, pago, "10")
    assert deshacer(client, pagos(client)[0]["devoluciones"][0]["id"], headers=lupita).status_code == 404


def test_devolucion_en_la_demo_regresa_la_etapa_completa(client, app):
    token = client.post("/api/demo", json={"codigo": "JURADO2026"}).json()["token"]
    pagar(client, app, cobrar(client, token, 1)["id"])
    devolver(client, pagos(client)[0], "1")
    assert client.get(f"/api/p/{token}").json()["cobrado"] == "0.00"
    deshacer(client, pagos(client)[0]["devoluciones"][0]["id"])
    assert client.get(f"/api/p/{token}").json()["cobrado"] == "3600.00"


# ---------------------------------------------------------------- dinero de más

def test_devolucion_de_lo_que_sobro_no_toca_la_etapa(client, app):
    p, pago = pagado(client, app, "1000", "1100")
    assert (pago["por_devolver"], pago["devolvible"]) == ("100.00", "1100.00")
    assert metricas(client)["devoluciones_pendientes"] == 1
    devolver(client, pago, "100")
    [pago] = pagos(client)
    assert (pago["por_devolver"], pago["devolvible"], pago["devuelto"]) == ("0.00", "1000.00", "100.00")
    assert metricas(client)["devoluciones_pendientes"] == 0
    d = detalle(client, p)
    assert d["liquidado"] and d["cobrado"] == "1000.00"


def test_devolucion_parcial_de_lo_que_sobro_sigue_pendiente(client, app):
    _, pago = pagado(client, app, "1000", "1100")
    devolver(client, pago, "30")
    assert pagos(client)[0]["por_devolver"] == "70.00"
    assert metricas(client)["devoluciones_pendientes"] == 1


# ---------------------------------------------------------------- deshacer

def test_deshacer_devolucion_deja_todo_como_estaba(client, app):
    p, pago = pagado(client, app)
    devolver(client, pago, "1000", "RASTREO1")
    [d] = pagos(client)[0]["devoluciones"]
    assert d["se_puede_deshacer"] and d["clave_rastreo"] == "RASTREO1"
    assert deshacer(client, d["id"]).status_code == 200
    despues = detalle(client, p)
    assert despues["liquidado"] and despues["cobrado"] == "1000.00" and despues["etapas"][0]["liquidada"]
    assert pagos(client)[0]["devoluciones"] == [] and pagos(client)[0]["clabe_disponible"]
    assert acciones(client)[0] == "devolución deshecha"
    assert deshacer(client, d["id"]).status_code == 404


def test_deshacer_devolucion_con_doble_clic(client, app):
    p, pago = pagado(client, app)
    devolver(client, pago, "600")
    peticion = ("POST", f"/api/negocio/devoluciones/{pagos(client)[0]['devoluciones'][0]['id']}/deshacer", {"headers": NEG})
    estados = sorted(r.status_code for r in a_la_vez(app, peticion, peticion))
    assert estados[0] == 200 and estados[1] in (404, 409)
    assert detalle(client, p)["cobrado"] == "1000.00"


def test_deshacer_devolucion_tiene_plazo(client, app):
    _, pago = pagado(client, app)
    devolver(client, pago, "1000")
    envejecer(app, hours=25)
    [d] = pagos(client)[0]["devoluciones"]
    assert not d["se_puede_deshacer"]
    assert deshacer(client, d["id"]).status_code == 409


def test_deshacer_devolucion_no_cobra_dos_veces(client, app):
    p, pago = pagado(client, app)
    devolver(client, pago, "1000")
    client.post(f"/api/negocio/pedidos/{p['id']}/etapas/1/habilitar", json={}, headers=NEG)
    pagar(client, app, cobrar(client, p["token"], 1)["id"])
    primera = pagos(client)[-1]["devoluciones"][0]
    assert deshacer(client, primera["id"]).status_code == 409
    assert detalle(client, p)["cobrado"] == "1000.00"


def test_deshacer_devolucion_de_un_pedido_cancelado(client, app):
    p, pago = pagado(client, app)
    devolver(client, pago, "1000")
    cancelar(client, p)
    assert deshacer(client, pagos(client)[0]["devoluciones"][0]["id"]).status_code == 409


# ---------------------------------------------------------------- CLABE

def test_clabe_de_devolucion_se_conserva_un_dia(client, app):
    _, pago = pagado(client, app, "1000", "1100")
    devolver(client, pago, "100")
    limpiar(app.state.estado)
    assert pagos(client)[0]["clabe_disponible"]
    envejecer(app, hours=25)
    limpiar(app.state.estado)
    [pago] = pagos(client)
    assert not pago["clabe_disponible"] and pago["clabe"].endswith("0019")


def test_clabe_de_devolucion_a_medias_no_se_borra(client, app):
    """Falta devolver el resto para cancelar el pedido."""
    _, pago = pagado(client, app)
    devolver(client, pago, "400")
    envejecer(app, hours=25)
    limpiar(app.state.estado)
    assert pagos(client)[0]["clabe_disponible"]


def test_clabe_de_un_pago_aplicado_hay_que_pedirla_a_proposito(client, app):
    _, pago = pagado(client, app)
    ruta = f"/api/negocio/pagos/{pago['id']}/clabe"
    assert client.post(ruta, headers=NEG).status_code == 409
    r = client.post(ruta, json={"devolver_aplicado": True}, headers=NEG)
    assert len(r.json()["clabe"]) == 18
    assert acciones(client)[0] == "CLABE consultada"
    devolver(client, pago, "1000")
    assert client.post(ruta, json={"devolver_aplicado": True}, headers=NEG).status_code == 409


# ---------------------------------------------------------------- complementos y datos anteriores

def test_devolucion_cambia_los_complementos_y_avisa(client, app):
    from app.cfdi.muestras import cfdi_xml

    p = pedido_de(client, "12000")
    subir_factura(client, p["id"], cfdi_xml("dev", "2026-12-01T10:00:00", "10344.83", metodo="PPD",
                                            total="12000.00", iva="1655.17"))
    pagar(client, app, cobrar(client, p["token"], 1)["id"])
    pagar(client, app, cobrar(client, p["token"], 1, metodo="push", telefono=TELEFONO)["id"])
    assert detalle(client, p)["avisos_factura"] == []
    devolver(client, pagos(client)[-1], "8000")
    d = detalle(client, p)
    assert [(c["num_parcialidad"], c["importe_pagado"], c["saldo_insoluto"]) for c in d["complementos"]] == [
        (1, "4000.00", "8000.00")]
    assert len(d["avisos_factura"]) == 1 and "contador" in d["avisos_factura"][0]


def test_devoluciones_marcadas_antes_se_conservan(url_db):
    from app.db import crear_motor

    motor = base_previa(url_db)
    ejecutar(motor, ANTES)
    ejecutar(motor, """
        INSERT INTO pagos (id, transaction_id, cobro_id, monto, pagado, extra, excedente, devuelto) VALUES
          (2, 'tx-2', 1, 500, '2026-12-01 10:06:00', true, 0, true),
          (3, 'tx-3', 1, 8100, '2026-12-01 10:07:00', false, 100, true),
          (4, 'tx-4', 1, 300, '2026-12-01 10:08:00', true, 0, false)""")
    motor, Sesion = crear_motor(url_db)
    with Sesion() as db:
        vistos = {p.id: (str(p.por_devolver), str(p.devuelto_total), str(p.neto)) for p in db.scalars(select(Pago))}
        assert vistos == {1: ("0", "0", "8000.00"), 2: ("0", "500.00", "0"), 3: ("0", "100.00", "8000.00"),
                          4: ("300.00", "0", "0")}
        assert db.scalar(text("SELECT count(*) FROM devoluciones WHERE fecha IS NULL")) == 2


def test_no_se_cancela_si_un_pago_no_se_ha_devuelto_aunque_la_etapa_diga_cero(client, app):
    """Antes de la Fase 1 un pago podía pisar a otro y dejar la etapa con menos de lo recibido."""
    p, _ = pagado(client, app)
    with app.state.estado.Sesion() as db:
        db.execute(text("UPDATE etapas SET pagado = 0"))
        db.commit()
    assert cancelar(client, p).status_code == 400
    assert cancelar(client, nuevo_pedido(client)).status_code == 200
