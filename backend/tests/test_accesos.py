"""Accesos: sesiones que se pueden cerrar, cambio de llave y contraseña, límites y bitácora."""
import hashlib
from datetime import timedelta

import httpx
import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import select, update

from app import cuentas
from app.config import Settings
from app.db import Auditoria, Cobro, Limite, Negocio, Pago, Sesion, ahora
from app.main import create_app, limpiar
from app.pey import PeyError
from app.rotar import rotar
from app.storage import Cifrador

from .conftest import SECRETO
from .test_carreras import TELEFONO, a_la_vez, pago_en_pey, pedido_de
from .test_negocios import DATOS, registrar
from .test_trama import MESA, NEG, cobrar, nuevo_pedido, pagar, webhook

CLAVE = DATOS["clave"]


def entrar(client, clave=CLAVE, correo="lupita@ejemplo.mx"):
    return client.post("/api/negocios/entrar", json={"correo": correo, "clave": clave})


def cuenta(client, auth):
    return client.get("/api/negocio/cuenta", headers=auth).status_code


def bearer(r):
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def acciones(client, auth=NEG):
    return [a["accion"] for a in client.get("/api/negocio/actividad", headers=auth).json()]


# ---------------------------------------------------------------- límites

def test_limite_de_cobros_por_etapa(client, app):
    p = nuevo_pedido(client)
    ruta = f"/api/p/{p['token']}/etapas/1/cobro"
    codigos = [client.post(ruta, json={"metodo": ("qr", "push")[i % 2], "telefono": f"55123456{i:02d}"}).status_code
               for i in range(11)]
    assert codigos == [200] * 10 + [429]
    with app.state.estado.Sesion() as db:
        assert len(list(db.scalars(select(Cobro).where(Cobro.estado == "pendiente")))) == 1


def test_limite_de_cobros_no_cuenta_los_pagados(client, app):
    p = pedido_de(client, "100000")  # se cobra en partes de $8,000
    for i in range(12):
        pagar(client, app, cobrar(client, p["token"], 1)["id"], f"m{i}")
    assert cobrar(client, p["token"], 1)["monto"] == "4000.00"


def test_limite_de_push_por_celular(client, app):
    codigos = []
    for _ in range(11):  # cada pedido es distinto: solo se repite el celular
        p = nuevo_pedido(client)
        codigos.append(client.post(f"/api/p/{p['token']}/etapas/1/cobro",
                                   json={"metodo": "push", "telefono": TELEFONO}).status_code)
    assert codigos == [200] * 10 + [429]
    assert client.post(f"/api/p/{p['token']}/etapas/1/cobro", json={"metodo": "qr"}).status_code == 200
    with app.state.estado.Sesion() as db:
        assert not any(TELEFONO in x.clave for x in db.scalars(select(Limite)))


def test_limite_de_intentos_por_correo(client):
    registrar(client)
    assert [entrar(client, "mala").status_code for _ in range(10)] == [400] * 10
    r = entrar(client)  # ni con la correcta
    assert r.status_code == 429 and int(r.headers["retry-after"]) > 0
    assert entrar(client, correo="otro@ejemplo.mx").status_code == 400


def test_limite_de_intentos_a_la_vez(client, app):
    registrar(client)
    cuerpo = {"json": {"correo": "lupita@ejemplo.mx", "clave": "mala"}}
    codigos = [r.status_code for r in a_la_vez(app, *[("POST", "/api/negocios/entrar", cuerpo)] * 15)]
    assert sorted(codigos) == [400] * 10 + [429] * 5


def test_limite_se_reinicia_al_entrar_bien(client):
    registrar(client)
    for _ in range(3):
        assert [entrar(client, "mala").status_code for _ in range(9)] == [400] * 9
        assert entrar(client).status_code == 200


def test_limite_de_intentos_del_taller(client):
    assert [entrar(client, "mala", "").status_code for _ in range(10)] == [400] * 10
    assert entrar(client, "clave-del-taller", "").status_code == 429


