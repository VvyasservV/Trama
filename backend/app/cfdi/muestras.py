"""Genera CFDI sintéticos para pruebas y para la demo.

Los RFC son de prueba y los nombres son inventados. Los XML no están
sellados por el SAT: sirven para probar la lectura, no son facturas reales.
"""
from __future__ import annotations

import uuid as uuidlib
import zlib
from decimal import Decimal
from xml.sax.saxutils import quoteattr

MI_RFC = "EKU9003173C9"
MI_NOMBRE = "MI NEGOCIO DE PRUEBA"
CLIENTES = [
    ("XIA190128J61", "CLIENTE FICTICIO UNO"),
    ("H&E951128469", "CLIENTE FICTICIO DOS"),
    ("URE180429TM6", "CLIENTE FICTICIO TRES"),
]


def _uuid(semilla: str) -> str:
    return str(uuidlib.uuid5(uuidlib.NAMESPACE_URL, f"trama-demo/{semilla}")).upper()


def cfdi_xml(
    semilla: str,
    fecha: str,
    subtotal: str,
    tipo: str = "I",
    metodo: str = "PUE",
    receptor: tuple[str, str] = CLIENTES[0],
    emisor: tuple[str, str] = (MI_RFC, MI_NOMBRE),
    total: str | None = None,
    iva: str | None = None,
    moneda: str = "MXN",
    tipo_cambio: str | None = None,
    con_timbre: bool = True,
) -> bytes:
    sub = Decimal(subtotal)
    iva_calc = Decimal(iva) if iva is not None else (sub * Decimal("0.16")).quantize(Decimal("0.01"))
    tot = Decimal(total) if total is not None else sub + iva_calc
    tc = f' TipoCambio="{tipo_cambio}"' if tipo_cambio else ""
    timbre = (
        f'<cfdi:Complemento><tfd:TimbreFiscalDigital Version="1.1" UUID="{_uuid(semilla)}" '
        f'FechaTimbrado="{fecha}" RfcProvCertif="SPR190613I52" SelloCFD="x" NoCertificadoSAT="0" SelloSAT="x"/>'
        f"</cfdi:Complemento>"
        if con_timbre else ""
    )
    forma = "99" if metodo == "PPD" else "03"
    folio = zlib.crc32(semilla.encode()) % 9000 + 1000
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<cfdi:Comprobante xmlns:cfdi="http://www.sat.gob.mx/cfd/4" '
        'xmlns:tfd="http://www.sat.gob.mx/TimbreFiscalDigital" '
        f'Version="4.0" Serie="A" Folio="{folio}" Fecha="{fecha}" '
        f'FormaPago="{forma}" SubTotal="{sub:.2f}" Moneda="{moneda}"{tc} Total="{tot:.2f}" '
        f'TipoDeComprobante="{tipo}" Exportacion="01" MetodoPago="{metodo}" LugarExpedicion="04369">'
        f'<cfdi:Emisor Rfc={quoteattr(emisor[0])} Nombre={quoteattr(emisor[1])} RegimenFiscal="626"/>'
        f'<cfdi:Receptor Rfc={quoteattr(receptor[0])} Nombre={quoteattr(receptor[1])} '
        'DomicilioFiscalReceptor="04369" RegimenFiscalReceptor="601" UsoCFDI="G03"/>'
        '<cfdi:Conceptos><cfdi:Concepto ClaveProdServ="80101500" Cantidad="1" ClaveUnidad="E48" '
        f'Descripcion="Servicio de prueba" ValorUnitario="{sub:.2f}" Importe="{sub:.2f}" ObjetoImp="02"/>'
        "</cfdi:Conceptos>"
        f'<cfdi:Impuestos TotalImpuestosTrasladados="{iva_calc:.2f}"><cfdi:Traslados>'
        f'<cfdi:Traslado Base="{sub:.2f}" Impuesto="002" TipoFactor="Tasa" TasaOCuota="0.160000" Importe="{iva_calc:.2f}"/>'
        "</cfdi:Traslados></cfdi:Impuestos>"
        f"{timbre}</cfdi:Comprobante>"
    ).encode()


