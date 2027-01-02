"""Cliente de la API de pey (CoDi QR, CoDi push y transacciones).

Referencia: https://docs.pey.mx (base https://api.pey.mx, auth Bearer).
"""
from __future__ import annotations

import asyncio
import json
import logging
import random
import secrets
import time
from datetime import datetime
from decimal import Decimal
from typing import Any, Protocol

import httpx

log = logging.getLogger("trama.pey")

REINTENTOS_CONSULTA = 2
ESPERA_REINTENTO_SEG = 0.5
MAX_PAGINAS = 50


class PeyError(Exception):
    def __init__(self, mensaje: str, tipo: str = "UNKNOWN", request_id: str | None = None, status: int = 0):
        super().__init__(mensaje)
        self.tipo = tipo
        self.request_id = request_id
        self.status = status


class ClientePey(Protocol):
    async def crear_qr(self, monto: Decimal, concepto: str, num_ref: str, expiracion: int,
                       metadata: dict[str, str]) -> dict[str, Any]: ...

    async def crear_push(self, monto: Decimal, telefono: str, concepto: str, num_ref: str,
                         expiracion: int, metadata: dict[str, str]) -> dict[str, Any]: ...

    async def transaccion(self, transaction_id: str) -> dict[str, Any]: ...

    async def transacciones_qr(self, idc: str) -> list[dict[str, Any]]: ...

    async def transacciones_desde(self, desde: datetime) -> list[dict[str, Any]]: ...


class PeyHttp:
    def __init__(self, api_key: str, base_url: str, bank_account_id: str = ""):
        if not api_key:
            raise RuntimeError("Falta PEY_API_KEY para el modo live")
        self._bank = bank_account_id or None
        self._http = httpx.AsyncClient(
            base_url=base_url,
            timeout=httpx.Timeout(15.0, connect=5.0),
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
                "Accept": "application/json",
            },
        )

    async def _enviar(self, metodo: str, ruta: str, **kwargs) -> httpx.Response:
        """Los errores de red salen como PeyError. Solo se reintentan las consultas: pey no tiene clave de
        idempotencia, y repetir la creación de un cobro podría duplicarlo."""
        for intento in range(REINTENTOS_CONSULTA + 1):
            try:
                return await self._http.request(metodo, ruta, **kwargs)
            except httpx.HTTPError as exc:
                log.warning("pey %s %s sin respuesta: %s", metodo, ruta, type(exc).__name__)
                agotado = metodo != "GET" or intento == REINTENTOS_CONSULTA
                if agotado or isinstance(exc, httpx.TimeoutException):
                    raise PeyError("pey no respondió", "NETWORK") from exc
            await asyncio.sleep(ESPERA_REINTENTO_SEG * (1 + random.random()))
        raise AssertionError("inalcanzable")

    async def _req(self, metodo: str, ruta: str, cuerpo: dict | None = None,
                   params: dict | None = None) -> dict[str, Any]:
        resp = await self._enviar(metodo, ruta, json=cuerpo, params=params)
        try:
            datos = resp.json()
        except ValueError:
            datos = None
        if resp.status_code >= 400:
            err = datos.get("error", {}) if isinstance(datos, dict) else {}
            # Nunca se registra la API key; requestId es lo que pide soporte de pey
            log.warning("pey %s %s -> %s %s requestId=%s", metodo, ruta, resp.status_code,
                        err.get("type"), err.get("requestId"))
            raise PeyError(err.get("message", f"pey respondió {resp.status_code}"),
                           err.get("type", "UNKNOWN"), err.get("requestId"), resp.status_code)
        if not isinstance(datos, dict):
            log.warning("pey %s %s -> %s con una respuesta que no se entiende", metodo, ruta, resp.status_code)
            raise PeyError("pey mandó una respuesta que no se entiende", "NETWORK")
        return datos

    def _base(self, monto: Decimal, concepto: str, num_ref: str, expiracion: int, metadata: dict) -> dict:
        cuerpo = {
            "amount": float(monto),
            "concept": concepto[:40],
            "numRef": num_ref,
            "expiration": max(expiracion, 360),
            "metadata": metadata,
        }
        if self._bank:
            cuerpo["bankAccountId"] = self._bank
        return cuerpo

    async def crear_qr(self, monto, concepto, num_ref, expiracion, metadata):
        cuerpo = self._base(monto, concepto, num_ref, expiracion, metadata)
        cuerpo["generateImage"] = True
        return await self._req("POST", "/codi/qr", cuerpo)

    async def crear_push(self, monto, telefono, concepto, num_ref, expiracion, metadata):
        cuerpo = self._base(monto, concepto, num_ref, expiracion, metadata)
        cuerpo["phoneNumber"] = telefono
        return await self._req("POST", "/codi/pn", cuerpo)

    async def transaccion(self, transaction_id):
        return await self._req("GET", f"/transaction/{transaction_id}")

    async def _paginas(self, ruta: str):
        """Lo que no se entiende sale como [None]: quien lee sabe que falta algo y no pierde las demás páginas."""
        token = None
        for _ in range(MAX_PAGINAS):
            datos = await self._req("GET", ruta, params={"nextToken": token} if token else None)
            items, token = datos.get("items"), datos.get("nextToken")
            if isinstance(items, list):
                yield items
            else:  # no es lo mismo que una lista vacía: pey no dijo que no hubiera pagos
                log.warning("pey %s respondió sin la lista de transacciones", ruta)
                yield [None]
            if token is not None and not isinstance(token, str):
                log.warning("pey %s no dijo bien si hay más páginas", ruta)
                yield [None]
                return
            if not token:
                return
        log.error("pey %s tiene más de %s páginas; no se leyeron todas", ruta, MAX_PAGINAS)
        yield [None]

    async def transacciones_qr(self, idc):
        return [t async for pagina in self._paginas(f"/transaction/codi/qr/{idc}") for t in pagina]

    async def transacciones_desde(self, desde):
        """Todas las transacciones de la llave creadas desde esa fecha. pey las manda de la más nueva a la más vieja."""
        limite, salida = desde.timestamp(), []
        async for pagina in self._paginas("/transaction/api-key"):
            recientes = [t for t in pagina if not _anterior(t, limite)]
            salida += recientes
            if len(recientes) < len(pagina):
                break
        return salida


