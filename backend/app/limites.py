"""Límites de uso guardados en la base, para que sobrevivan reinicios y valgan entre procesos.

Las claves llevan un HMAC del correo, el celular o la IP, nunca el dato: solo sirven para contar.
"""
from __future__ import annotations

import hashlib
import hmac
from datetime import timedelta

from sqlalchemy import case, delete
from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy.orm import Session

from .config import Settings
from .db import Limite, ahora
from .errores import LimiteError

MINUTO, HORA = 60, 3600


def clave_limite(cfg: Settings, tipo: str, valor: str) -> str:
    h = hmac.new(f"limites:{cfg.fernet_key}".encode(), f"{tipo}:{valor}".encode(), hashlib.sha256)
    return f"{tipo}:{h.hexdigest()}"


def contar(db: Session, clave: str, maximo: int, segundos: int, mensaje: str) -> None:
    """Suma uno y lanza LimiteError si se pasa del máximo. Es atómico; quien llama hace el commit."""
    t = ahora()
    nuevo = t + timedelta(seconds=segundos)
    insert = (postgresql if db.get_bind().dialect.name == "postgresql" else sqlite).insert
    vencido = Limite.vence < t
    n, vence = db.execute(
        insert(Limite).values(clave=clave, n=1, vence=nuevo)
        .on_conflict_do_update(index_elements=[Limite.clave], set_={
            "n": case((vencido, 1), else_=Limite.n + 1),
            "vence": case((vencido, nuevo), else_=Limite.vence),
        }).returning(Limite.n, Limite.vence)).one()
    if n > maximo:
        raise LimiteError(mensaje, int((vence - t).total_seconds()) + 1)


def reiniciar(db: Session, clave: str) -> None:
    db.execute(delete(Limite).where(Limite.clave == clave))
