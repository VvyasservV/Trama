"""Facturas que no corresponden, montos raros y texto que rompía el Excel."""
import io

import pytest
from openpyxl import load_workbook
from sqlalchemy import text

from app.cfdi.muestras import cfdi_xml

from .test_accesos import registrar
from .test_carreras import pedido_de
from .test_trama import NEG, cobrar, nuevo_pedido, pagar, pedido_demo, subir_factura

MAXIMO = "9999999999.99"


def factura(semilla="f", fecha="2026-12-01T10:00:00", **cambios):
    datos = {"metodo": "PPD", "total": "12000.00", "iva": "1655.17"} | cambios
    return cfdi_xml(semilla, fecha, "10344.83", **datos)


def excel(client, headers=NEG):
    r = client.get("/api/negocio/exportar.xlsx", headers=headers)
    assert r.status_code == 200, r.text
    return load_workbook(io.BytesIO(r.content))


# ---------------------------------------------------------------- factura

def test_factura_repetida_en_otro_pedido(client):
    a, b = nuevo_pedido(client), nuevo_pedido(client)
    assert subir_factura(client, a["id"], factura()).status_code == 200
    assert subir_factura(client, a["id"], factura()).status_code == 200  # la misma en el mismo pedido
    r = subir_factura(client, b["id"], factura())
    assert r.status_code == 400 and a["folio"] in r.json()["detail"]
    client.post(f"/api/negocio/pedidos/{a['id']}/cancelar", headers=NEG)
    assert subir_factura(client, b["id"], factura()).status_code == 200


@pytest.mark.parametrize("cambios, mensaje", [
    ({"moneda": "USD", "tipo_cambio": "18.5"}, "USD"),
    ({"tipo": "E"}, "Egreso"),
    ({"emisor": ("XIA190128J61", "OTRO NEGOCIO")}, "XIA190128J61"),
])
def test_factura_que_no_sirve_se_rechaza(client, cambios, mensaje):
    p = nuevo_pedido(client)
    r = subir_factura(client, p["id"], factura(**cambios))
    assert r.status_code == 400 and mensaje in r.json()["detail"]
    assert client.get(f"/api/negocio/pedidos/{p['id']}", headers=NEG).json()["factura"] is None


def test_factura_sin_rfc_del_negocio_avisa(client):
    lupita = registrar(client)
    p = client.post("/api/negocio/pedidos", headers=lupita, json={
        "cliente": "Ana", "descripcion": "Ramo", "total": "12000", "etapas": [{"nombre": "Pago", "monto": "12000"}]}).json()

    def subir():
        return client.post(f"/api/negocio/pedidos/{p['id']}/factura", headers=lupita,
                           files={"archivo": ("f.xml", factura(), "text/xml")})
    [aviso] = subir().json()["avisos"]
    assert "RFC" in aviso
    ruta = "/api/negocio/cuenta/rfc"
    assert client.put(ruta, json={"rfc": "no-es-rfc"}, headers=lupita).status_code == 400
    assert client.put(ruta, json={"rfc": " eku9003173c9 "}, headers=lupita).status_code == 200
    assert client.get("/api/negocio/cuenta", headers=lupita).json()["rfc"] == "EKU9003173C9"
    assert subir().json()["avisos"] == []
    client.put(ruta, json={"rfc": "XIA190128J61"}, headers=lupita)
    assert subir().status_code == 400


def test_factura_rfc_del_negocio_principal_va_en_la_configuracion(client):
    assert client.get("/api/negocio/cuenta", headers=NEG).json()["rfc"] == "EKU9003173C9"
    assert client.put("/api/negocio/cuenta/rfc", json={"rfc": "XIA190128J61"}, headers=NEG).status_code == 400


def test_factura_de_la_demo_no_depende_del_rfc_del_negocio(client, app):
    app.state.estado.cfg.negocio_rfc = "XIA190128J61"
    assert subir_factura(client, pedido_demo(client, app)["id"], factura()).status_code == 200


def test_factura_posterior_a_un_pago_avisa(client, app):
    p = nuevo_pedido(client)
    pagar(client, app, cobrar(client, p["token"], 1)["id"])
    [aviso] = subir_factura(client, p["id"], factura(fecha="2099-01-01T10:00:00")).json()["avisos"]
    assert "posterior" in aviso and "contador" in aviso


