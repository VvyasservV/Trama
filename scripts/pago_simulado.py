"""Recorre un pago simulado contra una Trama que ya está corriendo. Uso: python scripts/pago_simulado.py [URL]

Entra al panel con NEGOCIO_TOKEN; si no está, con la contraseña de compose.yaml."""
import json
import os
import sys
import urllib.request

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8000"
CLAVE = os.environ.get("NEGOCIO_TOKEN", "demo")


def pedir(ruta: str, cuerpo: dict | None = None, sesion: str = "") -> dict:
    datos = json.dumps(cuerpo).encode() if cuerpo is not None else None
    cabeceras = {"Content-Type": "application/json"} | ({"Authorization": f"Bearer {sesion}"} if sesion else {})
    pedido = urllib.request.Request(BASE + ruta, datos, cabeceras)
    with urllib.request.urlopen(pedido, timeout=10) as r:
        return json.load(r)


assert pedir("/api/config")["simulado"], "Solo funciona en modo simulado"
sesion = pedir("/api/negocios/entrar", {"correo": "", "clave": CLAVE})["token"]
token = pedir("/api/negocio/pedidos", {
    "cliente": "Andrea", "descripcion": "Mesa de nogal", "total": "3600",
    "etapas": [{"nombre": "Anticipo", "monto": "1200"}, {"nombre": "Liquidación", "monto": "2400"}],
}, sesion)["token"]
cobro = pedir(f"/api/p/{token}/etapas/1/cobro", {"metodo": "qr"})["etapas"][0]["cobro"]
pedir(f"/api/simulador/pagar/{cobro['id']}", {})
etapa = pedir(f"/api/p/{token}")["etapas"][0]
assert etapa["estado"] == "pagada", etapa
print(f"Listo: la etapa «{etapa['nombre']}» quedó pagada. Pedido: {BASE}/#/p/{token}")
