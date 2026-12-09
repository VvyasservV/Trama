"""Pedidos por etapas, cobros y pagos contra un pey falso."""
from decimal import Decimal

import pytest

from trama_wc.logica import ErrorTrama
from trama_wc.pey import PeyError

ETAPAS = [{"nombre": "Anticipo", "monto": "3600"}, {"nombre": "Avance", "monto": "4800"},
          {"nombre": "Liquidación", "monto": "3600"}]


def test_registro_guarda_llaves_cifradas(servicio, tienda):
    assert tienda["pey_key"] != "sk_live_prueba"
    assert "sk_live_prueba" not in str(tienda)
    assert servicio.d.descifrar(tienda["pey_key"], tienda["tid"]) == "sk_live_prueba"


def test_token_equivocado_no_entra(servicio, tienda):
    with pytest.raises(ErrorTrama):
        servicio.autenticar(tienda["tid"] + ".otro")
    with pytest.raises(ErrorTrama):
        servicio.autenticar(None)


def test_las_etapas_deben_sumar_el_total(servicio, tienda):
    with pytest.raises(ErrorTrama, match="suman"):
        servicio.crear_pedido(tienda, "101", "12000", ETAPAS[:2])


def test_pedido_sin_etapas_es_un_solo_pago(servicio, tienda):
    p = servicio.crear_pedido(tienda, "100", "499.90", [])
    assert [e["nombre"] for e in p["etapas"]] == ["Pago total"]
    assert p["etapas"][0]["estado"] == "por_cobrar"


def test_reintento_identico_regresa_el_mismo_pedido(servicio, tienda):
    a = servicio.crear_pedido(tienda, "101", "12000", ETAPAS)
    b = servicio.crear_pedido(tienda, "101", "12000", ETAPAS)
    assert a["ref"] == b["ref"]
    with pytest.raises(ErrorTrama):
        servicio.crear_pedido(tienda, "101", "500", [])


def test_flujo_completo_por_etapas(servicio, tienda, pey):
    servicio.crear_pedido(tienda, "101", "12000", ETAPAS)
    c = servicio.crear_cobro(tienda, "101")
    assert c["monto"] == "3600.00" and c["qr_string"]
    assert pey.llaves_usadas == ["sk_live_prueba"]
    assert pey.cobros[servicio.d.cobro(c["id"])["pey_id"]]["concepto"].startswith("Pedido 101 Anticipo")

    evento = pey.pagar(servicio.d.cobro(c["id"])["pey_id"])
    assert servicio.procesar_webhook(tienda, "msg_1", evento) == "pagado"
    p = servicio.consultar_pedido(tienda, "101")
    assert [e["estado"] for e in p["etapas"]] == ["pagada", "pendiente", "pendiente"]
    assert p["pagado"] == "3600.00" and not p["liquidado"]
    assert servicio.avisos and b"etapa_pagada" in servicio.avisos[-1][1]

    # La segunda etapa no se cobra hasta que la tienda la habilita
    with pytest.raises(ErrorTrama):
        servicio.crear_cobro(tienda, "101")
    with pytest.raises(ErrorTrama, match="anteriores"):
        servicio.habilitar_etapa(tienda, "101", 3)
    for orden in (2, 3):
        servicio.habilitar_etapa(tienda, "101", orden)
        c = servicio.crear_cobro(tienda, "101")
        evento = pey.pagar(servicio.d.cobro(c["id"])["pey_id"])
        assert servicio.procesar_webhook(tienda, f"msg_{orden}", evento) == "pagado"
    p = servicio.consultar_pedido(tienda, "101")
    assert p["liquidado"] and p["pagado"] == "12000.00"


def test_no_duplica_cobros_vigentes(servicio, tienda, pey):
    servicio.crear_pedido(tienda, "102", "100", [])
    a = servicio.crear_cobro(tienda, "102")
    b = servicio.crear_cobro(tienda, "102")
    assert a["id"] == b["id"] and len(pey.cobros) == 1
    assert servicio.consultar_pedido(tienda, "102")["cobro_vigente"]["id"] == a["id"]


def test_webhook_duplicado_y_transaccion_repetida(servicio, tienda, pey):
    servicio.crear_pedido(tienda, "103", "100", [])
    c = servicio.d.cobro(servicio.crear_cobro(tienda, "103")["id"])
    evento = pey.pagar(c["pey_id"])
    assert servicio.procesar_webhook(tienda, "msg_a", evento) == "pagado"
    assert servicio.procesar_webhook(tienda, "msg_a", evento) == "duplicado"
    assert servicio.procesar_webhook(tienda, "msg_b", evento) == "duplicada"
    assert servicio.consultar_pedido(tienda, "103")["pagado"] == "100.00"


