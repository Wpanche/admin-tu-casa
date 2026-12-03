"""Lectura de archivos subidos con límite de tamaño."""

from fastapi import UploadFile

from app.core.errores import DatosInvalidos


async def leer_limitado(archivo: UploadFile, max_bytes: int) -> bytes:
    contenido = await archivo.read(max_bytes + 1)
    if len(contenido) > max_bytes:
        raise DatosInvalidos(
            "ARCHIVO_MUY_GRANDE", f"El archivo supera el máximo de {max_bytes // 1_000_000} MB"
        )
    return contenido