def test_limite_de_registros_por_ip(cfg):
    app = create_app(cfg.model_copy(update={"cabecera_ip": "CF-Connecting-IP"}))
    with TestClient(app) as c:
        def registro(i, ip):
            return c.post("/api/negocios/registro", json={**DATOS, "correo": f"n{i}@ejemplo.mx"},
                          headers={"CF-Connecting-IP": ip, "X-Forwarded-For": f"9.9.9.{i}"}).status_code
        assert [registro(i, "1.1.1.1") for i in range(11)] == [200] * 10 + [429]
        assert registro(20, "2.2.2.2") == 200


def test_limite_vencido_se_borra(client, app):
    registrar(client)
    entrar(client, "mala")
    with app.state.estado.Sesion() as db:
        db.execute(update(Limite).values(vence=ahora() - timedelta(seconds=1)))
        db.execute(update(Sesion).values(expira=ahora() - timedelta(seconds=1)))
        db.commit()
    limpiar(app.state.estado)
    with app.state.estado.Sesion() as db:
        assert list(db.scalars(select(Limite))) == [] and list(db.scalars(select(Sesion))) == []


# ---------------------------------------------------------------- sesiones y contraseñas

def test_salir_cierra_la_sesion_en_el_servidor(client):
    auth = registrar(client)
    otra = bearer(entrar(client))
    assert client.post("/api/negocio/salir", headers=auth).status_code == 200
    assert (cuenta(client, auth), cuenta(client, otra)) == (401, 200)


def test_sesion_del_taller(client, app, cfg):
    # La contraseña ya no sirve como token: se cambia por una sesión
    assert cuenta(client, {"Authorization": "Bearer clave-del-taller"}) == 401
    auth = bearer(entrar(client, "clave-del-taller", ""))
    assert client.get("/api/negocio/cuenta", headers=auth).json()["principal"]
    # Cambiar NEGOCIO_TOKEN cierra las sesiones abiertas con la anterior
    with TestClient(create_app(cfg.model_copy(update={"negocio_token": "otra-clave"}))) as c:
        assert cuenta(c, auth) == 401


def test_sesion_vencida_no_entra_y_no_se_guarda_el_token(client, app):
    auth = registrar(client)
    with app.state.estado.Sesion() as db:
        assert all(auth["Authorization"][7:] not in s.huella for s in db.scalars(select(Sesion)))
        db.execute(update(Sesion).values(expira=ahora() - timedelta(seconds=1)))
        db.commit()
    assert cuenta(client, auth) == 401


def test_cambiar_la_clave_cierra_las_demas_sesiones(client):
    auth, otra = registrar(client), bearer(entrar(client))
    datos = {"clave_actual": CLAVE, "clave_nueva": "tulipanes-2027"}
    assert client.put("/api/negocio/cuenta/clave", json={**datos, "clave_actual": "mala"}, headers=auth).status_code == 403
    assert client.put("/api/negocio/cuenta/clave", json={**datos, "clave_nueva": "corta"}, headers=auth).status_code == 400
    nueva = bearer(client.put("/api/negocio/cuenta/clave", json=datos, headers=auth))
    assert [cuenta(client, a) for a in (auth, otra, nueva)] == [401, 401, 200]
    assert (entrar(client).status_code, entrar(client, "tulipanes-2027").status_code) == (400, 200)
    assert client.put("/api/negocio/cuenta/clave", json=datos, headers=NEG).status_code == 400


def test_hash_viejo_se_actualiza_al_entrar(client, app):
    registrar(client)
    viejo = hashlib.pbkdf2_hmac("sha256", CLAVE.encode(), b"s" * 16, 240_000)
    with app.state.estado.Sesion() as db:
        db.execute(update(Negocio).values(clave_hash=f"pbkdf2$240000${(b's' * 16).hex()}${viejo.hex()}"))
        db.commit()
    assert entrar(client).status_code == 200
    with app.state.estado.Sesion() as db:
        assert db.scalar(select(Negocio.clave_hash)).split("$")[1] == "600000"
    assert entrar(client).status_code == 200


