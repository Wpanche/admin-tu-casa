"""Las fotos que se publican se re-codifican sin metadatos: ni EXIF (con la ubicación GPS) en
JPEG ni chunks eXIf o de texto en PNG."""

import io

import pytest
from PIL import Image, PngImagePlugin

from app.core.errores import DatosInvalidos
from app.infrastructure.imagenes import LimpiadorImagenesPillow

_GPS_IFD = 0x8825


def _jpeg_con_gps() -> bytes:
    exif = Image.Exif()
    exif[0x010F] = "Fabricante de prueba"
    exif.get_ifd(_GPS_IFD).update({1: "N", 2: (4.0, 36.0, 0.0)})
    salida = io.BytesIO()
    Image.new("RGB", (12, 6), (1, 2, 3)).save(
        salida, format="JPEG", exif=exif.tobytes(), comment=b"comentario privado"
    )
    return salida.getvalue()


def _png_con_texto() -> bytes:
    info = PngImagePlugin.PngInfo()
    info.add_text("Location", "4.6097,-74.0817")
    info.add_itxt("Autor", "Nombre privado")
    exif = Image.Exif()
    exif[0x010F] = "Fabricante de prueba"
    salida = io.BytesIO()
    Image.new("RGBA", (5, 5), (0, 0, 0, 0)).save(
        salida, format="PNG", pnginfo=info, exif=exif.tobytes()
    )
    return salida.getvalue()


def test_jpeg_sin_exif_ni_comentarios() -> None:
    original = _jpeg_con_gps()
    assert b"Exif" in original
    limpio = LimpiadorImagenesPillow().sin_metadatos(original, "image/jpeg")
    assert limpio.startswith(b"\xff\xd8\xff")
    for prohibido in (b"Exif", b"Fabricante de prueba", b"comentario privado"):
        assert prohibido not in limpio
    imagen = Image.open(io.BytesIO(limpio))
    assert imagen.format == "JPEG"
    assert imagen.size == (12, 6)
    assert len(imagen.getexif()) == 0


def test_png_sin_chunks_de_texto_ni_exif() -> None:
    original = _png_con_texto()
    assert b"tEXt" in original and b"eXIf" in original
    limpio = LimpiadorImagenesPillow().sin_metadatos(original, "image/png")
    for prohibido in (b"tEXt", b"iTXt", b"zTXt", b"eXIf", b"Nombre privado", b"4.6097"):
        assert prohibido not in limpio
    imagen = Image.open(io.BytesIO(limpio))
    assert (imagen.format, imagen.mode, imagen.size) == ("PNG", "RGBA", (5, 5))


def test_rechaza_lo_que_no_es_una_imagen() -> None:
    falso = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
    with pytest.raises(DatosInvalidos) as error:
        LimpiadorImagenesPillow().sin_metadatos(falso, "image/png")
    assert error.value.codigo == "IMAGEN_INVALIDA"


def test_otros_tipos_no_se_tocan() -> None:
    assert LimpiadorImagenesPillow().sin_metadatos(b"%PDF-1.7", "application/pdf") == b"%PDF-1.7"
