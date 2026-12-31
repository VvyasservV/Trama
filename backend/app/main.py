"""API de Trama: pedidos por etapas cobrados con CoDi a través de la API de pey."""
from __future__ import annotations

import asyncio
import base64
import contextlib
import hashlib
import json
import logging
import os
import re
import secrets
from collections import Counter
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Annotated
from zoneinfo import ZoneInfo

import anyio.from_thread
from fastapi import Depends, FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response
from pydantic import AfterValidator, BaseModel, Field
from sqlalchemy import delete, select, text, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import contains_eager, defer, selectinload
from standardwebhooks.webhooks import Webhook, WebhookVerificationError

from . import avisos
from .cfdi.parser import CfdiError, parse_cfdi
from .conciliar import conciliar, conciliar_negocio
from .config import Settings, get_settings
from .cuentas import (
    Cuenta, abrir_sesion, anotar, cambiar_clave, cerrar_sesion, confirmar_clave, entrar, leer_sesion, registrar,
)
from .db import (
    CERO, Auditoria, Cobro, CorridaConciliacion, Devolucion, Etapa, Factura, Limite, Negocio, Pago, PagoSinAsignar,
    Imagen, Pedido, Sesion, ahora, crear_motor, sesiones_async,
)
from .devoluciones import clabe_ya_no_hace_falta, deshacer_devolucion, registrar_devolucion, se_puede_deshacer
from .errores import LimiteError, NoAplica, NoDisponible, TramaError
from .excel import exportar
from .limites import HORA, MINUTO, clave_limite, contar
from .marca import Marca, guardar_imagen, guardar_marca, marca_de, quitar_marca
from .metricas import calcular as calcular_metricas
from .pagos import (
    MAX_COMPROBAR, EtapaIn, agregar_nota, bloquear_pedido, crear_cobro, crear_pedido,
    estado_pedido, habilitar_etapa, procesar_evento, revisar_cobro,
)
from .pey import ClientePey, PeyError, PeyHttp, PeySimulado
from .registro import Peticion, contexto
from .registro import configurar as configurar_registros
from .rep import avisos_de_la_factura, complementos, revisar_factura
from .seguridad import Cabeceras, TopeDeCuerpo
from .storage import Cifrador
from .textos import leer_decimal, limpiar_texto

log = logging.getLogger("trama")
CDMX = ZoneInfo("America/Mexico_City")
RFC = re.compile(r"[A-ZÑ&]{3,4}\d{6}[A-Z0-9]{3}")
UUID = re.compile(r"[0-9A-F]{8}(-[0-9A-F]{4}){3}-[0-9A-F]{12}")
POR_PAGINA = 50
SIN_QR = (defer(Cobro.qr_string), defer(Cobro.qr_image))  # pesan varios KB por cobro
Texto = Annotated[str, AfterValidator(limpiar_texto)]


class Estado:
    def __init__(self, cfg: Settings):
        self.cfg = cfg
        self.motor, self.Sesion = crear_motor(cfg.database_url)
        self.SesionAsync = sesiones_async(cfg.database_url)
        self.cifrador = Cifrador(cfg.fernet_key, cfg.fernet_keys_anteriores)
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
        self._pey_negocios: dict[int, tuple[str, ClientePey]] = {}

    def pey_de(self, negocio: Negocio | None) -> ClientePey:
        """Cliente de pey del negocio dueño del pedido (cada negocio cobra con su propia llave)."""
        if negocio is None or self.cfg.es_mock:
            return self.pey
        cifrada = negocio.pey_api_key_cifrada
        if not cifrada:
            raise TramaError("Este negocio todavía no configura su llave de pey")
        guardada, cliente = self._pey_negocios.get(negocio.id, (None, None))
        if guardada != cifrada:  # primera vez, o la llave cambió (aquí o en otro proceso)
            # El cliente anterior no se cierra: puede tener un cobro a medias
            cliente = PeyHttp(self.cifrador.descifrar_texto(cifrada), self.cfg.pey_base_url, "")
            self._pey_negocios[negocio.id] = (cifrada, cliente)
        return cliente

    def webhook_de(self, negocio: Negocio) -> Webhook | None:
        if not negocio.webhook_secreto_cifrado:
            return None
        return Webhook(self.cifrador.descifrar_texto(negocio.webhook_secreto_cifrado))


# ---------------------------------------------------------------- esquemas

class EtapaEntrada(BaseModel):
    nombre: Texto = Field(max_length=80)
    monto: str
    al_pagar: Texto = Field("", max_length=80)


class PedidoEntrada(BaseModel):
    cliente: Texto = Field(max_length=120)
    descripcion: Texto = Field(max_length=1000)
    total: str
    etapas: list[EtapaEntrada]


class CobroEntrada(BaseModel):
    metodo: str = "qr"
    telefono: str | None = None
    # Para corregir el número: deja sin mostrar el cobro anterior y crea otro
    reemplazar: bool = False


class TextoEntrada(BaseModel):
    texto: Texto = Field("", max_length=500)


class RegistroEntrada(BaseModel):
    nombre: Texto = Field(max_length=120)
    giro: Texto = Field("", max_length=60)
    correo: str = Field(max_length=254)
    clave: str = Field(max_length=200)
    pey_api_key: str = Field("", max_length=500)


class EntrarEntrada(BaseModel):
    correo: str = Field(max_length=254)
    clave: str = Field(max_length=200)


