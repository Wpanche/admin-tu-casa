"""Adaptador del proveedor tecnológico Factus (API v2, https://developers.factus.com.co).

- Token: ``POST /oauth/token`` con ``grant_type=password`` (form-data). Dura una hora; se
  guarda en memoria por cuenta hasta un minuto antes de vencer. Si una llamada responde
  401 se pide un token nuevo y se repite una vez.
- Facturas: ``POST /v2/bills/validate`` y ``DELETE /v2/bills/destroy/reference/{ref}``.
- Notas crédito: ``POST /v2/credit-notes/validate`` y
  ``DELETE /v2/credit-notes/reference/{ref}``.
- Rangos: ``GET /v2/numbering-ranges?filter[document]=21|22&filter[is_active]=1``.

La URL de cada ambiente (sandbox y producción) llega por configuración.
"""

import logging
import time
from collections.abc import Mapping, Sequence
from typing import Any

import httpx

from app.core.errores import DatosInvalidos, ServicioNoDisponible
from app.domain.enums import ModoFacturacion
from app.domain.facturacion_electronica import (
    CuentaFacturacion,
    RangoNumeracion,
    RespuestaProveedor,
)

_log = logging.getLogger("tucasa.factus")
_MARGEN_TOKEN_SEGUNDOS = 60
_NO_AUTORIZADO = 401
_NO_ENCONTRADO = 404
_HTTP_ERROR = 400
_ENCABEZADOS = {"Accept": "application/json"}


def _json(respuesta: httpx.Response) -> Mapping[str, Any] | None:
    try:
        cuerpo = respuesta.json()
    except ValueError:
        return None
    return cuerpo if isinstance(cuerpo, Mapping) else None


def _entero(valor: object, defecto: int = 0) -> int:
    try:
        return int(str(valor))
    except (TypeError, ValueError):
        return defecto


def _verdadero(valor: object) -> bool:
    return valor is True or str(valor).lower() in {"1", "true"}


def rango_de_json(datos: Mapping[str, Any]) -> RangoNumeracion:
    return RangoNumeracion(
        id=_entero(datos.get("id")),
        prefijo=str(datos.get("prefix") or ""),
        resolucion=str(datos["resolution_number"]) if datos.get("resolution_number") else None,
        desde=_entero(datos.get("from")),
        hasta=_entero(datos.get("to")),
        actual=_entero(datos.get("current")),
        activo=_verdadero(datos.get("is_active")),
        vencido=_verdadero(datos.get("is_expired")),
    )


