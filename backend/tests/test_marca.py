"""El aspecto de cada negocio: qué se guarda, qué se rechaza y quién lo ve."""
import json
from pathlib import Path
from typing import get_args

import pytest
from pydantic import ValidationError

from app.marca import FAMILIAS, Marca

from .test_negocios import registrar
from .test_trama import NEG, nuevo_pedido

FRONT = Path(__file__).resolve().parents[2] / "frontend" / "src" / "marca"
PNG = b"\x89PNG\r\n\x1a\n" + b"\0" * 200
RUTA = "/api/negocio/marca"


def subir(client, cabeceras=NEG, datos=PNG, tipo="image/png"):
    return client.post("/api/negocio/imagenes", content=datos, headers={**cabeceras, "Content-Type": tipo})


def del_cliente(client, pedido):
    return client.get(f"/api/p/{pedido['token']}").json()["marca"]


def test_sin_personalizar_la_pagina_de_pago_no_cambia(client):
    assert del_cliente(client, nuevo_pedido(client)) is None


def test_el_cliente_ve_la_marca_del_negocio(client):
    p = nuevo_pedido(client)
    r = client.put(RUTA, json={"colores": {"acento": "#0b6e80"}, "letra": {"titulos": "Pacifico"}}, headers=NEG)
    assert r.status_code == 200
    marca = del_cliente(client, p)
    assert marca["colores"]["acento"] == "#0B6E80" and marca["letra"]["titulos"] == "Pacifico"
    assert marca["estilo"]["tarjeta"] == "solida"  # lo que no se tocó llega completo
    assert client.get(RUTA, headers=NEG).json() == marca


def test_todas_las_respuestas_del_cliente_traen_la_marca(client):
    """La página reemplaza el pedido completo al pagar: sin la marca, se despintaría a medio cobro."""
    p = nuevo_pedido(client)
    client.put(RUTA, json={"radio": "recto"}, headers=NEG)
    r = client.post(f"/api/p/{p['token']}/etapas/1/cobro", json={"metodo": "qr"})
    assert r.json()["marca"]["radio"] == "recto"
    r = client.post(f"/api/p/{p['token']}/etapas/1/comprobar")
    assert r.json()["marca"]["radio"] == "recto"


def test_cada_negocio_tiene_la_suya(client):
    otro = registrar(client)
    client.put(RUTA, json={"radio": "recto"}, headers=NEG)
    assert client.get(RUTA, headers=otro).json()["radio"] == "redondo"
    client.put(RUTA, json={"radio": "pildora"}, headers=otro)
    assert client.get(RUTA, headers=NEG).json()["radio"] == "recto"


def test_se_puede_volver_al_aspecto_de_trama(client):
    p = nuevo_pedido(client)
    client.put(RUTA, json={"radio": "recto"}, headers=NEG)
    assert client.delete(RUTA, headers=NEG).status_code == 200
    assert del_cliente(client, p) is None


def test_sin_sesion_no_se_toca(client):
    assert client.put(RUTA, json={}).status_code == 401
    assert client.delete(RUTA).status_code == 401
    assert subir(client, {}).status_code == 401


def test_las_imagenes_se_suben_y_se_ven(client):
    url = subir(client).json()["url"]
    r = client.get(url)
    assert r.content == PNG and r.headers["content-type"] == "image/png"
    assert "immutable" in r.headers["cache-control"] and r.headers["x-content-type-options"] == "nosniff"
    assert client.put(RUTA, json={"logo_url": url}, headers=NEG).status_code == 200


@pytest.mark.parametrize("datos, tipo", [
    (b"<svg xmlns='http://www.w3.org/2000/svg'><script>alert(1)</script></svg>", "image/svg+xml"),
    (b"<html>", "image/png"),
    (PNG, "image/jpeg"),
    (b"", "image/png"),
])
def test_solo_se_aceptan_fotos_de_verdad(client, datos, tipo):
    assert subir(client, datos=datos, tipo=tipo).status_code == 400


def test_una_imagen_muy_pesada_no_entra(client):
    assert subir(client, datos=PNG + b"\0" * 700_000).status_code == 413


def test_no_se_puede_usar_la_imagen_de_otro_negocio(client):
    ajena = subir(client, registrar(client)).json()["url"]
    r = client.put(RUTA, json={"logo_url": ajena}, headers=NEG)
    assert r.status_code == 400 and "imágenes" in r.json()["detail"]


def test_hay_un_tope_de_imagenes_y_guardar_borra_las_que_sobran(client, app):
    from app.db import Imagen, ahora
    from datetime import timedelta
    urls = [subir(client).json()["url"] for _ in range(12)]
    assert subir(client).status_code == 400
    with app.state.estado.Sesion() as db:
        for img in db.query(Imagen):
            img.creado = ahora() - timedelta(hours=2)
        db.commit()
    client.put(RUTA, json={"logo_url": urls[0]}, headers=NEG)
    assert client.get(urls[0]).status_code == 200 and client.get(urls[1]).status_code == 404
    assert subir(client).status_code == 201


@pytest.mark.parametrize("cambio", [
    {"estilo": {"tarjeta": "}body{display:none"}},
    {"colores": {"acento": "red;}"}},
    {"letra": {"titulos": "Comic Sans"}},
    {"letra": {"texto": "Pacifico"}},  # una cursiva no se lee en párrafos
    {"fondo": {"patron_fuerza": 500}},
    {"logo_url": "javascript:alert(1)"},
    {"logo_url": "https://otro.mx/logo.png"},  # la página no carga imágenes de fuera
    {"marca_agua": {"opacidad": 80}},  # taparía el pedido
    {"textos": {"pie": "x" * 161}},
    {"cosa_nueva": 1},
])
def test_lo_que_rompe_la_pantalla_no_se_guarda(cambio):
    with pytest.raises(ValidationError):
        Marca.model_validate(cambio)


def test_una_marca_guardada_con_una_opcion_que_ya_no_existe_no_tumba_el_cobro(client, app):
    from app.db import MarcaNegocio
    p = nuevo_pedido(client)
    with app.state.estado.Sesion() as db:
        db.add(MarcaNegocio(dueno=0, datos={"estilo": {"tarjeta": "quitada"}}))
        db.commit()
    r = client.get(f"/api/p/{p['token']}")
    assert r.status_code == 200 and r.json()["marca"] is None


def catalogo():
    return json.loads((FRONT / "opciones.json").read_text())


def test_el_editor_ofrece_exactamente_lo_que_el_servidor_acepta():
    for grupo, campos in catalogo().items():
        modelo = Marca if grupo == "general" else Marca.model_fields[grupo].annotation
        for clave, campo in campos.items():
            acepta = get_args(modelo.model_fields[clave].annotation)
            assert tuple(campo["opciones"]) == acepta, f"{grupo}.{clave}"
    assert set(catalogo()["estilo"]) == set(Marca.model_fields["estilo"].annotation.model_fields)


def test_el_aspecto_base_es_el_mismo_en_los_dos_lados():
    assert json.loads((FRONT / "base.json").read_text()) == Marca().publica()


def test_los_estilos_listos_son_validos():
    listos = json.loads((FRONT / "estilos.json").read_text())
    assert len(listos) >= 12
    for e in listos:
        Marca.model_validate(e["marca"])


def test_las_letras_son_las_mismas_en_los_dos_lados():
    codigo = (FRONT / "letras.ts").read_text()
    assert [f for f in FAMILIAS if f'"{f}"' not in codigo] == []
