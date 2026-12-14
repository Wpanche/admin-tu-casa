"""Validación y almacenamiento de archivos subidos por los usuarios."""

import asyncio
import hashlib
import uuid
from dataclasses import dataclass
from functools import partial
from uuid import UUID

from app.core.errores import DatosInvalidos, NoEncontrado
from app.domain.entidades import Archivo, NuevoArchivo
from app.domain.puertos import AlmacenArchivos, LimpiadorImagenes, UnidadDeTrabajo


@dataclass(frozen=True, slots=True)
class TipoArchivo:
    tipo_contenido: str
    extension: str
    firma: bytes


PDF = TipoArchivo("application/pdf", "pdf", b"%PDF-")
JPEG = TipoArchivo("image/jpeg", "jpg", b"\xff\xd8\xff")
PNG = TipoArchivo("image/png", "png", b"\x89PNG\r\n\x1a\n")
# XML de factura electrónica (el lector ya lo validó y le quitó el BOM).
XML = TipoArchivo("application/xml", "xml", b"<")

SOLO_PDF = (PDF,)
PDF_O_IMAGEN = (PDF, JPEG, PNG)
SOLO_XML = (XML,)

# Segundos de validez de un enlace de descarga.
VIGENCIA_DESCARGA = 300


def _detectar(contenido: bytes, permitidos: tuple[TipoArchivo, ...]) -> TipoArchivo:
    """El tipo se decide por el contenido, no por la extensión ni por lo que diga el cliente."""
    for tipo in permitidos:
        if contenido.startswith(tipo.firma):
            return tipo
    nombres = ", ".join(t.extension.upper() for t in permitidos)
    raise DatosInvalidos("TIPO_ARCHIVO_NO_PERMITIDO", f"Solo se aceptan archivos {nombres}")


def _nombre_seguro(nombre: str, extension: str) -> str:
    base = nombre.replace("\\", "/").rsplit("/", 1)[-1].strip() or "archivo"
    base = "".join(c for c in base if c.isprintable())[:150]
    return base if base.lower().endswith(f".{extension}") else f"{base}.{extension}"


_UN_MB = 1_000_000
_UN_KB = 1_000


def tamano_legible(cantidad_bytes: int) -> str:
    """Tamaño para un mensaje: «10 MB», «1,5 MB» o «200 KB» (múltiplos de mil, como el límite)."""
    if cantidad_bytes >= _UN_MB:
        megas = round(cantidad_bytes / _UN_MB, 1)
        texto = f"{megas:g}".replace(".", ",")
        return f"{texto} MB"
    return f"{max(1, round(cantidad_bytes / _UN_KB))} KB"


async def guardar_archivo(
    uow: UnidadDeTrabajo,
    almacen: AlmacenArchivos,
    conjunto_id: UUID,
    usuario_id: UUID | None,
    carpeta: str,
    nombre: str,
    contenido: bytes,
    permitidos: tuple[TipoArchivo, ...],
    max_bytes: int,
    limpiador: LimpiadorImagenes | None = None,
    *,
    conservar_original: bool = False,
) -> Archivo:
    """Valida y guarda el archivo, y registra su fila en la transacción de ``uow``.

    Las fotos JPG y PNG se guardan sin metadatos (EXIF con la ubicación GPS, modelo del
    teléfono, textos) con ``limpiador``, que es obligatorio si se admiten imágenes. Solo los
    soportes contables y documentos de terceros (comprobantes de pago, soportes de egresos y
    del fondo, documentos radicados por proveedores) piden ``conservar_original``: su contenido
    y su hash deben ser los que se recibieron.

    El objeto se sube al almacenamiento antes de crear la fila; si la transacción (o el punto
    de guardado en curso) se revierte, el objeto se borra."""
    admite_imagenes = any(t in (JPEG, PNG) for t in permitidos)
    if admite_imagenes and limpiador is None and not conservar_original:
        raise ValueError("Falta el limpiador de imágenes para guardar fotos sin metadatos")
    if not contenido:
        raise DatosInvalidos("ARCHIVO_VACIO", "El archivo está vacío")
    if len(contenido) > max_bytes:
        raise DatosInvalidos(
            "ARCHIVO_MUY_GRANDE", f"El archivo supera el máximo de {tamano_legible(max_bytes)}"
        )
    tipo = _detectar(contenido, permitidos)
    if limpiador is not None and not conservar_original and tipo in (JPEG, PNG):
        # Decodificar y re-codificar la foto ocupa la CPU: se hace fuera del bucle de eventos.
        contenido = await asyncio.to_thread(limpiador.sin_metadatos, contenido, tipo.tipo_contenido)
    llave = f"conjuntos/{conjunto_id}/{carpeta}/{uuid.uuid4()}.{tipo.extension}"
    await almacen.guardar(llave, contenido, tipo.tipo_contenido)
    # Si la transacción no se confirma, la fila no existe y el objeto quedaría huérfano.
    uow.al_revertir(partial(almacen.eliminar, llave))
    return await uow.archivos.crear(
        NuevoArchivo(
            conjunto_id=conjunto_id,
            llave=llave,
            nombre=_nombre_seguro(nombre, tipo.extension),
            tipo_contenido=tipo.tipo_contenido,
            tamano_bytes=len(contenido),
            hash_sha256=hashlib.sha256(contenido).hexdigest(),
            subido_por_id=usuario_id,
        )
    )


async def url_de(almacen: AlmacenArchivos, archivo: Archivo | None) -> str:
    if archivo is None:
        raise NoEncontrado("ARCHIVO_NO_ENCONTRADO", "El archivo no existe")
    return await almacen.url_descarga(archivo.llave, archivo.nombre, VIGENCIA_DESCARGA)