def test_factura_con_campos_largos_se_guarda(client):
    """La serie admite 25 caracteres y el folio 40: juntos no cabían en la columna."""
    p = nuevo_pedido(client)
    xml = factura().replace(b'Serie="A"', b'Serie="' + b"S" * 25 + b'"')
    xml = xml.replace(b'Folio="', b'Folio="' + b"9" * 36)
    r = subir_factura(client, p["id"], xml)
    assert r.status_code == 200 and len(r.json()["pedido"]["factura"]["serie_folio"]) == 60


def test_factura_con_uuid_invalido(client):
    p = nuevo_pedido(client)
    xml = factura()
    inicio = xml.index(b'UUID="') + 6
    assert subir_factura(client, p["id"], xml[:inicio] + b"x" * 50 + xml[inicio + 36:]).status_code == 400


@pytest.mark.parametrize("total", [b"NaN", b"sNaN", b"Infinity", b"1e30", b"10000000000.00", b"-1"])
def test_factura_con_monto_invalido(client, total):
    p = nuevo_pedido(client)
    r = subir_factura(client, p["id"], factura().replace(b' Total="12000.00"', b' Total="' + total + b'"'))
    assert r.status_code == 400 and "Importe" in r.json()["detail"]


# ---------------------------------------------------------------- pedidos

@pytest.mark.parametrize("monto", ["NaN", "sNaN", "Infinity", "-Infinity", "1e30", "10000000000.00", "99999999999999"])
def test_monto_invalido_en_un_pedido(client, monto):
    r = client.post("/api/negocio/pedidos", headers=NEG, json={
        "cliente": "Ana", "descripcion": "Mesa", "total": monto, "etapas": [{"nombre": "Pago", "monto": monto}]})
    assert r.status_code == 400 and "onto" in r.json()["detail"]


def test_monto_maximo_de_un_pedido(client):
    assert pedido_de(client, MAXIMO)["total"] == MAXIMO


def test_texto_con_caracteres_de_control_se_limpia(client):
    p = client.post("/api/negocio/pedidos", headers=NEG, json={
        "cliente": "Ana\x00 Ruiz", "descripcion": "Mesa\x0bde nogal", "total": "100",
        "etapas": [{"nombre": "Pago\x07", "monto": "100"}]}).json()
    assert (p["cliente"], p["descripcion"], p["etapas"][0]["nombre"]) == ("Ana  Ruiz", "Mesa de nogal", "Pago")
    p = client.post(f"/api/negocio/pedidos/{p['id']}/notas", json={"texto": "Listo\x0b"}, headers=NEG).json()
    assert p["avances"][0]["texto"] == "Listo"


# ---------------------------------------------------------------- Excel

def test_excel_con_texto_que_ya_estaba_guardado(client, app):
    nuevo_pedido(client)
    with app.state.estado.Sesion() as db:
        db.execute(text("UPDATE pedidos SET descripcion = :d"), {"d": "Mesa\x0bde nogal"})
        db.commit()
    assert excel(client)["Pedidos"]["D2"].value == "Mesa de nogal"


@pytest.mark.parametrize("cliente", ['=HYPERLINK("http://malo.mx","ver")', "=1+1", "#N/A"])
def test_excel_no_guarda_formulas(client, cliente):
    client.post("/api/negocio/pedidos", headers=NEG, json={
        "cliente": cliente, "descripcion": "Mesa", "total": "100", "etapas": [{"nombre": "Pago", "monto": "100"}]})
    celda = excel(client)["Pedidos"]["C2"]
    assert celda.data_type == "s" and celda.value == cliente


def test_excel_lleva_las_devoluciones(client, app):
    p = pedido_de(client, "1000")
    pagar(client, app, cobrar(client, p["token"], 1)["id"])
    [pago] = client.get("/api/negocio/pagos", headers=NEG).json()
    client.post(f"/api/negocio/pagos/{pago['id']}/devoluciones", headers=NEG,
                json={"monto": "400", "clave_rastreo": "RASTREO1"})
    wb = excel(client)
    assert wb["Pedidos"]["F2"].value == 600
    fila = [c.value for c in wb["Devoluciones"][2]]
    assert fila[1:] == [p["folio"], "Anticipo", 400, "RASTREO1"]
    assert [c.value for c in wb["Pagos CoDi"][2]][5:7] == [0, 400]
