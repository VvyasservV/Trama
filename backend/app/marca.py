"""El aspecto que cada negocio le da a su página de pago.

Todo son opciones de una lista cerrada, colores #RRGGBB y números con tope: nada de lo que escribe el negocio
llega a la página como CSS o HTML. Si no ha personalizado nada, la página se ve como siempre.
"""
from __future__ import annotations

import logging
import re
from collections.abc import Iterator
from datetime import timedelta
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from .db import Imagen, MarcaNegocio, ahora
from .errores import TramaError
from .textos import limpiar_texto

log = logging.getLogger("trama")
RUTA_IMAGEN = "/api/imagenes/"
MAX_IMAGENES = 12
FIRMAS = {"image/png": (b"\x89PNG\r\n\x1a\n",), "image/jpeg": (b"\xff\xd8\xff",), "image/webp": (b"RIFF",)}

# Las de adorno solo sirven para títulos
SOLO_TITULOS = ("Fraunces", "Instrument Serif", "Bricolage Grotesque", "Playfair Display", "Abril Fatface", "Cinzel",
                "Bebas Neue", "Righteous", "Pacifico", "Caveat", "Permanent Marker")
PARA_LEER = ("Figtree", "Work Sans", "Nunito", "Lora", "IBM Plex Mono")
FAMILIAS = SOLO_TITULOS + PARA_LEER


def _color(v: str) -> str:
    if not re.fullmatch(r"#[0-9A-Fa-f]{6}", v):
        raise ValueError("Usa un color en formato #RRGGBB")
    return v.upper()


def _imagen(v: str) -> str:
    if not re.fullmatch(RUTA_IMAGEN + r"[0-9a-f]{32}", v):
        raise ValueError("Usa una imagen subida aquí")
    return v


Color = Annotated[str, AfterValidator(_color)]
UrlImagen = Annotated[str, AfterValidator(_imagen)]
Texto = Annotated[str, AfterValidator(limpiar_texto)]


