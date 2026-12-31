"""Recorre un pago simulado contra una Trama que ya está corriendo. Uso: python scripts/pago_simulado.py [URL]"""
import json
import sys
import urllib.request

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8000"


def pedir(ruta: str, cuerpo: dict | None = None) -> dict:
    datos = json.dumps(cuerpo).encode() if cuerpo is not None else None
    pedido = urllib.request.Request(BASE + ruta, datos, {"Content-Type": "application/json"})
    with urllib.request.urlopen(pedido, timeout=10) as r:
        return json.load(r)


assert pedir("/api/config")["simulado"], "Solo funciona en modo simulado"
token = pedir("/api/demo", {"codigo": "prueba"})["token"]
cobro = pedir(f"/api/p/{token}/etapas/1/cobro", {"metodo": "qr"})["etapas"][0]["cobro"]
pedir(f"/api/simulador/pagar/{cobro['id']}", {})
etapa = pedir(f"/api/p/{token}")["etapas"][0]
assert etapa["estado"] == "pagada", etapa
print(f"Listo: la etapa «{etapa['nombre']}» quedó pagada. Pedido: {BASE}/#/p/{token}")
