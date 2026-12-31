"""Pagos simultáneos, sobrepagos y esperas largas a pey: cada peso recibido se aplica o queda por devolver."""
import asyncio
import os
import threading
import time
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from unittest.mock import patch

import httpx
import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st
from sqlalchemy import select

from app.db import Cobro, Etapa, Pedido
from app.pagos import procesar_evento

from .test_trama import MESA, NEG, cobrar, firmar, nuevo_pedido, pagar

UNA_ETAPA = {"cliente": "Fábrica Sur", "descripcion": "Lote de sillas"}
TELEFONO = "5512345678"


def pedido_de(client, total):
    return nuevo_pedido(client, {**UNA_ETAPA, "total": total, "etapas": [{"nombre": "Anticipo", "monto": total}]})


def pey_lento(app, segundos):
    """Agrega latencia a las consultas, para que otras peticiones avancen durante la espera."""
    pey = app.state.estado.pey
    for nombre in ("transaccion", "transacciones_qr", "crear_qr"):
        def envolver(original):
            async def lenta(*args):
                await asyncio.sleep(segundos)
                return await original(*args)
            return lenta
        setattr(pey, nombre, envolver(getattr(pey, nombre)))


def pago_en_pey(app, cobro_id, monto=None):
    """El cliente paga en su banco. Regresa el evento que mandaría pey, todavía sin enviarlo."""
    with app.state.estado.Sesion() as db:
        evento = app.state.estado.pey.simular_pago(db.get(Cobro, cobro_id).pey_id)
    if monto is not None:
        app.state.estado.pey.transacciones[evento["transactionId"]]["amount"] = float(monto)
    return evento


def vencer(app, cobro_id):
    with app.state.estado.Sesion() as db:
        db.get(Cobro, cobro_id).expira = datetime.now(timezone.utc) - timedelta(seconds=1)
        db.commit()


def a_la_vez(app, *peticiones):
    """Manda todas las peticiones juntas. Cada una es (método, ruta, argumentos de httpx)."""
    async def correr():
        transporte = httpx.ASGITransport(app=app, raise_app_exceptions=False)
        async with httpx.AsyncClient(transport=transporte, base_url="http://prueba") as c:
            return await asyncio.gather(*(c.request(m, r, **kw) for m, r, kw in peticiones))
    return asyncio.run(correr())


def aviso(evento, msg_id):
    cuerpo, headers = firmar(evento, msg_id)
    return "POST", "/api/webhooks/pey", {"content": cuerpo, "headers": headers}


def cuentas(client, pedido):
    """(aplicado, por devolver, recibido, por cobrar) según lo que ve el negocio."""
    detalle = client.get(f"/api/negocio/pedidos/{pedido['id']}", headers=NEG).json()
    pagos = [p for p in client.get("/api/negocio/pagos", headers=NEG).json() if p["folio"] == pedido["folio"]]
    return (Decimal(detalle["cobrado"]), sum((Decimal(p["por_devolver"]) for p in pagos), Decimal(0)),
            sum((Decimal(p["monto"]) for p in pagos), Decimal(0)), Decimal(detalle["por_cobrar"]))


# ---------------------------------------------------------------- sobrepago

def test_sobrepago_con_qr_y_push_vivos_aparta_lo_que_sobra(client, app):
    p = pedido_de(client, "12000")
    qr = cobrar(client, p["token"], 1)
    push = cobrar(client, p["token"], 1, metodo="push", telefono=TELEFONO)
    pagar(client, app, qr["id"])
    pagar(client, app, push["id"])
    assert cuentas(client, p) == (12000, 4000, 16000, 0)
    assert client.get("/api/negocio/metricas", headers=NEG).json()["devoluciones_pendientes"] == 1


def test_sobrepago_no_infla_los_complementos(client, app):
    """El importe del REP es lo aplicado a la factura, no lo que entró al banco."""
    from app.cfdi.muestras import cfdi_xml

    p = pedido_de(client, "12000")
    xml = cfdi_xml("sobrepago", "2026-12-01T10:00:00", "10344.83", metodo="PPD", total="12000.00", iva="1655.17")
    client.post(f"/api/negocio/pedidos/{p['id']}/factura", files={"archivo": ("f.xml", xml, "text/xml")}, headers=NEG)
    qr = cobrar(client, p["token"], 1)
    push = cobrar(client, p["token"], 1, metodo="push", telefono=TELEFONO)
    pagar(client, app, qr["id"])
    pagar(client, app, push["id"])
    assert client.get("/api/negocio/metricas", headers=NEG).json()["recibido_codi_mxn"] == "12000.00"
    reps = client.get(f"/api/negocio/pedidos/{p['id']}", headers=NEG).json()["complementos"]
    assert [(r["importe_pagado"], r["saldo_insoluto"]) for r in reps] == [("8000.00", "4000.00"), ("4000.00", "0.00")]


