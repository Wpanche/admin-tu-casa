"""Almacenamiento de archivos en Amazon S3 (o un servicio compatible, como MinIO en local)."""

import asyncio
from typing import Any
from urllib.parse import quote

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

from app.core.errores import ServicioNoDisponible


def _cliente(region: str, endpoint_url: str | None) -> Any:
    return boto3.client(
        "s3",
        region_name=region,
        endpoint_url=endpoint_url,
        config=Config(signature_version="s3v4", s3={"addressing_style": "path"})
        if endpoint_url
        else Config(signature_version="s3v4"),
    )


class AlmacenS3:
    """En AWS basta la región. En local, ``endpoint_url`` es la dirección del emulador dentro de
    la red de los contenedores y ``endpoint_publico_url`` la que abre el navegador: la URL
    firmada de descarga lleva el host en la firma, así que se firma con el cliente público."""

    def __init__(
        self,
        region: str,
        bucket: str,
        endpoint_url: str | None = None,
        endpoint_publico_url: str | None = None,
    ) -> None:
        self._cliente: Any = _cliente(region, endpoint_url)
        self._firmador: Any = (
            _cliente(region, endpoint_publico_url) if endpoint_publico_url else self._cliente
        )
        self._bucket = bucket

    async def guardar(self, llave: str, contenido: bytes, tipo_contenido: str) -> None:
        try:
            await asyncio.to_thread(
                self._cliente.put_object,
                Bucket=self._bucket,
                Key=llave,
                Body=contenido,
                ContentType=tipo_contenido,
                ServerSideEncryption="AES256",
            )
        except ClientError as error:
            raise ServicioNoDisponible("ALMACENAMIENTO", "No se pudo guardar el archivo") from error

    async def leer(self, llave: str) -> bytes:
        try:
            respuesta = await asyncio.to_thread(
                self._cliente.get_object, Bucket=self._bucket, Key=llave
            )
            contenido: bytes = await asyncio.to_thread(respuesta["Body"].read)
        except ClientError as error:
            raise ServicioNoDisponible("ALMACENAMIENTO", "No se pudo leer el archivo") from error
        return contenido

    async def eliminar(self, llave: str) -> None:
        # S3 responde con éxito aunque el objeto ya no exista: borrar es idempotente.
        try:
            await asyncio.to_thread(self._cliente.delete_object, Bucket=self._bucket, Key=llave)
        except ClientError as error:
            raise ServicioNoDisponible("ALMACENAMIENTO", "No se pudo borrar el archivo") from error

    async def url_descarga(self, llave: str, nombre: str, segundos: int) -> str:
        disposicion = f"attachment; filename*=UTF-8''{quote(nombre)}"
        url: str = await asyncio.to_thread(
            self._firmador.generate_presigned_url,
            "get_object",
            Params={
                "Bucket": self._bucket,
                "Key": llave,
                "ResponseContentDisposition": disposicion,
            },
            ExpiresIn=segundos,
        )
        return url
