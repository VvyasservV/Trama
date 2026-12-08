"""API de Trama: pedidos por etapas cobrados con CoDi a través de la API de pey."""
from __future__ import annotations

import asyncio
import base64
import contextlib
import json
import logging
import os
import secrets
from collections import Counter
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from zoneinfo import ZoneInfo

from fastapi import Depends, FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from standardwebhooks.webhooks import Webhook, WebhookVerificationError

from .cfdi.muestras import cfdi_xml
from .cfdi.parser import CfdiError, parse_cfdi
from .config import Settings, get_settings
from .db import CERO, Cobro, Etapa, Factura, Pago, Pedido, ahora, crear_motor
from .excel import exportar
from .pagos import (
    EtapaIn, TramaError, agregar_nota, comision_tarjeta, crear_cobro, crear_pedido, crear_pedido_demo,
    estado_pedido, habilitar_etapa, procesar_evento, revisar_cobro,
)
from .pey import PeyError, PeyHttp, PeySimulado
from .rep import complementos, revisar_factura
from .storage import Cifrador

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("trama")
CDMX = ZoneInfo("America/Mexico_City")


class Estado:
    def __init__(self, cfg: Settings):
        self.cfg = cfg
        self.motor, self.Sesion = crear_motor(cfg.database_url)
        self.cifrador = Cifrador(cfg.fernet_key)
        if cfg.es_mock:
            self.pey = PeySimulado()
            secreto = cfg.pey_webhook_secret or "whsec_" + base64.b64encode(os.urandom(24)).decode()
            log.warning("MODO SIMULADO: no se cobra dinero real. Usa PEY_MODE=live en producción.")
        else:
            self.pey = PeyHttp(cfg.pey_api_key, cfg.pey_base_url, cfg.pey_bank_account_id)
            secreto = cfg.pey_webhook_secret
            for nombre, valor in (("PEY_WEBHOOK_SECRET", secreto), ("FERNET_KEY", cfg.fernet_key),
                                  ("NEGOCIO_TOKEN", cfg.negocio_token)):
                if not valor:
                    raise RuntimeError(f"Falta {nombre} para el modo live")
        self.webhook = Webhook(secreto)


# ---------------------------------------------------------------- esquemas

class EtapaEntrada(BaseModel):
    nombre: str = Field(max_length=80)
    monto: str
    al_pagar: str = Field("", max_length=80)


class PedidoEntrada(BaseModel):
    cliente: str = Field(max_length=120)
    descripcion: str = Field(max_length=1000)
    total: str
    etapas: list[EtapaEntrada]


class CobroEntrada(BaseModel):
    metodo: str = "qr"
    telefono: str | None = None


class TextoEntrada(BaseModel):
    texto: str = Field("", max_length=500)


class CodigoEntrada(BaseModel):
    codigo: str = Field(max_length=100)


def _monto(texto: str) -> Decimal:
    try:
        return Decimal(str(texto).replace(",", "").replace("$", "").strip()).quantize(Decimal("0.01"))
    except InvalidOperation:
        raise TramaError(f"Monto inválido: {texto}")


# ---------------------------------------------------------------- vistas

def _cobro_json(c: Cobro) -> dict:
    return {
        "id": c.id, "metodo": c.metodo, "estado": c.estado, "monto": str(c.monto),
        "creado": c.creado.isoformat(), "expira": c.expira.isoformat(),
        "pagado": c.pagado.isoformat() if c.pagado else None,
        "qr_string": c.qr_string, "qr_image": c.qr_image,
    }


