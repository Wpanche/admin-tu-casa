"""Limpieza de metadatos de las fotos con Pillow.

La foto se decodifica y se vuelve a codificar desde los píxeles: así no sobrevive ningún
segmento EXIF (con la ubicación GPS, el modelo del teléfono o la fecha), XMP, IPTC, comentario
ni chunk de texto de PNG. Antes se aplica la orientación EXIF para que la foto no quede girada.
"""

import io
import warnings

from PIL import Image, ImageOps, UnidentifiedImageError

from app.core.errores import DatosInvalidos

_FORMATOS = {"image/jpeg": "JPEG", "image/png": "PNG"}
_CALIDAD_JPEG = 90
_MODOS_JPEG = {"RGB", "L", "CMYK"}


def _invalida() -> DatosInvalidos:
    return DatosInvalidos("IMAGEN_INVALIDA", "La foto no es una imagen JPG o PNG válida")


def _decodificar(contenido: bytes, formato: str) -> Image.Image:
    try:
        with warnings.catch_warnings():
            # Una imagen enorme (bomba de descompresión) se rechaza en lugar de solo avisar.
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(contenido)) as original:
                if original.format != formato:
                    raise _invalida()
                girada = ImageOps.exif_transpose(original)
                girada.load()
                return girada
    except DatosInvalidos:
        raise
    except (
        UnidentifiedImageError,
        OSError,
        ValueError,
        Image.DecompressionBombWarning,
        Image.DecompressionBombError,
    ) as error:
        raise _invalida() from error


class LimpiadorImagenesPillow:
    def sin_metadatos(self, contenido: bytes, tipo_contenido: str) -> bytes:
        formato = _FORMATOS.get(tipo_contenido)
        if formato is None:
            return contenido
        imagen = _decodificar(contenido, formato)
        # Una imagen nueva solo con los píxeles (y la paleta y la transparencia, si las hay):
        # no hereda info, EXIF, ICC ni textos de la original.
        limpia = Image.frombytes(imagen.mode, imagen.size, imagen.tobytes())
        if imagen.mode in {"P", "PA"}:
            limpia.putpalette(imagen.getpalette() or [])
        transparencia = imagen.info.get("transparency")
        salida = io.BytesIO()
        if formato == "JPEG":
            if limpia.mode not in _MODOS_JPEG:
                limpia = limpia.convert("RGB")
            limpia.save(salida, format="JPEG", quality=_CALIDAD_JPEG, optimize=True)
        elif transparencia is not None:
            limpia.save(salida, format="PNG", optimize=True, transparency=transparencia)
        else:
            limpia.save(salida, format="PNG", optimize=True)
        return salida.getvalue()
