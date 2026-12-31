"""Las vistas del panel hacen pocas consultas aunque haya muchos pedidos, y las listas largas se piden por partes."""
from contextlib import contextmanager
from datetime import timedelta
from decimal import Decimal

import pytest
from sqlalchemy import event
from sqlalchemy.engine import Engine

from app.db import Cobro, Pago, ahora
from app.pagos import EtapaIn, crear_pedido

from .test_trama import NEG

MAXIMO = 10


@contextmanager
def contar_consultas():
    hechas = []

    def anotar(con, cursor, sql, *_):
        hechas.append(sql)
    event.listen(Engine, "before_cursor_execute", anotar)
    try:
        yield hechas
    finally:
        event.remove(Engine, "before_cursor_execute", anotar)


def sembrar(app, n):
    """Pedidos de dos etapas, la primera pagada con un cobro que trae la imagen del QR."""
    with app.state.estado.Sesion() as db:
        for i in range(n):
            p = crear_pedido(db, f"Cliente {i}", "Mesa", Decimal("200"),
                             [EtapaIn("Anticipo", Decimal("100")), EtapaIn("Final", Decimal("100"))])
            e = p.etapas[0]
            cobro = Cobro(etapa=e, metodo="qr", monto=e.monto, estado="pagado", pey_id=f"qr{i}", num_ref="1",
                          expira=ahora() + timedelta(minutes=10), pagado=ahora(), qr_image="x" * 1000)
            e.pagado, e.estado, e.liquidada = e.monto, "pagada", ahora()
            db.add(Pago(cobro=cobro, transaction_id=f"tx{i}", monto=e.monto, pagado=ahora()))
        db.commit()


@pytest.mark.parametrize("vista", ["pedidos", "pagos", "metricas", "exportar.xlsx"])
def test_consultas_por_vista_del_panel(client, app, vista):
    sembrar(app, 50)
    with contar_consultas() as hechas:
        assert client.get(f"/api/negocio/{vista}", headers=NEG).status_code == 200
    assert len(hechas) <= MAXIMO
    assert not [sql for sql in hechas if "qr_image" in sql]  # pesa varios KB y ahí no se usa


@pytest.mark.parametrize("ruta", ["/api/p/{token}", "/api/p/{token}/estado", "/api/negocio/pedidos/{id}"])
def test_consultas_por_vista_de_un_pedido_con_seis_etapas(client, app, ruta):
    with app.state.estado.Sesion() as db:
        p = crear_pedido(db, "Ana", "Mesa", Decimal("600"), [EtapaIn(f"E{i}", Decimal("100")) for i in range(6)])
        for e in p.etapas:
            db.add(Cobro(etapa=e, metodo="qr", monto=e.monto, estado="pendiente", pey_id=f"qr{e.id}", num_ref="1",
                         expira=ahora() + timedelta(minutes=10), qr_image="x" * 1000))
        db.commit()
        ruta = ruta.format(token=p.token, id=p.id)
    with contar_consultas() as hechas:
        assert client.get(ruta, headers=NEG).status_code == 200
    assert len(hechas) <= MAXIMO
    if ruta.endswith("/estado"):  # la página la pide cada pocos segundos
        assert len(hechas) <= 4 and not [sql for sql in hechas if "qr_image" in sql]


@pytest.mark.parametrize("vista", ["pedidos", "pagos"])
def test_las_listas_largas_se_piden_por_partes_sin_repetir_ni_saltar(client, app, vista):
    sembrar(app, 120)
    vistos, antes_de, partes = [], "", []
    for _ in range(5):
        parte = client.get(f"/api/negocio/{vista}{antes_de}", headers=NEG).json()
        if not parte:
            break
        partes.append(len(parte))
        vistos += [f["id"] for f in parte]
        antes_de = f"?antes_de={vistos[-1]}"
    assert partes == [50, 50, 20]
    assert vistos == sorted(set(vistos), reverse=True) and len(vistos) == 120


def test_antes_de_no_deja_ver_pedidos_de_otro_negocio(client, app):
    from .test_negocios import registrar
    sembrar(app, 3)
    otro = registrar(client)
    assert client.get("/api/negocio/pedidos?antes_de=999", headers=otro).json() == []
    assert client.get("/api/negocio/pagos?antes_de=999", headers=otro).json() == []