# ---------------------------------------------------------------- carreras

def test_carrera_dos_partes_de_la_misma_etapa_se_suman(client, app):
    p = pedido_de(client, "20000")
    qr = cobrar(client, p["token"], 1)
    push = cobrar(client, p["token"], 1, metodo="push", telefono=TELEFONO)
    eventos = [pago_en_pey(app, c["id"]) for c in (qr, push)]
    pey_lento(app, 0.05)
    respuestas = a_la_vez(app, *(aviso(e, f"m{i}") for i, e in enumerate(eventos)))
    assert [r.json()["resultado"] for r in respuestas] == ["pagado", "pagado"]
    assert cuentas(client, p) == (16000, 0, 16000, 4000)


def test_carrera_el_mismo_qr_pagado_dos_veces_aparta_el_segundo(client, app):
    p = nuevo_pedido(client)
    qr = cobrar(client, p["token"], 1)
    eventos = [pago_en_pey(app, qr["id"]) for _ in range(2)]
    pey_lento(app, 0.05)
    respuestas = a_la_vez(app, *(aviso(e, f"m{i}") for i, e in enumerate(eventos)))
    assert sorted(r.json()["resultado"] for r in respuestas) == ["pagado", "para devolver"]
    assert cuentas(client, p) == (3600, 3600, 7200, 8400)


def test_carrera_webhook_repetido_y_visita_registran_un_solo_pago(client, app):
    p = nuevo_pedido(client)
    qr = cobrar(client, p["token"], 1)
    evento = pago_en_pey(app, qr["id"])
    vencer(app, qr["id"])  # así la visita también le pregunta a pey
    pey_lento(app, 0.05)
    visita = ("GET", f"/api/p/{p['token']}", {})
    respuestas = a_la_vez(app, aviso(evento, "m1"), visita, aviso(evento, "m1"), aviso(evento, "m2"), visita)
    assert [r.status_code for r in respuestas] == [200] * 5
    assert cuentas(client, p) == (3600, 0, 3600, 8400)


def test_carrera_cancelar_mientras_se_confirma_el_pago(client, app):
    p = nuevo_pedido(client)
    evento = pago_en_pey(app, cobrar(client, p["token"], 1)["id"])
    pey_lento(app, 0.3)
    respuestas = a_la_vez(app, aviso(evento, "m1"),
                          ("POST", f"/api/negocio/pedidos/{p['id']}/cancelar", {"headers": NEG}))
    assert [r.status_code for r in respuestas] == [200, 200]
    assert respuestas[0].json()["resultado"] == "para devolver"
    assert cuentas(client, p)[:3] == (0, 3600, 3600)


solo_postgres = pytest.mark.skipif(not os.environ.get("TEST_DATABASE_URL"),
                                   reason="SQLite no tiene candados por fila")


@solo_postgres
def test_carrera_entre_procesos_espera_el_candado(client, app):
    """Otro proceso ya abonó $8,000 pero no ha hecho commit: este pago debe esperarlo y sumar encima."""
    estado = app.state.estado
    p = pedido_de(client, "20000")
    evento = pago_en_pey(app, cobrar(client, p["token"], 1)["id"])

    def otro_proceso():
        with estado.Sesion() as db:
            asyncio.run(procesar_evento(db, estado.pey, estado.cifrador, "m1", evento))

    with estado.Sesion() as db:
        db.scalar(select(Pedido).where(Pedido.id == p["id"]).with_for_update())
        db.scalar(select(Etapa).where(Etapa.pedido_id == p["id"])).pagado += Decimal("8000")
        db.flush()
        hilo = threading.Thread(target=otro_proceso)
        hilo.start()
        hilo.join(0.5)
        assert hilo.is_alive()
        db.commit()
    hilo.join(10)
    assert not hilo.is_alive()
    with estado.Sesion() as db:
        assert db.scalar(select(Etapa.pagado).where(Etapa.pedido_id == p["id"])) == 16000


@solo_postgres
def test_carrera_cancelar_espera_al_pago_que_se_esta_guardando(client, app):
    p = pedido_de(client, "8000")
    respuestas = []

    def cancelar():
        respuestas.append(client.post(f"/api/negocio/pedidos/{p['id']}/cancelar", headers=NEG))

    with app.state.estado.Sesion() as db:
        db.scalar(select(Pedido).where(Pedido.id == p["id"]).with_for_update())
        db.scalar(select(Etapa).where(Etapa.pedido_id == p["id"])).pagado = Decimal("8000")
        db.flush()
        hilo = threading.Thread(target=cancelar)
        hilo.start()
        hilo.join(0.5)
        assert hilo.is_alive()
        db.commit()
    hilo.join(10)
    assert respuestas[0].status_code == 400 and "ya tiene pagos" in respuestas[0].json()["detail"]