def test_correo_inexistente_cuesta_lo_mismo(client, monkeypatch):
    registrar(client)
    vistas, original = [], hashlib.pbkdf2_hmac
    monkeypatch.setattr(cuentas.hashlib, "pbkdf2_hmac",
                        lambda *a, **k: vistas.append(a[3]) or original(*a, **k))
    entrar(client, "mala")
    entrar(client, "mala", "nadie@ejemplo.mx")
    assert vistas == [600_000, 600_000]


# ---------------------------------------------------------------- cambio de llave

@pytest.fixture
def vivo(cfg, tmp_path):
    app = create_app(cfg.model_copy(update={"pey_mode": "live", "pey_api_key": "k_principal"}))
    with TestClient(app) as c:
        yield app, c


def cambiar_llave(client, auth, llave="k_nueva", clave=CLAVE):
    return client.put("/api/negocio/cuenta/llave", json={"clave_actual": clave, "pey_api_key": llave}, headers=auth)


def test_llave_nueva_se_usa_en_el_siguiente_cobro(vivo, monkeypatch):
    app, client = vivo
    usadas = []

    def pey(req):
        if req.method == "GET":
            return httpx.Response(200, json={"items": [], "nextToken": None})
        usadas.append(req.headers["authorization"])
        return httpx.Response(200, json={"id": f"idc-{len(usadas)}", "qrString": "x"})
    original = httpx.AsyncClient
    monkeypatch.setattr("app.pey.httpx.AsyncClient",
                        lambda **k: original(**{**k, "transport": httpx.MockTransport(pey)}))
    auth = registrar(client, pey_api_key="k_vieja")
    secreto = {"secreto": SECRETO}
    client.post("/api/negocio/cuenta/webhook", json=secreto, headers=auth)
    p = client.post("/api/negocio/pedidos", json=MESA, headers=auth).json()
    cobrar(client, p["token"], 1)
    assert cambiar_llave(client, auth, clave="mala").status_code == 403
    assert cambiar_llave(client, auth, llave=" ").status_code == 400
    assert cambiar_llave(client, auth).status_code == 200
    # El cobro de la llave anterior ya no se muestra, y falta conectar el webhook de la nueva
    assert not client.get("/api/negocio/cuenta", headers=auth).json()["webhook_listo"]
    cobrar(client, p["token"], 1)
    assert ["k_vieja" in usadas[0], "k_nueva" in usadas[1], len(usadas)] == [True, True, 2]


def test_llave_nueva_primero_registra_lo_pagado_con_la_anterior(client, app):
    auth = registrar(client, pey_api_key="k_vieja")
    p = client.post("/api/negocio/pedidos", json=MESA, headers=auth).json()
    pago_en_pey(app, cobrar(client, p["token"], 1)["id"])  # sin webhook
    assert cambiar_llave(client, auth).status_code == 200
    assert client.get(f"/api/p/{p['token']}").json()["etapas"][0]["estado"] == "pagada"


def test_llave_nueva_se_guarda_aunque_la_anterior_ya_no_sirva(client, app):
    auth = registrar(client, pey_api_key="k_vieja")

    async def revocada(desde):
        raise PeyError("no autorizado", "UNAUTHORIZED", None, 401)
    app.state.estado.pey.transacciones_desde = revocada
    assert cambiar_llave(client, auth).status_code == 200
    assert acciones(client, auth) == ["llave cambiada"]


def test_llave_del_taller_no_se_cambia_desde_el_panel(client):
    assert cambiar_llave(client, NEG).status_code == 400


def test_limite_de_intentos_al_cambiar_la_llave(client):
    auth = registrar(client)
    assert [cambiar_llave(client, auth, clave="mala").status_code for _ in range(10)] == [403] * 10
    assert cambiar_llave(client, auth).status_code == 429


# ---------------------------------------------------------------- rotar FERNET_KEY

