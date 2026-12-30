"""Avisa a quien opera Trama cuando los pagos dejan de revisarse o hay dinero sin pedido.

Se manda por HTTPS a AVISOS_URL (un webhook de Slack o Discord) porque el plan gratis de Render bloquea los puertos de
correo. El texto no lleva montos ni nombres. Sin AVISOS_URL, el aviso solo queda en el registro.
"""
from __future__ import annotations

import logging
from datetime import timedelta
from typing import TYPE_CHECKING

import httpx
from sqlalchemy import func, select, update

from .db import CorridaConciliacion, PagoSinAsignar, ahora

if TYPE_CHECKING:
    from .main import Estado

log = logging.getLogger("trama.avisos")

SIN_CONCILIAR = timedelta(minutes=15)


async def mandar(url: str, texto: str) -> None:
    async with httpx.AsyncClient(timeout=10) as http:
        # Slack lee «text» y Discord lee «content»
        (await http.post(url, json={"text": texto, "content": texto})).raise_for_status()


async def _avisar(estado: Estado, texto: str) -> bool:
    log.error(texto)
    if not estado.cfg.avisos_url:
        return True
    try:
        await mandar(estado.cfg.avisos_url, f"Trama: {texto}")
    except (httpx.HTTPError, httpx.InvalidURL) as exc:
        log.warning("No se pudo mandar el aviso: %s", type(exc).__name__)  # el detalle trae la URL
        return False
    return True


def _nombre(negocio_id: int | None) -> str:
    return "negocio principal" if negocio_id is None else f"negocio {negocio_id}"


async def revisar(estado: Estado) -> None:
    """Corre después de cada conciliación. Cada problema se avisa una vez, aunque dure."""
    for texto, marcar in _pendientes(estado):
        if await _avisar(estado, texto):
            with estado.SesionAsync() as db:
                db.execute(marcar)
                db.commit()


def _pendientes(estado: Estado) -> list[tuple]:
    C, P = CorridaConciliacion, PagoSinAsignar
    pendientes = []
    with estado.SesionAsync() as db:
        for negocio_id in db.scalars(select(C.negocio_id).distinct()).all():
            suya = C.negocio_id.is_not_distinct_from(negocio_id)
            ultima_ok = db.scalar(select(func.max(C.id)).where(suya, C.ok)) or 0
            racha = (suya, C.id > ultima_ok)
            desde = db.scalar(select(func.min(C.fin)).where(*racha))
            if desde is None or desde > ahora() - SIN_CONCILIAR or db.scalar(select(C.id).where(*racha, C.avisado)
                                                                             .limit(1)):
                continue
            ultima = db.scalar(select(func.max(C.id)).where(*racha))
            pendientes.append((f"Los pagos del {_nombre(negocio_id)} llevan más de 15 minutos sin conciliarse con pey.",
                               update(C).where(C.id == ultima).values(avisado=True)))
        nuevos: dict[int | None, list[int]] = {}
        for pago_id, negocio_id in db.execute(select(P.id, P.negocio_id).where(P.resuelto.is_(False),
                                                                             P.avisado.is_(False))):
            nuevos.setdefault(negocio_id, []).append(pago_id)
        for negocio_id, ids in nuevos.items():
            cuantos = "un pago" if len(ids) == 1 else f"{len(ids)} pagos"
            pendientes.append((f"El {_nombre(negocio_id)} recibió {cuantos} sin pedido. Se revisan en el panel, en Pagos.",
                               update(P).where(P.id.in_(ids)).values(avisado=True)))
    return pendientes
