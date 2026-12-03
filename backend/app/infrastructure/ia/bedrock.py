"""Modelos Claude en Amazon Bedrock con el SDK oficial de Anthropic (cliente Mantle).

Los datos no salen de la cuenta y región de AWS. Las credenciales son las del rol de la tarea
(IAM/SigV4): no hay llaves en el código ni en la configuración. El SDK reintenta los errores
transitorios (conexión, 429, 5xx) con espera exponencial.
"""

import base64
from collections.abc import Mapping, Sequence
from decimal import Decimal
from typing import Literal, cast

import anthropic
from anthropic.types import (
    Base64ImageSourceParam,
    ContentBlockParam,
    DocumentBlockParam,
    ImageBlockParam,
    TextBlockParam,
)

from app.domain.fraude import TIPO_PDF
from app.domain.puertos_fraude import DocumentoIA, ErrorIA, RespuestaIA

_TipoImagen = Literal["image/jpeg", "image/png", "image/gif", "image/webp"]
_TIPOS_IMAGEN: frozenset[str] = frozenset({"image/jpeg", "image/png", "image/gif", "image/webp"})
_FINES_COMPLETOS = frozenset({"end_turn", "stop_sequence"})


def _bloque(documento: DocumentoIA) -> ContentBlockParam:
    datos = base64.standard_b64encode(documento.contenido).decode("ascii")
    if documento.tipo_contenido == TIPO_PDF:
        return DocumentBlockParam(
            type="document",
            title=documento.nombre,
            source={"type": "base64", "media_type": "application/pdf", "data": datos},
        )
    if documento.tipo_contenido in _TIPOS_IMAGEN:
        return ImageBlockParam(
            type="image",
            source=Base64ImageSourceParam(
                type="base64",
                media_type=cast("_TipoImagen", documento.tipo_contenido),
                data=datos,
            ),
        )
    raise ValueError(f"Tipo de documento no soportado: {documento.tipo_contenido}")


class AnalizadorBedrock:
    def __init__(
        self,
        *,
        region: str,
        modelo: str,
        precio_entrada_usd_millon: Decimal,
        precio_salida_usd_millon: Decimal,
        max_tokens: int,
        max_reintentos: int,
        timeout_segundos: float,
    ) -> None:
        self._modelo = modelo
        self._precio_entrada = precio_entrada_usd_millon
        self._precio_salida = precio_salida_usd_millon
        self._max_tokens = max_tokens
        self._cliente = anthropic.AsyncAnthropicBedrockMantle(
            aws_region=region, max_retries=max_reintentos, timeout=timeout_segundos
        )

    @property
    def modelo(self) -> str:
        return self._modelo

    @property
    def precio_entrada_usd_millon(self) -> Decimal:
        return self._precio_entrada

    @property
    def precio_salida_usd_millon(self) -> Decimal:
        return self._precio_salida

    async def analizar(
        self,
        instrucciones: str,
        contexto: str,
        documentos: Sequence[DocumentoIA],
        esquema: Mapping[str, object],
    ) -> RespuestaIA:
        contenido: list[ContentBlockParam] = [_bloque(d) for d in documentos]
        contenido.append(TextBlockParam(type="text", text=contexto))
        try:
            respuesta = await self._cliente.messages.create(
                model=self._modelo,
                max_tokens=self._max_tokens,
                system=instrucciones,
                messages=[{"role": "user", "content": contenido}],
                output_config={"format": {"type": "json_schema", "schema": dict(esquema)}},
            )
        except anthropic.APIError as error:
            raise ErrorIA(f"El modelo no respondió: {type(error).__name__}") from error
        uso = respuesta.usage
        tokens_entrada = (
            uso.input_tokens
            + (uso.cache_creation_input_tokens or 0)
            + (uso.cache_read_input_tokens or 0)
        )
        motivo = respuesta.stop_reason
        texto = next((b.text for b in respuesta.content if b.type == "text"), None)
        return RespuestaIA(
            texto=texto if motivo in _FINES_COMPLETOS else None,
            tokens_entrada=tokens_entrada,
            tokens_salida=uso.output_tokens,
            motivo_fin=motivo,
        )


__all__ = ["AnalizadorBedrock"]
