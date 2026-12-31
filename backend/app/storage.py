"""Cifrado de datos sensibles: reportes temporales y CLABE de devolución.

Los reportes se guardan cifrados en la base de datos (no en disco), así
sobreviven a reinicios del servidor en plataformas con disco efímero.
"""
from __future__ import annotations

import logging

from cryptography.fernet import Fernet, InvalidToken, MultiFernet

log = logging.getLogger("trama.storage")


class Cifrador:
    """Cifra con la clave actual y descifra también con las anteriores, para poder cambiarla (ver rotar.py)."""

    def __init__(self, clave: str, anteriores: str = ""):
        if not clave:
            # Solo para desarrollo: lo cifrado no se puede leer después de reiniciar
            log.warning("FERNET_KEY vacía: uso una clave temporal (solo desarrollo)")
            clave = Fernet.generate_key().decode()
        claves = [clave, *(c.strip() for c in anteriores.split(",") if c.strip())]
        self._f = MultiFernet([Fernet(c.encode()) for c in claves])

    def rotar(self, token: str) -> str:
        return self._f.rotate(token.encode()).decode()

    def cifrar_texto(self, texto: str) -> str:
        return self._f.encrypt(texto.encode()).decode()

    def descifrar_texto(self, token: str) -> str:
        return self._f.decrypt(token.encode()).decode()

    def cifrar(self, datos: bytes) -> bytes:
        return self._f.encrypt(datos)

    def descifrar(self, token: bytes) -> bytes | None:
        try:
            return self._f.decrypt(token)
        except InvalidToken:
            log.error("No se pudo descifrar un reporte (¿cambió FERNET_KEY?)")
            return None