class SecretoEntrada(BaseModel):
    secreto: str = Field(max_length=500)


class LlaveEntrada(BaseModel):
    clave_actual: str = Field(max_length=200)
    pey_api_key: str = Field(max_length=500)


class ClaveEntrada(BaseModel):
    clave_actual: str = Field(max_length=200)
    clave_nueva: str = Field(max_length=200)


class RfcEntrada(BaseModel):
    rfc: str = Field(max_length=20)


class ClabeEntrada(BaseModel):
    # La CLABE de un pago que se aplicó bien solo se muestra si se pide para devolverlo
    devolver_aplicado: bool = False


class DevolucionEntrada(BaseModel):
    monto: str = Field(max_length=30)
    clave_rastreo: str = Field("", max_length=60)


def _monto(texto: str) -> Decimal:
    valor = leer_decimal(texto.replace(",", "").replace("$", "").strip())
    if valor is None:
        raise TramaError(f"Monto inválido: {texto[:30]}")
    return valor.quantize(Decimal("0.01"))


# ---------------------------------------------------------------- vistas

def _cobro_json(c: Cobro) -> dict:
    return {
        "id": c.id, "metodo": c.metodo, "estado": c.estado, "monto": str(c.monto),
        "creado": c.creado.isoformat(), "expira": c.expira.isoformat(),
        "pagado": c.pagado.isoformat() if c.pagado else None,
        "qr_string": c.qr_string, "qr_image": c.qr_image, "telefono": c.telefono_ultimos4,
    }


def _version(p: Pedido) -> str:
    """Cambia cuando cambia algo de lo que se ve en la página del cliente."""
    partes = [p.cancelado, len(p.avances)]
    for e in p.etapas:
        c = e.cobros[-1] if e.cobros else None
        partes.append((e.estado, f"{e.pagado:.2f}", c and c.id, c and c.estado))
    return hashlib.sha256(repr(partes).encode()).hexdigest()[:16]


