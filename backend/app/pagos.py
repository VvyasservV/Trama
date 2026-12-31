"""Pedidos por etapas y cobros CoDi.

Reglas:
- El webhook es la señal; la API de pey (GET /transaction) es la fuente de verdad.
- Un transactionId solo se registra una vez (índice único en pagos).
- Un pago que no corresponde (moneda, monto, cobro ya pagado) se guarda para devolverlo.
- Una etapa mayor al tope por cobro se cobra en varias partes.
- A una etapa se le aplica solo lo que le falta; lo que sobra se guarda para devolverlo.
- Nunca se espera a pey con una transacción abierta: antes se hace commit y después se vuelve a leer.
- Una etapa tiene un solo cobro vivo. Los anteriores ya no se muestran, pero si alguien los paga se registran.
- El cobro se guarda antes de pedirlo a pey, con una referencia propia: si la respuesta se pierde, el pago aparece.
- Un pago confirmado nunca se descarta: si no se sabe de qué es, va a pagos_sin_asignar.
"""
from __future__ import annotations

import asyncio
import logging
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .config import Settings
from .db import CERO, Avance, Cobro, Etapa, EventoWebhook, Pago, PagoSinAsignar, Pedido, ahora
from .errores import LimiteError, TramaError
from .limites import HORA, clave_limite, contar
from .pey import ClientePey, PeyError
from .registro import contexto
from .storage import Cifrador
from .textos import limpiar_texto

log = logging.getLogger("trama.pagos")

EVENTOS_PAGO = {"codi.qr.payment_received", "codi.pn.payment_received"}
MAX_ETAPAS = 6
PLAZO_CREAR_SEG = 60  # más que el tiempo máximo que espera el cliente de pey
ESPERA_VISITA_SEG = 5
MAX_COBROS_HORA = 10  # por etapa, sin contar los pagados
MAX_PUSH_DIA = 10  # por celular
MAX_COMPROBAR = 10  # veces por hora que se puede pulsar «Ya pagué» en un cobro


def pesos(v: Decimal) -> str:
    return f"${v:,.2f}"


# ---------------------------------------------------------------- pedidos

@dataclass
class EtapaIn:
    nombre: str
    monto: Decimal
    al_pagar: str = ""


def crear_pedido(db: Session, cliente: str, descripcion: str, total: Decimal,
                 etapas: list[EtapaIn], demo: bool = False, negocio_id: int | None = None) -> Pedido:
    cliente, descripcion = cliente.strip(), descripcion.strip()
    if not cliente or not descripcion:
        raise TramaError("Falta el cliente o la descripción")
    if total <= 0:
        raise TramaError("El total debe ser mayor a cero")
    if not 1 <= len(etapas) <= MAX_ETAPAS:
        raise TramaError(f"Un pedido lleva de 1 a {MAX_ETAPAS} etapas")
    if any(e.monto <= 0 or not e.nombre.strip() for e in etapas):
        raise TramaError("Cada etapa necesita nombre y un monto mayor a cero")
    suma = sum((e.monto for e in etapas), CERO)
    if suma != total:
        raise TramaError(f"Las etapas suman {pesos(suma)} y el total es {pesos(total)}")

    pedido = Pedido(token=secrets.token_urlsafe(18), cliente=cliente[:120], descripcion=descripcion,
                    total=total, demo=demo, negocio_id=negocio_id)
    db.add(pedido)
    for i, e in enumerate(etapas, start=1):
        db.add(Etapa(pedido=pedido, orden=i, nombre=e.nombre.strip()[:80],
                     al_pagar=(e.al_pagar or "").strip()[:80], monto=e.monto))
    db.flush()
    primera = pedido.etapas[0]
    primera.estado, primera.habilitada = "por_cobrar", ahora()
    db.add(Avance(pedido=pedido, tipo="creado", texto=f"Pedido creado. Primer pago: {primera.nombre} por {pesos(primera.monto)}."))
    db.commit()
    db.refresh(pedido)
    return pedido


