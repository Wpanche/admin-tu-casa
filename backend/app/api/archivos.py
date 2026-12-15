"""Lectura de archivos subidos con límite de tamaño."""

from fastapi import UploadFile

from app.application.archivos import tamano_legible
from app.core.errores import DatosInvalidos


async def leer_limitado(archivo: UploadFile, max_bytes: int) -> bytes:
    contenido = await archivo.read(max_bytes + 1)
    if len(contenido) > max_bytes:
        raise DatosInvalidos(
            "ARCHIVO_MUY_GRANDE", f"El archivo supera el máximo de {tamano_legible(max_bytes)}"
        )
    return contenido