class Parte(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Colores(Parte):
    fondo: Color = "#F8F4EE"
    superficie: Color = "#FFFDFA"
    tinta: Color = "#1F1915"
    acento: Color = "#9A3412"
    sobre_acento: Color = "#FFFDFA"
    titulos: Color | None = "#3B2A20"  # vacío: el de la tinta
    secundario: Color | None = None  # vacío: el acento


class Letra(Parte):
    titulos: Literal[FAMILIAS] = "Fraunces"  # type: ignore[valid-type]
    texto: Literal[PARA_LEER] = "Figtree"  # type: ignore[valid-type]
    tamano_titulos: int = Field(100, ge=70, le=140)
    espacio_titulos: int = Field(-2, ge=-5, le=20)  # centésimas de em
    tamano_texto: int = Field(100, ge=90, le=125)
    mayusculas: bool = False


class Fondo(Parte):
    imagen_url: UrlImagen | None = None
    velo: int = Field(80, ge=0, le=100)  # color de fondo encima de la foto, para que se lea
    desenfoque: int = Field(0, ge=0, le=24)
    degradado: Literal["ninguno", "diagonal", "radial", "amanecer"] = "ninguno"
    patron: Literal["ninguno", "puntos", "lineas", "cuadricula", "papel", "mantel", "azulejo", "ondas", "zigzag",
                    "rombos", "ladrillos", "rayas", "confeti", "tejido"] = "ninguno"
    patron_color: Literal["tinta", "acento", "secundario"] = "tinta"
    patron_fuerza: int = Field(50, ge=10, le=100)
    patron_tamano: int = Field(100, ge=50, le=300)


class MarcaAgua(Parte):
    """Va detrás del contenido y tenue: identifica al negocio sin estorbar para leer ni para escanear."""
    tipo: Literal["ninguna", "logo", "texto", "imagen"] = "ninguna"
    imagen_url: UrlImagen | None = None
    texto: Texto = Field("", max_length=40)
    acomodo: Literal["mosaico", "centro", "esquina"] = "mosaico"
    opacidad: int = Field(8, ge=2, le=25)
    tamano: int = Field(110, ge=40, le=320)
    giro: int = Field(-18, ge=-90, le=90)


class Estilo(Parte):
    """Detalles que solo cambian cómo se ve. Cada uno se vuelve una clase «e-clave-valor»
    (frontend/src/marca/esencia.css). El primer valor es el aspecto de siempre."""
    encabezado: Literal["sencillo", "banda", "marco", "tarjeta"] = "sencillo"
    alineado: Literal["izquierda", "centro"] = "izquierda"
    logo_forma: Literal["libre", "circulo", "cuadro", "placa"] = "libre"
    logo_tamano: Literal["medio", "chico", "grande", "enorme"] = "medio"
    foto_forma: Literal["ancha", "redondeada", "arco", "hoja", "ovalo", "boleto", "ola"] = "ancha"
    foto_marco: Literal["ninguno", "linea", "doble", "polaroid", "desfasado"] = "ninguno"
    foto_filtro: Literal["ninguno", "calido", "vivo", "suave", "sepia", "blanco_negro"] = "ninguno"
    foto_gesto: Literal["ninguno", "acercar", "respirar"] = "ninguno"
    titulo_adorno: Literal["ninguno", "linea", "onda", "puntos", "rombos", "marcador", "cinta"] = "ninguno"
    tarjeta: Literal["solida", "cristal", "contorno", "relieve", "nota", "boleto", "sin_fondo"] = "solida"
    sombra: Literal["suave", "ninguna", "marcada"] = "suave"
    espacio: Literal["normal", "apretado", "amplio"] = "normal"
    boton_forma: Literal["auto", "pildora", "recto", "cortado", "hoja"] = "auto"
    boton_estilo: Literal["hundible", "plano", "relieve", "degradado", "brillante"] = "hundible"
    campo: Literal["caja", "linea", "relleno"] = "caja"
    paso_forma: Literal["circulo", "cuadro", "rombo", "hexagono", "gota"] = "circulo"
    paso_linea: Literal["solida", "punteada", "ninguna"] = "solida"
    barra: Literal["normal", "delgada", "gruesa", "rayas", "pasos"] = "normal"
    qr_marco: Literal["esquinas", "linea", "doble", "sello", "ninguno"] = "esquinas"
    bienvenida: Literal["ninguna", "logo", "cortina", "circulo", "persiana"] = "ninguna"
    carga: Literal["texto", "circulo", "puntos", "barra", "logo", "telar"] = "texto"
    silueta: Literal["brillo", "latido", "ola"] = "brillo"


class Animaciones(Parte):
    entrada: Literal["suave", "ninguna", "deslizar", "crecer", "rebote", "enfocar", "abrir"] = "suave"
    boton: Literal["ninguna", "pulso", "flotar", "brillo"] = "ninguna"
    fondo: Literal["ninguna", "degradado_vivo", "burbujas", "destellos", "petalos", "emoji"] = "ninguna"
    festejo: Literal["ninguna", "confeti", "chispas", "globos", "emoji", "logo"] = "ninguna"
    velocidad: Literal["normal", "lenta", "rapida"] = "normal"
    emoji_fondo: Texto = Field("✨", max_length=8)
    emoji_festejo: Texto = Field("🎉", max_length=8)


class Textos(Parte):
    saludo: Texto = Field("", max_length=80)
    gracias: Texto = Field("¡Gracias por tu compra!", max_length=80)
    pie: Texto = Field("", max_length=160)


class Marca(Parte):
    colores: Colores = Colores()
    radio: Literal["redondo", "recto", "suave", "pildora"] = "redondo"
    logo_url: UrlImagen | None = None
    foto_url: UrlImagen | None = None
    letra: Letra = Letra()
    estilo: Estilo = Estilo()
    fondo: Fondo = Fondo()
    marca_agua: MarcaAgua = MarcaAgua()
    animaciones: Animaciones = Animaciones()
    textos: Textos = Textos()
    mostrar_historial: bool = True

    def publica(self) -> dict:
        return self.model_dump(mode="json")

    def imagenes(self) -> Iterator[str]:
        """Identificadores de las imágenes que usa."""
        for url in (self.logo_url, self.foto_url, self.fondo.imagen_url, self.marca_agua.imagen_url):
            if url:
                yield url.removeprefix(RUTA_IMAGEN)


def _dueno(negocio_id: int | None) -> int:
    return negocio_id or 0  # el negocio principal no tiene fila en `negocios`


def marca_de(db: Session, negocio_id: int | None) -> dict | None:
    """None si el negocio no ha personalizado nada, o si lo guardado ya no es válido: cobrar va primero."""
    fila = db.get(MarcaNegocio, _dueno(negocio_id))
    if fila is None:
        return None
    try:
        return Marca.model_validate(fila.datos).publica()
    except ValidationError:
        log.error("La marca guardada del negocio %s ya no es válida", fila.dueno)
        return None


def guardar_marca(db: Session, negocio_id: int | None, marca: Marca) -> dict:
    """Guarda la marca y borra las imágenes que dejó de usar. Las de la última hora pueden estar en un
    formulario abierto, así que se respetan."""
    dueno, usadas = _dueno(negocio_id), set(marca.imagenes())
    suyas = set(db.scalars(select(Imagen.id).where(Imagen.dueno == dueno)))
    if not usadas <= suyas:
        raise TramaError("Una de las imágenes ya no está. Vuelve a subirla.")
    datos = marca.publica()
    db.merge(MarcaNegocio(dueno=dueno, datos=datos))
    db.execute(delete(Imagen).where(Imagen.dueno == dueno, Imagen.id.not_in(usadas),
                                    Imagen.creado < ahora() - timedelta(hours=1)))
    return datos


def quitar_marca(db: Session, negocio_id: int | None) -> None:
    db.execute(delete(MarcaNegocio).where(MarcaNegocio.dueno == _dueno(negocio_id)))


def guardar_imagen(db: Session, negocio_id: int | None, tipo: str, datos: bytes) -> str:
    """Regresa la dirección de la imagen. SVG no se acepta: puede traer programas adentro."""
    if not datos.startswith(FIRMAS.get(tipo, ())) or (tipo == "image/webp" and datos[8:12] != b"WEBP"):
        raise TramaError("Sube una imagen PNG, JPG o WebP")
    dueno = _dueno(negocio_id)
    if db.scalar(select(func.count()).select_from(Imagen).where(Imagen.dueno == dueno)) >= MAX_IMAGENES:
        raise TramaError("Ya subiste muchas imágenes. Guarda tu diseño y vuelve a intentar en una hora.")
    imagen = Imagen(dueno=dueno, tipo=tipo, datos=datos)
    db.add(imagen)
    db.flush()
    return RUTA_IMAGEN + imagen.id