def test_pago_incompleto_queda_para_devolver(servicio, tienda, pey):
    servicio.crear_pedido(tienda, "104", "100", [])
    c = servicio.d.cobro(servicio.crear_cobro(tienda, "104")["id"])
    evento = pey.pagar(c["pey_id"], monto=Decimal("40"))
    assert servicio.procesar_webhook(tienda, "msg_x", evento) == "para devolver"
    p = servicio.consultar_pedido(tienda, "104")
    assert p["etapas"][0]["estado"] == "por_cobrar"
    assert p["por_devolver"][0]["monto"] == "40.00"


def test_pago_de_mas_abona_lo_cobrado_y_aparta_el_excedente(servicio, tienda, pey):
    servicio.crear_pedido(tienda, "111", "100", [])
    c = servicio.d.cobro(servicio.crear_cobro(tienda, "111")["id"])
    evento = pey.pagar(c["pey_id"], monto=Decimal("130"))
    assert servicio.procesar_webhook(tienda, "mm", evento) == "pagado"
    p = servicio.consultar_pedido(tienda, "111")
    assert p["pagado"] == "100.00" and p["liquidado"]
    assert p["por_devolver"][0]["monto"] == "30.00"


def test_moneda_distinta_no_se_aplica(servicio, tienda, pey):
    servicio.crear_pedido(tienda, "105", "100", [])
    c = servicio.d.cobro(servicio.crear_cobro(tienda, "105")["id"])
    evento = pey.pagar(c["pey_id"], moneda="USD")
    assert servicio.procesar_webhook(tienda, "m", evento) == "para devolver"


def test_webhook_no_toca_cobros_de_otra_tienda(servicio, tienda, pey):
    otra = servicio.autenticar(servicio.registrar_tienda("Otra", "sk_otra")["token"])
    servicio.crear_pedido(otra, "1", "100", [])
    c = servicio.d.cobro(servicio.crear_cobro(otra, "1")["id"])
    evento = pey.pagar(c["pey_id"])
    assert servicio.procesar_webhook(tienda, "m1", evento) == "cobro desconocido"
    assert servicio.consultar_pedido(otra, "1")["pagado"] == "0.00"


def test_si_pey_aun_no_confirma_se_reintenta(servicio, tienda, pey):
    servicio.crear_pedido(tienda, "106", "100", [])
    c = servicio.d.cobro(servicio.crear_cobro(tienda, "106")["id"])
    evento = pey.pagar(c["pey_id"])
    pey.transacciones[evento["transactionId"]]["status"] = "PENDING"
    with pytest.raises(PeyError):
        servicio.procesar_webhook(tienda, "m2", evento)
    pey.transacciones[evento["transactionId"]]["status"] = "PAID"
    assert servicio.procesar_webhook(tienda, "m2", evento) == "pagado"


def test_barrido_rescata_pago_sin_webhook(servicio, tienda, pey):
    servicio.crear_pedido(tienda, "107", "100", [])
    cid = servicio.crear_cobro(tienda, "107")["id"]
    c = servicio.d.cobro(cid)
    pey.pagar(c["pey_id"])  # pagó, pero el webhook nunca llegó
    servicio.d.tabla.update_item(Key={"pk": f"COBRO#{cid}", "sk": "META"},
                                 UpdateExpression="SET expira = :e, gsi2sk = :e",
                                 ExpressionAttributeValues={":e": "2020-01-01T00:00:00Z"})
    assert servicio.barrido() == {"pagado": 1}
    assert servicio.consultar_pedido(tienda, "107")["liquidado"]
    assert servicio.barrido() == {}


def test_barrido_expira_cobro_no_pagado(servicio, tienda):
    servicio.crear_pedido(tienda, "108", "100", [])
    cid = servicio.crear_cobro(tienda, "108")["id"]
    servicio.d.tabla.update_item(Key={"pk": f"COBRO#{cid}", "sk": "META"},
                                 UpdateExpression="SET expira = :e, gsi2sk = :e",
                                 ExpressionAttributeValues={":e": "2020-01-01T00:00:00Z"})
    assert servicio.barrido() == {"expirado": 1}
    assert servicio.d.cobro(cid)["estado"] == "expirado"


def test_push_valida_celular(servicio, tienda, pey):
    servicio.crear_pedido(tienda, "109", "100", [])
    with pytest.raises(ErrorTrama, match="10 dígitos"):
        servicio.crear_cobro(tienda, "109", "push", "123")
    c = servicio.crear_cobro(tienda, "109", "push", "5512345678")
    evento = pey.pagar(servicio.d.cobro(c["id"])["pey_id"])
    assert servicio.procesar_webhook(tienda, "mp", evento) == "pagado"


def test_error_de_codi_no_activo_se_explica(servicio, tienda, pey):
    servicio.crear_pedido(tienda, "110", "100", [])
    pey.fallar_con = PeyError("API key does not have CoDi enabled", "INVALID_STATE", "req1", 400)
    with pytest.raises(ErrorTrama, match="activando"):
        servicio.crear_cobro(tienda, "110")
