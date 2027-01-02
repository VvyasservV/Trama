"""Busca en pey los pagos que Trama no registró: webhooks perdidos o cobros cuya respuesta no llegó.

La app lo corre al arrancar y cada 5 minutos. También se puede correr a mano: python -m app.conciliar
Con --dias busca más atrás, por ejemplo si la app estuvo apagada más de tres días.
"""
from __future__ import annotations

import argparse
import asyncio
import logging
from collections import Counter
from datetime import timedelta
from typing import TYPE_CHECKING

from sqlalchemy import select

from .db import CorridaConciliacion, Negocio, Pago, PagoSinAsignar, ahora
from .pagos import registrar_transaccion, separar_pagadas
from .pey import PeyError

if TYPE_CHECKING:
    from .main import Estado

log = logging.getLogger("trama.conciliar")

VENTANA = timedelta(hours=72)
TIPOS_CODI = ("API_CODI_QR", "API_CODI_PN")


async def conciliar(estado: Estado, ventana: timedelta = VENTANA) -> Counter:
    """Regresa cuántos pagos encontró de cada tipo. Correrlo de nuevo no cambia nada."""
    with estado.SesionAsync() as db:
        negocios = [None, *db.scalars(select(Negocio).order_by(Negocio.id))]
    resumen: Counter = Counter()
    for negocio in negocios:
        if negocio and not negocio.pey_api_key_cifrada and not estado.cfg.es_mock:
            continue  # todavía no puede cobrar
        propio: Counter = Counter()
        try:
            await conciliar_negocio(estado, negocio, propio, ventana)
        except Exception as exc:  # el problema de un negocio no debe frenar a los demás
            log.warning("No se pudo conciliar el negocio %s: %s", negocio.id if negocio else "principal", exc,
                        exc_info=not isinstance(exc, PeyError))
            propio["error"] += 1
        with estado.SesionAsync() as db:
            db.add(CorridaConciliacion(negocio_id=negocio.id if negocio else None, ok=not propio["error"],
                                       encontrados=propio.total() - propio["error"]))
            db.commit()
        resumen += propio
    return resumen


async def conciliar_negocio(estado: Estado, negocio: Negocio | None, resumen: Counter,
                             ventana: timedelta = VENTANA) -> None:
    txs = await estado.pey_de(negocio).transacciones_desde(ahora() - ventana)
    pagadas, ilegibles = separar_pagadas(
        [t for t in txs if not isinstance(t, dict) or t.get("payableType") in TIPOS_CODI])
    if ilegibles:  # puede ser dinero sin registrar. El contenido no va al registro: trae datos bancarios
        log.error("pey mandó %s transacciones que no se pudieron leer al negocio %s: hay que revisarlas en su portal",
                  ilegibles, negocio.id if negocio else "principal")
        resumen["error"] += ilegibles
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

    args = argparse.ArgumentParser(prog="python -m app.conciliar", description="Busca en pey pagos sin registrar")
    args.add_argument("--dias", type=int, default=VENTANA.days, metavar="N",
                      help="cuántos días hacia atrás buscar, de 1 a 365 (por omisión, %(default)s)")
    dias = args.parse_args().dias
    if not 1 <= dias <= 365:
        args.error("--dias debe estar entre 1 y 365")
    print(dict(asyncio.run(conciliar(Estado(get_settings()), timedelta(days=dias)))) or "Nada pendiente")