def habilitar_etapa(db: Session, pedido: Pedido, orden: int, nota: str = "") -> Etapa:
    """El negocio avisa que ya toca cobrar la siguiente etapa."""
    if pedido.cancelado:
        raise TramaError("El pedido está cancelado")
    etapa = next((e for e in pedido.etapas if e.orden == orden), None)
    if not etapa:
        raise TramaError("Esa etapa no existe")
    if etapa.estado != "pendiente":
        raise TramaError("Esa etapa ya se puede cobrar o ya está pagada")
    if any(e.estado != "pagada" for e in pedido.etapas if e.orden < orden):
        raise TramaError("Primero deben estar pagadas las etapas anteriores")
    etapa.estado, etapa.habilitada = "por_cobrar", ahora()
    texto = f"Listo para cobrar: {etapa.nombre} por {pesos(etapa.restante)}."
    if nota.strip():
        texto += f" Nota del negocio: {nota.strip()[:300]}"
    db.add(Avance(pedido=pedido, tipo="etapa", texto=texto))
    db.commit()
    return etapa


def agregar_nota(db: Session, pedido: Pedido, texto: str) -> None:
    if not texto.strip():
        raise TramaError("La nota está vacía")
    db.add(Avance(pedido=pedido, tipo="nota", texto=texto.strip()[:500]))
    db.commit()


def estado_pedido(pedido: Pedido) -> str:
    if pedido.cancelado:
        return "Cancelado"
    if all(e.estado == "pagada" for e in pedido.etapas):
        return "Liquidado"
    pagadas = [e for e in pedido.etapas if e.estado == "pagada"]
    por_cobrar = next((e for e in pedido.etapas if e.estado == "por_cobrar"), None)
    if not pagadas:
        return f"Esperando {por_cobrar.nombre.lower()}" if por_cobrar else "Pendiente"
    actual = pagadas[-1].al_pagar or f"{pagadas[-1].nombre} pagado"
    if por_cobrar:
        return f"{actual} · por cobrar {por_cobrar.nombre.lower()}"
    return actual


# ---------------------------------------------------------------- jurado

def codigo_jurado_valido(cfg: Settings, codigo: str | None) -> bool:
    if not cfg.demo_activa or not codigo:
        return False
    return secrets.compare_digest(codigo.strip().encode(), cfg.codigo_jurado.encode())


def crear_pedido_demo(db: Session, cfg: Settings, codigo: str | None) -> Pedido:
    if not codigo_jurado_valido(cfg, codigo):
        raise TramaError("El código de prueba no es válido")
    usados = db.scalar(select(func.count()).select_from(Pedido).where(Pedido.demo.is_(True))) or 0
    if usados >= cfg.codigo_jurado_max_usos:
        raise TramaError("El código de prueba ya se usó el máximo de veces")
    return crear_pedido(
        db, "Andrea (demo)", "Mesa de comedor de nogal a la medida, 1.80 × 0.90 m, acabado natural",
        Decimal("12000.00"),
        [EtapaIn("Anticipo", Decimal("3600.00"), "En producción"),
         EtapaIn("Avance de producción", Decimal("4800.00"), "Lista para entregar"),
         EtapaIn("Liquidación", Decimal("3600.00"), "Entregado")],
        demo=True,
    )


# ---------------------------------------------------------------- cobros

def monto_a_cobrar(cfg: Settings, etapa: Etapa) -> Decimal:
    if etapa.pedido.demo:
        return cfg.precio_demo_mxn
    return min(etapa.restante, cfg.limite_cobro_mxn)


def mensaje_error_pey(exc: PeyError) -> str:
    """Traduce los errores de pey a algo que entienda quien paga (sin detalles internos)."""
    texto = str(exc).lower()
    if exc.tipo == "INVALID_STATE" or "codi enabled" in texto or "not active" in texto:
        return ("Este negocio todavía está activando sus cobros con CoDi, así que por ahora no se puede pagar. "
                "Intenta más tarde o avísale al negocio.")
    if exc.status == 401 or exc.tipo in ("UNAUTHORIZED", "FORBIDDEN"):
        return "El negocio tiene un problema con su conexión a pey. Avísale para que lo revise."
    return "No pudimos generar el cobro con el banco. Intenta de nuevo."


