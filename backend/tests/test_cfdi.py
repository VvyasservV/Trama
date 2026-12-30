"""Lectura de CFDI: versión 3.3, retenciones, complementos de pago y XML malicioso."""
from decimal import Decimal

import pytest

from app.cfdi.muestras import cfdi_xml, pago_xml
from app.cfdi.parser import CfdiError, parse_cfdi

CFDI_33 = b"""<?xml version="1.0" encoding="UTF-8"?>
<cfdi:Comprobante xmlns:cfdi="http://www.sat.gob.mx/cfd/3" Version="3.3" Serie="B" Folio="7"
  Fecha="2021-05-04T12:00:00" FormaPago="99" SubTotal="1000.00" Moneda="MXN" Total="1101.67"
  TipoDeComprobante="I" MetodoPago="PPD">
  <cfdi:Emisor Rfc="eku9003173c9" Nombre="NEGOCIO DE PRUEBA"/>
  <cfdi:Receptor Rfc="XIA190128J61" Nombre="CLIENTE FICTICIO" UsoCFDI="G03"/>
  <cfdi:Impuestos TotalImpuestosTrasladados="240.00" TotalImpuestosRetenidos="138.33">
    <cfdi:Retenciones>
      <cfdi:Retencion Impuesto="001" Importe="100.00"/>
      <cfdi:Retencion Impuesto="002" Importe="38.33"/>
    </cfdi:Retenciones>
    <cfdi:Traslados>
      <cfdi:Traslado Impuesto="002" TipoFactor="Tasa" TasaOCuota="0.160000" Importe="160.00"/>
      <cfdi:Traslado Impuesto="003" TipoFactor="Tasa" TasaOCuota="0.080000" Importe="80.00"/>
    </cfdi:Traslados>
  </cfdi:Impuestos>
</cfdi:Comprobante>"""


def test_lee_cfdi_33_con_retenciones():
    c = parse_cfdi(CFDI_33, "vieja.xml")
    assert (c.version, c.metodo_pago, c.total) == ("3.3", "PPD", Decimal("1101.67"))
    assert c.emisor_rfc == "EKU9003173C9"  # siempre en mayúsculas
    assert c.uuid is None
    assert (c.iva_trasladado, c.ieps_trasladado) == (Decimal("160.00"), Decimal("80.00"))
    assert (c.isr_retenido, c.iva_retenido) == (Decimal("100.00"), Decimal("38.33"))
    assert (c.total_trasladados, c.total_retenidos) == (Decimal("240.00"), Decimal("138.33"))


def test_lee_complemento_de_pago():
    factura = parse_cfdi(cfdi_xml("f4", "2026-11-15T16:45:00", "10000.00", metodo="PPD"), "f4.xml")
    c = parse_cfdi(pago_xml("p1", "2026-11-28T13:00:00", "f4", "5800.00", "11600.00"), "p1.xml")
    assert c.tipo_nombre == "Pago" and c.monto_pagos == Decimal("5800.00")
    [doc] = c.pagos
    assert doc.uuid == factura.uuid
    assert (doc.imp_pagado, doc.saldo_insoluto, doc.parcialidad) == (Decimal("5800.00"), Decimal("5800.00"), "1")


def test_complemento_en_dolares_se_pasa_a_pesos():
    xml = pago_xml("p2", "2026-11-28T13:00:00", "f4", "100.00", "100.00")
    xml = xml.replace(b'MonedaP="MXN" TipoCambioP="1"', b'MonedaP="USD" TipoCambioP="18.505"')
    assert parse_cfdi(xml, "p2.xml").monto_pagos == Decimal("1850.50")


@pytest.mark.parametrize("dtd, serie", [
    ('<!DOCTYPE x [<!ENTITY e SYSTEM "file:///etc/hostname">]>', "&e;"),
    ('<!DOCTYPE x [<!ENTITY a "aaaa"><!ENTITY b "&a;&a;&a;&a;"><!ENTITY e "&b;&b;&b;&b;">]>', "&e;"),
    ('<!DOCTYPE x SYSTEM "http://127.0.0.1:9/x.dtd">', "A"),
], ids=["entidad-externa", "bomba-de-entidades", "dtd-remota"])
def test_rechaza_dtd_y_entidades(dtd, serie):
    xml = cfdi_xml("mala", "2026-12-01T10:00:00", "100.00").decode()
    xml = xml.replace("?>", f"?>{dtd}", 1).replace('Serie="A"', f'Serie="{serie}"')
    with pytest.raises(CfdiError, match="no permitidas"):
        parse_cfdi(xml.encode(), "mala.xml")


@pytest.mark.parametrize("xml, mensaje", [
    (b"esto no es un xml", "no es un XML"),
    (cfdi_xml("i", "2026-12-01T10:00:00", "100.00").replace(b'Total="116.00"', b'Total="mucho"'), "Importe inv"),
], ids=["texto", "importe"])
def test_xml_que_no_se_puede_leer(xml, mensaje):
    with pytest.raises(CfdiError, match=mensaje):
        parse_cfdi(xml, "x.xml")
