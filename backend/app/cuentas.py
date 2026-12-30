"""Cuentas de negocio: registro, contraseñas, sesiones del panel y bitácora.

- La contraseña se guarda con PBKDF2 (sal aleatoria por cuenta).
- La sesión es un token al azar. En la base solo queda su huella, así que se puede cerrar desde el servidor.
- La llave de pey y el secreto del webhook se guardan cifrados con FERNET_KEY.
"""
from __future__ import annotations

import hashlib
import re
import secrets
from dataclasses import dataclass
from datetime import timedelta

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from .config import Settings
from .db import Auditoria, Negocio, Sesion, ahora
from .errores import ClaveIncorrecta, TramaError
from .limites import MINUTO, clave_limite, contar, reiniciar
from .storage import Cifrador

ITERACIONES = 600_000  # recomendación de OWASP para PBKDF2 con SHA-256
HASH_FALSO = f"pbkdf2${ITERACIONES}${'00' * 16}${'00' * 32}"
SESION_SEG = 12 * 3600
MAX_INTENTOS = 10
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


def validar_clave(clave: str) -> None:
    if len(clave) < 8:
        raise TramaError("La contraseña debe tener al menos 8 caracteres")


def registrar(db: Session, cifrador: Cifrador, *, nombre: str, giro: str, correo: str, clave: str,
              pey_api_key: str, llave_obligatoria: bool) -> Negocio:
    nombre, giro, correo, pey_api_key = nombre.strip(), giro.strip(), correo.strip().lower(), pey_api_key.strip()
    if len(nombre) < 2:
        raise TramaError("Escribe el nombre de tu negocio")
    if not CORREO.match(correo):
        raise TramaError("Ese correo no parece válido")
    validar_clave(clave)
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


def _contar_intento(db: Session, cfg: Settings, correo: str) -> str:
    """Se cuenta antes de revisar la contraseña, para que los intentos simultáneos no se cuelen."""
    clave = clave_limite(cfg, "clave", correo)
    contar(db, clave, MAX_INTENTOS, 15 * MINUTO, "Demasiados intentos. Espera 15 minutos y vuelve a probar.")
    db.commit()
    return clave


def entrar(db: Session, cfg: Settings, correo: str, clave: str) -> Cuenta:
    """Sin correo entra el negocio principal, con NEGOCIO_TOKEN."""
    correo = correo.strip().lower()
    limite = _contar_intento(db, cfg, correo)
    if not correo:
        if not cfg.negocio_token or not secrets.compare_digest(clave.encode(), cfg.negocio_token.encode()):
            raise TramaError("Contraseña incorrecta")
        cuenta = Cuenta(None, cfg.negocio_nombre)
    else:
        negocio = db.scalar(select(Negocio).where(Negocio.correo == correo))
        # Mismo mensaje y mismo trabajo si no existe el correo, para no revelar qué cuentas hay
        if not clave_correcta(clave, negocio.clave_hash if negocio else HASH_FALSO) or not negocio:
            raise TramaError("Correo o contraseña incorrectos")
        if negocio.clave_hash.split("$")[1] != str(ITERACIONES):
            negocio.clave_hash = hash_clave(clave)
        cuenta = Cuenta(negocio.id, negocio.nombre)
    reiniciar(db, limite)
    db.commit()
    return cuenta


def confirmar_clave(db: Session, cfg: Settings, cuenta: Cuenta, clave: str) -> Negocio:
    """Pide la contraseña otra vez antes de un cambio delicado."""
    if cuenta.id is None:
        raise TramaError("Los datos del negocio principal se cambian en las variables de entorno")
    negocio = db.get(Negocio, cuenta.id)
    limite = _contar_intento(db, cfg, negocio.correo)
    if not clave_correcta(clave, negocio.clave_hash):
        raise ClaveIncorrecta("Tu contraseña actual no es correcta")
    reiniciar(db, limite)
    db.commit()
    return negocio


def _huella(cfg: Settings, token: str) -> str:
    # Incluye NEGOCIO_TOKEN: al cambiarlo se cierran las sesiones que se abrieron con el anterior
    return hashlib.sha256(f"{token}:{cfg.negocio_token}".encode()).hexdigest()


def abrir_sesion(db: Session, cfg: Settings, negocio_id: int | None, token: str | None = None) -> str:
    token = token or secrets.token_urlsafe(32)
    db.add(Sesion(huella=_huella(cfg, token), negocio_id=negocio_id, expira=ahora() + timedelta(seconds=SESION_SEG)))
    db.commit()
    return token


def leer_sesion(db: Session, cfg: Settings, token: str) -> Cuenta | None:
    sesion = db.get(Sesion, _huella(cfg, token))
    if sesion is None or sesion.expira < ahora():
        return None
    if sesion.negocio_id is None:
        return Cuenta(None, cfg.negocio_nombre)
    return Cuenta(sesion.negocio_id, db.get(Negocio, sesion.negocio_id).nombre)


def cerrar_sesion(db: Session, cfg: Settings, token: str) -> None:
    db.execute(delete(Sesion).where(Sesion.huella == _huella(cfg, token)))
    db.commit()


def cambiar_clave(db: Session, negocio: Negocio, nueva: str) -> None:
    """Cierra todas las sesiones del negocio: quien tuviera la contraseña anterior queda fuera."""
    validar_clave(nueva)
    negocio.clave_hash = hash_clave(nueva)
    db.execute(delete(Sesion).where(Sesion.negocio_id == negocio.id))
    anotar(db, Cuenta(negocio.id, negocio.nombre), "contraseña cambiada")
    db.commit()


def anotar(db: Session, cuenta: Cuenta, accion: str, objeto: str = "") -> None:
    """Deja la acción en la bitácora. Va en la misma transacción que el cambio."""
    db.add(Auditoria(negocio_id=cuenta.id, accion=accion, objeto=objeto))
