"""Limpieza de lo que escribe la gente antes de guardarlo o exportarlo."""
from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation

MONTO_MAXIMO = Decimal("9999999999.99")  # lo que cabe en Numeric(12, 2)
# Postgres no guarda \x00 y Excel no acepta el resto. Se conservan tabulador y saltos de línea
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]")


def limpiar_texto(texto: str) -> str:
    """Cambia los caracteres de control por espacios; suelen venir al pegar desde otro programa."""
    return _CONTROL.sub(" ", texto)


def leer_decimal(texto: str) -> Decimal | None:
    """None si no es un número normal o no cabe en la base. Decimal acepta NaN, Infinity y 1e30."""
    try:
        valor = Decimal(texto)
    except InvalidOperation:
        return None
    return valor if valor.is_finite() and abs(valor) <= MONTO_MAXIMO else None
