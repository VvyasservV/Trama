"""Cifrado de datos sensibles: reportes temporales y CLABE de devolución.

Los reportes se guardan cifrados en la base de datos (no en disco), así
sobreviven a reinicios del servidor en plataformas con disco efímero.
"""
from __future__ import annotations

import logging

from cryptography.fernet import Fernet, InvalidToken

log = logging.getLogger("trama.storage")


class Cifrador:
    def __init__(self, clave: str):
        if not clave:
            # Solo para desarrollo: lo cifrado no se puede leer después de reiniciar
            log.warning("FERNET_KEY vacía: uso una clave temporal (solo desarrollo)")
            clave = Fernet.generate_key().decode()
        self._f = Fernet(clave.encode())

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
