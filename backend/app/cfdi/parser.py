"""Lectura segura de CFDI (3.3 y 4.0).

Solo usa la información que viene dentro del XML. No consulta al SAT,
así que no puede saber si una factura fue cancelada.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from xml.etree.ElementTree import Element

from defusedxml import ElementTree as SafeET
from defusedxml.common import DefusedXmlException

from ..textos import leer_decimal

NS_CFDI = {
    "4.0": "http://www.sat.gob.mx/cfd/4",
    "3.3": "http://www.sat.gob.mx/cfd/3",
}
NS_TFD = "http://www.sat.gob.mx/TimbreFiscalDigital"
NS_PAGOS = ["http://www.sat.gob.mx/Pagos20", "http://www.sat.gob.mx/Pagos"]

IMPUESTO_ISR = "001"
IMPUESTO_IVA = "002"
IMPUESTO_IEPS = "003"

TIPOS = {
    "I": "Ingreso",
    "E": "Egreso",
    "T": "Traslado",
    "P": "Pago",
    "N": "Nómina",
}

CERO = Decimal("0")


class CfdiError(Exception):
    """El archivo no se pudo leer como CFDI."""


def _dec(valor: str | None) -> Decimal:
    if valor is None or valor == "":
        return CERO
    numero = leer_decimal(valor)
    if numero is None or numero < 0:
        raise CfdiError(f"Importe inválido: {valor[:30]!r}")
    return numero


@dataclass
class Traslado:
    impuesto: str
    base: Decimal
    tasa: Decimal | None
    importe: Decimal
    tipo_factor: str


@dataclass
class DoctoPagado:
    uuid: str
    imp_pagado: Decimal
    saldo_insoluto: Decimal | None
    parcialidad: str


@dataclass
class Cfdi:
    archivo: str
    version: str
    uuid: str | None
    fecha: str
    serie: str
    folio: str
    tipo: str
    metodo_pago: str
    forma_pago: str
    moneda: str
    tipo_cambio: Decimal
    subtotal: Decimal
    descuento: Decimal
    total: Decimal
    emisor_rfc: str
    emisor_nombre: str
    receptor_rfc: str
    receptor_nombre: str
    uso_cfdi: str
    iva_trasladado: Decimal = CERO
    ieps_trasladado: Decimal = CERO
    iva_retenido: Decimal = CERO
    isr_retenido: Decimal = CERO
    total_trasladados: Decimal = CERO
    total_retenidos: Decimal = CERO
    traslados: list[Traslado] = field(default_factory=list)
    pagos: list[DoctoPagado] = field(default_factory=list)
    monto_pagos: Decimal = CERO

    @property
    def tipo_nombre(self) -> str:
        return TIPOS.get(self.tipo, self.tipo)

    @property
    def mes(self) -> str:
        return self.fecha[:7]

    def en_mxn(self, valor: Decimal) -> Decimal:
        if self.moneda in ("MXN", "XXX", ""):
            return valor
        return (valor * self.tipo_cambio).quantize(Decimal("0.01"))


def _hijo(nodo: Element, ns: str, nombre: str) -> Element | None:
    return nodo.find(f"{{{ns}}}{nombre}")


def _sumar_impuestos_comprobante(raiz: Element, ns: str, cfdi: Cfdi) -> None:
    """Toma los impuestos del nodo Impuestos del comprobante (nivel global)."""
    impuestos = _hijo(raiz, ns, "Impuestos")
    if impuestos is None:
        return
    cfdi.total_trasladados = _dec(impuestos.get("TotalImpuestosTrasladados"))
    cfdi.total_retenidos = _dec(impuestos.get("TotalImpuestosRetenidos"))

    traslados = _hijo(impuestos, ns, "Traslados")
    if traslados is not None:
        for t in traslados.findall(f"{{{ns}}}Traslado"):
            tasa = t.get("TasaOCuota")
            tr = Traslado(
                impuesto=t.get("Impuesto", ""),
                # En CFDI 3.3 el nivel global no trae Base
                base=_dec(t.get("Base")),
                tasa=_dec(tasa) if tasa else None,
                importe=_dec(t.get("Importe")),
                tipo_factor=t.get("TipoFactor", ""),
            )
            cfdi.traslados.append(tr)
            if tr.impuesto == IMPUESTO_IVA:
                cfdi.iva_trasladado += tr.importe
            elif tr.impuesto == IMPUESTO_IEPS:
                cfdi.ieps_trasladado += tr.importe

    retenciones = _hijo(impuestos, ns, "Retenciones")
    if retenciones is not None:
        for r in retenciones.findall(f"{{{ns}}}Retencion"):
            importe = _dec(r.get("Importe"))
            if r.get("Impuesto") == IMPUESTO_IVA:
                cfdi.iva_retenido += importe
            elif r.get("Impuesto") == IMPUESTO_ISR:
                cfdi.isr_retenido += importe


def _leer_pagos(complemento: Element, cfdi: Cfdi) -> None:
    for ns_p in NS_PAGOS:
        pagos = complemento.find(f"{{{ns_p}}}Pagos")
        if pagos is None:
            continue
        for pago in pagos.findall(f"{{{ns_p}}}Pago"):
            monto = _dec(pago.get("Monto"))
            moneda_p = pago.get("MonedaP", "MXN")
            tc = _dec(pago.get("TipoCambioP")) if pago.get("TipoCambioP") else Decimal("1")
            cfdi.monto_pagos += monto if moneda_p == "MXN" else (monto * tc).quantize(Decimal("0.01"))
            for doc in pago.findall(f"{{{ns_p}}}DoctoRelacionado"):
                saldo = doc.get("ImpSaldoInsoluto")
                cfdi.pagos.append(
                    DoctoPagado(
                        uuid=(doc.get("IdDocumento") or "").upper(),
                        imp_pagado=_dec(doc.get("ImpPagado")),
                        saldo_insoluto=_dec(saldo) if saldo is not None else None,
                        parcialidad=doc.get("NumParcialidad", ""),
                    )
                )


def parse_cfdi(contenido: bytes, archivo: str) -> Cfdi:
    """Convierte los bytes de un XML en un Cfdi. Lanza CfdiError si no se puede."""
    try:
        # defusedxml bloquea DTDs, entidades externas y "bombas" de entidades
        raiz = SafeET.fromstring(contenido, forbid_dtd=True)
    except DefusedXmlException as exc:
        raise CfdiError("El XML trae construcciones no permitidas (DTD o entidades)") from exc
    except SafeET.ParseError as exc:
        raise CfdiError("El archivo no es un XML válido") from exc

    version = None
    ns = None
    for ver, uri in NS_CFDI.items():
        if raiz.tag == f"{{{uri}}}Comprobante":
            version, ns = ver, uri
            break
    if ns is None:
        raise CfdiError("No es un CFDI (no encontré el nodo Comprobante 3.3 o 4.0)")

    emisor = _hijo(raiz, ns, "Emisor")
    receptor = _hijo(raiz, ns, "Receptor")
    if emisor is None or receptor is None:
        raise CfdiError("El CFDI no tiene Emisor o Receptor")

    uuid = None
    complemento = _hijo(raiz, ns, "Complemento")
    if complemento is not None:
        tfd = complemento.find(f"{{{NS_TFD}}}TimbreFiscalDigital")
        if tfd is not None and tfd.get("UUID"):
            uuid = tfd.get("UUID").upper()

    tc_texto = raiz.get("TipoCambio")
    cfdi = Cfdi(
        archivo=archivo,
        version=version,
        uuid=uuid,
        fecha=raiz.get("Fecha", ""),
        serie=raiz.get("Serie", ""),
        folio=raiz.get("Folio", ""),
        tipo=raiz.get("TipoDeComprobante", ""),
        metodo_pago=raiz.get("MetodoPago", ""),
        forma_pago=raiz.get("FormaPago", ""),
        moneda=raiz.get("Moneda", ""),
        tipo_cambio=_dec(tc_texto) if tc_texto else Decimal("1"),
        subtotal=_dec(raiz.get("SubTotal")),
        descuento=_dec(raiz.get("Descuento")),
        total=_dec(raiz.get("Total")),
        emisor_rfc=(emisor.get("Rfc") or "").upper(),
        emisor_nombre=emisor.get("Nombre", ""),
        receptor_rfc=(receptor.get("Rfc") or "").upper(),
        receptor_nombre=receptor.get("Nombre", ""),
        uso_cfdi=receptor.get("UsoCFDI", ""),
    )
    _sumar_impuestos_comprobante(raiz, ns, cfdi)
    if cfdi.tipo == "P" and complemento is not None:
        _leer_pagos(complemento, cfdi)
    return cfdi
