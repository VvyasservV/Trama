"""Registro de devoluciones.

pey no puede devolver un pago CoDi: el negocio hace un SPEI desde su banco y aquí queda anotado.

- Lo que se devuelve cubre primero lo que sobró del pago. El resto se descuenta de la etapa.
- La etapa a la que se le descuenta vuelve a "pendiente": el negocio decide si la vuelve a cobrar.
- Se puede deshacer durante un día. Por eso la CLABE se conserva ese tiempo.
"""
from __future__ import annotations

import re
from datetime import timedelta
from decimal import Decimal

from sqlalchemy import delete
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .db import CERO, Avance, Devolucion, Etapa, Pago, ahora
from .errores import NoAplica, TramaError
from .pagos import bloquear_pedido, pesos

PLAZO_DESHACER = timedelta(hours=24)
CLAVE_RASTREO = re.compile(r"[A-Za-z0-9]{1,30}")


def se_puede_deshacer(d: Devolucion) -> bool:
    return d.fecha is not None and d.fecha > ahora() - PLAZO_DESHACER


def clabe_ya_no_hace_falta(pago: Pago) -> bool:
    """Se devolvió lo que sobraba o el pago completo, y ya pasó el plazo para deshacer."""
    return (bool(pago.devoluciones) and pago.devuelto_total in (pago.sobrante, pago.monto)
            and not any(se_puede_deshacer(d) for d in pago.devoluciones))


def _cambio_en_la_etapa(pago: Pago, antes: Decimal) -> Decimal:
    """Cuánto sube o baja lo pagado de la etapa cuando el neto del pago era `antes`."""
    etapa = pago.cobro.etapa
    if etapa.pedido.demo:  # el pago de $1 representa la etapa completa
        return etapa.monto * ((pago.neto > 0) - (antes > 0))
    return pago.neto - antes


def _ajustar_etapa(etapa: Etapa, cambio: Decimal, estado_si_falta: str, liquidada) -> None:
    etapa.pagado = max(etapa.pagado + cambio, CERO)
    for c in etapa.cobros:
        if c.estado in ("creando", "pendiente"):
            c.estado = "reemplazado"  # pedía lo que faltaba antes de este cambio
    if etapa.pagado >= etapa.monto:
        etapa.estado, etapa.liquidada = "pagada", liquidada
    else:
        etapa.estado, etapa.liquidada = estado_si_falta, None


def _marcar(pago: Pago) -> None:
    pago.devuelto = pago.sobrante > 0 and pago.por_devolver == 0  # lo lee la versión anterior de la app


def registrar_devolucion(db: Session, pago: Pago, monto: Decimal, clave_rastreo: str) -> None:
    """Quien llama hace el commit."""
    clave = clave_rastreo.strip().upper() or None
    if clave and not CLAVE_RASTREO.fullmatch(clave):
        raise TramaError("La clave de rastreo lleva solo letras y números, hasta 30")
    if monto <= 0:
        raise TramaError("El monto a devolver debe ser mayor a cero")
    etapa = pago.cobro.etapa
    bloquear_pedido(db, etapa.pedido_id)
    if monto > pago.devolvible:
        queda = pago.devolvible
        db.rollback()  # suelta el candado ya; la sesión se cierra hasta después de responder
        raise TramaError(f"De ese pago solo quedan {pesos(queda)} por devolver" if queda
                         else "Ese pago ya se devolvió completo")
    antes = pago.neto
    pago.devoluciones.append(Devolucion(monto=monto, clave_rastreo=clave, fecha=ahora()))
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise NoAplica("Esa devolución ya está registrada")
    _marcar(pago)
    cambio = _cambio_en_la_etapa(pago, antes)
    if cambio:
        _ajustar_etapa(etapa, cambio, "pendiente", etapa.liquidada)
    texto = f"Devolución de {pesos(monto)} registrada ({etapa.nombre})."
    if clave:
        texto += f" Clave de rastreo: {clave}."
    db.add(Avance(pedido=etapa.pedido, tipo="devolucion", texto=texto))


def deshacer_devolucion(db: Session, d: Devolucion) -> None:
    """Quien llama hace el commit."""
    pago, id_, monto, a_tiempo = d.pago, d.id, d.monto, se_puede_deshacer(d)
    etapa = pago.cobro.etapa
    bloquear_pedido(db, etapa.pedido_id)
    if not a_tiempo:
        db.rollback()
        raise NoAplica("Una devolución solo se puede deshacer durante las primeras 24 horas")
    antes = pago.neto
    if db.execute(delete(Devolucion).where(Devolucion.id == id_)).rowcount == 0:  # otro clic la deshizo antes
        db.rollback()
        raise NoAplica("Esa devolución ya se deshizo")
    db.expire(pago, ["devoluciones"])
    cambio = _cambio_en_la_etapa(pago, antes)
    if cambio and etapa.pedido.cancelado:
        db.rollback()
        raise NoAplica("El pedido ya está cancelado")
    if cambio > etapa.restante:
        db.rollback()
        raise NoAplica("Esa etapa ya se volvió a pagar")
    _marcar(pago)
    if cambio:
        _ajustar_etapa(etapa, cambio, "por_cobrar", pago.pagado)
    db.add(Avance(pedido=etapa.pedido, tipo="devolucion",
                  texto=f"Se anuló el registro de una devolución de {pesos(monto)} ({etapa.nombre})."))
