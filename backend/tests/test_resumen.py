"""Lo pendiente del Resumen: quién puede pagar ya, a quién falta avisarle y cuánto suma."""
from datetime import timedelta

from app.db import Cobro, Etapa, ahora

from .test_negocios import registrar
from .test_trama import MESA, NEG, cobrar, nuevo_pedido, pagar


def resumen(client, auth=NEG):
    return client.get("/api/negocio/metricas", headers=auth).json()


def test_pendientes_dice_quien_debe_y_a_quien_falta_avisarle(client, app):
    pagado = nuevo_pedido(client, {**MESA, "cliente": "Eva Luna"})
    pagar(client, app, cobrar(client, pagado["token"], 1)["id"])
    debe = nuevo_pedido(client)
    m = resumen(client)
    assert m["toca_pagar_mxn"] == "3600.00" and m["pendientes_total"] == 2
    assert [(p["id"], p["cliente"], p["etapa"], p["monto"], p["toca"]) for p in m["pendientes"]] == [
        (debe["id"], "Andrea López", "Anticipo", "3600.00", "pagar"),
        (pagado["id"], "Eva Luna", "Avance", "4800.00", "avisar"),
    ]
    assert m["pendientes"][0]["desde"] and m["pendientes"][0]["folio"] == debe["folio"]


def test_pendientes_pone_primero_a_quien_lleva_mas_tiempo_sin_pagar(client, app):
    nuevo, viejo = nuevo_pedido(client), nuevo_pedido(client)
    with app.state.estado.Sesion() as db:
        db.query(Etapa).filter_by(pedido_id=viejo["id"], orden=1).one().habilitada = ahora() - timedelta(days=9)
        db.commit()
    assert [p["id"] for p in resumen(client)["pendientes"]] == [viejo["id"], nuevo["id"]]


def test_pendientes_descuenta_lo_ya_pagado_de_la_etapa(client, app):
    p = nuevo_pedido(client, {**MESA, "total": "20000", "etapas": [{"nombre": "Todo", "monto": "20000", "al_pagar": ""}]})
    pagar(client, app, cobrar(client, p["token"], 1)["id"])  # CoDi cobra hasta 8,000 por operación
    m = resumen(client)
    assert m["pendientes"][0]["monto"] == m["toca_pagar_mxn"] == "12000.00"


def test_pendientes_sin_cancelados_liquidados_demos_ni_otros_negocios(client, app):
    cancelado = nuevo_pedido(client)
    client.post(f"/api/negocio/pedidos/{cancelado['id']}/cancelar", headers=NEG)
    unico = nuevo_pedido(client, {**MESA, "total": "100", "etapas": [{"nombre": "Pago", "monto": "100", "al_pagar": ""}]})
    pagar(client, app, cobrar(client, unico["token"], 1)["id"])
    client.post("/api/demo", json={"codigo": "JURADO2026"})
    client.post("/api/negocio/pedidos", json=MESA, headers=registrar(client))
    m = resumen(client)
    assert (m["pendientes"], m["pendientes_total"], m["toca_pagar_mxn"]) == ([], 0, "0.00")


def test_pendientes_manda_pocos_pero_suma_todos(client):
    for _ in range(12):
        nuevo_pedido(client)
    m = resumen(client)
    assert len(m["pendientes"]) == 8 and m["pendientes_total"] == 12 and m["toca_pagar_mxn"] == "43200.00"


def test_los_tiempos_de_pago_nunca_son_negativos(client, app):
    """pey manda la hora del pago sin fracciones de segundo, y puede quedar antes de la del cobro."""
    c = cobrar(client, nuevo_pedido(client)["token"], 1)
    pagar(client, app, c["id"])
    with app.state.estado.Sesion() as db:
        cobro = db.get(Cobro, c["id"])
        cobro.pagado = cobro.creado - timedelta(seconds=1)
        cobro.etapa.liquidada = cobro.etapa.habilitada - timedelta(seconds=1)
        db.commit()
    m = resumen(client)
    assert m["mediana_seg_qr_a_pago"] == 0 and m["mediana_seg_etapa_a_pago"] == 0
