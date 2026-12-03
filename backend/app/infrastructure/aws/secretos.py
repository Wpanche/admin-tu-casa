"""Secretos de cada conjunto en AWS Secrets Manager (llaves de Wompi y cuenta de Factus)."""

import asyncio
import json
from typing import Any

import boto3
from botocore.exceptions import ClientError

from app.core.errores import ServicioNoDisponible


class AlmacenSecretosManager:
    """Cada secreto se crea con un nombre nuevo bajo ``prefijo``; nunca se sobrescribe.

    La referencia que se guarda en la base es el nombre completo del secreto. El rol de la
    API solo tiene permisos sobre los secretos que empiezan por ``prefijo``.
    """

    def __init__(self, region: str, prefijo: str, endpoint_url: str | None = None) -> None:
        self._cliente: Any = boto3.client(
            "secretsmanager", region_name=region, endpoint_url=endpoint_url
        )
        self._prefijo = prefijo.rstrip("/") + "/"

    async def guardar(self, nombre: str, valores: dict[str, str]) -> str:
        referencia = f"{self._prefijo}{nombre}"
        try:
            await asyncio.to_thread(
                self._cliente.create_secret,
                Name=referencia,
                SecretString=json.dumps(valores),
                Description="Credenciales de un proveedor de un conjunto (tuCasa)",
            )
        except ClientError as error:
            raise ServicioNoDisponible(
                "SECRETOS", "No se pudieron guardar las credenciales"
            ) from error
        return referencia

    async def leer(self, referencia: str) -> dict[str, str]:
        if not referencia.startswith(self._prefijo):
            raise ValueError("Referencia de secreto fuera del prefijo permitido")
        try:
            respuesta = await asyncio.to_thread(self._cliente.get_secret_value, SecretId=referencia)
        except ClientError as error:
            raise ServicioNoDisponible(
                "SECRETOS", "No se pudieron leer las credenciales"
            ) from error
        valores = json.loads(respuesta["SecretString"])
        return {str(k): str(v) for k, v in valores.items()}