async def crear_cobro(db: Session, pey: ClientePey, cfg: Settings, etapa: Etapa, metodo: str,
                      telefono: str | None, reemplazar: bool = False) -> Cobro:
    if metodo not in ("qr", "push"):
        raise TramaError("Método de pago no válido")
    if metodo == "push" and (not telefono or not telefono.isdigit() or len(telefono) != 10):
        raise TramaError("El celular debe tener 10 dígitos")
    bloquear_pedido(db, etapa.pedido_id)
    pedido = etapa.pedido
    if pedido.cancelado:
        raise TramaError("El pedido está cancelado")
    if etapa.estado != "por_cobrar":
        raise TramaError("Esta etapa todavía no se puede pagar" if etapa.estado == "pendiente"
                         else "Esta etapa ya está pagada")
    anterior = next((c for c in etapa.cobros if c.estado in ("creando", "pendiente")), None)
    vigente = anterior is not None and anterior.vigente
    if vigente and (anterior.estado == "creando" or (anterior.metodo == metodo and not reemplazar)):
        db.commit()
        return anterior  # clics repetidos o dos pestañas: se muestra el que ya existe
    # Con el enlace se podrían mandar solicitudes sin parar a cualquier celular
    recientes = [c for c in etapa.cobros if c.creado > ahora() - timedelta(hours=1)
                 and c.estado not in ("pagado", "fallido")]
    if len(recientes) >= MAX_COBROS_HORA:
        raise LimiteError("Se generaron demasiados cobros para esta etapa. Intenta de nuevo en una hora.", HORA)
    if metodo == "push":
        contar(db, clave_limite(cfg, "push", telefono), MAX_PUSH_DIA, 24 * HORA,
               "Ese celular ya recibió demasiadas solicitudes hoy. Paga con el código QR o intenta mañana.")
    if vigente:
        anterior.estado = "reemplazado"
    elif anterior:
        anterior.estado = "expirado" if anterior.estado == "pendiente" else "sin_respuesta"
    db.flush()  # libera el lugar del cobro vivo antes de insertar el nuevo

    monto = monto_a_cobrar(cfg, etapa)
    cobro = Cobro(etapa=etapa, metodo=metodo, monto=monto, estado="creando", referencia=secrets.token_hex(16),
                  expira=ahora() + timedelta(seconds=PLAZO_CREAR_SEG), num_ref="0",
                  telefono_ultimos4=telefono[-4:] if metodo == "push" else None)
    db.add(cobro)
    db.flush()
    contexto(cobro_id=cobro.id)
    num_ref = cobro.num_ref = str(cobro.id % 10_000_000)  # pey pide 1 a 7 dígitos
    # El concepto lo ve quien paga en su banco: debe decir claramente qué paga
    concepto = f"{pedido.folio} {etapa.nombre}"[:40]
    metadata = {"pedido": pedido.folio, "etapa": str(etapa.orden), "numRef": num_ref, "cobro": cobro.referencia}
    exp = max(cfg.cobro_expiracion_seg, 360)
    db.commit()  # suelta la conexión mientras pey responde
    try:
        if metodo == "qr":
            r = await pey.crear_qr(monto, concepto, num_ref, exp, metadata)
            pey_id, qr_string, qr_image = r["id"], r.get("qrString"), r.get("qrImage")
        else:
            r = await pey.crear_push(monto, telefono, concepto, num_ref, exp, metadata)
            pey_id, qr_string, qr_image = r["transactionId"], None, None
    except (PeyError, KeyError) as exc:
        if not isinstance(exc, PeyError):
            exc = PeyError(f"pey respondió sin {exc}", "NETWORK")
        log.error("Error creando cobro en pey: %s (%s) requestId=%s", exc, exc.tipo, exc.request_id)
        # Con un error 4xx el cobro no existe. Si pey falló o no contestó, puede que sí
        incierto = exc.tipo == "NETWORK" or exc.status >= 500
        bloquear_pedido(db, cobro.etapa.pedido_id)
        if cobro.estado == "creando":
            cobro.estado = "sin_respuesta" if incierto else "fallido"
        db.commit()
        if cobro.estado == "pagado":  # el webhook llegó aunque la respuesta no
            return cobro
        if incierto and metodo == "push":
            raise TramaError("pey tardó en responder. Si te llegó la solicitud a tu banco puedes pagarla y quedará "
                             "registrada. Si no te llegó, intenta de nuevo.") from exc
        raise TramaError(mensaje_error_pey(exc)) from exc

    bloquear_pedido(db, cobro.etapa.pedido_id)  # el webhook pudo llegar antes que esta respuesta
    cobro.pey_id = pey_id
    cobro.qr_string, cobro.qr_image = qr_string, qr_image
    cobro.expira = ahora() + timedelta(seconds=exp)
    if cobro.estado == "creando":
        cobro.estado = "pendiente"
    db.commit()
    return cobro


