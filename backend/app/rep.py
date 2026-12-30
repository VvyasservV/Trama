"""Datos para el complemento de pago (REP) de cada pago de un pedido con factura PPD.

Trama NO timbra ni genera el CFDI de pago: calcula los datos (parcialidad, saldo
anterior, importe pagado, saldo insoluto) para que el negocio lo emita con su
sistema de facturación o su contador.
"""
from __future__ import annotations

from zoneinfo import ZoneInfo

from .cfdi.parser import Cfdi
from .db import Pago, Pedido
from .errores import TramaError

CDMX = ZoneInfo("America/Mexico_City")
# CoDi es una transferencia electrónica; confírmalo con tu contador
FORMA_PAGO_CODI = "03"


def revisar_factura(cfdi: Cfdi, pedido: Pedido, rfc: str) -> list[str]:
    """Rechaza una factura con la que no se puede calcular nada y regresa avisos de lo que conviene revisar."""
    if cfdi.tipo != "I":
        raise TramaError(f"El CFDI es de tipo {cfdi.tipo_nombre}. Sube la factura de ingreso del pedido.")
    if cfdi.moneda not in ("MXN", ""):
        raise TramaError(f"La factura está en {cfdi.moneda} y los cobros CoDi son en pesos.")
    avisos = []
    if rfc and cfdi.emisor_rfc != rfc:
        raise TramaError(f"La factura la emitió {cfdi.emisor_rfc or 'otro RFC'} y el RFC de tu negocio es {rfc}.")
    if not rfc and not pedido.demo:
        avisos.append("Guarda el RFC de tu negocio para comprobar que las facturas sean tuyas.")
    if cfdi.metodo_pago != "PPD":
        avisos.append(f"La factura es {cfdi.metodo_pago or 'sin método de pago'}: el complemento de pago solo aplica a PPD.")
    if any(cfdi.fecha[:10] > p.pagado.astimezone(CDMX).strftime("%Y-%m-%d") for p in _pagos_aplicados(pedido)):
        avisos.append("La factura es posterior a un pago que ya recibiste. Pregunta a tu contador si a ese pago le "
                      "corresponde un complemento.")
    if cfdi.total != pedido.total:
        avisos.append(f"El total de la factura (${cfdi.total:,.2f}) no coincide con el del pedido (${pedido.total:,.2f}).")
    return avisos


def _pagos_aplicados(pedido: Pedido) -> list[Pago]:
    return sorted((p for e in pedido.etapas for c in e.cobros for p in c.pagos if p.neto > 0),
                  key=lambda p: (p.pagado, p.id))


def avisos_de_la_factura(pedido: Pedido) -> list[str]:
    """Lo que hay que revisar de un pedido que ya tiene factura."""
    if pedido.factura and any(p.devuelto_total > p.sobrante for e in pedido.etapas for c in e.cobros for p in c.pagos):
        return ["Este pedido tiene devoluciones y aquí solo aparece lo que no se devolvió. Si ya emitiste el "
                "complemento de un pago devuelto, pregunta a tu contador cómo corregirlo."]
    return []


def complementos(pedido: Pedido) -> list[dict]:
    """Una fila por pago aplicado, en orden, con los datos del DoctoRelacionado."""
    f = pedido.factura
    if f is None or f.metodo_pago != "PPD":
        return []
    filas = []
    saldo = f.total
    parcialidad = 0
    for p in _pagos_aplicados(pedido):
        etapa = p.cobro.etapa
        # En la demo el pago de $1 representa la etapa completa
        importe = etapa.monto if pedido.demo else p.neto
        importe = min(importe, saldo)
        if importe <= 0:
            continue
        parcialidad += 1
        filas.append({
            "etapa": etapa.nombre,
            "fecha_pago": p.pagado.astimezone(CDMX).strftime("%Y-%m-%dT%H:%M:%S"),
            "forma_pago": FORMA_PAGO_CODI,
            "moneda": "MXN",
            "id_documento": f.uuid,
            "serie_folio": f.serie_folio,
            "num_parcialidad": parcialidad,
            "saldo_anterior": str(saldo),
            "importe_pagado": str(importe),
            "saldo_insoluto": str(saldo - importe),
            "clave_rastreo": p.clave_rastreo,
        })
        saldo -= importe
    return filas
