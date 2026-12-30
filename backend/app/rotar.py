"""Vuelve a cifrar todo con la FERNET_KEY actual: python -m app.rotar

1. Pon la llave nueva en FERNET_KEY y la anterior en FERNET_KEYS_ANTERIORES, y despliega.
2. Corre este comando. Debe terminar con 0 sin leer.
3. Quita FERNET_KEYS_ANTERIORES y despliega.
"""
from __future__ import annotations

import sys

from cryptography.fernet import InvalidToken
from sqlalchemy import select, update

from .config import Settings, get_settings
from .db import Negocio, Pago, PagoSinAsignar, crear_motor
from .storage import Cifrador

COLUMNAS = [Negocio.pey_api_key_cifrada, Negocio.webhook_secreto_cifrado, Pago.clabe_cifrada,
            PagoSinAsignar.clabe_cifrada]


def rotar(cfg: Settings) -> tuple[int, int]:
    """Regresa cuántos valores volvió a cifrar y cuántos no pudo leer. Los que no puede leer no los toca."""
    cifrador = Cifrador(cfg.fernet_key, cfg.fernet_keys_anteriores)
    _, Sesion = crear_motor(cfg.database_url)
    hechos = fallos = 0
    with Sesion() as db:
        for columna in COLUMNAS:
            tabla = columna.class_
            for id_, valor in db.execute(select(tabla.id, columna).where(columna.is_not(None), columna != "")).all():
                try:
                    nuevo = cifrador.rotar(valor)
                except InvalidToken:
                    print(f"No se pudo leer {tabla.__tablename__}.{columna.key} id={id_}", file=sys.stderr)
                    fallos += 1
                    continue
                # Solo si sigue igual: alguien pudo cambiarlo o borrarlo mientras tanto
                hechos += db.execute(update(tabla).where(tabla.id == id_, columna == valor)
                                     .values({columna.key: nuevo})).rowcount
        db.commit()
    return hechos, fallos


if __name__ == "__main__":
    hechos, fallos = rotar(get_settings())
    print(f"{hechos} valores cifrados con la llave actual, {fallos} sin leer")
    sys.exit(1 if fallos else 0)