def id_valido(tx: dict) -> bool:
    """Sin un id que quepa en la base no se puede registrar el pago ni saber si ya estaba."""
    tx_id = tx.get("id")
    return isinstance(tx_id, str) and bool(tx_id.strip()) and len(tx_id) <= 64 and tx_id.isprintable()


def _referencia(tx: dict) -> str | None:
    """La referencia que mandamos en metadata al crear el cobro."""
    return ((tx.get("metadata") or {}).get("externalMetadata") or {}).get("cobro")


def _id_en_pey(metodo: str, tx: dict) -> str | None:
    return tx.get("id") if metodo == "push" else tx.get("payableId")


def pertenece_al_cobro(cobro: Cobro, tx: dict) -> bool:
    """La transacción debe ser de este QR (payableId) o ser el push mismo (id)."""
    if cobro.pey_id is None:
        return cobro.referencia is not None and _referencia(tx) == cobro.referencia
    pey_id = _id_en_pey(cobro.metodo, tx)
    return pey_id == cobro.pey_id or (cobro.metodo == "qr" and pey_id is None)


def _buscar_cobro(db: Session, tx: dict) -> Cobro | None:
    ids = [i for i in (tx.get("payableId"), tx.get("id")) if i]
    cobro = db.scalar(select(Cobro).where(Cobro.pey_id.in_(ids)))
    if cobro is None and _referencia(tx):
        cobro = db.scalar(select(Cobro).where(Cobro.referencia == _referencia(tx)))
    return cobro


def bloquear_pedido(db: Session, pedido_id: int) -> None:
    """Toma el candado del pedido y descarta lo leído antes, que otro pago pudo cambiar.

    No debe haber ningún await entre esta llamada y el commit. SQLite ignora FOR UPDATE; ahí basta con
    que los pagos se apliquen en un solo proceso.
    """
    db.execute(select(Pedido.id).where(Pedido.id == pedido_id).with_for_update())
    db.expire_all()


def _motivo_rechazo(cobro: Cobro, monto: Decimal, moneda: str) -> str | None:
    if moneda != "MXN":
        return f"moneda {moneda or 'no informada'}"
    if monto < cobro.monto:
        return f"pagó {monto} de {cobro.monto}"
    if cobro.estado == "pagado":
        return "el cobro ya estaba pagado"
    etapa = cobro.etapa
    if etapa.estado == "pagada":
        return "la etapa ya estaba pagada"
    if etapa.pedido.cancelado:
        return "el pedido estaba cancelado"
    return None


def _aplicar_pago(db: Session, cobro: Cobro, pagado: datetime, aplicado: Decimal) -> None:
    etapa = cobro.etapa
    pedido = etapa.pedido
    cobro.estado, cobro.pagado = "pagado", pagado
    # En la demo cada cobro de $1 representa la etapa completa (se avisa en pantalla)
    etapa.pagado = etapa.monto if pedido.demo else etapa.pagado + aplicado
    if etapa.pagado >= etapa.monto:
        etapa.estado, etapa.liquidada = "pagada", pagado
        texto = f"Pago recibido con CoDi: {etapa.nombre} por {pesos(etapa.monto)}."
        if etapa.al_pagar:
            texto += f" Estado: {etapa.al_pagar}."
        db.add(Avance(pedido=pedido, tipo="pago", texto=texto))
        if all(e.estado == "pagada" for e in pedido.etapas):
            db.add(Avance(pedido=pedido, tipo="pago", texto="Pedido liquidado. ¡Gracias!"))
    else:
        db.add(Avance(pedido=pedido, tipo="pago", texto=(
            f"Pago parcial recibido con CoDi: {pesos(aplicado)} de {etapa.nombre}. "
            f"Faltan {pesos(etapa.restante)}.")))


