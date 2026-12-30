"""Busca en pey los pagos que Trama no registró: webhooks perdidos o cobros cuya respuesta no llegó.

La app lo corre al arrancar y cada 5 minutos. También se puede correr a mano: python -m app.conciliar
"""
from __future__ import annotations

import asyncio
import logging
from collections import Counter
from datetime import timedelta
from typing import TYPE_CHECKING

from sqlalchemy import select

from .db import Negocio, Pago, PagoSinAsignar, ahora
from .pagos import registrar_transaccion
from .pey import PeyError

if TYPE_CHECKING:
    from .main import Estado

log = logging.getLogger("trama.conciliar")

VENTANA = timedelta(hours=72)
TIPOS_CODI = {"API_CODI_QR", "API_CODI_PN"}


async def conciliar(estado: Estado) -> Counter:
    """Regresa cuántos pagos encontró de cada tipo. Correrlo de nuevo no cambia nada."""
    with estado.SesionAsync() as db:
        negocios = [None, *db.scalars(select(Negocio).order_by(Negocio.id))]
    resumen: Counter = Counter()
    for negocio in negocios:
        if negocio and not negocio.pey_api_key_cifrada and not estado.cfg.es_mock:
            continue  # todavía no puede cobrar
        try:
            await _conciliar_negocio(estado, negocio, resumen)
        except Exception as exc:  # el problema de un negocio no debe frenar a los demás
            log.warning("No se pudo conciliar el negocio %s: %s", negocio.id if negocio else "principal", exc,
                        exc_info=not isinstance(exc, PeyError))
            resumen["error"] += 1
    return resumen


async def _conciliar_negocio(estado: Estado, negocio: Negocio | None, resumen: Counter) -> None:
    txs = await estado.pey_de(negocio).transacciones_desde(ahora() - VENTANA)
    pagadas = [t for t in txs if t.get("status") == "PAID" and t.get("payableType") in TIPOS_CODI]
    with estado.SesionAsync() as db:
        ids = [t["id"] for t in pagadas]
        vistas = {i for tabla in (Pago, PagoSinAsignar)
                  for i in db.scalars(select(tabla.transaction_id).where(tabla.transaction_id.in_(ids)))}
        for tx in reversed(pagadas):  # de la más vieja a la más nueva, como habrían llegado los webhooks
            if tx["id"] in vistas:
                continue
            try:
                resultado = registrar_transaccion(db, estado.cifrador, tx, negocio.id if negocio else None)
            except Exception:
                db.rollback()
                log.exception("No se pudo registrar el pago %s", tx["id"])
                resultado = "error"
            if resultado:
                log.warning("Pago %s encontrado al conciliar: %s", tx["id"], resultado)
                resumen[resultado] += 1


if __name__ == "__main__":
    from .config import get_settings
    from .main import Estado

    print(dict(asyncio.run(conciliar(Estado(get_settings())))) or "Nada pendiente")
