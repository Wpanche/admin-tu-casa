"""Contrato estándar de tuCasa con las apps de domicilios (README, 6.27).

Cada petición, en las dos direcciones, va firmada:

    X-TuCasa-Marca: <segundos Unix>
    X-TuCasa-Firma: sha256=<hex de HMAC-SHA256(secreto, "<marca>.<cuerpo crudo>")>

Se rechaza una marca con más de 5 minutos de diferencia con el reloj del servidor, en el pasado
o en el futuro. Los eventos son JSON:

    {"eventoId": "...", "tipo": "pedido.en_camino", "datos": {...}}

``pedido.en_camino`` trae ``identificadorEntrega``, ``referenciaPedido``, ``comercio`` (opcional),
``domiciliario`` (``nombre`` y ``documento``), ``placa`` (opcional) y ``llegadaEstimada`` (ISO 8601
con zona). ``pedido.cancelado`` trae ``identificadorEntrega`` y ``referenciaPedido``.
"""

import hashlib
import hmac
import json
import re
import time
from collections.abc import Mapping
from datetime import datetime
from typing import Any

import httpx

from app.core.errores import DatosInvalidos, NoAutenticado
from app.domain.domicilios import (
    Domiciliario,
    EventoEntrante,
    PedidoCancelado,
    PedidoEnCamino,
    ResultadoEnvio,
)
from app.domain.enums import TipoEventoDomicilios

ENCABEZADO_FIRMA = "X-TuCasa-Firma"
ENCABEZADO_MARCA = "X-TuCasa-Marca"
TOLERANCIA_SEGUNDOS = 300
_PREFIJO_FIRMA = "sha256="
_HTTP_ERROR = 400
_TEXTO_CORTO = 100
_PLACA = re.compile(r"^[A-Z0-9]{3,8}$")
_ENTRANTES = (TipoEventoDomicilios.EN_CAMINO, TipoEventoDomicilios.CANCELADO)


def firmar(secreto: str, marca: int, cuerpo: bytes) -> str:
    mensaje = f"{marca}.".encode() + cuerpo
    digesto = hmac.new(secreto.encode(), mensaje, hashlib.sha256).hexdigest()
    return f"{_PREFIJO_FIRMA}{digesto}"


def _invalido(detalle: str) -> DatosInvalidos:
    return DatosInvalidos("EVENTO_INVALIDO", f"El evento no es válido: {detalle}")


def _opcional(datos: Mapping[str, Any], campo: str) -> str | None:
    if datos.get(campo) is None:
        return None
    return _obligatorio(datos, campo)


def _obligatorio(datos: Mapping[str, Any], campo: str) -> str:
    valor = datos.get(campo)
    if not isinstance(valor, str) or not valor.strip() or len(valor.strip()) > _TEXTO_CORTO:
        raise _invalido(f"falta «{campo}» o es demasiado largo")
    return valor.strip()


def _objeto(datos: Mapping[str, Any], campo: str) -> Mapping[str, Any]:
    valor = datos.get(campo)
    if not isinstance(valor, Mapping):
        raise _invalido(f"falta «{campo}»")
    return valor


def _fecha(datos: Mapping[str, Any], campo: str) -> datetime:
    texto = _obligatorio(datos, campo)
    try:
        fecha = datetime.fromisoformat(texto)
    except ValueError as error:
        raise _invalido(f"«{campo}» no es una fecha ISO 8601") from error
    if fecha.tzinfo is None:
        raise _invalido(f"«{campo}» debe indicar la zona horaria")
    return fecha


def _placa(datos: Mapping[str, Any]) -> str | None:
    placa = _opcional(datos, "placa")
    if placa is None:
        return None
    limpia = placa.replace(" ", "").replace("-", "").upper()
    if not _PLACA.match(limpia):
        raise _invalido("«placa» no es válida")
    return limpia


