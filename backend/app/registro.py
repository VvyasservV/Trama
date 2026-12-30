"""Registros: una línea por petición con los identificadores para seguirla, sin tokens, CLABE ni secretos."""
from __future__ import annotations

import json
import logging
import re
import secrets
import time
from contextvars import ContextVar
from datetime import datetime, timezone

from starlette.datastructures import MutableHeaders

log = logging.getLogger("trama.peticion")

CALLADAS = {"/api/salud", "/api/listo"}  # Render las pide cada pocos segundos
_datos: ContextVar[dict | None] = ContextVar("datos_de_la_peticion", default=None)
_TAPAR = (
    (re.compile(r"/p/[\w-]+"), "/p/***"),  # el token del enlace abre el pedido
    (re.compile(r"(?<!\d)\d{18}(?!\d)"), "***CLABE***"),
    (re.compile(r"whsec_[\w+/=-]+"), "whsec_***"),
    (re.compile(r"Bearer [\w.~+/=-]+"), "Bearer ***"),
)


def contexto(**datos) -> None:
    """Agrega datos a todas las líneas de esta petición. Fuera de una petición no hace nada."""
    actuales = _datos.get()
    if actuales is not None:
        actuales.update(datos)


def tapar(texto: str) -> str:
    for patron, reemplazo in _TAPAR:
        texto = patron.sub(reemplazo, texto)
    return texto


class Formato(logging.Formatter):
    """JSON en producción y texto en desarrollo. Los dos tapan lo delicado, también en los errores."""

    def __init__(self, como_json: bool):
        super().__init__("%(asctime)s %(levelname)s %(name)s: %(message)s")
        self.como_json = como_json

    def format(self, record: logging.LogRecord) -> str:
        extra = {**(_datos.get() or {}), **getattr(record, "datos", {})}
        if not self.como_json:
            detalle = " ".join(f"{k}={v}" for k, v in extra.items())
            return tapar(super().format(record) + (f" [{detalle}]" if detalle else ""))
        linea = {"fecha": datetime.fromtimestamp(record.created, timezone.utc).isoformat(timespec="milliseconds"),
                 "nivel": record.levelname, "origen": record.name, "mensaje": record.getMessage(), **extra}
        if record.exc_info:
            linea["error"] = self.formatException(record.exc_info)
        return tapar(json.dumps(linea, ensure_ascii=False, default=str))


class Peticion:
    """Capa ASGI de más afuera: le pone número a cada petición y la registra al terminar."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        request_id, inicio, estado = secrets.token_hex(8), time.perf_counter(), 500
        anterior = _datos.set({"request_id": request_id})

        async def enviar(mensaje):
            nonlocal estado
            if mensaje["type"] == "http.response.start":
                estado = mensaje["status"]
                MutableHeaders(scope=mensaje)["X-Request-ID"] = request_id
            await send(mensaje)
        try:
            await self.app(scope, receive, enviar)
        except Exception:
            self._registrar(scope, 500, inicio, exc_info=True)
            raise
        else:
            self._registrar(scope, estado, inicio)
        finally:
            _datos.reset(anterior)

    @staticmethod
    def _registrar(scope, estado: int, inicio: float, exc_info: bool = False) -> None:
        if scope["path"] in CALLADAS and estado < 400:
            return
        ms = round((time.perf_counter() - inicio) * 1000)
        log.log(logging.ERROR if estado >= 500 else logging.INFO, "%s %s %s", scope["method"], scope["path"], estado,
                exc_info=exc_info,
                extra={"datos": {"metodo": scope["method"], "ruta": tapar(scope["path"]), "estado": estado, "ms": ms}})


_manejador = logging.StreamHandler()  # uno solo: addHandler no lo repite si la app se crea varias veces


def configurar(como_json: bool) -> None:
    """Todo sale por el mismo formato, incluido lo de uvicorn. Su registro de accesos lo reemplaza `Peticion`."""
    _manejador.setFormatter(Formato(como_json))
    raiz = logging.getLogger()
    raiz.setLevel(logging.INFO)
    raiz.addHandler(_manejador)
    for nombre in ("uvicorn", "uvicorn.error", "uvicorn.access"):
        logging.getLogger(nombre).handlers.clear()
        logging.getLogger(nombre).propagate = nombre != "uvicorn.access"
    logging.getLogger("httpx").setLevel(logging.WARNING)  # escribe la URL completa, y la de los avisos es secreta
