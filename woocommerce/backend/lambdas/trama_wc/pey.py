"""Cliente mínimo de la API de pey (CoDi QR, CoDi push y transacciones).

Viene del cliente de Trama, pero sin dependencias: solo usa la librería estándar
para que la Lambda no necesite empaquetar nada.
Referencia: https://docs.pey.mx (base https://api.pey.mx, auth Bearer).
"""
from __future__ import annotations

import json
import logging
import urllib.error
import urllib.request
from decimal import Decimal
from typing import Any, Callable

log = logging.getLogger("trama_wc.pey")

BASE_URL = "https://api.pey.mx"
EXPIRACION_MINIMA = 360  # segundos; pey no acepta menos


class PeyError(Exception):
    def __init__(self, mensaje: str, tipo: str = "UNKNOWN", request_id: str | None = None, status: int = 0):
        super().__init__(mensaje)
        self.tipo = tipo
        self.request_id = request_id
        self.status = status


# (metodo, url, headers, cuerpo_bytes) -> (status, cuerpo_bytes). Se cambia en pruebas.
Transporte = Callable[[str, str, dict, bytes | None], tuple[int, bytes]]


def _urllib(metodo: str, url: str, headers: dict, cuerpo: bytes | None) -> tuple[int, bytes]:
    req = urllib.request.Request(url, data=cuerpo, method=metodo, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            return resp.status, resp.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read()


class Pey:
    def __init__(self, api_key: str, base_url: str = BASE_URL, bank_account_id: str = "",
                 transporte: Transporte = _urllib):
        if not api_key:
            raise PeyError("Falta la API key de pey", "CONFIG")
        self._key = api_key
        self._base = base_url.rstrip("/")
        self._bank = bank_account_id or None
        self._t = transporte

    def _req(self, metodo: str, ruta: str, cuerpo: dict | None = None) -> Any:
        headers = {"Authorization": f"Bearer {self._key}", "Accept": "application/json"}
        datos_b = None
        if cuerpo is not None:
            headers["Content-Type"] = "application/json"
            datos_b = json.dumps(cuerpo).encode()
        status, raw = self._t(metodo, self._base + ruta, headers, datos_b)
        try:
            datos = json.loads(raw or b"{}")
        except ValueError:
            datos = {}
        if status >= 400:
            err = datos.get("error", {}) if isinstance(datos, dict) else {}
            # Nunca se registra la API key; requestId es lo que pide soporte de pey
            log.warning("pey %s %s -> %s %s requestId=%s", metodo, ruta, status, err.get("type"), err.get("requestId"))
            raise PeyError(err.get("message", f"pey respondió {status}"), err.get("type", "UNKNOWN"),
                           err.get("requestId"), status)
        return datos

    def _base_cobro(self, monto: Decimal, concepto: str, num_ref: str, expiracion: int, metadata: dict) -> dict:
        cuerpo = {
            "amount": float(monto),
            "concept": concepto[:40],
            "numRef": num_ref,
            "expiration": max(expiracion, EXPIRACION_MINIMA),
            "metadata": {k: str(v) for k, v in metadata.items()},
        }
        if self._bank:
            cuerpo["bankAccountId"] = self._bank
        return cuerpo

    def crear_qr(self, monto: Decimal, concepto: str, num_ref: str, expiracion: int, metadata: dict) -> dict:
        cuerpo = self._base_cobro(monto, concepto, num_ref, expiracion, metadata)
        cuerpo["generateImage"] = True
        return self._req("POST", "/codi/qr", cuerpo)

    def crear_push(self, monto: Decimal, telefono: str, concepto: str, num_ref: str, expiracion: int,
                   metadata: dict) -> dict:
        cuerpo = self._base_cobro(monto, concepto, num_ref, expiracion, metadata)
        cuerpo["phoneNumber"] = telefono
        return self._req("POST", "/codi/pn", cuerpo)

    def transaccion(self, transaction_id: str) -> dict:
        return self._req("GET", f"/transaction/{transaction_id}")

    def transacciones_qr(self, idc: str) -> list[dict]:
        datos = self._req("GET", f"/transaction/codi/qr/{idc}")
        if isinstance(datos, list):
            return datos
        for clave in ("items", "transactions", "data", "results"):
            if isinstance(datos.get(clave), list):
                return datos[clave]
        return []
