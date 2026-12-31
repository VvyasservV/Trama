"""Capas ASGI: cabeceras de seguridad y tope al tamaño de las peticiones."""
from __future__ import annotations

import re

from starlette.datastructures import MutableHeaders
from starlette.responses import JSONResponse

# Solo Trama puede ponerse a sí misma en un marco: es la vista previa del editor de diseño
CSP = ("default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; object-src 'none'; "
       "frame-ancestors 'self'; base-uri 'none'; form-action 'self'")
KB = 1024
MAX_IMAGEN = 600 * KB


class Cabeceras:
    def __init__(self, app, hsts: bool):
        self.app = app
        self.fijas = {"X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer"}
        if hsts:
            self.fijas["Strict-Transport-Security"] = "max-age=31536000"

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)

        async def enviar(mensaje):
            if mensaje["type"] == "http.response.start":
                headers = MutableHeaders(scope=mensaje)
                headers.update(self.fijas)
                if scope["path"] != "/api/docs":  # solo existe en modo simulado y carga Swagger de un CDN
                    headers["Content-Security-Policy"] = CSP
            await send(mensaje)
        await self.app(scope, receive, enviar)


class TopeDeCuerpo:
    """Lee el cuerpo hasta su tope antes de pasarlo a la ruta. No se fía de Content-Length, que puede faltar."""

    def __init__(self, app, max_xml_kb: int):
        self.app = app
        self.factura = max_xml_kb * KB * 3 // 2  # el formulario pesa un poco más que el archivo

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        tope = 64 * KB
        if re.fullmatch(r"/api/negocio/pedidos/\d+/factura", scope["path"]):
            tope = self.factura
        elif scope["path"] == "/api/negocio/imagenes":
            tope = MAX_IMAGEN
        largo = dict(scope["headers"]).get(b"content-length", b"")
        if largo.isdigit() and int(largo) > tope:
            return await self._rechazar(scope, receive, send)
        partes, total, sigue = [], 0, True
        while sigue:
            mensaje = await receive()
            if mensaje["type"] == "http.disconnect":
                return
            partes.append(mensaje.get("body", b""))
            total += len(partes[-1])
            if total > tope:
                return await self._rechazar(scope, receive, send)
            sigue = mensaje.get("more_body", False)
        pendiente = [{"type": "http.request", "body": b"".join(partes), "more_body": False}]

        async def recibir():
            return pendiente.pop() if pendiente else await receive()
        await self.app(scope, recibir, send)

    async def _rechazar(self, scope, receive, send):
        respuesta = JSONResponse({"detail": "La petición es demasiado grande"}, 413, {"Connection": "close"})
        await respuesta(scope, receive, send)
