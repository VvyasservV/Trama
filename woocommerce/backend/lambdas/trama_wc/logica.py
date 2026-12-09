"""Reglas de cobro por etapas para pedidos de WooCommerce.

Igual que en Trama:
- El webhook es la señal; GET /transaction de pey es la fuente de verdad.
- Una transacción de pey solo se aplica una vez.
- Un pago que no cuadra (moneda, monto menor, etapa ya pagada) se guarda para devolverlo, no se aplica.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import logging
import secrets
import time
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Callable

from .datos import Conflicto, Datos
from .firma import secreto_valido
from .pey import Pey, PeyError

log = logging.getLogger("trama_wc.logica")

EVENTOS_PAGO = {"codi.qr.payment_received", "codi.pn.payment_received"}
MAX_ETAPAS = 6
CENTAVO = Decimal("0.01")
EXPIRACION_SEG = 15 * 60

FabricaPey = Callable[[str, str], Pey]  # (api_key, bank_account_id) -> Pey


class ErrorTrama(Exception):
    """Error que se le puede mostrar a la tienda o a quien paga."""

    def __init__(self, mensaje: str, status: int = 400):
        super().__init__(mensaje)
        self.status = status


def ahora() -> datetime:
    return datetime.now(timezone.utc)


def iso(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def dinero(v) -> Decimal:
    try:
        d = Decimal(str(v)).quantize(CENTAVO)
    except Exception as exc:  # noqa: BLE001
        raise ErrorTrama("Monto inválido") from exc
    if not d.is_finite():
        raise ErrorTrama("Monto inválido")
    return d


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def mensaje_error_pey(exc: PeyError) -> str:
    texto = str(exc).lower()
    if exc.tipo == "INVALID_STATE" or "codi enabled" in texto or "not active" in texto:
        return "La tienda todavía está activando sus cobros con CoDi. Intenta más tarde."
    if exc.status == 401 or exc.tipo in ("UNAUTHORIZED", "FORBIDDEN"):
        return "La tienda tiene un problema con su conexión a pey."
    return "No pudimos generar el cobro con el banco. Intenta de nuevo."


class Servicio:
    def __init__(self, datos: Datos, fabrica_pey: FabricaPey, url_publica: str = ""):
        self.d = datos
        self.fabrica_pey = fabrica_pey
        self.url_publica = url_publica.rstrip("/")

    # ============================================================ tiendas
    def registrar_tienda(self, nombre: str, pey_api_key: str, webhook_secret: str = "",
                         aviso_url: str = "", bank_account_id: str = "") -> dict:
        nombre = (nombre or "").strip()[:120]
        if not nombre or not pey_api_key:
            raise ErrorTrama("Falta el nombre de la tienda o la API key de pey")
        if webhook_secret and not secreto_valido(webhook_secret):
            raise ErrorTrama("El secreto del webhook debe ser el whsec_... que te da pey")
        if aviso_url and not aviso_url.startswith("https://"):
            raise ErrorTrama("La URL de avisos debe usar https")
        tid = secrets.token_hex(8)
        token = f"{tid}.{secrets.token_urlsafe(32)}"
        aviso_secreto = secrets.token_urlsafe(32)
        item = {
            "tid": tid, "nombre": nombre, "token_hash": _hash(token), "creada": iso(ahora()),
            "pey_key": self.d.cifrar(pey_api_key, tid), "aviso_url": aviso_url,
            "aviso_secreto": self.d.cifrar(aviso_secreto, tid), "bank_account_id": bank_account_id,
            "contador": 0,
        }
        if webhook_secret:
            item["webhook_secret"] = self.d.cifrar(webhook_secret, tid)
        self.d.crear_tienda(item)
        return {"tienda_id": tid, "token": token, "aviso_secreto": aviso_secreto,
                "webhook_url": f"{self.url_publica}/v1/webhooks/{tid}"}

    def autenticar(self, token: str | None) -> dict:
        if not token or "." not in token:
            raise ErrorTrama("Falta el token de la tienda", 401)
        tid = token.split(".", 1)[0]
        tienda = self.d.tienda(tid)
        if not tienda or not hmac.compare_digest(tienda["token_hash"], _hash(token)):
            raise ErrorTrama("Token inválido", 401)
        return tienda

    def actualizar_tienda(self, tienda: dict, cambios: dict) -> dict:
        tid = tienda["tid"]
        nuevos: dict = {}
        if cambios.get("pey_api_key"):
            nuevos["pey_key"] = self.d.cifrar(cambios["pey_api_key"], tid)
        if cambios.get("webhook_secret"):
            if not secreto_valido(cambios["webhook_secret"]):
                raise ErrorTrama("El secreto del webhook debe ser el whsec_... que te da pey")
            nuevos["webhook_secret"] = self.d.cifrar(cambios["webhook_secret"], tid)
        if "aviso_url" in cambios:
            if cambios["aviso_url"] and not str(cambios["aviso_url"]).startswith("https://"):
                raise ErrorTrama("La URL de avisos debe usar https")
            nuevos["aviso_url"] = cambios["aviso_url"] or ""
        if "bank_account_id" in cambios:
            nuevos["bank_account_id"] = cambios["bank_account_id"] or ""
        if nuevos:
            self.d.actualizar_tienda(tid, nuevos)
        return self.estado_tienda({**tienda, **nuevos})

    def estado_tienda(self, tienda: dict) -> dict:
        return {"tienda_id": tienda["tid"], "nombre": tienda["nombre"],
                "webhook_listo": bool(tienda.get("webhook_secret")),
                "webhook_url": f"{self.url_publica}/v1/webhooks/{tienda['tid']}",
                "aviso_url": tienda.get("aviso_url", "")}

    def _pey(self, tienda: dict) -> Pey:
        return self.fabrica_pey(self.d.descifrar(tienda["pey_key"], tienda["tid"]), tienda.get("bank_account_id", ""))

    # ============================================================ pedidos
    def crear_pedido(self, tienda: dict, ref: str, total, etapas: list[dict], descripcion: str = "") -> dict:
        ref = str(ref or "").strip()
        if not ref or len(ref) > 64:
            raise ErrorTrama("Falta la referencia del pedido")
        total = dinero(total)
        if total <= 0:
            raise ErrorTrama("El total debe ser mayor a cero")
        if not etapas:
            etapas = [{"nombre": "Pago total", "monto": total}]
        if len(etapas) > MAX_ETAPAS:
            raise ErrorTrama(f"Un pedido lleva de 1 a {MAX_ETAPAS} etapas")
        lista = []
        for i, e in enumerate(etapas, start=1):
            nombre, monto = str(e.get("nombre", "")).strip()[:60], dinero(e.get("monto"))
            if not nombre or monto <= 0:
                raise ErrorTrama("Cada etapa necesita nombre y un monto mayor a cero")
            lista.append({"orden": i, "nombre": nombre, "monto": monto, "pagado": Decimal("0.00"),
                          "estado": "pendiente", "cobro": ""})
        suma = sum((e["monto"] for e in lista), Decimal("0.00"))
        if suma != total:
            raise ErrorTrama(f"Las etapas suman ${suma:,.2f} y el total es ${total:,.2f}")
        lista[0]["estado"] = "por_cobrar"
        item = {"tid": tienda["tid"], "ref": ref, "total": total, "descripcion": descripcion.strip()[:120],
                "etapas": lista, "creado": iso(ahora()), "por_devolver": []}
        if not self.d.crear_pedido(item):
            existente = self.d.pedido(tienda["tid"], ref)
            # Reintento idéntico de la tienda: se regresa el mismo pedido
            if existente and existente["total"] == total and [
                    (e["nombre"], e["monto"]) for e in existente["etapas"]] == [(e["nombre"], e["monto"]) for e in lista]:
                return self.vista_pedido(existente)
            raise ErrorTrama("Ya existe un pedido con esa referencia y es distinto", 409)
        return self.vista_pedido(self.d.pedido(tienda["tid"], ref))

    def _pedido(self, tienda: dict, ref: str) -> dict:
        p = self.d.pedido(tienda["tid"], str(ref))
        if not p:
            raise ErrorTrama("Ese pedido no existe", 404)
        return p

    def habilitar_etapa(self, tienda: dict, ref: str, orden: int) -> dict:
        p = self._pedido(tienda, ref)
        etapa = next((e for e in p["etapas"] if int(e["orden"]) == int(orden)), None)
        if not etapa:
            raise ErrorTrama("Esa etapa no existe", 404)
        if etapa["estado"] != "pendiente":
            raise ErrorTrama("Esa etapa ya se puede cobrar o ya está pagada", 409)
        if any(e["estado"] != "pagada" for e in p["etapas"] if int(e["orden"]) < int(orden)):
            raise ErrorTrama("Primero deben estar pagadas las etapas anteriores", 409)
        etapa["estado"] = "por_cobrar"
        self.d.guardar_pedido(p)
        return self.vista_pedido(p)

    def consultar_pedido(self, tienda: dict, ref: str) -> dict:
        p = self._pedido(tienda, ref)
        actual = self._etapa_por_cobrar(p)
        if actual and actual.get("cobro"):
            cobro = self.d.cobro(actual["cobro"])
            if cobro and cobro["estado"] == "pendiente" and cobro["expira"] <= iso(ahora()):
                self.revisar_cobro(cobro)
                p = self._pedido(tienda, ref)
        return self.vista_pedido(p)

    @staticmethod
    def _etapa_por_cobrar(p: dict) -> dict | None:
        return next((e for e in p["etapas"] if e["estado"] == "por_cobrar"), None)

    def vista_pedido(self, p: dict) -> dict:
        etapas = []
        cobro_vigente = None
        for e in p["etapas"]:
            etapas.append({"orden": int(e["orden"]), "nombre": e["nombre"], "monto": str(e["monto"]),
                           "pagado": str(e["pagado"]), "estado": e["estado"]})
            if e["estado"] == "por_cobrar" and e.get("cobro"):
                c = self.d.cobro(e["cobro"])
                if c and c["estado"] == "pendiente" and c["expira"] > iso(ahora()):
                    cobro_vigente = self.vista_cobro(c)
        pagado = sum((Decimal(str(e["pagado"])) for e in p["etapas"]), Decimal("0.00"))
        liquidado = all(e["estado"] == "pagada" for e in p["etapas"])
        return {"ref": p["ref"], "total": str(p["total"]), "pagado": str(pagado), "liquidado": liquidado,
                "etapas": etapas, "cobro_vigente": cobro_vigente,
                "por_devolver": [{**d, "monto": str(d["monto"])} for d in p.get("por_devolver", [])]}

    @staticmethod
    def vista_cobro(c: dict) -> dict:
        return {"id": c["cid"], "etapa": int(c["etapa"]), "monto": str(c["monto"]), "metodo": c["metodo"],
                "estado": c["estado"], "expira": c["expira"], "qr_string": c.get("qr_string"),
                "qr_image": c.get("qr_image")}

    # ============================================================ cobros
    def crear_cobro(self, tienda: dict, ref: str, metodo: str = "qr", telefono: str | None = None) -> dict:
        p = self._pedido(tienda, ref)
        etapa = self._etapa_por_cobrar(p)
        if not etapa:
            raise ErrorTrama("Este pedido no tiene una etapa por cobrar", 409)
        if metodo not in ("qr", "push"):
            raise ErrorTrama("Método de pago no válido")
        if metodo == "push" and (not telefono or not telefono.isdigit() or len(telefono) != 10):
            raise ErrorTrama("El celular debe tener 10 dígitos")
        if etapa.get("cobro"):
            previo = self.d.cobro(etapa["cobro"])
            if previo and previo["estado"] == "pendiente" and previo["expira"] > iso(ahora()) \
                    and previo["metodo"] == metodo:
                return self.vista_cobro(previo)  # no generamos cobros duplicados

        monto = Decimal(str(etapa["monto"])) - Decimal(str(etapa["pagado"]))
        num_ref = self.d.siguiente_num_ref(tienda["tid"])
        concepto = f"Pedido {p['ref']} {etapa['nombre']}"[:40]
        metadata = {"tienda": tienda["tid"], "pedido": p["ref"], "etapa": str(etapa["orden"])}
        pey = self._pey(tienda)
        try:
            if metodo == "qr":
                r = pey.crear_qr(monto, concepto, num_ref, EXPIRACION_SEG, metadata)
                pey_id, qr_string, qr_image = r["id"], r.get("qrString"), r.get("qrImage")
            else:
                r = pey.crear_push(monto, telefono, concepto, num_ref, EXPIRACION_SEG, metadata)
                pey_id, qr_string, qr_image = r["transactionId"], None, None
        except PeyError as exc:
            log.error("pey no creó el cobro: %s (%s) requestId=%s", exc, exc.tipo, exc.request_id)
            raise ErrorTrama(mensaje_error_pey(exc), 502) from exc

        cobro = {"cid": secrets.token_hex(10), "tid": tienda["tid"], "ref": p["ref"], "etapa": int(etapa["orden"]),
                 "monto": monto, "metodo": metodo, "pey_id": pey_id, "estado": "pendiente", "num_ref": num_ref,
                 "expira": iso(ahora() + timedelta(seconds=EXPIRACION_SEG)), "creado": iso(ahora())}
        if qr_string:
            cobro["qr_string"] = qr_string
        if qr_image:
            cobro["qr_image"] = qr_image
        self.d.crear_cobro(cobro)
        etapa["cobro"] = cobro["cid"]
        self.d.guardar_pedido(p)
        return self.vista_cobro(cobro)

    # ============================================================ pagos
    @staticmethod
    def _pertenece(cobro: dict, tx: dict) -> bool:
        if cobro["metodo"] == "push":
            return tx.get("id") == cobro["pey_id"]
        payable = tx.get("payableId")
        return payable is None or payable == cobro["pey_id"]

    def aplicar_transaccion(self, cobro: dict, tx: dict) -> str:
        """Aplica una transacción PAID ya confirmada con pey. Idempotente."""
        if tx.get("status") != "PAID":
            return "no pagada"
        if not self._pertenece(cobro, tx):
            log.error("La transacción %s no corresponde al cobro %s", tx.get("id"), cobro["cid"])
            return "no corresponde"
        monto = dinero(tx.get("amount", 0))
        moneda = str(tx.get("currency") or "").upper()
        if not self.d.reservar_transaccion(tx["id"], {"cid": cobro["cid"], "monto": monto}):
            return "duplicada"

        for _ in range(5):  # bloqueo optimista sobre el pedido
            p = self.d.pedido(cobro["tid"], cobro["ref"])
            etapa = next(e for e in p["etapas"] if int(e["orden"]) == int(cobro["etapa"]))
            motivo = None
            if moneda != "MXN":
                motivo = f"moneda {moneda or 'no informada'}"
            elif monto < Decimal(str(cobro["monto"])):
                motivo = f"pagó {monto} de {cobro['monto']}"
            elif etapa["estado"] == "pagada":
                motivo = "la etapa ya estaba pagada"
            if motivo:
                p.setdefault("por_devolver", []).append(
                    {"transaccion": tx["id"], "monto": monto, "motivo": motivo})
            else:
                # Solo se abona lo que se cobró: si pagó de más, el excedente se aparta para devolverlo
                esperado = Decimal(str(cobro["monto"]))
                if monto > esperado:
                    p.setdefault("por_devolver", []).append(
                        {"transaccion": tx["id"], "monto": monto - esperado,
                         "motivo": f"pagó {monto} y el cobro era de {esperado}"})
                etapa["pagado"] = Decimal(str(etapa["pagado"])) + esperado
                # La siguiente etapa espera a que la tienda la habilite (ej. al terminar producción)
                etapa["estado"] = "pagada"
            try:
                self.d.guardar_pedido(p)
                break
            except Conflicto:
                continue
        else:
            raise Conflicto("No pude guardar el pago tras varios intentos")
        self.d.cerrar_cobro(cobro["cid"], "pagado" if not motivo else "revisar")
        self.avisar_tienda(cobro["tid"], cobro["ref"], "por_devolver" if motivo else "etapa_pagada")
        return "para devolver" if motivo else "pagado"

    def procesar_webhook(self, tienda: dict, webhook_id: str, evento: dict) -> str:
        """El evento ya viene con la firma verificada."""
        if self.d.aviso_visto(tienda["tid"], webhook_id):
            return "duplicado"
        tipo = evento.get("type", "")
        if tipo not in EVENTOS_PAGO:
            self.d.marcar_aviso(tienda["tid"], webhook_id, "ignorado")
            return "ignorado"
        pey_id = evento.get("codiQrId") if tipo == "codi.qr.payment_received" else evento.get("transactionId")
        cobro = self.d.cobro_por_pey(pey_id) if pey_id else None
        if not cobro or cobro["tid"] != tienda["tid"]:
            # Un aviso firmado por una tienda nunca toca cobros de otra
            self.d.marcar_aviso(tienda["tid"], webhook_id, "cobro desconocido")
            return "cobro desconocido"
        tx = self._pey(tienda).transaccion(evento["transactionId"])  # si falla, pey reintenta
        if tx.get("status") != "PAID":
            raise PeyError("La transacción aún no aparece como pagada", "NOT_PAID")
        resultado = self.aplicar_transaccion(cobro, tx)
        self.d.marcar_aviso(tienda["tid"], webhook_id, resultado)
        return resultado

    def revisar_cobro(self, cobro: dict) -> str:
        """Si un cobro venció sin aviso, pregunta a pey antes de darlo por expirado."""
        if cobro["estado"] != "pendiente":
            return cobro["estado"]
        tienda = self.d.tienda(cobro["tid"])
        try:
            pey = self._pey(tienda)
            txs = pey.transacciones_qr(cobro["pey_id"]) if cobro["metodo"] == "qr" \
                else [pey.transaccion(cobro["pey_id"])]
        except PeyError as exc:
            log.warning("No pude confirmar el cobro %s con pey: %s", cobro["cid"], exc)
            return "sin confirmar"
        resultado = "expirado"
        for t in (t for t in txs if t.get("status") == "PAID"):
            r = self.aplicar_transaccion(cobro, t)
            if r in ("pagado", "para devolver"):
                resultado = r
        if resultado == "expirado" and cobro["expira"] <= iso(ahora()):
            self.d.cerrar_cobro(cobro["cid"], "expirado")
        return resultado

    def barrido(self) -> dict:
        """Lo corre EventBridge cada pocos minutos: rescata pagos cuyo webhook no llegó."""
        conteo: dict[str, int] = {}
        for c in self.d.cobros_vencidos(iso(ahora())):
            cobro = self.d.cobro(c["cid"])
            if cobro:
                r = self.revisar_cobro(cobro)
                conteo[r] = conteo.get(r, 0) + 1
        return conteo

    # ============================================================ avisos a WordPress
    avisador: Callable[[str, bytes, dict], None] | None = None

    def avisar_tienda(self, tid: str, ref: str, evento: str) -> None:
        """Le avisa a WordPress que algo cambió. WordPress no confía en el aviso: vuelve a consultar."""
        tienda = self.d.tienda(tid)
        if not tienda or not tienda.get("aviso_url") or not self.avisador:
            return
        cuerpo = json.dumps({"pedido": ref, "evento": evento, "ts": int(time.time())}).encode()
        secreto = self.d.descifrar(tienda["aviso_secreto"], tid)
        firma = hmac.new(secreto.encode(), cuerpo, hashlib.sha256).hexdigest()
        try:
            self.avisador(tienda["aviso_url"], cuerpo, {"X-Trama-Firma": firma, "Content-Type": "application/json"})
        except Exception as exc:  # noqa: BLE001 - el aviso es de cortesía; WordPress también consulta
            log.warning("No pude avisar a la tienda %s: %s", tid, exc)
