"""Entradas de las Lambdas (API Gateway HTTP API, payload 2.0, y EventBridge)."""
from __future__ import annotations

import base64
import hmac
import json
import logging
import os
import urllib.request
from decimal import Decimal

from .datos import Conflicto, Datos
from .firma import FirmaInvalida, verificar
from .logica import ErrorTrama, Servicio
from .pey import BASE_URL, Pey, PeyError

logging.getLogger().setLevel(logging.INFO)
log = logging.getLogger("trama_wc.handlers")

_servicio: Servicio | None = None


def _avisar(url: str, cuerpo: bytes, headers: dict) -> None:
    req = urllib.request.Request(url, data=cuerpo, method="POST", headers=headers)
    with urllib.request.urlopen(req, timeout=5):
        pass


def servicio() -> Servicio:
    global _servicio
    if _servicio is None:
        base = os.environ.get("PEY_BASE_URL", BASE_URL)
        _servicio = Servicio(Datos(), lambda key, bank: Pey(key, base, bank), os.environ.get("URL_PUBLICA", ""))
        _servicio.avisador = _avisar
    return _servicio


def _json(status: int, cuerpo) -> dict:
    return {"statusCode": status, "headers": {"Content-Type": "application/json"},
            "body": json.dumps(cuerpo, default=lambda o: str(o) if isinstance(o, Decimal) else None,
                               ensure_ascii=False)}


def _cuerpo_bytes(event: dict) -> bytes:
    raw = event.get("body") or ""
    return base64.b64decode(raw) if event.get("isBase64Encoded") else raw.encode()


def _cuerpo(event: dict) -> dict:
    try:
        datos = json.loads(_cuerpo_bytes(event) or b"{}")
    except ValueError as exc:
        raise ErrorTrama("El cuerpo debe ser JSON") from exc
    if not isinstance(datos, dict):
        raise ErrorTrama("El cuerpo debe ser un objeto JSON")
    return datos


def _token(event: dict) -> str | None:
    h = {k.lower(): v for k, v in (event.get("headers") or {}).items()}
    auth = h.get("authorization", "")
    return auth[7:].strip() if auth.lower().startswith("bearer ") else None


def api(event: dict, _ctx=None) -> dict:
    s = servicio()
    ruta = event.get("routeKey", "")
    params = event.get("pathParameters") or {}
    try:
        if ruta == "GET /v1/salud":
            return _json(200, {"ok": True})
        if ruta == "POST /v1/tiendas":
            codigo = os.environ.get("CODIGO_REGISTRO", "")
            dado = {k.lower(): v for k, v in (event.get("headers") or {}).items()}.get("x-trama-registro", "")
            # Si se configuró un código, solo quien lo tenga puede dar de alta tiendas
            if codigo and not hmac.compare_digest(dado.encode(), codigo.encode()):
                return _json(403, {"error": "Código de registro inválido"})
            b = _cuerpo(event)
            return _json(201, s.registrar_tienda(b.get("nombre", ""), b.get("pey_api_key", ""),
                                                 b.get("webhook_secret", ""), b.get("aviso_url", ""),
                                                 b.get("bank_account_id", "")))
        tienda = s.autenticar(_token(event))
        if ruta == "GET /v1/tienda":
            return _json(200, s.estado_tienda(tienda))
        if ruta == "PATCH /v1/tienda":
            return _json(200, s.actualizar_tienda(tienda, _cuerpo(event)))
        if ruta == "POST /v1/pedidos":
            b = _cuerpo(event)
            return _json(201, s.crear_pedido(tienda, b.get("ref"), b.get("total"), b.get("etapas") or [],
                                             b.get("descripcion", "")))
        if ruta == "GET /v1/pedidos/{ref}":
            return _json(200, s.consultar_pedido(tienda, params["ref"]))
        if ruta == "POST /v1/pedidos/{ref}/cobros":
            b = _cuerpo(event)
            return _json(201, s.crear_cobro(tienda, params["ref"], b.get("metodo", "qr"), b.get("telefono")))
        if ruta == "POST /v1/pedidos/{ref}/etapas/{orden}/habilitar":
            return _json(200, s.habilitar_etapa(tienda, params["ref"], int(params["orden"])))
        return _json(404, {"error": "ruta no encontrada"})
    except ErrorTrama as exc:
        return _json(exc.status, {"error": str(exc)})
    except Conflicto as exc:
        return _json(409, {"error": str(exc)})
    except (ValueError, KeyError) as exc:
        log.warning("Petición inválida en %s: %s", ruta, exc)
        return _json(400, {"error": "Petición inválida"})


def webhook(event: dict, _ctx=None) -> dict:
    s = servicio()
    tid = (event.get("pathParameters") or {}).get("tienda", "")
    tienda = s.d.tienda(tid) if tid else None
    if not tienda or not tienda.get("webhook_secret"):
        return _json(404, {"error": "webhook no configurado"})
    cuerpo = _cuerpo_bytes(event)
    headers = event.get("headers") or {}
    try:
        evento = verificar(s.d.descifrar(tienda["webhook_secret"], tid), cuerpo, headers)
    except FirmaInvalida as exc:
        log.warning("Webhook con firma inválida (tienda %s): %s", tid, exc)
        return _json(401, {"error": "firma inválida"})
    webhook_id = {k.lower(): v for k, v in headers.items()}["webhook-id"]
    try:
        resultado = s.procesar_webhook(tienda, webhook_id, evento)
    except (PeyError, Conflicto) as exc:
        # Respondemos error para que pey vuelva a intentar
        log.warning("No pude confirmar el webhook %s: %s", webhook_id, exc)
        return _json(503, {"error": "reintentar"})
    log.info("Webhook %s (tienda %s): %s", webhook_id, tid, resultado)
    return _json(200, {"resultado": resultado})


def barrido(_event=None, _ctx=None) -> dict:
    conteo = servicio().barrido()
    log.info("Barrido: %s", conteo)
    return conteo