def _datos_del_pago(cifrador: Cifrador, tx: dict) -> dict:
    meta = tx.get("metadata") or {}
    clabe = meta.get("clabe")
    pagado = tx.get("datePaid")
    return {
        "transaction_id": tx["id"],
        "monto": Decimal(str(tx.get("amount", 0))).quantize(Decimal("0.01")),
        "moneda": str(tx.get("currency") or "").upper()[:8],  # no asumimos la moneda
        "pagado": datetime.fromtimestamp(pagado, tz=timezone.utc) if pagado else ahora(),
        "clabe_cifrada": cifrador.cifrar_texto(clabe) if clabe else None,
        "clabe_ultimos4": clabe[-4:] if clabe else None,
        "clave_rastreo": meta.get("trackingKey"),
    }


def _apartar_sin_asignar(db: Session, cifrador: Cifrador, tx: dict, negocio_id: int | None) -> bool:
    """Guarda un pago confirmado que no es de ningún cobro. Regresa False si ya estaba guardado."""
    if db.scalar(select(PagoSinAsignar.id).where(PagoSinAsignar.transaction_id == tx["id"])):
        return False
    db.add(PagoSinAsignar(negocio_id=negocio_id, concepto=limpiar_texto(str(tx.get("description") or ""))[:120],
                          **_datos_del_pago(cifrador, tx)))
    try:
        db.commit()
    except IntegrityError:
        db.rollback()  # el webhook y la conciliación lo encontraron al mismo tiempo
        return False
    log.warning("El pago %s no corresponde a ningún cobro: queda sin asignar", tx["id"])
    return True


def registrar_transaccion(db: Session, cifrador: Cifrador, tx: dict, negocio_id: int | None) -> str | None:
    """Registra un pago confirmado que apareció en la lista de pey. Regresa None si no había nada que hacer."""
    cobro = _buscar_cobro(db, tx)
    if cobro is None:
        return "sin asignar" if _apartar_sin_asignar(db, cifrador, tx, negocio_id) else None
    if cobro.etapa.pedido.negocio_id != negocio_id:
        return None  # dos negocios pueden compartir llave: le toca al dueño del pedido
    pago = _registrar_pago(db, cifrador, cobro, tx)
    if pago is None:
        return None
    return "para devolver" if pago.extra else "pagado"


def _registrar_pago(db: Session, cifrador: Cifrador, cobro: Cobro, tx: dict) -> Pago | None:
    """Registra la transacción de forma idempotente. Regresa None si ya existía o no aplica."""
    contexto(cobro_id=cobro.id)
    if not pertenece_al_cobro(cobro, tx):
        log.error("La transacción %s no corresponde al cobro %s", tx.get("id"), cobro.id)
        return None
    bloquear_pedido(db, cobro.etapa.pedido_id)
    if db.scalar(select(Pago).where(Pago.transaction_id == tx["id"])):
        return None
    if cobro.pey_id is None:  # la respuesta al crearlo se perdió o no ha llegado
        cobro.pey_id = _id_en_pey(cobro.metodo, tx)
    datos = _datos_del_pago(cifrador, tx)
    monto, moneda, pagado = datos["monto"], datos.pop("moneda"), datos["pagado"]

    motivo = _motivo_rechazo(cobro, monto, moneda)
    extra = motivo is not None
    # Otro cobro de la misma etapa pudo pagarse antes: se aplica solo lo que falta
    aplicado = cobro.monto if cobro.etapa.pedido.demo else min(cobro.monto, cobro.etapa.restante)
    excedente = CERO if extra else monto - aplicado
    pago = Pago(
        cobro_id=cobro.id, extra=extra, excedente=excedente,
        motivo=motivo or (f"pagó {excedente} de más" if excedente else None), **datos,
    )
    db.add(pago)
    if not extra:
        _aplicar_pago(db, cobro, pagado, aplicado)
    else:
        log.warning("Pago %s en cobro %s no se aplica (%s): hay que devolverlo", tx["id"], cobro.id, motivo)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()  # otro proceso registró la misma transacción al mismo tiempo
        return None
    return pago


