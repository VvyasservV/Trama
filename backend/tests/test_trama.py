"""Flujo de Trama en modo simulado: pedidos por etapas, cobros, webhooks y REP."""
import io
import json
from datetime import datetime, timedelta, timezone

from openpyxl import load_workbook
from standardwebhooks.webhooks import Webhook

from app.cfdi.muestras import cfdi_xml
from app.cfdi.parser import parse_cfdi
from app.db import Cobro, Pedido

from .conftest import SECRETO, SESION

NEG = {"Authorization": f"Bearer {SESION}"}
MESA = {
    "cliente": "Andrea López",
    "descripcion": "Mesa de nogal 1.80 m",
    "total": "12000",
    "etapas": [
        {"nombre": "Anticipo", "monto": "3600", "al_pagar": "En producción"},
        {"nombre": "Avance", "monto": "4800", "al_pagar": "Lista para entregar"},
        {"nombre": "Liquidación", "monto": "3600", "al_pagar": "Entregado"},
    ],
}


def nuevo_pedido(client, datos=MESA):
    r = client.post("/api/negocio/pedidos", json=datos, headers=NEG)
    assert r.status_code == 200, r.text
    return r.json()


def firmar(evento, msg_id, secreto=SECRETO, cuando=None):
    """Cuerpo y cabeceras de un webhook firmado como los manda pey."""
    cuerpo = json.dumps(evento)
    cuando = cuando or datetime.now(timezone.utc)
    return cuerpo, {"webhook-id": msg_id, "webhook-timestamp": str(int(cuando.timestamp())),
                    "webhook-signature": Webhook(secreto).sign(msg_id, cuando, cuerpo),
                    "content-type": "application/json"}


def webhook(client, evento, msg_id, secreto=SECRETO, cuando=None):
    cuerpo, headers = firmar(evento, msg_id, secreto, cuando)
    return client.post("/api/webhooks/pey", content=cuerpo, headers=headers)


def cobrar(client, token, orden, metodo="qr", telefono=None):
    r = client.post(f"/api/p/{token}/etapas/{orden}/cobro", json={"metodo": metodo, "telefono": telefono})
    assert r.status_code == 200, r.text
    return r.json()["etapas"][orden - 1]["cobro"]


def pagar(client, app, cobro_id, msg_id=None, cambios=None):
    """Simula que el cliente paga: pey marca la transacción y manda el webhook firmado."""
    pey = app.state.estado.pey
    with app.state.estado.Sesion() as db:
        pey_id = db.get(Cobro, cobro_id).pey_id
    evento = pey.simular_pago(pey_id)
    if cambios:
        pey.transacciones[evento["transactionId"]].update(cambios)
    return webhook(client, evento, msg_id or f"msg_{cobro_id}_{len(pey.transacciones)}"), evento


# ---------------------------------------------------------------- pedidos

def test_etapas_deben_sumar_el_total(client):
    malo = dict(MESA, total="13000")
    r = client.post("/api/negocio/pedidos", json=malo, headers=NEG)
    assert r.status_code == 400 and "suman" in r.json()["detail"]


def test_panel_requiere_contrasena(client):
    assert client.get("/api/negocio/pedidos").status_code == 401
    assert client.post("/api/negocio/pedidos", json=MESA).status_code == 401


def test_pagina_publica_no_expone_datos_internos(client):
    p = nuevo_pedido(client)
    pub = client.get(f"/api/p/{p['token']}").json()
    assert pub["cliente"] == "Andrea"  # solo primer nombre
    assert pub["id"] is None and "factura" not in pub and "complementos" not in pub
    assert client.get("/api/p/token-inventado").status_code == 404


def test_recorrido_completo_de_un_pedido(client, app):
    p = nuevo_pedido(client)
    tok = p["token"]
    assert p["estado"] == "Esperando anticipo"
    # La segunda etapa no se puede pagar todavía
    r = client.post(f"/api/p/{tok}/etapas/2/cobro", json={"metodo": "qr"})
    assert r.status_code == 400

    c1 = cobrar(client, tok, 1)
    assert c1["monto"] == "3600.00" and c1["qr_string"]
    r, _ = pagar(client, app, c1["id"])
    assert r.json()["resultado"] == "pagado"
    pub = client.get(f"/api/p/{tok}").json()
    assert pub["etapas"][0]["estado"] == "pagada"
    assert pub["estado"] == "En producción"
    assert "Pago recibido con CoDi: Anticipo" in pub["avances"][0]["texto"]

    # El taller habilita la siguiente etapa con una nota
    r = client.post(f"/api/negocio/pedidos/{p['id']}/etapas/2/habilitar", json={"texto": "Ya está armada"}, headers=NEG)
    assert r.status_code == 200
    assert "Ya está armada" in client.get(f"/api/p/{tok}").json()["avances"][0]["texto"]
    c2 = cobrar(client, tok, 2)
    pagar(client, app, c2["id"])
    client.post(f"/api/negocio/pedidos/{p['id']}/etapas/3/habilitar", json={}, headers=NEG)
    c3 = cobrar(client, tok, 3, metodo="push", telefono="5512345678")
    pagar(client, app, c3["id"])

    final = client.get(f"/api/p/{tok}").json()
    assert final["liquidado"] and final["estado"] == "Liquidado" and final["por_cobrar"] == "0.00"
    m = client.get("/api/negocio/metricas", headers=NEG).json()
    assert m["cobrado_mxn"] == "12000.00" and m["liquidados"] == 1 and m["cobros"]["push"] == 1