def _pedido_json(p: Pedido, cfg: Settings, publico: bool) -> dict:
    cobrado = sum((e.pagado for e in p.etapas), CERO)
    datos = {
        "id": None if publico else p.id,
        "folio": p.folio,
        "token": p.token,
        # En la página pública solo va el primer nombre del cliente
        "cliente": p.cliente.split()[0] if publico else p.cliente,
        "descripcion": p.descripcion,
        "total": str(p.total),
        "cobrado": str(cobrado),
        "por_cobrar": str(p.total - cobrado),
        "estado": estado_pedido(p),
        "liquidado": all(e.estado == "pagada" for e in p.etapas),
        "cancelado": p.cancelado,
        "demo": p.demo,
        "precio_demo": str(cfg.precio_demo_mxn) if p.demo else None,
        "creado": p.creado.isoformat(),
        "negocio": cfg.negocio_nombre,
        "etapas": [
            {
                "orden": e.orden, "nombre": e.nombre, "al_pagar": e.al_pagar, "monto": str(e.monto),
                "pagado": str(e.pagado), "restante": str(e.restante), "estado": e.estado,
                "liquidada": e.liquidada.isoformat() if e.liquidada else None,
                "a_cobrar": str(cfg.precio_demo_mxn if p.demo else min(e.restante, cfg.limite_cobro_mxn)),
                "cobro": _cobro_json(e.cobros[-1]) if e.cobros and e.estado == "por_cobrar" else None,
            }
            for e in p.etapas
        ],
        "avances": [{"fecha": a.fecha.isoformat(), "tipo": a.tipo, "texto": a.texto} for a in reversed(p.avances)],
    }
    if not publico:
        f = p.factura
        datos["factura"] = None if f is None else {
            "uuid": f.uuid, "serie_folio": f.serie_folio, "fecha": f.fecha, "metodo_pago": f.metodo_pago,
            "moneda": f.moneda, "total": str(f.total), "receptor_rfc": f.receptor_rfc,
            "receptor_nombre": f.receptor_nombre,
        }
        datos["complementos"] = complementos(p)
    return datos


def _resumen_pedido(p: Pedido) -> dict:
    cobrado = sum((e.pagado for e in p.etapas), CERO)
    return {"folio": p.folio, "id": p.id, "cliente": p.cliente, "descripcion": p.descripcion[:80],
            "total": str(p.total), "cobrado": str(cobrado), "estado": estado_pedido(p),
            "liquidado": all(e.estado == "pagada" for e in p.etapas), "demo": p.demo,
            "creado": p.creado.isoformat(), "con_factura": p.factura is not None}


def limpiar(estado: Estado) -> None:
    limite = ahora() - timedelta(days=estado.cfg.clabe_ttl_dias)
    with estado.Sesion() as db:
        for pago in db.scalars(select(Pago).where(Pago.clabe_cifrada.is_not(None), Pago.pagado < limite)):
            pago.clabe_cifrada = None
        db.commit()


async def _limpieza_periodica(estado: Estado) -> None:
    while True:
        try:
            limpiar(estado)
        except Exception:  # noqa: BLE001
            log.exception("Falló la limpieza")
        await asyncio.sleep(3600)


# ---------------------------------------------------------------- app

