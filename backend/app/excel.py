"""Exportación a Excel para el contador o el ERP del negocio."""
from __future__ import annotations

import io
from datetime import datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter

from .db import CERO, Pedido
from .pagos import estado_pedido
from .rep import complementos
from .textos import limpiar_texto

CDMX = ZoneInfo("America/Mexico_City")
MONEDA = '"$"#,##0.00'
ENC_FONDO = PatternFill("solid", fgColor="7C2D12")
ENC_FUENTE = Font(bold=True, color="FFFFFF")


def _hoja(wb: Workbook, titulo: str, columnas: list[str], filas: list[list], monedas: set[int]):
    ws = wb.create_sheet(titulo)
    ws.append(columnas)
    for c in ws[1]:
        c.fill, c.font = ENC_FONDO, ENC_FUENTE
    for f in filas:
        ws.append([float(v) if isinstance(v, Decimal) else limpiar_texto(v) if isinstance(v, str) else v for v in f])
        for c in ws[ws.max_row]:
            if isinstance(c.value, str):
                c.data_type = "s"  # un cliente que se llame "=HYPERLINK(...)" no debe quedar como fórmula
    for i in monedas:
        for c in ws[get_column_letter(i)][1:]:
            c.number_format = MONEDA
    for i, col in enumerate(columnas, start=1):
        largo = max([len(col)] + [len(str(f[i - 1])) for f in filas[:300]])
        ws.column_dimensions[get_column_letter(i)].width = min(max(largo + 2, 10), 50)
    ws.freeze_panes = "A2"
    if filas:
        ws.auto_filter.ref = ws.dimensions


def _fecha(dt: datetime | None) -> str:
    return dt.astimezone(CDMX).strftime("%Y-%m-%d %H:%M") if dt else ""


def exportar(pedidos: list[Pedido]) -> bytes:
    wb = Workbook()
    wb.remove(wb.active)

    filas = []
    for p in pedidos:
        cobrado = sum((e.pagado for e in p.etapas), CERO)
        filas.append([p.folio, _fecha(p.creado), p.cliente, p.descripcion, p.total, cobrado,
                      p.total - cobrado, estado_pedido(p), "sí" if p.demo else "",
                      p.factura.uuid if p.factura else ""])
    _hoja(wb, "Pedidos", ["Folio", "Creado", "Cliente", "Descripción", "Total", "Cobrado", "Por cobrar",
                          "Estado", "Demo", "UUID factura"], filas, {5, 6, 7})

    filas = []
    for p in pedidos:
        for e in p.etapas:
            for c in e.cobros:
                for pg in c.pagos:
                    filas.append([_fecha(pg.pagado), p.folio, e.nombre, c.metodo.upper(), pg.monto,
                                  pg.por_devolver, pg.devuelto_total, pg.motivo or "",
                                  pg.clave_rastreo or "", pg.transaction_id])
    filas.sort(key=lambda f: f[0])
    _hoja(wb, "Pagos CoDi", ["Fecha", "Folio", "Etapa", "Método", "Monto", "Por devolver", "Devuelto",
                             "Motivo", "Clave de rastreo", "ID de transacción"], filas, {5, 6, 7})

    filas = [[_fecha(d.fecha), p.folio, e.nombre, d.monto, d.clave_rastreo or ""]
             for p in pedidos for e in p.etapas for c in e.cobros for pg in c.pagos for d in pg.devoluciones]
    _hoja(wb, "Devoluciones", ["Fecha", "Folio", "Etapa", "Monto", "Clave de rastreo"], filas, {4})

    filas = []
    for p in pedidos:
        for r in complementos(p):
            filas.append([p.folio, r["etapa"], r["fecha_pago"], r["forma_pago"], r["moneda"], r["id_documento"],
                          r["serie_folio"], r["num_parcialidad"], Decimal(r["saldo_anterior"]),
                          Decimal(r["importe_pagado"]), Decimal(r["saldo_insoluto"]), r["clave_rastreo"] or ""])
    _hoja(wb, "Datos para REP", ["Folio", "Etapa", "FechaPago", "FormaDePagoP", "MonedaP", "IdDocumento",
                                 "Serie-Folio", "NumParcialidad", "ImpSaldoAnt", "ImpPagado", "ImpSaldoInsoluto",
                                 "Clave de rastreo"], filas, {9, 10, 11})
    ws = wb["Datos para REP"]
    ws.cell(ws.max_row + 2, 1, "Datos para emitir el complemento de pago con tu sistema de facturación. "
                               "Trama no timbra CFDI; revisa la forma de pago con tu contador.")

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
