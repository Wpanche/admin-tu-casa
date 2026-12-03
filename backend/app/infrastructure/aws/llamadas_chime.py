"""Salas de audio para las llamadas de portería con Amazon Chime SDK Meetings.

La sala solo transporta audio en tiempo real; no se graba nada.
"""

import asyncio
from typing import Any

import boto3
from botocore.exceptions import ClientError

from app.core.errores import ServicioNoDisponible
from app.domain.puertos import Sala


class ProveedorLlamadasChime:
    def __init__(self, region: str) -> None:
        self._cliente: Any = boto3.client("chime-sdk-meetings", region_name=region)
        self._region = region

    async def crear_sala(self, referencia: str) -> Sala:
        try:
            respuesta = await asyncio.to_thread(
                self._cliente.create_meeting,
                ClientRequestToken=referencia,
                MediaRegion=self._region,
                ExternalMeetingId=referencia[:64],
                MeetingFeatures={"Audio": {"EchoReduction": "AVAILABLE"}},
            )
        except ClientError as error:
            raise ServicioNoDisponible("LLAMADAS", "No se pudo iniciar la llamada") from error
        reunion: dict[str, object] = respuesta["Meeting"]
        return Sala(id=str(reunion["MeetingId"]), datos=reunion)

    async def agregar_participante(self, sala_id: str, referencia: str) -> dict[str, object]:
        try:
            respuesta = await asyncio.to_thread(
                self._cliente.create_attendee, MeetingId=sala_id, ExternalUserId=referencia[:64]
            )
        except ClientError as error:
            raise ServicioNoDisponible("LLAMADAS", "No se pudo unir a la llamada") from error
        participante: dict[str, object] = respuesta["Attendee"]
        return participante

    async def cerrar_sala(self, sala_id: str) -> None:
        try:
            await asyncio.to_thread(self._cliente.delete_meeting, MeetingId=sala_id)
        except ClientError as error:
            codigo = error.response.get("Error", {}).get("Code")
            if codigo not in {"NotFoundException", "NotFound"}:
                raise ServicioNoDisponible("LLAMADAS", "No se pudo cerrar la llamada") from error