def _encabezados(encabezados: Mapping[str, str], ahora: datetime) -> tuple[str, int]:
    """Firma y marca de tiempo de la petición; la marca debe estar dentro de la tolerancia."""
    normalizados = {k.lower(): v for k, v in encabezados.items()}
    firma = normalizados.get(ENCABEZADO_FIRMA.lower(), "")
    marca_texto = normalizados.get(ENCABEZADO_MARCA.lower(), "")
    if not marca_texto.isdigit() or not firma.startswith(_PREFIJO_FIRMA):
        raise NoAutenticado("FIRMA_INVALIDA", "Faltan la firma o la marca de tiempo")
    marca = int(marca_texto)
    if abs(ahora.timestamp() - marca) > TOLERANCIA_SEGUNDOS:
        raise NoAutenticado("MARCA_VENCIDA", "La marca de tiempo está fuera de la tolerancia")
    return firma, marca


class ContratoEstandar:
    def __init__(
        self, timeout_segundos: float, transporte: httpx.AsyncBaseTransport | None = None
    ) -> None:
        self._timeout = timeout_segundos
        self._transporte = transporte

    def verificar_encabezados(self, encabezados: Mapping[str, str], ahora: datetime) -> None:
        _encabezados(encabezados, ahora)

    def autenticar(
        self, secreto: str, encabezados: Mapping[str, str], cuerpo: bytes, ahora: datetime
    ) -> Mapping[str, Any]:
        firma, marca = _encabezados(encabezados, ahora)
        if not hmac.compare_digest(firmar(secreto, marca, cuerpo), firma.lower()):
            raise NoAutenticado("FIRMA_INVALIDA", "La firma no coincide")
        try:
            datos = json.loads(cuerpo)
        except ValueError as error:
            raise _invalido("el cuerpo no es JSON") from error
        if not isinstance(datos, dict):
            raise _invalido("el cuerpo no es un objeto")
        return datos

    def leer_codigo(self, datos: Mapping[str, Any]) -> str:
        return _obligatorio(datos, "codigo").upper()

    def leer_evento(self, datos: Mapping[str, Any]) -> EventoEntrante:
        evento_id = _obligatorio(datos, "eventoId")
        try:
            tipo = TipoEventoDomicilios(str(datos.get("tipo")))
        except ValueError as error:
            raise _invalido("tipo de evento desconocido") from error
        if tipo not in _ENTRANTES:
            raise _invalido("tipo de evento desconocido")
        cuerpo = _objeto(datos, "datos")
        identificador = _obligatorio(cuerpo, "identificadorEntrega")
        referencia = _obligatorio(cuerpo, "referenciaPedido")
        if tipo == TipoEventoDomicilios.CANCELADO:
            return EventoEntrante(evento_id, tipo, PedidoCancelado(identificador, referencia))
        domiciliario = _objeto(cuerpo, "domiciliario")
        return EventoEntrante(
            evento_id,
            tipo,
            PedidoEnCamino(
                identificador_entrega=identificador,
                referencia_pedido=referencia,
                comercio=_opcional(cuerpo, "comercio"),
                domiciliario=Domiciliario(
                    nombre=_obligatorio(domiciliario, "nombre"),
                    documento=_obligatorio(domiciliario, "documento"),
                ),
                placa=_placa(cuerpo),
                llegada_estimada=_fecha(cuerpo, "llegadaEstimada"),
            ),
        )

    async def enviar(self, url: str, secreto: str, evento: Mapping[str, object]) -> ResultadoEnvio:
        cuerpo = json.dumps(evento, separators=(",", ":"), ensure_ascii=False).encode()
        marca = int(time.time())
        encabezados = {
            "Content-Type": "application/json",
            ENCABEZADO_MARCA: str(marca),
            ENCABEZADO_FIRMA: firmar(secreto, marca, cuerpo),
        }
        try:
            async with httpx.AsyncClient(
                timeout=self._timeout, transport=self._transporte
            ) as cliente:
                respuesta = await cliente.post(url, content=cuerpo, headers=encabezados)
        except httpx.HTTPError as error:
            return ResultadoEnvio(False, f"Sin respuesta de la app: {type(error).__name__}")
        if respuesta.status_code >= _HTTP_ERROR:
            return ResultadoEnvio(False, f"La app respondió {respuesta.status_code}")
        return ResultadoEnvio(True)
