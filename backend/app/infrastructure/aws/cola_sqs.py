"""Colas SQS: trabajos de documentos (publicar y consumir) y eventos de entrega de SES."""

import asyncio
import json
from dataclasses import dataclass
from typing import Any
from uuid import UUID

import boto3

from app.domain.cartera import TrabajoDocumento
from app.domain.enums import TipoDocumentoGenerado


@dataclass(frozen=True, slots=True)
class MensajeCola:
    recibo: str
    cuerpo: str


class ColaSqs:
    def __init__(self, region: str, url: str, endpoint_url: str | None = None) -> None:
        self._cliente: Any = boto3.client("sqs", region_name=region, endpoint_url=endpoint_url)
        self._url = url

    async def enviar(self, cuerpo: str) -> None:
        await asyncio.to_thread(self._cliente.send_message, QueueUrl=self._url, MessageBody=cuerpo)

    async def recibir(self, espera_segundos: int, maximo: int = 10) -> list[MensajeCola]:
        respuesta = await asyncio.to_thread(
            self._cliente.receive_message,
            QueueUrl=self._url,
            MaxNumberOfMessages=maximo,
            WaitTimeSeconds=espera_segundos,
        )
        return [
            MensajeCola(recibo=m["ReceiptHandle"], cuerpo=m["Body"])
            for m in respuesta.get("Messages", [])
        ]

    async def borrar(self, recibo: str) -> None:
        await asyncio.to_thread(
            self._cliente.delete_message, QueueUrl=self._url, ReceiptHandle=recibo
        )


def trabajo_a_json(trabajo: TrabajoDocumento) -> str:
    return json.dumps(
        {
            "id": str(trabajo.id),
            "conjuntoId": str(trabajo.conjunto_id),
            "tipo": trabajo.tipo.value,
            "entidadId": str(trabajo.entidad_id),
            "enviarCorreo": trabajo.enviar_correo,
        }
    )


def trabajo_de_json(cuerpo: str) -> TrabajoDocumento:
    datos = json.loads(cuerpo)
    return TrabajoDocumento(
        id=UUID(datos["id"]),
        conjunto_id=UUID(datos["conjuntoId"]),
        tipo=TipoDocumentoGenerado(datos["tipo"]),
        entidad_id=UUID(datos["entidadId"]),
        enviar_correo=bool(datos["enviarCorreo"]),
    )


class ColaTrabajosSqs:
    """Implementa ``ColaTrabajos`` sobre una cola SQS."""

    def __init__(self, cola: ColaSqs) -> None:
        self._cola = cola

    async def publicar(self, trabajo: TrabajoDocumento) -> None:
        await self._cola.enviar(trabajo_a_json(trabajo))