def test_no_se_habilita_fuera_de_orden(client):
    p = nuevo_pedido(client)
    r = client.post(f"/api/negocio/pedidos/{p['id']}/etapas/3/habilitar", json={}, headers=NEG)
    assert r.status_code == 400


def test_etapa_mayor_al_tope_se_cobra_en_partes(client, app):
    grande = {"cliente": "Fábrica Sur", "descripcion": "Lote de 40 sillas", "total": "20000",
              "etapas": [{"nombre": "Anticipo", "monto": "20000"}]}
    p = nuevo_pedido(client, grande)
    c1 = cobrar(client, p["token"], 1)
    assert c1["monto"] == "8000.00"  # tope por cobro
    pagar(client, app, c1["id"])
    pub = client.get(f"/api/p/{p['token']}").json()
    assert pub["etapas"][0]["estado"] == "por_cobrar" and pub["etapas"][0]["restante"] == "12000.00"
    assert "Pago parcial" in pub["avances"][0]["texto"]
    c2 = cobrar(client, p["token"], 1)
    assert c2["id"] != c1["id"] and c2["monto"] == "8000.00"
    pagar(client, app, c2["id"])
    c3 = cobrar(client, p["token"], 1)
    assert c3["monto"] == "4000.00"
    pagar(client, app, c3["id"])
    assert client.get(f"/api/p/{p['token']}").json()["liquidado"]


def test_no_duplica_cobros_pendientes(client):
    p = nuevo_pedido(client)
    assert cobrar(client, p["token"], 1)["id"] == cobrar(client, p["token"], 1)["id"]


# ---------------------------------------------------------------- seguridad de pagos

def test_webhook_repetido_no_cuenta_doble(client, app):
    p = nuevo_pedido(client)
    c = cobrar(client, p["token"], 1)
    r, evento = pagar(client, app, c["id"], msg_id="msg_x")
    assert webhook(client, evento, "msg_x").json()["resultado"] == "duplicado"
    webhook(client, evento, "msg_y")  # mismo pago, otro id de webhook
    assert len(client.get("/api/negocio/pagos", headers=NEG).json()) == 1


def test_firma_invalida(client):
    evento = {"type": "codi.qr.payment_received", "codiQrId": "x", "transactionId": "y"}
    assert webhook(client, evento, "m1", secreto="whsec_" + "A" * 32).status_code == 401
    viejo = datetime.now(timezone.utc) - timedelta(minutes=10)
    assert webhook(client, evento, "m2", cuando=viejo).status_code == 401


def test_pagos_que_no_aplican(client, app):
    for cambios, esperado in (({"currency": "USD"}, "para devolver"), ({"currency": None}, "para devolver"),
                              ({"amount": 100.0}, "para devolver"), ({"payableId": "otro"}, "rechazado")):
        p = nuevo_pedido(client)
        c = cobrar(client, p["token"], 1)
        r, _ = pagar(client, app, c["id"], cambios=cambios)
        assert r.json()["resultado"] == esperado, cambios
        assert client.get(f"/api/p/{p['token']}").json()["etapas"][0]["estado"] == "por_cobrar"


def test_pago_de_mas_aplica_y_queda_excedente(client, app):
    p = nuevo_pedido(client)
    c = cobrar(client, p["token"], 1)
    pagar(client, app, c["id"], cambios={"amount": 3700.0})
    pago = client.get("/api/negocio/pagos", headers=NEG).json()[0]
    assert pago["por_devolver"] == "100.00"
    assert client.get(f"/api/p/{p['token']}").json()["etapas"][0]["estado"] == "pagada"