def test_rotar_deja_todo_legible_solo_con_la_llave_nueva(client, app, cfg):
    auth = registrar(client, pey_api_key="k_de_lupita")
    client.post("/api/negocio/cuenta/webhook", json={"secreto": SECRETO}, headers=auth)
    pagar(client, app, cobrar(client, nuevo_pedido(client)["token"], 1)["id"])
    nueva = Fernet.generate_key().decode()
    ambas = cfg.model_copy(update={"fernet_key": nueva, "fernet_keys_anteriores": cfg.fernet_key})
    assert rotar(ambas) == (3, 0)
    solo_nueva = Cifrador(nueva)
    with app.state.estado.Sesion() as db:
        n, pago = db.scalar(select(Negocio)), db.scalar(select(Pago))
        assert solo_nueva.descifrar_texto(n.pey_api_key_cifrada) == "k_de_lupita"
        assert solo_nueva.descifrar_texto(n.webhook_secreto_cifrado) == SECRETO
        assert len(solo_nueva.descifrar_texto(pago.clabe_cifrada)) == 18
    assert cuenta(client, auth) == 200  # las sesiones no dependen de FERNET_KEY


def test_rotar_no_toca_lo_que_no_puede_leer(client, app, cfg):
    registrar(client, pey_api_key="k_de_lupita")
    otra = cfg.model_copy(update={"fernet_key": Fernet.generate_key().decode()})
    assert rotar(otra) == (0, 1)
    with app.state.estado.Sesion() as db:
        assert app.state.estado.cifrador.descifrar_texto(db.scalar(select(Negocio.pey_api_key_cifrada))) == "k_de_lupita"


# ---------------------------------------------------------------- enlace, CLABE y bitácora

def test_enlace_nuevo_invalida_el_anterior(client):
    p, lupita = nuevo_pedido(client), registrar(client)
    ruta = f"/api/negocio/pedidos/{p['id']}/enlace"
    assert client.post(ruta, headers=lupita).status_code == 404
    nuevo = client.post(ruta, headers=NEG).json()["token"]
    assert client.get(f"/api/p/{p['token']}").status_code == 404
    assert client.get(f"/api/p/{nuevo}").json()["folio"] == p["folio"]
    assert acciones(client) == ["enlace cambiado"]


def test_clabe_solo_si_hay_algo_por_devolver(client, app):
    p = nuevo_pedido(client)
    pagar(client, app, cobrar(client, p["token"], 1)["id"])
    [pago] = client.get("/api/negocio/pagos", headers=NEG).json()
    for accion in ("clabe", "devuelto"):
        assert client.post(f"/api/negocio/pagos/{pago['id']}/{accion}", headers=NEG).status_code == 409
    assert client.get("/api/negocio/pagos", headers=NEG).json()[0]["clabe_disponible"]
    assert acciones(client) == []


def test_auditoria_de_devoluciones_y_cancelaciones(client, app):
    p = nuevo_pedido(client)
    webhook(client, pago_en_pey(app, cobrar(client, p["token"], 1)["id"], 3700.0), "m1")
    [pago] = client.get("/api/negocio/pagos", headers=NEG).json()
    ruta = f"/api/negocio/pagos/{pago['id']}"
    assert client.post(f"{ruta}/clabe", headers=NEG).status_code == 200
    assert client.post(f"{ruta}/devuelto", headers=NEG).status_code == 200
    client.post(f"/api/negocio/pedidos/{nuevo_pedido(client)['id']}/cancelar", headers=NEG)
    assert acciones(client) == ["pedido cancelado", "pago devuelto", "CLABE consultada"]
    assert acciones(client, registrar(client)) == []  # cada negocio ve lo suyo
    with app.state.estado.Sesion() as db:
        fila = db.scalar(select(Auditoria).order_by(Auditoria.id))
        assert fila.objeto == f"pago {pago['id']}" and fila.negocio_id is None


# ---------------------------------------------------------------- configuración

@pytest.mark.parametrize("cambios", [
    {"pey_mode": "Live"},
    {"pey_mode": "mock", "database_url": "postgresql://u:c@servidor/trama"},
])
def test_modo_simulado_no_se_activa_por_error(cambios):
    with pytest.raises(ValidationError):
        Settings(_env_file=None, **cambios)


def test_modo_simulado_con_postgres_se_pide_a_proposito():
    assert Settings(_env_file=None, pey_mode="mock", database_url="postgresql://u:c@h/t", permitir_simulador=True).es_mock