def _pedido_json(p: Pedido, cfg: Settings, publico: bool) -> dict:
    cobrado = sum((e.pagado for e in p.etapas), CERO)
    datos = {
        "version": _version(p),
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
        "negocio": p.negocio.nombre if p.negocio else cfg.negocio_nombre,
        "puede_cobrar": cfg.es_mock or p.negocio is None or bool(p.negocio.pey_api_key_cifrada),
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
        datos["avisos_factura"] = avisos_de_la_factura(p)
    return datos


def _resumen_pedido(p: Pedido) -> dict:
    cobrado = sum((e.pagado for e in p.etapas), CERO)
    return {"folio": p.folio, "id": p.id, "cliente": p.cliente, "descripcion": p.descripcion[:80],
            "total": str(p.total), "cobrado": str(cobrado), "estado": estado_pedido(p),
            "liquidado": all(e.estado == "pagada" for e in p.etapas), "demo": p.demo,
            "creado": p.creado.isoformat(), "con_factura": p.factura is not None}


def limpiar(estado: Estado) -> None:
    limite = ahora() - timedelta(days=estado.cfg.clabe_ttl_dias)
    with estado.SesionAsync() as db:
        for pago in db.scalars(select(Pago).where(Pago.clabe_cifrada.is_not(None), Pago.pagado < limite)):
            pago.clabe_cifrada = None
        for pago in db.scalars(select(Pago).where(Pago.clabe_cifrada.is_not(None), Pago.devoluciones.any())):
            if clabe_ya_no_hace_falta(pago):
                pago.clabe_cifrada = None
        for sin in db.scalars(select(PagoSinAsignar).where(PagoSinAsignar.clabe_cifrada.is_not(None),
                                                           PagoSinAsignar.pagado < limite)):
            sin.clabe_cifrada = None
        db.execute(delete(Sesion).where(Sesion.expira < ahora()))
        db.execute(delete(Limite).where(Limite.vence < ahora()))
        db.execute(delete(CorridaConciliacion).where(CorridaConciliacion.fin < ahora() - timedelta(days=30)))
        db.commit()


async def _limpieza(estado: Estado) -> None:
    limpiar(estado)


async def _conciliacion(estado: Estado) -> None:
    await conciliar(estado)
    await avisos.revisar(estado)


async def _cada(segundos: int, tarea, estado: Estado) -> None:
    """Corre la tarea al arrancar y luego cada tanto. Un error no la detiene."""
    while True:
        try:
            await tarea(estado)
        except Exception:  # noqa: BLE001
            log.exception("Falló la tarea %s", tarea.__name__)
        await asyncio.sleep(segundos)


# ---------------------------------------------------------------- app

def create_app(cfg: Settings | None = None) -> FastAPI:
    cfg = cfg or get_settings()
    configurar_registros(como_json=not cfg.es_mock)
    estado = Estado(cfg)

    @contextlib.asynccontextmanager
    async def lifespan(app: FastAPI):
        tareas = [asyncio.create_task(_cada(3600, _limpieza, estado)),
                  asyncio.create_task(_cada(300, _conciliacion, estado))]
        yield
        for tarea in tareas:
            tarea.cancel()

    app = FastAPI(title="Trama", lifespan=lifespan, docs_url="/api/docs" if cfg.es_mock else None,
                  redoc_url=None, openapi_url="/api/openapi.json" if cfg.es_mock else None)
    app.state.estado = estado
    app.add_middleware(TopeDeCuerpo, max_xml_kb=cfg.max_xml_kb)
    app.add_middleware(Cabeceras, hsts=not cfg.es_mock)
    app.add_middleware(Peticion)  # la última es la de afuera: también cubre los 413

    @app.exception_handler(TramaError)
    async def _error_negocio(request: Request, exc: TramaError):
        headers = {"Retry-After": str(exc.reintentar_en)} if isinstance(exc, LimiteError) else None
        return JSONResponse({"detail": str(exc)}, exc.status, headers)

    def db_dep():
        """Solo para rutas def: se cierra después de responder. Las async abren SesionAsync en su cuerpo."""
        with estado.Sesion() as db:
            yield db

    def token_de(request: Request) -> str:
        return request.headers.get("authorization", "").removeprefix("Bearer ").strip()

    def negocio_dep(request: Request) -> Cuenta:
        token = token_de(request)
        if not token:
            raise HTTPException(401, "Falta la contraseña")
        with estado.Sesion() as db:
            cuenta = leer_sesion(db, cfg, token)
        if cuenta is None:
            raise HTTPException(401, "Tu sesión se cerró; vuelve a entrar")
        contexto(negocio_id=cuenta.id or "principal")
        return cuenta

    def limitar_ip(db, request: Request, tipo: str, maximo: int, segundos: int) -> None:
        ip = request.headers.get(cfg.cabecera_ip, "") if cfg.cabecera_ip else ""
        ip = ip or (request.client.host if request.client else "")
        contar(db, clave_limite(cfg, f"{tipo}-ip", ip), maximo, segundos,
               "Demasiados intentos desde tu conexión. Espera un rato y vuelve a probar.")
        db.commit()

    def de_cuenta(cuenta: Cuenta):
        """Filtro de pedidos que le tocan a esta cuenta."""
        return Pedido.negocio_id.is_(None) if cuenta.id is None else Pedido.negocio_id == cuenta.id

    def es_de(p: Pedido, cuenta: Cuenta) -> bool:
        return p.negocio_id == cuenta.id

    con_cobros = selectinload(Pedido.etapas).selectinload(Etapa.cobros)

    def por_token(db, token: str, *opciones) -> Pedido:
        p = db.scalar(select(Pedido).where(Pedido.token == token).options(con_cobros, *opciones))
        if not p:
            raise HTTPException(404, "No encontramos ese pedido")
        return p

    def por_id(db, pedido_id: int, cuenta: Cuenta) -> Pedido:
        p = db.get(Pedido, pedido_id, options=[con_cobros.selectinload(Cobro.pagos)])
        if not p or not es_de(p, cuenta):
            raise HTTPException(404, "No encontramos ese pedido")
        return p

    def pago_de(db, pago_id: int, cuenta: Cuenta) -> Pago:
        pago = db.get(Pago, pago_id)
        if not pago or not es_de(pago.cobro.etapa.pedido, cuenta):
            raise HTTPException(404, "pago no existe")
        return pago

    def etapa_de(p: Pedido, orden: int) -> Etapa:
        e = next((e for e in p.etapas if e.orden == orden), None)
        if not e:
            raise HTTPException(404, "Esa etapa no existe")
        return e

    async def refrescar(db, p: Pedido) -> None:
        ultimos = [e.cobros[-1] for e in p.etapas if e.cobros]
        vencidos = [c for c in ultimos if c.estado == "pendiente" and c.expira <= ahora()]
        for cobro in vencidos:
            await revisar_cobro(db, estado.pey_de(p.negocio), estado.cifrador, cobro)
        if vencidos:
            db.refresh(p)

    def rfc_de(db, cuenta_id: int | None) -> str:
        return (cfg.negocio_rfc.strip().upper() if cuenta_id is None else db.get(Negocio, cuenta_id).rfc)

    def guardar_factura(db, p: Pedido, c) -> list[str]:
        if not c.uuid:
            raise TramaError("El XML no trae timbre fiscal (UUID)")
        if not UUID.fullmatch(c.uuid):
            raise TramaError("El timbre fiscal del XML no es válido")
        # La factura de la demo es de ejemplo: no la emite el negocio
        avisos = revisar_factura(c, p, "" if p.demo else rfc_de(db, p.negocio_id))
        del_negocio = Pedido.negocio_id.is_(None) if p.negocio_id is None else Pedido.negocio_id == p.negocio_id
        otro = db.scalar(select(Pedido).join(Pedido.factura).where(
            del_negocio, Pedido.id != p.id, Pedido.cancelado.is_(False), Factura.uuid == c.uuid).limit(1))
        if otro:
            raise TramaError(f"Esa factura ya está en el pedido {otro.folio}")
        if p.factura:
            db.delete(p.factura)
            db.flush()
        # SQLite guarda textos de cualquier largo; Postgres rechaza los que no caben en la columna
        db.add(Factura(pedido=p, uuid=c.uuid, serie_folio=f"{c.serie}-{c.folio}".strip("-")[:60], fecha=c.fecha[:25],
                       metodo_pago=c.metodo_pago[:3], moneda="MXN", total=c.total, emisor_rfc=c.emisor_rfc[:13],
                       receptor_rfc=c.receptor_rfc[:13], receptor_nombre=c.receptor_nombre[:255]))
        db.commit()
        db.refresh(p)
        return avisos

    def para_el_cliente(db, p: Pedido) -> dict:
        return {**_pedido_json(p, cfg, publico=True), "marca": marca_de(db, p.negocio_id)}

    # ----- público
    @app.get("/api/config")
    def config_publica():
        return {"negocio": cfg.negocio_nombre, "simulado": cfg.es_mock,
                "limite_cobro": str(cfg.limite_cobro_mxn), "contacto_privacidad": cfg.contacto_privacidad,
                "expiracion_seg": max(cfg.cobro_expiracion_seg, 360)}

    @app.get("/api/p/{token}")
    async def ver_pedido(token: str):
        with estado.SesionAsync() as db:
            p = por_token(db, token)
            await refrescar(db, p)
            return para_el_cliente(db, p)

    @app.get("/api/p/{token}/estado")
    async def version_del_pedido(token: str):
        """Respuesta corta para preguntar seguido: el pedido completo solo se pide si la versión cambió."""
        with estado.SesionAsync() as db:
            p = por_token(db, token, con_cobros.options(*SIN_QR))
            await refrescar(db, p)
            return {"version": _version(p)}

    @app.get("/api/imagenes/{imagen_id}")
    def ver_imagen(imagen_id: str, db=Depends(db_dep)):
        img = db.get(Imagen, imagen_id)
        if not img:
            raise HTTPException(404, "No existe esa imagen")
        # Cada subida es una dirección nueva, así que nunca cambian
        return Response(img.datos, media_type=img.tipo, headers={"Cache-Control": "public, max-age=31536000, immutable"})

    @app.post("/api/p/{token}/etapas/{orden}/comprobar")
    async def comprobar_pago(token: str, orden: int):
        """«Ya pagué»: pregunta a pey sin esperar el webhook."""
        with estado.SesionAsync() as db:
            p = por_token(db, token)
            e = etapa_de(p, orden)
            cobro = next((c for c in e.cobros if c.estado == "pendiente"), None)
            if cobro:
                contar(db, clave_limite(cfg, "comprobar", str(cobro.id)), MAX_COMPROBAR, HORA,
                       "Ya consultamos varias veces. Si pagaste, tu pago se registra solo en unos minutos.")
                db.commit()
                if not await revisar_cobro(db, estado.pey_de(p.negocio), estado.cifrador, cobro, forzar=True):
                    raise NoDisponible("No pudimos consultar tu pago. Si ya pagaste, se registra solo en unos minutos.")
                db.refresh(p)
            return para_el_cliente(db, p)

    @app.post("/api/p/{token}/etapas/{orden}/cobro")
    async def pagar_etapa(token: str, orden: int, datos: CobroEntrada):
        with estado.SesionAsync() as db:
            p = por_token(db, token)
            await crear_cobro(db, estado.pey_de(p.negocio), cfg, etapa_de(p, orden), datos.metodo, datos.telefono,
                              datos.reemplazar)
            db.refresh(p)
            return para_el_cliente(db, p)

    @app.post("/api/p/{token}/demo/avanzar")
    def demo_avanzar(token: str, db=Depends(db_dep)):
        """Solo pedidos demo: quien los abre hace de taller y habilita la siguiente etapa."""
        p = por_token(db, token)
        if not p.demo:
            raise HTTPException(403, "Solo disponible en pedidos de demostración")
        siguiente = next((e for e in p.etapas if e.estado == "pendiente"), None)
        if not siguiente:
            raise TramaError("No hay más etapas por habilitar")
        nota = {2: "La mesa ya está armada; falta el acabado.", 3: "La mesa está lista para entregar."}
        habilitar_etapa(db, p, siguiente.orden, nota.get(siguiente.orden, ""))
        db.refresh(p)
        return para_el_cliente(db, p)

    @app.post("/api/webhooks/pey")
    async def webhook_pey(request: Request):
        cuerpo = await request.body()  # bytes crudos: la firma se calcula sobre esto
        headers = {k.lower(): v for k, v in request.headers.items()}
        try:
            evento = estado.webhook.verify(cuerpo, headers)
        except WebhookVerificationError:
            log.warning("Webhook con firma inválida")
            raise HTTPException(401, "firma inválida")
        try:
            with estado.SesionAsync() as db:
                resultado = await procesar_evento(db, estado.pey, estado.cifrador, headers["webhook-id"], evento,
                                                  negocio_id=None, revisar_negocio=True)
        except PeyError as exc:
            log.warning("No se pudo confirmar el webhook %s: %s", headers.get("webhook-id"), exc)
            return JSONResponse({"ok": False}, status_code=503)  # pey reintenta
        log.info("Webhook %s: %s", headers.get("webhook-id"), resultado)
        return {"ok": True, "resultado": resultado}

    @app.post("/api/webhooks/pey/{negocio_id}")
    async def webhook_pey_negocio(negocio_id: int, request: Request):
        """Webhook de un negocio registrado: se verifica con el secreto de ese negocio."""
        contexto(negocio_id=negocio_id)
        with estado.SesionAsync() as db:
            negocio = db.get(Negocio, negocio_id)
        verificador = estado.webhook_de(negocio) if negocio else None
        if verificador is None:
            raise HTTPException(404, "webhook no configurado")
        cuerpo = await request.body()
        headers = {k.lower(): v for k, v in request.headers.items()}
        try:
            evento = verificador.verify(cuerpo, headers)
        except WebhookVerificationError:
            log.warning("Webhook con firma inválida (negocio %s)", negocio_id)
            raise HTTPException(401, "firma inválida")
        try:
            with estado.SesionAsync() as db:
                resultado = await procesar_evento(db, estado.pey_de(negocio), estado.cifrador, headers["webhook-id"],
                                                  evento, negocio_id=negocio.id, revisar_negocio=True)
        except PeyError as exc:
            log.warning("No se pudo confirmar el webhook %s: %s", headers.get("webhook-id"), exc)
            return JSONResponse({"ok": False}, status_code=503)
        log.info("Webhook %s (negocio %s): %s", headers.get("webhook-id"), negocio_id, resultado)
        return {"ok": True, "resultado": resultado}

    # ----- cuentas de negocio
    @app.post("/api/negocios/registro")
    def registro(datos: RegistroEntrada, request: Request, db=Depends(db_dep)):
        limitar_ip(db, request, "registro", 10, HORA)
        n = registrar(db, estado.cifrador, nombre=datos.nombre, giro=datos.giro, correo=datos.correo,
                      clave=datos.clave, pey_api_key=datos.pey_api_key)
        log.info("Se registró el negocio %s", n.id)
        return {"token": abrir_sesion(db, cfg, n.id), "nombre": n.nombre}

    @app.post("/api/negocios/entrar")
    def iniciar_sesion(datos: EntrarEntrada, request: Request, db=Depends(db_dep)):
        limitar_ip(db, request, "entrar", 50, 15 * MINUTO)
        cuenta = entrar(db, cfg, datos.correo, datos.clave)
        return {"token": abrir_sesion(db, cfg, cuenta.id), "nombre": cuenta.nombre}

    if cfg.es_mock:
        @app.post("/api/simulador/pagar/{cobro_id}")
        async def simular_pago(cobro_id: int):
            """Solo en modo simulado: imita el webhook firmado que mandaría pey."""
            with estado.SesionAsync() as db:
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
    @app.post("/api/negocio/salir")
    def salir(request: Request, cuenta: Cuenta = Depends(negocio_dep), db=Depends(db_dep)):
        cerrar_sesion(db, cfg, token_de(request))
        return {"ok": True}

    @app.get("/api/negocio/actividad")
    def actividad(cuenta: Cuenta = Depends(negocio_dep), db=Depends(db_dep)):
        suya = Auditoria.negocio_id.is_(None) if cuenta.id is None else Auditoria.negocio_id == cuenta.id
        filas = db.scalars(select(Auditoria).where(suya).order_by(Auditoria.id.desc()).limit(50))
        return [{"id": a.id, "fecha": a.fecha.isoformat(), "accion": a.accion, "objeto": a.objeto} for a in filas]

    @app.get("/api/negocio/cuenta")
    def cuenta_actual(cuenta: Cuenta = Depends(negocio_dep), db=Depends(db_dep)):
        if cuenta.id is None:
            return {"nombre": cuenta.nombre, "principal": True, "giro": "", "correo": None, "rfc": rfc_de(db, None),
                    "webhook_ruta": "/api/webhooks/pey", "webhook_listo": True, "llave_lista": True}
        n = db.get(Negocio, cuenta.id)
        return {"nombre": n.nombre, "principal": False, "giro": n.giro, "correo": n.correo, "rfc": n.rfc,
                "webhook_ruta": f"/api/webhooks/pey/{n.id}", "webhook_listo": bool(n.webhook_secreto_cifrado),
                "llave_lista": bool(n.pey_api_key_cifrada)}

    @app.post("/api/negocio/cuenta/webhook")
    def guardar_webhook(datos: SecretoEntrada, cuenta: Cuenta = Depends(negocio_dep), db=Depends(db_dep)):
        if cuenta.id is None:
            raise TramaError("El secreto del negocio principal se cambia en las variables de entorno")
        secreto = datos.secreto.strip()
        try:
            if not secreto.startswith("whsec_") or len(secreto) < 20:
                raise ValueError
            Webhook(secreto)
        except Exception:  # noqa: BLE001 - la librería lanza distintos errores de formato
            raise TramaError("Ese secreto no parece válido; cópialo completo, empieza con whsec_")
        n = db.get(Negocio, cuenta.id)
        n.webhook_secreto_cifrado = estado.cifrador.cifrar_texto(secreto)
        anotar(db, cuenta, "webhook cambiado")
        db.commit()
        return {"ok": True}

    @app.put("/api/negocio/cuenta/rfc")
    def guardar_rfc(datos: RfcEntrada, cuenta: Cuenta = Depends(negocio_dep), db=Depends(db_dep)):
        if cuenta.id is None:
            raise TramaError("El RFC del negocio principal se cambia en las variables de entorno")
        rfc = datos.rfc.strip().upper()
        if not RFC.fullmatch(rfc):
            raise TramaError("Ese RFC no parece válido; revisa que tenga 12 o 13 caracteres")
        db.get(Negocio, cuenta.id).rfc = rfc
        anotar(db, cuenta, "RFC cambiado", rfc)
        db.commit()
        return {"ok": True}

    @app.get("/api/negocio/marca")
    def ver_marca(cuenta: Cuenta = Depends(negocio_dep), db=Depends(db_dep)):
        return marca_de(db, cuenta.id) or Marca().publica()

    @app.put("/api/negocio/marca")
    def cambiar_marca(datos: Marca, cuenta: Cuenta = Depends(negocio_dep), db=Depends(db_dep)):
        marca = guardar_marca(db, cuenta.id, datos)
        anotar(db, cuenta, "diseño cambiado")
        db.commit()
        return marca

    @app.delete("/api/negocio/marca")
    def volver_al_diseno_base(cuenta: Cuenta = Depends(negocio_dep), db=Depends(db_dep)):
        quitar_marca(db, cuenta.id)
        anotar(db, cuenta, "diseño quitado")
        db.commit()
        return {"ok": True}

    @app.post("/api/negocio/imagenes", status_code=201)
    async def subir_imagen(request: Request, cuenta: Cuenta = Depends(negocio_dep)):
        datos = await request.body()  # TopeDeCuerpo ya revisó el tamaño
        with estado.SesionAsync() as db:
            url = guardar_imagen(db, cuenta.id, request.headers.get("content-type", ""), datos)
            db.commit()
        return {"url": url}

    async def conciliar_antes_de_cambiar(negocio: Negocio) -> None:
        """Con la llave nueva ya no se podrá preguntar por los cobros de la anterior."""
        try:
            async with asyncio.timeout(10):
                await conciliar_negocio(estado, negocio, Counter())
        except Exception as exc:  # noqa: BLE001 - la llave anterior puede estar revocada
            log.warning("No se pudo conciliar el negocio %s antes de cambiar su llave: %s", negocio.id, exc)

    @app.put("/api/negocio/cuenta/llave")
    def cambiar_llave(datos: LlaveEntrada, cuenta: Cuenta = Depends(negocio_dep), db=Depends(db_dep)):
        n = confirmar_clave(db, cfg, cuenta, datos.clave_actual)
        llave = datos.pey_api_key.strip()
        if not llave:
            raise TramaError("Pega tu nueva API key de pey")
        if n.pey_api_key_cifrada:
            db.refresh(n)
            db.expunge(n)
            db.commit()  # suelta la conexión mientras pey responde
            anyio.from_thread.run(conciliar_antes_de_cambiar, n)
            n = db.get(Negocio, cuenta.id)
        n.pey_api_key_cifrada = estado.cifrador.cifrar_texto(llave)
        n.webhook_secreto_cifrado = None  # en pey el webhook es de cada llave
        suyas = select(Etapa.id).join(Etapa.pedido).where(Pedido.negocio_id == n.id)
        db.execute(update(Cobro).where(Cobro.etapa_id.in_(suyas), Cobro.estado.in_(("creando", "pendiente")))
                   .values(estado="reemplazado"), execution_options={"synchronize_session": False})
        anotar(db, cuenta, "llave cambiada")
        db.commit()
        return {"ok": True}

    @app.put("/api/negocio/cuenta/clave")
    def cambiar_contrasena(datos: ClaveEntrada, cuenta: Cuenta = Depends(negocio_dep), db=Depends(db_dep)):
        cambiar_clave(db, confirmar_clave(db, cfg, cuenta, datos.clave_actual), datos.clave_nueva)
        return {"token": abrir_sesion(db, cfg, cuenta.id)}

    @app.get("/api/negocio/pedidos")
    def lista(antes_de: int | None = None, cuenta: Cuenta = Depends(negocio_dep), db=Depends(db_dep)):
        """Del más nuevo al más viejo. `antes_de` es el id del último que ya se tiene."""
        consulta = (select(Pedido).where(de_cuenta(cuenta)).order_by(Pedido.id.desc()).limit(POR_PAGINA)
                    .options(selectinload(Pedido.etapas), selectinload(Pedido.factura)))
        if antes_de is not None:
            consulta = consulta.where(Pedido.id < antes_de)
        return [_resumen_pedido(p) for p in db.scalars(consulta)]

    @app.post("/api/negocio/pedidos")
    def nuevo(datos: PedidoEntrada, cuenta: Cuenta = Depends(negocio_dep), db=Depends(db_dep)):
        etapas = [EtapaIn(e.nombre, _monto(e.monto), e.al_pagar) for e in datos.etapas]
        p = crear_pedido(db, datos.cliente, datos.descripcion, _monto(datos.total), etapas, negocio_id=cuenta.id)
        return _pedido_json(p, cfg, publico=False)

    @app.get("/api/negocio/pedidos/{pedido_id}")
    async def detalle(pedido_id: int, cuenta: Cuenta = Depends(negocio_dep)):
        with estado.SesionAsync() as db:
            p = por_id(db, pedido_id, cuenta)
            await refrescar(db, p)
            return _pedido_json(p, cfg, publico=False)

    @app.post("/api/negocio/pedidos/{pedido_id}/etapas/{orden}/habilitar")
    def habilitar(pedido_id: int, orden: int, datos: TextoEntrada, cuenta: Cuenta = Depends(negocio_dep),
                  db=Depends(db_dep)):
        p = por_id(db, pedido_id, cuenta)
        habilitar_etapa(db, p, orden, datos.texto)
        db.refresh(p)
        return _pedido_json(p, cfg, publico=False)

    @app.post("/api/negocio/pedidos/{pedido_id}/notas")
    def nota(pedido_id: int, datos: TextoEntrada, cuenta: Cuenta = Depends(negocio_dep), db=Depends(db_dep)):
        p = por_id(db, pedido_id, cuenta)
        agregar_nota(db, p, datos.texto)
        db.refresh(p)
        return _pedido_json(p, cfg, publico=False)

    @app.post("/api/negocio/pedidos/{pedido_id}/cancelar")
    def cancelar(pedido_id: int, cuenta: Cuenta = Depends(negocio_dep), db=Depends(db_dep)):
        p = por_id(db, pedido_id, cuenta)
        bloquear_pedido(db, p.id)  # un pago puede estarse guardando en este momento
        # También se miran los pagos: en datos viejos la etapa puede decir menos de lo que se recibió
        if any(e.pagado > 0 or any(pg.neto > 0 for c in e.cobros for pg in c.pagos) for e in p.etapas):
            db.rollback()  # suelta el candado ya; la sesión se cierra hasta después de responder
            raise TramaError("El pedido ya tiene pagos. Para cancelarlo, primero registra su devolución en Pagos")
        p.cancelado = True
        anotar(db, cuenta, "pedido cancelado", p.folio)
        db.commit()
        return _pedido_json(p, cfg, publico=False)

    @app.post("/api/negocio/pedidos/{pedido_id}/enlace")
    def enlace_nuevo(pedido_id: int, cuenta: Cuenta = Depends(negocio_dep), db=Depends(db_dep)):
        """El enlace anterior deja de abrir el pedido."""
        p = por_id(db, pedido_id, cuenta)
        p.token = secrets.token_urlsafe(18)
        anotar(db, cuenta, "enlace cambiado", p.folio)
        db.commit()
        return _pedido_json(p, cfg, publico=False)

    @app.post("/api/negocio/pedidos/{pedido_id}/factura")
    async def subir_factura(pedido_id: int, archivo: UploadFile = File(...),
                            cuenta: Cuenta = Depends(negocio_dep)):
        datos = await archivo.read(cfg.max_xml_kb * 1024 + 1)
        if len(datos) > cfg.max_xml_kb * 1024:
            raise TramaError("El XML pesa demasiado")
        try:
            c = parse_cfdi(datos, archivo.filename or "factura.xml")
        except CfdiError as exc:
            raise TramaError(str(exc)) from exc
        with estado.SesionAsync() as db:
            p = por_id(db, pedido_id, cuenta)
            avisos = guardar_factura(db, p, c)
            return {"avisos": avisos, "pedido": _pedido_json(p, cfg, publico=False)}

    @app.get("/api/negocio/exportar.xlsx")
    def exportar_excel(cuenta: Cuenta = Depends(negocio_dep), db=Depends(db_dep)):
        pedidos = list(db.scalars(select(Pedido).where(de_cuenta(cuenta)).order_by(Pedido.id).options(
            selectinload(Pedido.factura), con_cobros.options(*SIN_QR), con_cobros.selectinload(Cobro.pagos))))
        nombre = f"trama_{datetime.now(CDMX).strftime('%Y%m%d_%H%M')}.xlsx"
        return Response(exportar(pedidos),
                        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        headers={"Content-Disposition": f'attachment; filename="{nombre}"', "Cache-Control": "no-store"})

    @app.get("/api/negocio/metricas")
    def metricas(cuenta: Cuenta = Depends(negocio_dep), db=Depends(db_dep)):
        return calcular_metricas(db, cfg, de_cuenta(cuenta))

    @app.get("/api/negocio/pagos")
    def lista_pagos(antes_de: int | None = None, cuenta: Cuenta = Depends(negocio_dep), db=Depends(db_dep)):
        """Del más nuevo al más viejo. `antes_de` es el id del último que ya se tiene."""
        salida = []
        consulta = (select(Pago).join(Pago.cobro).join(Cobro.etapa).join(Etapa.pedido)
                    .where(de_cuenta(cuenta)).order_by(Pago.id.desc()).limit(POR_PAGINA)
                    .options(contains_eager(Pago.cobro).options(*SIN_QR).contains_eager(Cobro.etapa)
                             .contains_eager(Etapa.pedido)))
        if antes_de is not None:
            consulta = consulta.where(Pago.id < antes_de)
        for p in db.scalars(consulta):
            etapa = p.cobro.etapa
            salida.append({
                "id": p.id, "folio": etapa.pedido.folio, "etapa": etapa.nombre, "monto": str(p.monto),
                "pagado": p.pagado.astimezone(CDMX).isoformat(timespec="seconds"), "extra": p.extra,
                "excedente": str(p.excedente or 0), "motivo": p.motivo, "cliente": etapa.pedido.cliente,
                "por_devolver": f"{p.por_devolver:.2f}", "devolvible": f"{p.devolvible:.2f}",
                "devuelto": f"{p.devuelto_total:.2f}",
                "devoluciones": [{"id": d.id, "monto": str(d.monto), "clave_rastreo": d.clave_rastreo,
                                  "fecha": d.fecha.isoformat() if d.fecha else None,
                                  "se_puede_deshacer": se_puede_deshacer(d)} for d in p.devoluciones],
                "clabe": f"••••{p.clabe_ultimos4}" if p.clabe_ultimos4 else None,
                "clabe_disponible": p.clabe_cifrada is not None, "clave_rastreo": p.clave_rastreo,
            })
        return salida

    @app.post("/api/negocio/pagos/{pago_id}/clabe")
    def ver_clabe(pago_id: int, datos: ClabeEntrada | None = None, cuenta: Cuenta = Depends(negocio_dep),
                  db=Depends(db_dep)):
        """Muestra la CLABE completa solo para hacer una devolución manual por SPEI."""
        pago = pago_de(db, pago_id, cuenta)
        monto = pago.por_devolver or (pago.devolvible if datos and datos.devolver_aplicado else CERO)
        if monto <= 0:
            raise NoAplica("Ese pago no tiene nada por devolver")
        if not pago.clabe_cifrada:
            raise HTTPException(404, "No hay CLABE guardada para ese pago")
        respuesta = {"clabe": estado.cifrador.descifrar_texto(pago.clabe_cifrada), "monto": f"{monto:.2f}"}
        anotar(db, cuenta, "CLABE consultada", f"pago {pago_id}")
        db.commit()
        return respuesta

    @app.post("/api/negocio/pagos/{pago_id}/devoluciones")
    def devolver(pago_id: int, datos: DevolucionEntrada, cuenta: Cuenta = Depends(negocio_dep), db=Depends(db_dep)):
        """Anota una devolución que el negocio ya hizo desde su banco. Aquí no se mueve dinero."""
        monto = _monto(datos.monto)
        registrar_devolucion(db, pago_de(db, pago_id, cuenta), monto, datos.clave_rastreo)
        anotar(db, cuenta, "pago devuelto", f"pago {pago_id} por ${monto:,.2f}")
        db.commit()
        return {"ok": True}

    @app.post("/api/negocio/devoluciones/{devolucion_id}/deshacer")
    def deshacer(devolucion_id: int, cuenta: Cuenta = Depends(negocio_dep), db=Depends(db_dep)):
        d = db.get(Devolucion, devolucion_id)
        if not d or not es_de(d.pago.cobro.etapa.pedido, cuenta):
            raise HTTPException(404, "devolución no existe")
        objeto = f"pago {d.pago_id} por ${d.monto:,.2f}"
        deshacer_devolucion(db, d)
        anotar(db, cuenta, "devolución deshecha", objeto)
        db.commit()
        return {"ok": True}

    def sin_asignar_de(db, pago_id: int, cuenta: Cuenta) -> PagoSinAsignar:
        pago = db.get(PagoSinAsignar, pago_id)
        if not pago or pago.negocio_id != cuenta.id:
            raise HTTPException(404, "pago no existe")
        return pago

    @app.get("/api/negocio/pagos-sin-asignar")
    def lista_sin_asignar(cuenta: Cuenta = Depends(negocio_dep), db=Depends(db_dep)):
        """Pagos que entraron con la llave del negocio y no son de ningún pedido."""
        consulta = (select(PagoSinAsignar).where(PagoSinAsignar.negocio_id == cuenta.id,
                                                 PagoSinAsignar.resuelto.is_(False))
                    .order_by(PagoSinAsignar.id.desc()).limit(100))
        return [{
            "id": p.id, "monto": str(p.monto), "moneda": p.moneda, "concepto": p.concepto,
            "pagado": p.pagado.astimezone(CDMX).isoformat(timespec="seconds"), "clave_rastreo": p.clave_rastreo,
            "clabe": f"••••{p.clabe_ultimos4}" if p.clabe_ultimos4 else None,
            "clabe_disponible": p.clabe_cifrada is not None,
        } for p in db.scalars(consulta)]

    @app.post("/api/negocio/pagos-sin-asignar/{pago_id}/clabe")
    def ver_clabe_sin_asignar(pago_id: int, cuenta: Cuenta = Depends(negocio_dep), db=Depends(db_dep)):
        pago = sin_asignar_de(db, pago_id, cuenta)
        if not pago.clabe_cifrada:
            raise HTTPException(404, "No hay CLABE guardada para ese pago")
        datos = {"clabe": estado.cifrador.descifrar_texto(pago.clabe_cifrada), "monto": str(pago.monto)}
        anotar(db, cuenta, "CLABE consultada", f"pago sin pedido {pago_id}")
        db.commit()
        return datos

    @app.post("/api/negocio/pagos-sin-asignar/{pago_id}/resuelto")
    def marcar_resuelto(pago_id: int, cuenta: Cuenta = Depends(negocio_dep), db=Depends(db_dep)):
        pago = sin_asignar_de(db, pago_id, cuenta)
        pago.resuelto, pago.clabe_cifrada = True, None
        anotar(db, cuenta, "pago sin pedido revisado", f"pago sin pedido {pago_id}")
        db.commit()
        return {"ok": True}

    @app.get("/api/salud")
    def salud():
        """El proceso está vivo. No mira la base: reiniciar la app no la arregla."""
        return {"ok": True, "modo": "simulado" if cfg.es_mock else "live"}

    @app.get("/api/listo")
    def listo():
        """La app puede atender: también responde la base."""
        try:
            with estado.motor.connect() as con:
                con.execute(text("SELECT 1"))
        except SQLAlchemyError:
            log.error("La base de datos no responde", exc_info=True)
            return JSONResponse({"ok": False}, 503)
        return {"ok": True}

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
                # Vite cambia el nombre de los archivos de assets/ cuando cambia su contenido
                fijo = ruta.startswith("assets/")
                return FileResponse(archivo, headers={
                    "Cache-Control": "public, max-age=31536000, immutable" if fijo else "no-cache"})
            if ruta.startswith("assets/"):
                raise HTTPException(404)  # de una versión anterior: la portada en su lugar no se podría ejecutar
            return FileResponse(raiz / "index.html", headers={"Cache-Control": "no-cache"})

    return app
# Se arranca con: uvicorn --factory app.main:create_app
