"""Almacenamiento de archivos en Amazon S3 (o un servicio compatible, como MinIO en local)."""

import asyncio
from typing import Any
from urllib.parse import quote

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

from app.core.errores import ServicioNoDisponible


class AlmacenS3:
    def __init__(self, region: str, bucket: str, endpoint_url: str | None = None) -> None:
        self._cliente: Any = boto3.client(
            "s3",
            region_name=region,
            endpoint_url=endpoint_url,
            config=Config(signature_version="s3v4"),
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

    async def url_descarga(self, llave: str, nombre: str, segundos: int) -> str:
        disposicion = f"attachment; filename*=UTF-8''{quote(nombre)}"
        url: str = await asyncio.to_thread(
            self._cliente.generate_presigned_url,
            "get_object",
            Params={
                "Bucket": self._bucket,
                "Key": llave,
                "ResponseContentDisposition": disposicion,
            },
            ExpiresIn=segundos,
        )
        return url
