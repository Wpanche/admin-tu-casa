"""La CSP del frontend deja al service worker traer lo que la página carga de otros orígenes.

Con el service worker activo, las fuentes y hojas de estilo externas las pide el worker con
``fetch()``, y esa petición se rige por ``connect-src`` y no por ``font-src`` ni ``style-src``.
Si falta el origen en ``connect-src``, los íconos de Material Symbols no cargan y en su lugar
aparece el nombre del ícono como texto.
"""

import re
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[3]
PLANTILLA = RAIZ / "infra" / "edge.yaml"


def _directivas() -> dict[str, set[str]]:
    plantilla = PLANTILLA.read_text(encoding="utf-8")
    politica = re.search(r'"(default-src [^"]+)"', plantilla)
    assert politica, "No se encontró la Content-Security-Policy en infra/edge.yaml"
    directivas: dict[str, set[str]] = {}
    for parte in politica.group(1).split(";"):
        nombre, *valores = parte.split()
        directivas[nombre] = set(valores)
    return directivas


def _origenes_externos(valores: set[str]) -> set[str]:
    return {v for v in valores if v.startswith("https://") and "${" not in v}


def test_la_pagina_carga_fuentes_externas() -> None:
    assert _origenes_externos(_directivas()["font-src"])


def test_connect_src_incluye_los_origenes_de_fuentes_y_estilos() -> None:
    directivas = _directivas()
    externos = _origenes_externos(directivas["font-src"] | directivas["style-src"])
    faltantes = externos - directivas["connect-src"]
    assert not faltantes, f"Agrega a connect-src de infra/edge.yaml: {sorted(faltantes)}"