def _lista_de_rangos(cuerpo: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    datos: object = cuerpo.get("data")
    # La lista viene en ``data`` o, paginada, en ``data.data``.
    if isinstance(datos, Mapping):
        datos = datos.get("data")
    if not isinstance(datos, list):
        return []
    return [d for d in datos if isinstance(d, Mapping)]


class ProveedorFactus:
    def __init__(
        self,
        url_pruebas: str,
        url_produccion: str,
        timeout_segundos: float,
        transporte: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._urls = {
            ModoFacturacion.PRUEBAS: url_pruebas.rstrip("/"),
            ModoFacturacion.PRODUCCION: url_produccion.rstrip("/"),
        }
        self._timeout = timeout_segundos
        self._transporte = transporte
        self._tokens: dict[str, tuple[str, float]] = {}

    def _cliente(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(timeout=self._timeout, transport=self._transporte)

    @staticmethod
    def _llave(cuenta: CuentaFacturacion) -> str:
        return f"{cuenta.modo.value}:{cuenta.referencia}"

    async def _token(self, cuenta: CuentaFacturacion, cliente: httpx.AsyncClient) -> str:
        guardado = self._tokens.get(self._llave(cuenta))
        if guardado and guardado[1] > time.monotonic():
            return guardado[0]
        respuesta = await cliente.post(
            f"{self._urls[cuenta.modo]}/oauth/token",
            headers=_ENCABEZADOS,
            data={
                "grant_type": "password",
                "client_id": cuenta.client_id,
                "client_secret": cuenta.client_secret,
                "username": cuenta.usuario,
                "password": cuenta.contrasena,
            },
        )
        cuerpo = _json(respuesta) or {}
        token = cuerpo.get("access_token")
        if respuesta.status_code >= _HTTP_ERROR or not isinstance(token, str):
            raise _CredencialesRechazadas(respuesta.status_code)
        vence = _entero(cuerpo.get("expires_in"), 600)
        self._tokens[self._llave(cuenta)] = (
            token,
            time.monotonic() + max(vence - _MARGEN_TOKEN_SEGUNDOS, 0),
        )
        return token

    async def _pedir(
        self,
        cuenta: CuentaFacturacion,
        metodo: str,
        ruta: str,
        *,
        json: dict[str, object] | None = None,
        params: dict[str, str] | None = None,
    ) -> httpx.Response:
        """Llama a la API con el token de la cuenta; ante un 401 renueva el token una vez."""
        async with self._cliente() as cliente:
            for intento in range(2):
                token = await self._token(cuenta, cliente)
                respuesta = await cliente.request(
                    metodo,
                    f"{self._urls[cuenta.modo]}{ruta}",
                    headers={**_ENCABEZADOS, "Authorization": f"Bearer {token}"},
                    json=json,
                    params=params,
                )
                if respuesta.status_code != _NO_AUTORIZADO or intento:
                    return respuesta
                self._tokens.pop(self._llave(cuenta), None)
        raise AssertionError("inalcanzable")  # pragma: no cover

    async def _emitir(
        self, cuenta: CuentaFacturacion, ruta: str, cuerpo: dict[str, object]
    ) -> RespuestaProveedor:
        try:
            respuesta = await self._pedir(cuenta, "POST", ruta, json=cuerpo)
        except _CredencialesRechazadas:
            # Se informa como 401 para que el envío se reintente al corregir las credenciales.
            return RespuestaProveedor(
                _NO_AUTORIZADO, {"message": "Factus rechazó las credenciales del conjunto"}
            )
        except httpx.HTTPError as error:
            return RespuestaProveedor(None, error_red=f"Sin comunicación con Factus: {error}")
        return RespuestaProveedor(respuesta.status_code, _json(respuesta))

    async def emitir_factura(
        self, cuenta: CuentaFacturacion, cuerpo: dict[str, object]
    ) -> RespuestaProveedor:
        return await self._emitir(cuenta, "/v2/bills/validate", cuerpo)

    async def emitir_nota_credito(
        self, cuenta: CuentaFacturacion, cuerpo: dict[str, object]
    ) -> RespuestaProveedor:
        return await self._emitir(cuenta, "/v2/credit-notes/validate", cuerpo)

    async def _eliminar(self, cuenta: CuentaFacturacion, ruta: str) -> None:
        try:
            respuesta = await self._pedir(cuenta, "DELETE", ruta)
        except (_CredencialesRechazadas, httpx.HTTPError):
            _log.warning("No se pudo eliminar %s en Factus", ruta, exc_info=True)
            return
        if respuesta.status_code >= _HTTP_ERROR and respuesta.status_code != _NO_ENCONTRADO:
            # El siguiente envío responderá 409 y se volverá a intentar.
            _log.warning("Factus no eliminó %s (HTTP %s)", ruta, respuesta.status_code)

    async def eliminar_factura(self, cuenta: CuentaFacturacion, referencia: str) -> None:
        await self._eliminar(cuenta, f"/v2/bills/destroy/reference/{referencia}")

    async def eliminar_nota_credito(self, cuenta: CuentaFacturacion, referencia: str) -> None:
        await self._eliminar(cuenta, f"/v2/credit-notes/reference/{referencia}")

    async def rangos(self, cuenta: CuentaFacturacion, documento: str) -> Sequence[RangoNumeracion]:
        try:
            respuesta = await self._pedir(
                cuenta,
                "GET",
                "/v2/numbering-ranges",
                params={"filter[document]": documento, "filter[is_active]": "1"},
            )
        except _CredencialesRechazadas as error:
            raise DatosInvalidos(
                "FACTUS_CREDENCIALES",
                "Factus rechazó las credenciales: revisa el client id, el secreto, el usuario "
                "y la contraseña",
            ) from error
        except httpx.HTTPError as error:
            raise ServicioNoDisponible("FACTUS", "No fue posible comunicarse con Factus") from error
        if respuesta.status_code >= _HTTP_ERROR:
            raise ServicioNoDisponible(
                "FACTUS",
                f"Factus no entregó los rangos de numeración (HTTP {respuesta.status_code})",
            )
        return [rango_de_json(r) for r in _lista_de_rangos(_json(respuesta) or {})]


class _CredencialesRechazadas(Exception):
    def __init__(self, estado_http: int) -> None:
        super().__init__(f"Factus rechazó las credenciales (HTTP {estado_http})")
        self.estado_http = estado_http
