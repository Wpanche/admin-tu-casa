"""Fuente HTTP de la tasa certificada por la Superintendencia Financiera.

La URL y los nombres de los campos los da quien opera (variables de entorno): el servicio
debe responder una lista JSON de registros con la vigencia y las tasas efectivas anuales en
porcentaje (por ejemplo, el conjunto de datos abierto de la Superfinanciera). El código no
fija ninguna URL ni valor; si la fuente no está configurada, la tasa se registra a mano.
"""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any
from urllib.parse import urlparse

import httpx

from app.core.errores import ServicioNoDisponible
from app.domain.puertos import TasaCertificada

_LARGO_FECHA = 10


@dataclass(frozen=True, slots=True)
class CamposTasa:
    vigente_desde: str
    vigente_hasta: str
    interes_bancario_corriente: str
    tasa_usura: str


def _fecha(valor: object) -> date | None:
    if not isinstance(valor, str) or len(valor) < _LARGO_FECHA:
        return None
    try:
        return date.fromisoformat(valor[:_LARGO_FECHA])
    except ValueError:
        return None


def _porcentaje(valor: object) -> Decimal | None:
    if not isinstance(valor, (str, int, float)):
        return None
    try:
        numero = Decimal(str(valor).strip().replace(",", "."))
    except InvalidOperation:
        return None
    return numero if numero > 0 else None


def registro_a_tasa(
    registro: dict[str, Any], campos: CamposTasa, fuente: str
) -> TasaCertificada | None:
    desde = _fecha(registro.get(campos.vigente_desde))
    hasta = _fecha(registro.get(campos.vigente_hasta))
    ibc = _porcentaje(registro.get(campos.interes_bancario_corriente))
    usura = _porcentaje(registro.get(campos.tasa_usura))
    if desde is None or hasta is None or ibc is None or usura is None or hasta < desde:
        return None
    return TasaCertificada(
        vigente_desde=desde,
        vigente_hasta=hasta,
        interes_bancario_corriente_ea=ibc,
        tasa_usura_ea=usura,
        fuente=fuente,
    )


class FuenteTasaHttp:
    def __init__(self, url: str, campos: CamposTasa, timeout_segundos: float) -> None:
        self._url = url
        self._campos = campos
        self._timeout = timeout_segundos
        self._fuente = urlparse(url).netloc or url

    async def certificada_para(self, fecha: date) -> TasaCertificada | None:
        try:
            async with httpx.AsyncClient(timeout=self._timeout) as cliente:
                respuesta = await cliente.get(self._url)
                respuesta.raise_for_status()
                datos = respuesta.json()
        except (httpx.HTTPError, ValueError) as error:
            raise ServicioNoDisponible(
                "FUENTE_TASA_NO_DISPONIBLE", "No se pudo consultar la tasa certificada"
            ) from error
        if not isinstance(datos, list):
            return None
        for registro in datos:
            if not isinstance(registro, dict):
                continue
            tasa = registro_a_tasa(registro, self._campos, self._fuente)
            if tasa is not None and tasa.vigente_desde <= fecha <= tasa.vigente_hasta:
                return tasa
        return None