async def procesar_evento(db: Session, pey: ClientePey, cifrador: Cifrador, webhook_id: str, evento: dict,
                          *, negocio_id: int | None = None, revisar_negocio: bool = False) -> str:
    """Procesa un webhook ya verificado. Regresa un texto corto para logs."""
    contexto(webhook_id=webhook_id)
    tipo = evento.get("type", "")
    previo = db.get(EventoWebhook, webhook_id)
    if previo and previo.procesado:
        return "duplicado"
    if not previo:
        previo = EventoWebhook(webhook_id=webhook_id, tipo=tipo)
        db.add(previo)
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            previo = db.get(EventoWebhook, webhook_id)
            if previo and previo.procesado:
                return "duplicado"

    if tipo not in EVENTOS_PAGO:
        previo.procesado = ahora()
        db.commit()
        return "ignorado"

    pey_id = evento.get("codiQrId") if tipo == "codi.qr.payment_received" else evento.get("transactionId")
    cobro = db.scalar(select(Cobro).where(Cobro.pey_id == pey_id)) if pey_id else None

    def es_de_otro_negocio() -> bool:
        """Un webhook firmado por un negocio solo puede tocar cobros de ese mismo negocio."""
        if not revisar_negocio or cobro is None or cobro.etapa.pedido.negocio_id == negocio_id:
            return False
        previo.procesado, previo.error = ahora(), "cobro de otro negocio"
        db.commit()
        return True

    if es_de_otro_negocio():
        return "cobro de otro negocio"

    db.commit()  # suelta la conexión mientras pey responde
    # Confirmar con la API antes de aplicar nada (si falla, pey reintenta)
    tx = await pey.transaccion(evento["transactionId"])
    if tx.get("status") != "PAID":
        previo.error = f"status {tx.get('status')}"
        db.commit()
        raise PeyError("La transacción aún no aparece como pagada", "NOT_PAID")

    if cobro is None:  # la respuesta de pey al crearlo pudo perderse
        cobro = _buscar_cobro(db, tx)
        if es_de_otro_negocio():
            return "cobro de otro negocio"
    if cobro is None:
        _apartar_sin_asignar(db, cifrador, tx, negocio_id)
        previo.procesado, previo.error = ahora(), "sin asignar"
        db.commit()
        return "sin asignar"

    pago = _registrar_pago(db, cifrador, cobro, tx)
    previo.procesado = ahora()
    if pago is None and not pertenece_al_cobro(cobro, tx):
        previo.error = "la transacción no corresponde al cobro"
        db.commit()
        return "rechazado"
    previo.error = pago.motivo if pago and pago.extra else None
    db.commit()
    return "para devolver" if pago and pago.extra else "pagado"


async def revisar_cobro(db: Session, pey: ClientePey, cifrador: Cifrador, cobro: Cobro,
                        forzar: bool = False) -> bool:
    """Si el cobro venció sin webhook, pregunta a pey antes de marcarlo expirado. Con `forzar` pregunta aunque no venza.

    Es un respaldo de la conciliación periódica para quien está viendo el pedido, así que no espera mucho.
    Regresa False si pey no contestó.
    """
    if cobro.estado != "pendiente" or (cobro.expira > ahora() and not forzar):
        return True
    db.commit()  # suelta la conexión mientras pey responde
    try:
        async with asyncio.timeout(ESPERA_VISITA_SEG):
            txs = (await pey.transacciones_qr(cobro.pey_id) if cobro.metodo == "qr"
                   else [await pey.transaccion(cobro.pey_id)])
    except (PeyError, TimeoutError) as exc:
        log.warning("No pude confirmar el cobro %s con pey: %s", cobro.id, exc)
        return False
    for t in (t for t in txs if t.get("status") == "PAID" and id_valido(t)):
        _registrar_pago(db, cifrador, cobro, t)
    bloquear_pedido(db, cobro.etapa.pedido_id)
    if cobro.estado == "pendiente" and cobro.expira <= ahora():
        cobro.estado = "expirado"
    db.commit()
    return True


def comision_tarjeta(cfg: Settings, monto: Decimal) -> Decimal:
    base = monto * cfg.tarjeta_comision_pct / Decimal(100) + cfg.tarjeta_comision_fija
    if cfg.tarjeta_iva:
        base *= Decimal("1.16")
    return base.quantize(Decimal("0.01"))
