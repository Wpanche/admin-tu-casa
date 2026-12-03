"""Envío de correos con Amazon SES. Con adjuntos se envía el mensaje MIME completo."""

import asyncio
from collections.abc import Sequence
from email.message import EmailMessage
from typing import Any

import boto3
from botocore.exceptions import ClientError

from app.core.errores import ServicioNoDisponible
from app.domain.puertos import Adjunto


class EnviadorSes:
    def __init__(
        self, region: str, remitente: str, configuracion_eventos: str | None = None
    ) -> None:
        self._cliente: Any = boto3.client("sesv2", region_name=region)
        self._remitente = remitente
        # Configuration set de SES que publica entregas, rebotes y quejas en SNS.
        self._configuracion = configuracion_eventos

    def _contenido(
        self, destinatario: str, asunto: str, cuerpo: str, adjuntos: Sequence[Adjunto]
    ) -> dict[str, Any]:
        if not adjuntos:
            return {
                "Simple": {
                    "Subject": {"Data": asunto, "Charset": "UTF-8"},
                    "Body": {"Text": {"Data": cuerpo, "Charset": "UTF-8"}},
                }
            }
        mensaje = EmailMessage()
        mensaje["From"] = self._remitente
        mensaje["To"] = destinatario
        mensaje["Subject"] = asunto
        mensaje.set_content(cuerpo)
        for adjunto in adjuntos:
            principal, _, secundario = adjunto.tipo_contenido.partition("/")
            mensaje.add_attachment(
                adjunto.contenido,
                maintype=principal,
                subtype=secundario or "octet-stream",
                filename=adjunto.nombre,
            )
        return {"Raw": {"Data": mensaje.as_bytes()}}

    async def enviar(
        self, destinatario: str, asunto: str, cuerpo: str, adjuntos: Sequence[Adjunto] = ()
    ) -> str:
        parametros: dict[str, Any] = {
            "FromEmailAddress": self._remitente,
            "Destination": {"ToAddresses": [destinatario]},
            "Content": self._contenido(destinatario, asunto, cuerpo, adjuntos),
        }
        if self._configuracion:
            parametros["ConfigurationSetName"] = self._configuracion
        try:
            respuesta = await asyncio.to_thread(self._cliente.send_email, **parametros)
        except ClientError as error:
            raise ServicioNoDisponible("CORREO", "No se pudo enviar el correo") from error
        return str(respuesta["MessageId"])