def pago_xml(semilla: str, fecha: str, factura_semilla: str, pagado: str, saldo_anterior: str,
             receptor: tuple[str, str] = CLIENTES[1]) -> bytes:
    pag = Decimal(pagado)
    ant = Decimal(saldo_anterior)
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<cfdi:Comprobante xmlns:cfdi="http://www.sat.gob.mx/cfd/4" '
        'xmlns:tfd="http://www.sat.gob.mx/TimbreFiscalDigital" xmlns:pago20="http://www.sat.gob.mx/Pagos20" '
        f'Version="4.0" Serie="P" Folio="1" Fecha="{fecha}" SubTotal="0" Moneda="XXX" Total="0" '
        'TipoDeComprobante="P" Exportacion="01" LugarExpedicion="04369">'
        f'<cfdi:Emisor Rfc="{MI_RFC}" Nombre="{MI_NOMBRE}" RegimenFiscal="626"/>'
        f'<cfdi:Receptor Rfc={quoteattr(receptor[0])} Nombre={quoteattr(receptor[1])} DomicilioFiscalReceptor="04369" '
        'RegimenFiscalReceptor="601" UsoCFDI="CP01"/>'
        '<cfdi:Conceptos><cfdi:Concepto ClaveProdServ="84111506" Cantidad="1" ClaveUnidad="ACT" '
        'Descripcion="Pago" ValorUnitario="0" Importe="0" ObjetoImp="01"/></cfdi:Conceptos>'
        '<cfdi:Complemento>'
        f'<pago20:Pagos Version="2.0"><pago20:Totales MontoTotalPagos="{pag:.2f}"/>'
        f'<pago20:Pago FechaPago="{fecha}" FormaDePagoP="03" MonedaP="MXN" TipoCambioP="1" Monto="{pag:.2f}">'
        f'<pago20:DoctoRelacionado IdDocumento="{_uuid(factura_semilla)}" MonedaDR="MXN" EquivalenciaDR="1" '
        f'NumParcialidad="1" ImpSaldoAnt="{ant:.2f}" ImpPagado="{pag:.2f}" ImpSaldoInsoluto="{ant - pag:.2f}" ObjetoImpDR="01"/>'
        "</pago20:Pago></pago20:Pagos>"
        f'<tfd:TimbreFiscalDigital Version="1.1" UUID="{_uuid(semilla)}" FechaTimbrado="{fecha}" '
        'RfcProvCertif="SPR190613I52" SelloCFD="x" NoCertificadoSAT="0" SelloSAT="x"/>'
        "</cfdi:Complemento></cfdi:Comprobante>"
    ).encode()


def lote_demo() -> list[tuple[str, bytes]]:
    """Un lote con casos típicos: normales, duplicado, PPD sin pago, IVA mal, etc."""
    return [
        ("factura_001.xml", cfdi_xml("f1", "2026-11-03T10:15:00", "1500.00")),
        ("factura_002.xml", cfdi_xml("f2", "2026-11-07T12:00:00", "820.00", receptor=CLIENTES[1])),
        ("factura_003.xml", cfdi_xml("f3", "2026-11-12T09:30:00", "4300.00", receptor=CLIENTES[2])),
        ("factura_004_ppd.xml", cfdi_xml("f4", "2026-11-15T16:45:00", "10000.00", metodo="PPD", receptor=CLIENTES[1])),
        ("factura_005_ppd.xml", cfdi_xml("f5", "2026-11-20T11:10:00", "2500.00", metodo="PPD", receptor=CLIENTES[2])),
        ("pago_factura_004.xml", pago_xml("p1", "2026-11-28T13:00:00", "f4", "5800.00", "11600.00")),
        ("factura_006_iva_mal.xml", cfdi_xml("f6", "2026-11-22T10:00:00", "1000.00", iva="150.00", receptor=CLIENTES[2])),
        ("factura_007_usd.xml", cfdi_xml("f7", "2026-11-25T18:20:00", "300.00", moneda="USD", tipo_cambio="18.50")),
        ("nota_credito_001.xml", cfdi_xml("e1", "2026-11-26T09:00:00", "200.00", tipo="E")),
        ("factura_001_copia.xml", cfdi_xml("f1", "2026-11-03T10:15:00", "1500.00")),
        ("sin_timbre.xml", cfdi_xml("x1", "2026-11-29T10:00:00", "999.00", con_timbre=False)),
        ("no_es_xml.xml", b"esto no es un xml"),
    ]
