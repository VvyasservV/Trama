"""Cuentas de negocio: registro, contraseñas y sesiones del panel.

- La contraseña se guarda con PBKDF2 (sal aleatoria por cuenta).
- La sesión es un token Fernet con el id del negocio y su vencimiento; no se guarda en la base.
- La llave de pey y el secreto del webhook se guardan cifrados con FERNET_KEY.
"""
from __future__ import annotations

import hashlib
import json
import re
import secrets
import time
from dataclasses import dataclass

from cryptography.fernet import InvalidToken
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .db import Negocio
from .pagos import TramaError
from .storage import Cifrador

ITERACIONES = 240_000
SESION_SEG = 12 * 3600
CORREO = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


@dataclass(frozen=True)
class Cuenta:
    """Quién está usando el panel. id None = negocio principal (variables de entorno)."""
    id: int | None
    nombre: str


def hash_clave(clave: str) -> str:
    sal = secrets.token_bytes(16)
    h = hashlib.pbkdf2_hmac("sha256", clave.encode(), sal, ITERACIONES)
    return f"pbkdf2${ITERACIONES}${sal.hex()}${h.hex()}"


def clave_correcta(clave: str, guardada: str) -> bool:
    try:
        _, iteraciones, sal, h = guardada.split("$")
        calculado = hashlib.pbkdf2_hmac("sha256", clave.encode(), bytes.fromhex(sal), int(iteraciones))
    except ValueError:
        return False
    return secrets.compare_digest(calculado.hex(), h)


def registrar(db: Session, cifrador: Cifrador, *, nombre: str, giro: str, correo: str, clave: str,
              pey_api_key: str, llave_obligatoria: bool) -> Negocio:
    nombre, giro, correo, pey_api_key = nombre.strip(), giro.strip(), correo.strip().lower(), pey_api_key.strip()
    if len(nombre) < 2:
        raise TramaError("Escribe el nombre de tu negocio")
    if not CORREO.match(correo):
        raise TramaError("Ese correo no parece válido")
    if len(clave) < 8:
        raise TramaError("La contraseña debe tener al menos 8 caracteres")
    if llave_obligatoria and not pey_api_key:
        raise TramaError("Pega tu API key de pey para poder cobrar con CoDi")
    if db.scalar(select(func.count()).select_from(Negocio).where(Negocio.correo == correo)):
        raise TramaError("Ya hay un negocio con ese correo; entra con tu contraseña")
    negocio = Negocio(nombre=nombre[:120], giro=giro[:60], correo=correo, clave_hash=hash_clave(clave),
                      pey_api_key_cifrada=cifrador.cifrar_texto(pey_api_key) if pey_api_key else "")
    db.add(negocio)
    db.commit()
    db.refresh(negocio)
    return negocio


def entrar(db: Session, correo: str, clave: str) -> Negocio:
    negocio = db.scalar(select(Negocio).where(Negocio.correo == correo.strip().lower()))
    # Mismo mensaje si no existe el correo, para no revelar qué cuentas hay
    if not negocio or not clave_correcta(clave, negocio.clave_hash):
        raise TramaError("Correo o contraseña incorrectos")
    return negocio


def emitir_sesion(cifrador: Cifrador, negocio_id: int) -> str:
    return cifrador.cifrar_texto(json.dumps({"n": negocio_id, "exp": int(time.time()) + SESION_SEG}))


def leer_sesion(cifrador: Cifrador, token: str) -> int | None:
    try:
        datos = json.loads(cifrador.descifrar_texto(token))
    except (InvalidToken, ValueError, UnicodeDecodeError):
        return None
    if not isinstance(datos, dict) or datos.get("exp", 0) < time.time():
        return None
    return datos.get("n") if isinstance(datos.get("n"), int) else None