def _anterior(tx: Any, limite: float) -> bool:
    """Un registro sin fecha válida no cuenta como antiguo: cortaría la búsqueda y ocultaría los siguientes."""
    fecha = tx.get("dateCreated") if isinstance(tx, dict) else None
    # En Python True y False también son enteros
    return isinstance(fecha, int | float) and not isinstance(fecha, bool) and fecha < limite


class PeySimulado:
    """Imita la API de pey en memoria para desarrollo y pruebas automáticas."""

    def __init__(self):
        self.cobros: dict[str, dict] = {}
        self.transacciones: dict[str, dict] = {}

    async def crear_qr(self, monto, concepto, num_ref, expiracion, metadata):
        idc = secrets.token_hex(5)
        self.cobros[idc] = {"tipo": "qr", "monto": monto, "metadata": metadata, "concepto": concepto, "num_ref": num_ref}
        qr = json.dumps({"TYP": 19, "v": {"DEV": "SIMULADO"}, "ic": {"IDC": idc, "MNT": float(monto)}})
        return {"id": idc, "qrString": qr, "qrImage": None}

    async def crear_push(self, monto, telefono, concepto, num_ref, expiracion, metadata):
        tx = _ulid()
        self.cobros[tx] = {"tipo": "push", "monto": monto, "metadata": metadata, "concepto": concepto, "num_ref": num_ref}
        self.transacciones[tx] = self._tx(tx, monto, metadata, "PENDING", "API_CODI_PN", tx)
        return {"transactionId": tx, "codiId": "".join(secrets.choice("0123456789") for _ in range(20))}

    def _tx(self, tx, monto, metadata, estado, payable_type, payable_id):
        return {
            "id": tx, "status": estado, "amount": float(monto), "currency": "MXN", "paymentMethod": "CODI",
            "payableType": payable_type, "payableId": payable_id,
            "dateCreated": int(time.time()), "datePaid": int(time.time()) if estado == "PAID" else None,
            "metadata": {
                "clabe": "002180700000000019", "bankCode": "40002", "trackingKey": f"SIM{secrets.token_hex(6).upper()}",
                "externalMetadata": {k: str(v) for k, v in metadata.items()},
            },
        }

    def simular_pago(self, pey_id: str) -> dict:
        """Marca el cobro como pagado y regresa el cuerpo del webhook que mandaría pey."""
        c = self.cobros[pey_id]
        if c["tipo"] == "qr":
            tx = _ulid()
            self.transacciones[tx] = self._tx(tx, c["monto"], c["metadata"], "PAID", "API_CODI_QR", pey_id)
            evento = {"type": "codi.qr.payment_received", "codiQrId": pey_id}
        else:
            tx = pey_id
            self.transacciones[tx]["status"] = "PAID"
            self.transacciones[tx]["datePaid"] = int(time.time())
            evento = {"type": "codi.pn.payment_received"}
        evento.update({
            "transactionId": tx, "amount": float(c["monto"]), "concept": c["concepto"], "numRef": c["num_ref"],
            "datePaid": int(time.time()), "apiKeyId": "simulado",
            "metadata": self.transacciones[tx]["metadata"],
        })
        return evento

    async def transaccion(self, transaction_id):
        if transaction_id not in self.transacciones:
            raise PeyError("Transaction not found", "NOT_FOUND", None, 404)
        return self.transacciones[transaction_id]

    async def transacciones_qr(self, idc):
        return [t for t in self.transacciones.values() if t["payableId"] == idc]

    async def transacciones_desde(self, desde):
        return [t for t in reversed(self.transacciones.values()) if t["dateCreated"] >= int(desde.timestamp())]


_CROCKFORD = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"


def _ulid() -> str:
    return "".join(secrets.choice(_CROCKFORD) for _ in range(26))
