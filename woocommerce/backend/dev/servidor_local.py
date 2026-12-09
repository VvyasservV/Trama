"""Corre el backend completo en tu compu, sin AWS ni pey real.

- DynamoDB y KMS: moto en memoria.
- pey: simulado (el mismo de las pruebas). Para "pagar" un cobro: POST /dev/pagar/{cobro_id}
  y el servidor manda el webhook firmado como lo haría pey.

Uso:  python dev/servidor_local.py  (escucha en http://127.0.0.1:8787)
"""
from __future__ import annotations

import json
import os
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

AQUI = Path(__file__).resolve().parent
sys.path[:0] = [str(AQUI.parent / "lambdas"), str(AQUI.parent)]
for k, v in {"AWS_DEFAULT_REGION": "us-east-1", "AWS_REGION": "us-east-1",
             "AWS_ACCESS_KEY_ID": "local", "AWS_SECRET_ACCESS_KEY": "local"}.items():
    os.environ.setdefault(k, v)

import boto3  # noqa: E402
from moto import mock_aws  # noqa: E402

from tests.conftest import SECRETO_WH, PeyFalso, crear_tabla  # noqa: E402
from trama_wc import handlers  # noqa: E402
from trama_wc.datos import Datos  # noqa: E402
from trama_wc.firma import firmar  # noqa: E402
from trama_wc.logica import Servicio  # noqa: E402

PUERTO = int(os.environ.get("PUERTO", "8787"))

RUTAS = [r[1] for r in __import__("infra.stack", fromlist=["RUTAS_API"]).RUTAS_API]


def emparejar(metodo: str, ruta: str):
    partes = ruta.rstrip("/").split("/")
    for plantilla in RUTAS + ["/v1/webhooks/{tienda}"]:
        pp = plantilla.split("/")
        if len(pp) != len(partes):
            continue
        params = {}
        for a, b in zip(pp, partes):
            if a.startswith("{"):
                params[a[1:-1]] = b
            elif a != b:
                break
        else:
            return f"{metodo} {plantilla}", params
    return None, {}


def main():
    with mock_aws():
        os.environ["TABLA"] = crear_tabla()
        os.environ["KMS_KEY_ID"] = boto3.client("kms").create_key()["KeyMetadata"]["KeyId"]
        pey = PeyFalso()
        url = os.environ.get("URL_PUBLICA", f"http://127.0.0.1:{PUERTO}")
        servicio = Servicio(Datos(), lambda key, bank: pey, url)
        servicio.avisador = handlers._avisar
        handlers._servicio = servicio

        class Manejador(BaseHTTPRequestHandler):
            def _responder(self, r):
                cuerpo = r["body"].encode()
                self.send_response(r["statusCode"])
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(cuerpo)))
                self.end_headers()
                self.wfile.write(cuerpo)

            def _atender(self, metodo):
                largo = int(self.headers.get("Content-Length") or 0)
                cuerpo = self.rfile.read(largo).decode() if largo else ""
                ruta = self.path.split("?")[0]
                if metodo == "POST" and ruta.startswith("/dev/pagar/"):
                    return self._responder(self._pagar(ruta.rsplit("/", 1)[1]))
                clave, params = emparejar(metodo, ruta)
                evento = {"routeKey": clave or "", "pathParameters": params, "body": cuerpo,
                          "headers": {k.lower(): v for k, v in self.headers.items()}, "isBase64Encoded": False}
                if clave and clave.startswith("POST /v1/webhooks"):
                    return self._responder(handlers.webhook(evento))
                self._responder(handlers.api(evento))

            def _pagar(self, cid):
                cobro = servicio.d.cobro(cid)
                if not cobro:
                    return {"statusCode": 404, "body": '{"error":"cobro no existe"}'}
                tienda = servicio.d.tienda(cobro["tid"])
                if not tienda.get("webhook_secret"):
                    return {"statusCode": 409, "body": '{"error":"la tienda no tiene secreto de webhook"}'}
                secreto = servicio.d.descifrar(tienda["webhook_secret"], cobro["tid"])
                evento = pey.pagar(cobro["pey_id"])
                cuerpo = json.dumps(evento).encode()
                ts = int(time.time())
                msg = f"msg_{cid}_{ts}"
                return handlers.webhook({"pathParameters": {"tienda": cobro["tid"]}, "body": cuerpo.decode(),
                                         "headers": {"webhook-id": msg, "webhook-timestamp": str(ts),
                                                     "webhook-signature": firmar(secreto, msg, ts, cuerpo)}})

            def do_GET(self):
                self._atender("GET")

            def do_POST(self):
                self._atender("POST")

            def do_PATCH(self):
                self._atender("PATCH")

            def log_message(self, fmt, *args):
                sys.stderr.write("[trama-local] " + fmt % args + "\n")

        print(f"Backend local de Trama en http://127.0.0.1:{PUERTO}  (secreto de webhook para pruebas: {SECRETO_WH})",
              flush=True)
        ThreadingHTTPServer(("127.0.0.1", PUERTO), Manejador).serve_forever()


if __name__ == "__main__":
    main()