# ---------------------------------------------------------------- pool de conexiones

@pytest.fixture
def pool_impaciente(app):
    """Sin esto, cada fallo tardaría 30 s."""
    estado = app.state.estado
    for sesion in (estado.Sesion, getattr(estado, "SesionAsync", estado.Sesion)):
        sesion.kw["bind"].pool._timeout = 0.5


def test_pool_no_se_agota_con_visitas_mientras_pey_tarda(client, app, pool_impaciente):
    p = nuevo_pedido(client)
    vencer(app, cobrar(client, p["token"], 1)["id"])
    pey_lento(app, 0.3)
    inicio = time.perf_counter()
    respuestas = a_la_vez(app, *[("GET", f"/api/p/{p['token']}", {})] * 20)
    assert [r.status_code for r in respuestas] == [200] * 20
    assert time.perf_counter() - inicio < 2


def test_pool_no_se_agota_con_webhooks_mientras_pey_tarda(client, app, pool_impaciente):
    pedidos = [nuevo_pedido(client) for _ in range(20)]
    eventos = [pago_en_pey(app, cobrar(client, p["token"], 1)["id"]) for p in pedidos]
    pey_lento(app, 0.3)
    respuestas = a_la_vez(app, *(aviso(e, f"m{i}") for i, e in enumerate(eventos)))
    assert [r.status_code for r in respuestas] == [200] * 20
    assert client.get("/api/negocio/metricas", headers=NEG).json()["cobrado_mxn"] == "72000.00"


def test_pool_no_se_agota_al_crear_cobros_mientras_pey_tarda(client, app, pool_impaciente):
    pedidos = [nuevo_pedido(client, MESA) for _ in range(20)]
    pey_lento(app, 0.3)
    respuestas = a_la_vez(app, *(("POST", f"/api/p/{p['token']}/etapas/1/cobro", {"json": {"metodo": "qr"}})
                                 for p in pedidos))
    assert [r.status_code for r in respuestas] == [200] * 20


def test_pool_el_panel_no_deja_sin_conexiones_a_los_clientes(client, app, pool_impaciente):
    p = nuevo_pedido(client)
    vencer(app, cobrar(client, p["token"], 1)["id"])
    pey_lento(app, 0.05)
    visitas = [("GET", f"/api/p/{p['token']}", {})] * 30
    panel = [("GET", "/api/negocio/metricas", {"headers": NEG})] * 30
    respuestas = a_la_vez(app, *(x for par in zip(visitas, panel) for x in par))
    assert [r.status_code for r in respuestas[::2]] == [200] * 30


# ---------------------------------------------------------------- propiedad

PAGOS = st.lists(st.tuples(st.sampled_from(["qr", "push"]),
                           st.sampled_from(["-0.01", "0", "0.01", "150.50"]),  # diferencia contra lo cobrado
                           st.booleans()),  # ¿pey repite el aviso?
                 min_size=1, max_size=5)


@patch("app.pagos.MAX_PUSH_DIA", 1_000_000)  # todos los ejemplos usan el mismo celular
@settings(max_examples=40, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(total=st.sampled_from(["0.01", "3600.00", "8000.01", "12000.00", "20000.00"]), pagos=PAGOS)
def test_propiedad_lo_recibido_es_lo_aplicado_mas_lo_que_se_devuelve(client, app, total, pagos):
    p = pedido_de(client, total)
    avisos, recibido = [], Decimal(0)
    for i, (metodo, diferencia, repetido) in enumerate(pagos):
        c = cobrar(client, p["token"], 1, metodo=metodo, telefono=TELEFONO)
        vencer(app, c["id"])  # un cobro vencido todavía se puede pagar; así conviven varios
        monto = Decimal(c["monto"]) + Decimal(diferencia)
        evento = pago_en_pey(app, c["id"], monto)
        recibido += monto
        avisos += [aviso(evento, f"{p['token']}-{i}-{n}") for n in range(1 + repetido)]
    assert {r.status_code for r in a_la_vez(app, *avisos)} == {200}
    aplicado, por_devolver, registrado, por_cobrar = cuentas(client, p)
    assert registrado == recibido
    assert aplicado + por_devolver == recibido
    assert por_cobrar == Decimal(total) - aplicado >= 0
