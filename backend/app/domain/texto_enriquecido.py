"""Texto con formato (PQRS, comunicados, convivencia, hallazgos).

El editor del frontend envía HTML. Aquí se limpia con una lista blanca (nh3/ammonia) antes de
guardarlo: solo párrafos, saltos de línea, negrita, cursiva, subrayado, tachado, listas, citas,
subtítulos y enlaces http(s)/mailto. Lo guardado siempre empieza con una etiqueta de bloque, y eso
distingue un texto con formato de uno plano anterior (que se sigue mostrando como texto).

Los límites de largo cuentan el texto visible, no las etiquetas: dar formato no gasta caracteres.
"""

import html
import re

import nh3

from app.core.errores import DatosInvalidos

ETIQUETAS = frozenset(
    {"p", "br", "strong", "em", "u", "s", "ul", "ol", "li", "blockquote", "h3", "h4", "a"}
)
_ATRIBUTOS = {"a": {"href"}}
_ESQUEMAS = frozenset({"http", "https", "mailto"})
_BLOQUES = ("<p", "<ul", "<ol", "<blockquote", "<h3", "<h4")
# El HTML guardado puede ser varias veces más largo que su texto visible, pero no sin límite.
_FACTOR_HTML = 4


def es_html(texto: str) -> bool:
    """Si el texto viene del editor (HTML limpio) y no es un texto plano anterior."""
    return texto.lstrip().startswith(_BLOQUES)


def limpiar_html(texto: str) -> str:
    """HTML seguro con solo las etiquetas permitidas. Un texto plano pasa a párrafos."""
    if not es_html(texto):
        return desde_texto_plano(texto)
    limpio = nh3.clean(
        texto,
        tags=set(ETIQUETAS),
        attributes={k: set(v) for k, v in _ATRIBUTOS.items()},
        url_schemes=set(_ESQUEMAS),
        link_rel="noopener noreferrer nofollow",
        strip_comments=True,
    )
    # Párrafos vacíos que deja el editor al final o entre bloques.
    limpio = re.sub(r"(<p>(\s|<br\s*/?>)*</p>\s*)+$", "", limpio.strip())
    return limpio if es_html(limpio) or not limpio else f"<p>{limpio}</p>"


def desde_texto_plano(texto: str) -> str:
    """Texto plano a HTML: un párrafo por bloque separado por líneas en blanco."""
    parrafos = [p.strip() for p in re.split(r"\n\s*\n", texto.strip()) if p.strip()]
    return "".join(f"<p>{html.escape(p).replace(chr(10), '<br>')}</p>" for p in parrafos)


_FIN_DE_BLOQUE = re.compile(r"</(p|li|h3|h4|blockquote)>|<br\s*/?>", re.IGNORECASE)
_ITEM = re.compile(r"<li[^>]*>", re.IGNORECASE)
_ETIQUETA = re.compile(r"<[^>]+>")


def a_texto(texto: str) -> str:
    """Texto plano (notificaciones, correos, largo visible). Un texto sin formato queda igual."""
    if not es_html(texto):
        return texto.strip()
    plano = _ITEM.sub("• ", texto)
    plano = _FIN_DE_BLOQUE.sub("\n", plano)
    plano = html.unescape(_ETIQUETA.sub("", plano))
    lineas = [" ".join(linea.split()) for linea in plano.split("\n")]
    return "\n".join(linea for linea in lineas if linea).strip()


def texto_enriquecido(valor: str, codigo: str, nombre: str, maximo: int) -> str:
    """Limpia el HTML del editor y valida su largo visible (de 1 a ``maximo`` caracteres)."""
    limpio = limpiar_html(valor)
    visible = len(a_texto(limpio))
    if visible == 0 or visible > maximo or len(limpio) > maximo * _FACTOR_HTML:
        raise DatosInvalidos(codigo, f"{nombre} debe tener de 1 a {maximo} caracteres")
    return limpio