def test_cobro_vencido_pero_pagado_se_recupera(client, app):
    p = nuevo_pedido(client)
    c = cobrar(client, p["token"], 1)
    with app.state.estado.Sesion() as db:
        cobro = db.get(Cobro, c["id"])
        app.state.estado.pey.simular_pago(cobro.pey_id)  # pagó pero el webhook no llegó
        cobro.expira = datetime.now(timezone.utc) - timedelta(seconds=1)
        db.commit()
    assert client.get(f"/api/p/{p['token']}").json()["etapas"][0]["estado"] == "pagada"


def test_cobro_vencido_sin_pago_expira(client, app):
    p = nuevo_pedido(client)
    c = cobrar(client, p["token"], 1)
    with app.state.estado.Sesion() as db:
        db.get(Cobro, c["id"]).expira = datetime.now(timezone.utc) - timedelta(seconds=1)
        db.commit()
    assert client.get(f"/api/p/{p['token']}").json()["etapas"][0]["cobro"]["estado"] == "expirado"


def test_pago_tardio_de_un_cobro_ya_expirado_se_aplica(client, app):
    p = nuevo_pedido(client)
    c = cobrar(client, p["token"], 1)
    with app.state.estado.Sesion() as db:
        db.get(Cobro, c["id"]).expira = datetime.now(timezone.utc) - timedelta(seconds=1)
        db.commit()
    assert client.get(f"/api/p/{p['token']}").json()["etapas"][0]["cobro"]["estado"] == "expirado"
    r, _ = pagar(client, app, c["id"])
    assert r.json()["resultado"] == "pagado"
    assert client.get(f"/api/p/{p['token']}").json()["etapas"][0]["estado"] == "pagada"


def test_devolucion_muestra_la_clabe_mientras_haga_falta(client, app):
    p = nuevo_pedido(client)
    pagar(client, app, cobrar(client, p["token"], 1)["id"], cambios={"amount": 3700.0})
    pago = client.get("/api/negocio/pagos", headers=NEG).json()[0]
    assert pago["clabe"].endswith("0019") and pago["clabe_disponible"]
    ruta = f"/api/negocio/pagos/{pago['id']}"
    datos = client.post(f"{ruta}/clabe", headers=NEG).json()
    assert len(datos["clabe"]) == 18 and datos["monto"] == "100.00"
    assert client.get("/api/negocio/metricas", headers=NEG).json()["devoluciones_pendientes"] == 1
    assert client.post(f"{ruta}/devoluciones", json={"monto": "100"}, headers=NEG).status_code == 200
    assert client.get("/api/negocio/metricas", headers=NEG).json()["devoluciones_pendientes"] == 0
    assert client.post(f"{ruta}/clabe", headers=NEG).status_code == 409


def test_simulador_paga_un_cobro(client):
    p = nuevo_pedido(client)
    c = cobrar(client, p["token"], 1)
    assert client.post(f"/api/simulador/pagar/{c['id']}").json()["resultado"] == "pagado"
    assert client.post("/api/simulador/pagar/99999").status_code == 404


def test_no_se_cancela_con_pagos(client, app):
    p = nuevo_pedido(client)
    pagar(client, app, cobrar(client, p["token"], 1)["id"])
    assert client.post(f"/api/negocio/pedidos/{p['id']}/cancelar", headers=NEG).status_code == 400


# ---------------------------------------------------------------- pedidos de demostración

def pedido_demo(client, app):
    """Como los que se creaban con código: cada etapa se cobra en $1. Ya no se crean, pero los que hay siguen vivos."""
    p = nuevo_pedido(client)
    with app.state.estado.Sesion() as db:
        db.get(Pedido, p["id"]).demo = True
        db.commit()
    return p


def test_el_servidor_ya_no_crea_demostraciones(client):
    """La demostración corre en el navegador: nadie sin cuenta puede generar cobros reales desde la portada."""
    assert client.post("/api/demo", json={"codigo": "prueba"}).status_code in (404, 405)
    assert not {"demo", "precio_demo"} & client.get("/api/config").json().keys()


def test_las_demostraciones_anteriores_siguen_cobrando_un_peso(client, app):
    token = pedido_demo(client, app)["token"]
    c = cobrar(client, token, 1)
    assert c["monto"] == "1.00"
    pagar(client, app, c["id"])
    pub = client.get(f"/api/p/{token}").json()
    assert pub["demo"] and pub["cobrado"] == "3600.00"
    r = client.post(f"/api/p/{token}/demo/avanzar")
    assert r.json()["etapas"][1]["estado"] == "por_cobrar"
    # No funciona en pedidos reales
    assert client.post(f"/api/p/{nuevo_pedido(client)['token']}/demo/avanzar").status_code == 403


# ---------------------------------------------------------------- CFDI y complementos

