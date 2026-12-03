"""Envío de correos con Amazon SES."""

import asyncio
from typing import Any

import boto3
from botocore.exceptions import ClientError

from app.core.errores import ServicioNoDisponible


class EnviadorSes:
    def __init__(self, region: str, remitente: str) -> None:
        self._cliente: Any = boto3.client("sesv2", region_name=region)
        self._remitente = remitente

    async def enviar(self, destinatario: str, asunto: str, cuerpo: str) -> str:
        try:
            respuesta = await asyncio.to_thread(
                self._cliente.send_email,
                FromEmailAddress=self._remitente,
                Destination={"ToAddresses": [destinatario]},
                Content={
                    "Simple": {
                        "Subject": {"Data": asunto, "Charset": "UTF-8"},
                        "Body": {"Text": {"Data": cuerpo, "Charset": "UTF-8"}},
                    }
                },
            )
        except ClientError as error:
            raise ServicioNoDisponible("CORREO", "No se pudo enviar el correo") from error
        return str(respuesta["MessageId"])