def create_app(cfg: Settings | None = None) -> FastAPI:
    cfg = cfg or get_settings()
    estado = Estado(cfg)

    @contextlib.asynccontextmanager
    async def lifespan(app: FastAPI):
        tarea = asyncio.create_task(_limpieza_periodica(estado))
        yield
        tarea.cancel()

    app = FastAPI(title="Trama", lifespan=lifespan, docs_url="/api/docs" if cfg.es_mock else None,
                  redoc_url=None, openapi_url="/api/openapi.json" if cfg.es_mock else None)
    app.state.estado = estado

    @app.exception_handler(TramaError)
    async def _error_negocio(request: Request, exc: TramaError):
        return JSONResponse({"detail": str(exc)}, status_code=400)

    def db_dep():
        with estado.Sesion() as db:
            yield db

    def negocio_dep(request: Request):
        if not cfg.negocio_token:
            raise HTTPException(503, "Configura NEGOCIO_TOKEN para usar el panel")
        token = request.headers.get("authorization", "").removeprefix("Bearer ").strip()
        if not secrets.compare_digest(token.encode(), cfg.negocio_token.encode()):
            raise HTTPException(401, "Contraseña incorrecta")

    def por_token(db, token: str) -> Pedido:
        p = db.scalar(select(Pedido).where(Pedido.token == token))
        if not p:
            raise HTTPException(404, "No encontramos ese pedido")
        return p

    def por_id(db, pedido_id: int) -> Pedido:
        p = db.get(Pedido, pedido_id)
        if not p:
            raise HTTPException(404, "No encontramos ese pedido")
        return p

    def etapa_de(p: Pedido, orden: int) -> Etapa:
        e = next((e for e in p.etapas if e.orden == orden), None)
        if not e:
            raise HTTPException(404, "Esa etapa no existe")
        return e

    async def refrescar(db, p: Pedido) -> None:
        for e in p.etapas:
            if e.cobros:
                await revisar_cobro(db, estado.pey, estado.cifrador, e.cobros[-1])
        db.refresh(p)

    def guardar_factura(db, p: Pedido, c) -> list[str]:
        if not c.uuid:
            raise TramaError("El XML no trae timbre fiscal (UUID)")
        avisos = revisar_factura(c, p)
        if p.factura:
            db.delete(p.factura)
            db.flush()
        db.add(Factura(pedido=p, uuid=c.uuid, serie_folio=f"{c.serie}-{c.folio}".strip("-"), fecha=c.fecha,
                       metodo_pago=c.metodo_pago, moneda=c.moneda or "MXN", total=c.total,
                       emisor_rfc=c.emisor_rfc, receptor_rfc=c.receptor_rfc, receptor_nombre=c.receptor_nombre))
        db.commit()
        db.refresh(p)
        return avisos

    # ----- público
    @app.get("/api/config")
    def config_publica():
        return {"negocio": cfg.negocio_nombre, "simulado": cfg.es_mock, "demo": cfg.demo_activa,
                "precio_demo": str(cfg.precio_demo_mxn) if cfg.demo_activa else None,
                "limite_cobro": str(cfg.limite_cobro_mxn), "expiracion_seg": max(cfg.cobro_expiracion_seg, 360)}

    @app.get("/api/p/{token}")
    async def ver_pedido(token: str, db=Depends(db_dep)):
        p = por_token(db, token)
        await refrescar(db, p)
        return _pedido_json(p, cfg, publico=True)

    @app.post("/api/p/{token}/etapas/{orden}/cobro")
    async def pagar_etapa(token: str, orden: int, datos: CobroEntrada, db=Depends(db_dep)):
        p = por_token(db, token)
        await crear_cobro(db, estado.pey, cfg, etapa_de(p, orden), datos.metodo, datos.telefono)
        db.refresh(p)
        return _pedido_json(p, cfg, publico=True)

    @app.post("/api/demo")
    def demo(datos: CodigoEntrada, db=Depends(db_dep)):
        p = crear_pedido_demo(db, cfg, datos.codigo)
        # Factura PPD sintética para mostrar los datos de los complementos de pago
        xml = cfdi_xml(f"demo-{p.token}", p.creado.astimezone(CDMX).strftime("%Y-%m-%dT%H:%M:%S"),
                       "10344.83", metodo="PPD", receptor=("XAXX010101000", "PUBLICO EN GENERAL"),
                       total="12000.00", iva="1655.17")
        guardar_factura(db, p, parse_cfdi(xml, "demo.xml"))
        return {"token": p.token, "folio": p.folio}

    @app.post("/api/p/{token}/demo/avanzar")
    def demo_avanzar(token: str, db=Depends(db_dep)):
        """Solo pedidos demo: el jurado hace de taller y habilita la siguiente etapa."""
        p = por_token(db, token)
        if not p.demo:
            raise HTTPException(403, "Solo disponible en pedidos de demostración")
        siguiente = next((e for e in p.etapas if e.estado == "pendiente"), None)
        if not siguiente:
            raise TramaError("No hay más etapas por habilitar")
        nota = {2: "La mesa ya está armada; falta el acabado.", 3: "La mesa está lista para entregar."}
        habilitar_etapa(db, p, siguiente.orden, nota.get(siguiente.orden, ""))
        db.refresh(p)
        return _pedido_json(p, cfg, publico=True)

    @app.post("/api/webhooks/pey")
    async def webhook_pey(request: Request, db=Depends(db_dep)):
        cuerpo = await request.body()  # bytes crudos: la firma se calcula sobre esto
        headers = {k.lower(): v for k, v in request.headers.items()}
        try:
            evento = estado.webhook.verify(cuerpo, headers)
        except WebhookVerificationError:
            log.warning("Webhook con firma inválida")
            raise HTTPException(401, "firma inválida")
        try:
            resultado = await procesar_evento(db, estado.pey, estado.cifrador, headers["webhook-id"], evento)
        except PeyError as exc:
            log.warning("No se pudo confirmar el webhook %s: %s", headers.get("webhook-id"), exc)
            return JSONResponse({"ok": False}, status_code=503)  # pey reintenta
        log.info("Webhook %s: %s", headers.get("webhook-id"), resultado)
        return {"ok": True, "resultado": resultado}

    if cfg.es_mock:
        @app.post("/api/simulador/pagar/{cobro_id}")
        async def simular_pago(cobro_id: int, db=Depends(db_dep)):
            """Solo en modo simulado: imita el webhook firmado que mandaría pey."""
            cobro = db.get(Cobro, cobro_id)
            if not cobro:
                raise HTTPException(404, "cobro no existe")
            evento = estado.pey.simular_pago(cobro.pey_id)
            cuerpo = json.dumps(evento)
            msg_id = f"msg_{secrets.token_hex(8)}"
            momento = datetime.now(timezone.utc)
            headers = {"webhook-id": msg_id, "webhook-timestamp": str(int(momento.timestamp())),
                       "webhook-signature": estado.webhook.sign(msg_id, momento, cuerpo)}
            verificado = estado.webhook.verify(cuerpo, headers)
            return {"ok": True, "resultado": await procesar_evento(db, estado.pey, estado.cifrador, msg_id, verificado)}

    # ----- negocio
    neg = [Depends(negocio_dep)]

    @app.get("/api/negocio/pedidos", dependencies=neg)
    def lista(db=Depends(db_dep)):
        return [_resumen_pedido(p) for p in db.scalars(select(Pedido).order_by(Pedido.id.desc()).limit(200))]

    @app.post("/api/negocio/pedidos", dependencies=neg)
    def nuevo(datos: PedidoEntrada, db=Depends(db_dep)):
        etapas = [EtapaIn(e.nombre, _monto(e.monto), e.al_pagar) for e in datos.etapas]
        p = crear_pedido(db, datos.cliente, datos.descripcion, _monto(datos.total), etapas)
        return _pedido_json(p, cfg, publico=False)

    @app.get("/api/negocio/pedidos/{pedido_id}", dependencies=neg)
    async def detalle(pedido_id: int, db=Depends(db_dep)):
        p = por_id(db, pedido_id)
        await refrescar(db, p)
        return _pedido_json(p, cfg, publico=False)

    @app.post("/api/negocio/pedidos/{pedido_id}/etapas/{orden}/habilitar", dependencies=neg)
    def habilitar(pedido_id: int, orden: int, datos: TextoEntrada, db=Depends(db_dep)):
        p = por_id(db, pedido_id)
        habilitar_etapa(db, p, orden, datos.texto)
        db.refresh(p)
        return _pedido_json(p, cfg, publico=False)

    @app.post("/api/negocio/pedidos/{pedido_id}/notas", dependencies=neg)
    def nota(pedido_id: int, datos: TextoEntrada, db=Depends(db_dep)):
        p = por_id(db, pedido_id)
        agregar_nota(db, p, datos.texto)
        db.refresh(p)
        return _pedido_json(p, cfg, publico=False)

    @app.post("/api/negocio/pedidos/{pedido_id}/cancelar", dependencies=neg)
    def cancelar(pedido_id: int, db=Depends(db_dep)):
        p = por_id(db, pedido_id)
        if any(e.pagado > 0 for e in p.etapas):
            raise TramaError("El pedido ya tiene pagos; para cancelarlo primero devuelve el dinero")
        p.cancelado = True
        db.commit()
        return _pedido_json(p, cfg, publico=False)

    @app.post("/api/negocio/pedidos/{pedido_id}/factura", dependencies=neg)
    async def subir_factura(pedido_id: int, archivo: UploadFile = File(...), db=Depends(db_dep)):
        p = por_id(db, pedido_id)
        datos = await archivo.read(cfg.max_xml_kb * 1024 + 1)
        if len(datos) > cfg.max_xml_kb * 1024:
            raise TramaError("El XML pesa demasiado")
        try:
            c = parse_cfdi(datos, archivo.filename or "factura.xml")
        except CfdiError as exc:
            raise TramaError(str(exc)) from exc
        avisos = guardar_factura(db, p, c)
        return {"avisos": avisos, "pedido": _pedido_json(p, cfg, publico=False)}

    @app.get("/api/negocio/exportar.xlsx", dependencies=neg)
    def exportar_excel(db=Depends(db_dep)):
        pedidos = list(db.scalars(select(Pedido).order_by(Pedido.id)))
        nombre = f"trama_{datetime.now(CDMX).strftime('%Y%m%d_%H%M')}.xlsx"
        return Response(exportar(pedidos),
                        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        headers={"Content-Disposition": f'attachment; filename="{nombre}"', "Cache-Control": "no-store"})

    @app.get("/api/negocio/metricas", dependencies=neg)
    def metricas(db=Depends(db_dep)):
        pedidos = list(db.scalars(select(Pedido).where(Pedido.cancelado.is_(False))))
        cobros = list(db.scalars(select(Cobro)))
        pagos = list(db.scalars(select(Pago)))
        etapas = [e for p in pedidos for e in p.etapas]
        pagados = [c for c in cobros if c.estado == "pagado"]
        resueltos = [c for c in cobros if c.estado in ("pagado", "expirado")]
        buenos = [p for p in pagos if not p.extra]
        # De "toca cobrar" a "pagada": cuánto tarda el cliente en pagar cada etapa
        espera = sorted((e.liquidada - e.habilitada).total_seconds() for e in etapas if e.liquidada and e.habilitada)
        qr_a_pago = sorted((c.pagado - c.creado).total_seconds() for c in pagados if c.pagado)
        por_hora = Counter(c.pagado.astimezone(CDMX).hour for c in pagados if c.pagado)
        hoy = datetime.now(CDMX).date()
        dias = [hoy - timedelta(days=i) for i in range(13, -1, -1)]
        por_dia = Counter(c.pagado.astimezone(CDMX).date() for c in pagados if c.pagado)

        def mediana(v):
            return round(v[len(v) // 2], 1) if v else None
        reales = [p for p in pedidos if not p.demo]
        return {
            "pedidos": len(pedidos), "pedidos_demo": sum(1 for p in pedidos if p.demo),
            "liquidados": sum(1 for p in pedidos if all(e.estado == "pagada" for e in p.etapas)),
            "vendido_mxn": str(sum((p.total for p in reales), CERO)),
            "cobrado_mxn": str(sum((e.pagado for p in reales for e in p.etapas), CERO)),
            "por_cobrar_mxn": str(sum((e.restante for p in reales for e in p.etapas), CERO)),
            "recibido_codi_mxn": str(sum((p.monto - (p.excedente or CERO) for p in buenos), CERO)),
            "cobros": {"generados": len(cobros), "pagados": len(pagados),
                       "expirados": sum(1 for c in cobros if c.estado == "expirado"),
                       "qr": sum(1 for c in cobros if c.metodo == "qr"),
                       "push": sum(1 for c in cobros if c.metodo == "push")},
            "conversion_cobro_a_pago": round(len(pagados) / len(resueltos), 3) if resueltos else None,
            "mediana_seg_qr_a_pago": mediana(qr_a_pago),
            "mediana_seg_etapa_a_pago": mediana(espera),
            "comision_tarjeta_evitada_est_mxn": str(sum((comision_tarjeta(cfg, p.monto) for p in buenos), CERO)),
            "supuesto_tarjeta": f"{cfg.tarjeta_comision_pct}% + ${cfg.tarjeta_comision_fija}"
                                + (" + IVA" if cfg.tarjeta_iva else ""),
            "pagos_por_hora": [por_hora.get(h, 0) for h in range(24)],
            "pagos_por_dia": [{"dia": d.isoformat(), "pagos": por_dia.get(d, 0)} for d in dias],
            "devoluciones_pendientes": sum(1 for p in pagos if (p.extra or p.excedente > 0) and not p.devuelto),
        }

    @app.get("/api/negocio/pagos", dependencies=neg)
    def lista_pagos(db=Depends(db_dep)):
        salida = []
        for p in db.scalars(select(Pago).order_by(Pago.id.desc()).limit(100)):
            etapa = p.cobro.etapa
            salida.append({
                "id": p.id, "folio": etapa.pedido.folio, "etapa": etapa.nombre, "monto": str(p.monto),
                "pagado": p.pagado.astimezone(CDMX).isoformat(timespec="seconds"), "extra": p.extra,
                "excedente": str(p.excedente or 0), "motivo": p.motivo,
                "por_devolver": str(p.monto if p.extra else (p.excedente or 0)), "devuelto": p.devuelto,
                "clabe": f"••••{p.clabe_ultimos4}" if p.clabe_ultimos4 else None,
                "clabe_disponible": p.clabe_cifrada is not None, "clave_rastreo": p.clave_rastreo,
            })
        return salida

    @app.post("/api/negocio/pagos/{pago_id}/clabe", dependencies=neg)
    def ver_clabe(pago_id: int, db=Depends(db_dep)):
        """Muestra la CLABE completa solo para hacer una devolución manual por SPEI."""
        pago = db.get(Pago, pago_id)
        if not pago or not pago.clabe_cifrada:
            raise HTTPException(404, "No hay CLABE guardada para ese pago")
        log.info("Se consultó la CLABE del pago %s para devolución", pago_id)
        por_devolver = pago.monto if pago.extra else (pago.excedente or 0)
        return {"clabe": estado.cifrador.descifrar_texto(pago.clabe_cifrada), "monto": str(por_devolver)}

    @app.post("/api/negocio/pagos/{pago_id}/devuelto", dependencies=neg)
    def marcar_devuelto(pago_id: int, db=Depends(db_dep)):
        pago = db.get(Pago, pago_id)
        if not pago:
            raise HTTPException(404, "pago no existe")
        pago.devuelto, pago.clabe_cifrada = True, None
        db.commit()
        return {"ok": True}

    @app.get("/api/salud")
    def salud():
        return {"ok": True, "modo": "simulado" if cfg.es_mock else "live"}

    # ----- frontend (build de Vite)
    dist = cfg.frontend_dist
    if dist.exists():
        raiz = dist.resolve()

        @app.get("/{ruta:path}", include_in_schema=False)
        def spa(ruta: str):
            if ruta.startswith("api/"):
                raise HTTPException(404)
            archivo = (raiz / ruta).resolve()
            if ruta and archivo.is_file() and raiz in archivo.parents:
                return FileResponse(archivo)
            return FileResponse(raiz / "index.html")

    return app
# Se arranca con: uvicorn --factory app.main:create_app