def subir_factura(client, pedido_id, xml):
    return client.post(f"/api/negocio/pedidos/{pedido_id}/factura",
                       files={"archivo": ("factura.xml", xml, "text/xml")}, headers=NEG)


def test_factura_ppd_y_datos_de_complemento(client, app):
    p = nuevo_pedido(client)
    xml = cfdi_xml("mesa", "2026-12-01T10:00:00", "10344.83", metodo="PPD", total="12000.00", iva="1655.17")
    r = subir_factura(client, p["id"], xml)
    assert r.status_code == 200 and r.json()["avisos"] == []
    pagar(client, app, cobrar(client, p["token"], 1)["id"])
    client.post(f"/api/negocio/pedidos/{p['id']}/etapas/2/habilitar", json={}, headers=NEG)
    pagar(client, app, cobrar(client, p["token"], 2)["id"])
    reps = client.get(f"/api/negocio/pedidos/{p['id']}", headers=NEG).json()["complementos"]
    assert [(x["num_parcialidad"], x["saldo_anterior"], x["importe_pagado"], x["saldo_insoluto"]) for x in reps] == [
        (1, "12000.00", "3600.00", "8400.00"),
        (2, "8400.00", "4800.00", "3600.00"),
    ]
    assert reps[0]["forma_pago"] == "03" and reps[0]["id_documento"] == r.json()["pedido"]["factura"]["uuid"]


def test_factura_que_no_coincide_da_avisos(client):
    p = nuevo_pedido(client)
    xml = cfdi_xml("otra", "2026-12-01T10:00:00", "500.00", metodo="PUE")
    avisos = subir_factura(client, p["id"], xml).json()["avisos"]
    assert any("PUE" in a for a in avisos) and any("no coincide" in a for a in avisos)


def test_subir_otra_factura_reemplaza_la_anterior(client):
    p = nuevo_pedido(client)
    for semilla in ("primera", "segunda"):
        xml = cfdi_xml(semilla, "2026-12-01T10:00:00", "10344.83", metodo="PPD", total="12000.00", iva="1655.17")
        r = subir_factura(client, p["id"], xml)
        assert r.status_code == 200, r.text
    detalle = client.get(f"/api/negocio/pedidos/{p['id']}", headers=NEG).json()
    assert detalle["factura"]["uuid"] == parse_cfdi(xml, "segunda.xml").uuid


def test_factura_con_dtd_o_muy_pesada_se_rechaza(client, app):
    p = nuevo_pedido(client)
    xml = cfdi_xml("d", "2026-12-01T10:00:00", "100.00")
    con_dtd = xml.replace(b"?>", b'?><!DOCTYPE x [<!ENTITY e "x">]>', 1)
    r = subir_factura(client, p["id"], con_dtd)
    assert r.status_code == 400 and "no permitidas" in r.json()["detail"]
    app.state.estado.cfg.max_xml_kb = 1
    r = subir_factura(client, p["id"], xml)
    assert r.status_code == 400 and "pesa demasiado" in r.json()["detail"]


def test_factura_invalida(client):
    p = nuevo_pedido(client)
    assert subir_factura(client, p["id"], b"<no/>").status_code == 400
    sin_timbre = cfdi_xml("st", "2026-12-01T10:00:00", "100.00", con_timbre=False)
    assert subir_factura(client, p["id"], sin_timbre).status_code == 400


def test_exportacion_excel(client, app):
    p = nuevo_pedido(client)
    subir_factura(client, p["id"], cfdi_xml("mesa2", "2026-12-01T10:00:00", "10344.83", metodo="PPD",
                                            total="12000.00", iva="1655.17"))
    pagar(client, app, cobrar(client, p["token"], 1)["id"])
    r = client.get("/api/negocio/exportar.xlsx", headers=NEG)
    wb = load_workbook(io.BytesIO(r.content))
    assert wb.sheetnames == ["Pedidos", "Pagos CoDi", "Devoluciones", "Datos para REP"]
    assert wb["Pedidos"]["F2"].value == 3600
    assert wb["Datos para REP"]["J2"].value == 3600


def test_cuenta_codi_pendiente_da_mensaje_claro(client, app):
    from app.pey import PeyError

    async def sin_codi(*args, **kwargs):
        raise PeyError("API key does not have CoDi enabled", "INVALID_STATE", "req-1", 400)

    app.state.estado.pey.crear_qr = sin_codi
    p = nuevo_pedido(client)
    r = client.post(f"/api/p/{p['token']}/etapas/1/cobro", json={"metodo": "qr", "telefono": None})
    assert r.status_code == 400
    assert "activando sus cobros con CoDi" in r.json()["detail"]
