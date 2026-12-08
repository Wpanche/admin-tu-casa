"""El ícono de la pestaña del navegador es el de tuCasa y no el logo que trae Angular."""

from pathlib import Path

from PIL import Image, ImageChops, ImageStat

RAIZ = Path(__file__).resolve().parents[3]
PUBLICO = RAIZ / "frontend" / "public"


def _a_48(ruta: Path) -> Image.Image:
    return Image.open(ruta).convert("RGB").resize((48, 48), Image.Resampling.LANCZOS)


def test_el_favicon_es_el_icono_de_la_app() -> None:
    favicon = Image.open(PUBLICO / "favicon.ico")
    favicon.size = (48, 48)
    diferencia = ImageChops.difference(
        favicon.convert("RGB"), _a_48(PUBLICO / "icons" / "icono-512.png")
    )
    promedio = sum(ImageStat.Stat(diferencia).mean) / 3
    assert promedio < 12, (
        f"favicon.ico no coincide con icons/icono-512.png (diferencia {promedio:.1f})"
    )
