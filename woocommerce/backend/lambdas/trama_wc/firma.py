"""Verificación de webhooks de pey (formato Standard Webhooks) con la librería estándar.

pey firma cada aviso con HMAC-SHA256 sobre "{webhook-id}.{webhook-timestamp}.{cuerpo}"
usando el secreto whsec_... de la tienda. Se acepta una ventana de 5 minutos.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time

TOLERANCIA_SEG = 5 * 60


class FirmaInvalida(Exception):
    pass


def _llave(secreto: str) -> bytes:
    if secreto.startswith("whsec_"):
        secreto = secreto[len("whsec_"):]
    try:
        return base64.b64decode(secreto, validate=True)
    except ValueError as exc:
        raise FirmaInvalida("secreto con formato inválido") from exc


def secreto_valido(secreto: str) -> bool:
    try:
        return len(_llave(secreto)) >= 16
    except FirmaInvalida:
        return False


def firmar(secreto: str, msg_id: str, timestamp: int, cuerpo: bytes) -> str:
    base = f"{msg_id}.{timestamp}.".encode() + cuerpo
    mac = hmac.new(_llave(secreto), base, hashlib.sha256).digest()
    return "v1," + base64.b64encode(mac).decode()


def verificar(secreto: str, cuerpo: bytes, headers: dict, ahora: float | None = None) -> dict:
    """Regresa el evento ya decodificado o lanza FirmaInvalida."""
    h = {k.lower(): v for k, v in headers.items()}
    msg_id, ts, firmas = h.get("webhook-id"), h.get("webhook-timestamp"), h.get("webhook-signature")
    if not (msg_id and ts and firmas):
        raise FirmaInvalida("faltan encabezados")
    try:
        ts_int = int(ts)
    except ValueError as exc:
        raise FirmaInvalida("timestamp inválido") from exc
    ahora = time.time() if ahora is None else ahora
    if abs(ahora - ts_int) > TOLERANCIA_SEG:
        raise FirmaInvalida("aviso fuera de la ventana de tiempo")
    esperada = firmar(secreto, msg_id, ts_int, cuerpo).split(",", 1)[1]
    for f in firmas.split(" "):
        version, _, valor = f.partition(",")
        if version == "v1" and hmac.compare_digest(valor, esperada):
            try:
                return json.loads(cuerpo)
            except ValueError as exc:
                raise FirmaInvalida("cuerpo no es JSON") from exc
    raise FirmaInvalida("ninguna firma coincide")
