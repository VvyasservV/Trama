"""Números del Resumen. Pide solo las columnas que usa: cargar cada pedido completo costaba cientos de consultas."""
from __future__ import annotations

from collections import Counter
from datetime import datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import Settings
from .db import CERO, Cobro, Etapa, Pago, Pedido
from .pagos import comision_tarjeta

CDMX = ZoneInfo("America/Mexico_City")
PENDIENTES = 8  # los que caben en el Resumen; el total los suma todos


def _mediana(valores) -> float | None:
    v = sorted(valores)
    return round(v[len(v) // 2], 1) if v else None


def _segundos(desde: datetime, hasta: datetime) -> float:
    # pey manda la hora sin fracciones: un pago inmediato puede quedar "antes" que su cobro
    return max((hasta - desde).total_seconds(), 0.0)


def _pendientes(pedidos: dict, etapas) -> tuple[list[dict], list[dict]]:
    """Etapas que el cliente ya puede pagar, de la más vieja a la más nueva, y las que el negocio aún no ha pedido."""
    pagar, avisar = [], {}
    for e in etapas:
        fila = {"id": e.pedido_id, "folio": f"TR-{e.pedido_id:03d}", "cliente": pedidos[e.pedido_id].cliente,
                "etapa": e.nombre, "monto": str(max(e.monto - e.pagado, CERO)),
                "desde": e.habilitada.isoformat() if e.habilitada else None}
        if e.estado == "por_cobrar":
            pagar.append({**fila, "toca": "pagar"})
        elif e.estado == "pendiente":
            avisar.setdefault(e.pedido_id, {**fila, "toca": "avisar"})
    esperando = {f["id"] for f in pagar}
    pagar.sort(key=lambda f: f["desde"] or "")
    return pagar, [f for pedido, f in avisar.items() if pedido not in esperando]


def calcular(db: Session, cfg: Settings, de_cuenta) -> dict:
    """`de_cuenta` es el filtro de los pedidos del negocio."""
    pedidos = db.execute(select(Pedido.id, Pedido.total, Pedido.demo, Pedido.cliente)
                         .where(de_cuenta, Pedido.cancelado.is_(False))).all()
    etapas = db.execute(select(Etapa.pedido_id, Etapa.monto, Etapa.pagado, Etapa.estado, Etapa.habilitada,
                               Etapa.liquidada, Etapa.nombre).join(Etapa.pedido)
                        .where(de_cuenta, Pedido.cancelado.is_(False)).order_by(Etapa.pedido_id, Etapa.orden)).all()
    # Los cobros y pagos de pedidos cancelados también cuentan: ese dinero sí llegó
    cobros = db.execute(select(Cobro.metodo, Cobro.estado, Cobro.creado, Cobro.pagado)
                        .join(Cobro.etapa).join(Etapa.pedido).where(de_cuenta)).all()
    pagos = db.scalars(select(Pago).join(Pago.cobro).join(Cobro.etapa).join(Etapa.pedido).where(de_cuenta)).all()

    reales = {p.id: p for p in pedidos if not p.demo}
    etapas_reales = [e for e in etapas if e.pedido_id in reales]
    pagar, avisar = _pendientes(reales, etapas_reales)
    sin_liquidar = {e.pedido_id for e in etapas if e.estado != "pagada"}
    pagados = [c for c in cobros if c.estado == "pagado"]
    expirados = sum(1 for c in cobros if c.estado == "expirado")
    resueltos = len(pagados) + expirados
    buenos = [p for p in pagos if not p.extra]
    momentos = [c.pagado.astimezone(CDMX) for c in pagados if c.pagado]
    por_hora = Counter(m.hour for m in momentos)
    por_dia = Counter(m.date() for m in momentos)
    hoy = datetime.now(CDMX).date()
    dias = [hoy - timedelta(days=i) for i in range(13, -1, -1)]
    return {
        "pedidos": len(pedidos), "pedidos_demo": len(pedidos) - len(reales),
        "liquidados": sum(1 for p in pedidos if p.id not in sin_liquidar),
        "vendido_mxn": str(sum((p.total for p in pedidos if not p.demo), CERO)),
        "cobrado_mxn": str(sum((e.pagado for e in etapas_reales), CERO)),
        "por_cobrar_mxn": str(sum((max(e.monto - e.pagado, CERO) for e in etapas_reales), CERO)),
        "toca_pagar_mxn": f"{sum((Decimal(f['monto']) for f in pagar), CERO):.2f}",
        "pendientes": (pagar + avisar)[:PENDIENTES], "pendientes_total": len(pagar) + len(avisar),
        "recibido_codi_mxn": str(sum((p.neto for p in buenos), CERO)),
        "cobros": {"generados": len(cobros), "pagados": len(pagados), "expirados": expirados,
                   "qr": sum(1 for c in cobros if c.metodo == "qr"),
                   "push": sum(1 for c in cobros if c.metodo == "push")},
        "conversion_cobro_a_pago": round(len(pagados) / resueltos, 3) if resueltos else None,
        "mediana_seg_qr_a_pago": _mediana(_segundos(c.creado, c.pagado) for c in pagados if c.pagado),
        # De "toca cobrar" a "pagada": cuánto tarda el cliente en pagar cada etapa
        "mediana_seg_etapa_a_pago": _mediana(_segundos(e.habilitada, e.liquidada) for e in etapas
                                             if e.liquidada and e.habilitada),
        "comision_tarjeta_evitada_est_mxn": str(sum((comision_tarjeta(cfg, p.monto) for p in buenos if p.neto > 0),
                                                    CERO)),
        "supuesto_tarjeta": f"{cfg.tarjeta_comision_pct}% + ${cfg.tarjeta_comision_fija}"
                            + (" + IVA" if cfg.tarjeta_iva else ""),
        "pagos_por_hora": [por_hora.get(h, 0) for h in range(24)],
        "pagos_por_dia": [{"dia": d.isoformat(), "pagos": por_dia.get(d, 0)} for d in dias],
        "devoluciones_pendientes": sum(1 for p in pagos if p.por_devolver > 0),
    }
