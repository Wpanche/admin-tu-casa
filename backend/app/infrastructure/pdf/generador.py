"""Generación de PDF con plantillas Jinja2 y WeasyPrint.

Las plantillas solo dan forma: todos los datos (conjunto, valores, fechas) llegan de la
base de datos a través de la capa de aplicación.
"""

from datetime import date, datetime, tzinfo
from decimal import Decimal, InvalidOperation
from functools import partial
from pathlib import Path

import segno
from jinja2 import Environment, FileSystemLoader, StrictUndefined, select_autoescape
from markupsafe import Markup
from weasyprint import HTML

from app.domain.texto_enriquecido import es_html, limpiar_html

_DIRECTORIO = Path(__file__).resolve().parent / "plantillas"


def _pesos(valor: object) -> str:
    if not isinstance(valor, int):
        return "—"
    signo = "-" if valor < 0 else ""
    return f"{signo}${abs(valor):,}".replace(",", ".")


def _fecha(valor: object, zona: tzinfo) -> str:
    if isinstance(valor, datetime):
        # La hora se muestra en la zona horaria de operación, venga como venga (el reloj del
        # sistema da UTC; la base, la hora de la sesión).
        local = valor.astimezone(zona) if valor.tzinfo is not None else valor
        return local.strftime("%d/%m/%Y %H:%M")
    if isinstance(valor, date):
        return valor.strftime("%d/%m/%Y")
    if isinstance(valor, str) and valor:
        try:
            return date.fromisoformat(valor[:10]).strftime("%d/%m/%Y")
        except ValueError:
            return valor
    return "—"


def _porcentaje(valor: object) -> str:
    if isinstance(valor, str):
        try:
            valor = Decimal(valor)
        except InvalidOperation:
            return "—"
    if isinstance(valor, (Decimal, int, float)):
        return f"{Decimal(str(valor)):.4f}".rstrip("0").rstrip(".").replace(".", ",") + " %"
    return "—"


def _enriquecido(valor: object) -> Markup:
    """Texto con formato del editor (se vuelve a limpiar al imprimirlo) o texto plano escapado,
    que conserva sus saltos de línea con la clase ``texto``."""
    if not isinstance(valor, str) or not valor.strip():
        return Markup("—")
    if es_html(valor):
        return Markup(f'<div class="enriquecido">{limpiar_html(valor)}</div>')  # noqa: S704
    return Markup('<div class="texto">{}</div>').format(valor)


def _qr(valor: object) -> str:
    return segno.make(str(valor), error="m").svg_data_uri(scale=4, border=1)


class GeneradorPdfWeasyprint:
    def __init__(self, zona: tzinfo, directorio: Path = _DIRECTORIO) -> None:
        self._entorno = Environment(
            loader=FileSystemLoader(directorio),
            autoescape=select_autoescape(["html"]),
            undefined=StrictUndefined,
        )
        self._entorno.filters["pesos"] = _pesos
        self._entorno.filters["fecha"] = partial(_fecha, zona=zona)
        self._entorno.filters["porcentaje"] = _porcentaje
        self._entorno.filters["qr"] = _qr
        self._entorno.filters["enriquecido"] = _enriquecido
        self._base = directorio.as_uri()

    def generar(self, plantilla: str, datos: dict[str, object]) -> bytes:
        html = self._entorno.get_template(plantilla).render(**datos)
        pdf = HTML(string=html, base_url=self._base).write_pdf()
        if not isinstance(pdf, bytes):
            raise RuntimeError("WeasyPrint no devolvió el PDF")
        return pdf
