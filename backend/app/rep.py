"""Datos para el complemento de pago (REP) de cada pago de un pedido con factura PPD.

Trama NO timbra ni genera el CFDI de pago: calcula los datos (parcialidad, saldo
anterior, importe pagado, saldo insoluto) para que el negocio lo emita con su
sistema de facturación o su contador.
"""
from __future__ import annotations

from zoneinfo import ZoneInfo

from .cfdi.parser import Cfdi
from .db import CERO, Pedido

CDMX = ZoneInfo("America/Mexico_City")
# CoDi es una transferencia electrónica; confírmalo con tu contador
FORMA_PAGO_CODI = "03"


def revisar_factura(cfdi: Cfdi, pedido: Pedido) -> list[str]:
    """Advertencias al ligar una factura a un pedido (no bloquean)."""
    avisos = []
    if cfdi.tipo != "I":
        avisos.append(f"El CFDI es de tipo {cfdi.tipo_nombre}, no de ingreso.")
    if cfdi.metodo_pago != "PPD":
        avisos.append(f"La factura es {cfdi.metodo_pago or 'sin método de pago'}: el complemento de pago solo aplica a PPD.")
    if cfdi.moneda not in ("MXN", ""):
        avisos.append(f"La factura está en {cfdi.moneda}; los cobros CoDi son en pesos.")
    if cfdi.total != pedido.total:
        avisos.append(f"El total de la factura (${cfdi.total:,.2f}) no coincide con el del pedido (${pedido.total:,.2f}).")
    return avisos


def complementos(pedido: Pedido) -> list[dict]:
    """Una fila por pago aplicado, en orden, con los datos del DoctoRelacionado."""
    f = pedido.factura
    if f is None or f.metodo_pago != "PPD":
        return []
    filas = []
    saldo = f.total
    parcialidad = 0
    pagos = sorted(
        (p for e in pedido.etapas for c in e.cobros for p in c.pagos if not p.extra),
        key=lambda p: (p.pagado, p.id),
    )
    for p in pagos:
        etapa = p.cobro.etapa
        # En la demo el pago de $1 representa la etapa completa
        importe = etapa.monto if pedido.demo else p.monto - (p.excedente or CERO)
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
