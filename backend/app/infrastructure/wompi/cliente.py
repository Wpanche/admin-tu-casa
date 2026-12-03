"""Cliente de la API de Wompi (Colombia).

Detalles del protocolo según la documentación pública de Wompi y el SDK
``@pulgueta/wompi``; deben validarse en el modo de pruebas de cada cuenta antes de pasar
a producción:

- Transacciones: ``POST /transactions`` con la llave pública, un token de aceptación
  vigente (``GET /merchants/{llave_publica}``) y la firma de integridad
  ``sha256(referencia + monto_en_centavos + moneda [+ expiración] + secreto_integridad)``.
- Checkout web: ``https://checkout.wompi.co/p/`` con los mismos datos firmados; permite
  pagar con Nequi, PSE, tarjeta, Bre-B y los demás métodos habilitados en la cuenta.
- Eventos: ``checksum = sha256(valores de signature.properties + timestamp + secreto)``.
"""

import hashlib
import hmac
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlencode

import httpx

from app.core.errores import ServicioNoDisponible
from app.domain.enums import ModoWompi
from app.domain.puertos import CuentaWompi, EstadoTransaccion, EventoWompi, TransaccionWompi

_MONEDA = "COP"


def firma_integridad(
    referencia: str, monto_centavos: int, secreto: str, expira: str | None = None
) -> str:
    cadena = f"{referencia}{monto_centavos}{_MONEDA}{expira or ''}{secreto}"
    return hashlib.sha256(cadena.encode()).hexdigest()


def _valor_en(datos: object, ruta: str) -> object:
    actual = datos
    for parte in ruta.split("."):
        if not isinstance(actual, dict):
            return None
        actual = actual.get(parte)
    return actual


def checksum_evento(cuerpo: dict[str, object], secreto: str) -> str | None:
    """Checksum esperado de un evento, o ``None`` si al evento le faltan datos."""
    firma = cuerpo.get("signature")
    datos = cuerpo.get("data")
    timestamp = cuerpo.get("timestamp")
    if not isinstance(firma, dict) or timestamp is None:
        return None
    propiedades = firma.get("properties")
    if not isinstance(propiedades, list) or not propiedades:
        return None
    valores = [_valor_en(datos, str(p)) for p in propiedades]
    if any(v is None for v in valores):
        return None
    cadena = "".join(str(v) for v in valores) + str(timestamp) + secreto
    return hashlib.sha256(cadena.encode()).hexdigest()


def _transaccion(datos: dict[str, Any]) -> TransaccionWompi:
    try:
        estado = EstadoTransaccion(str(datos.get("status")))
    except ValueError:
        estado = EstadoTransaccion.ERROR
    return TransaccionWompi(
        id=str(datos["id"]),
        estado=estado,
        referencia=str(datos.get("reference", "")),
        monto_centavos=int(datos.get("amount_in_cents", 0)),
        metodo=str(datos["payment_method_type"]) if datos.get("payment_method_type") else None,
    )


class PasarelaWompiHttp:
    def __init__(
        self,
        url_pruebas: str,
        url_produccion: str,
        url_checkout: str,
        timeout_segundos: float,
    ) -> None:
        self._urls = {ModoWompi.PRUEBAS: url_pruebas, ModoWompi.PRODUCCION: url_produccion}
        self._checkout = url_checkout
        self._timeout = timeout_segundos

    def _url(self, cuenta: CuentaWompi, ruta: str) -> str:
        return f"{self._urls[cuenta.modo].rstrip('/')}{ruta}"

    async def _pedir(
        self,
        metodo: str,
        url: str,
        *,
        llave: str | None = None,
        json: dict[str, object] | None = None,
        params: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        encabezados = {"Authorization": f"Bearer {llave}"} if llave else {}
        try:
            async with httpx.AsyncClient(timeout=self._timeout) as cliente:
                respuesta = await cliente.request(
                    metodo, url, headers=encabezados, json=json, params=params
                )
        except httpx.HTTPError as error:
            raise ServicioNoDisponible("WOMPI", "No fue posible comunicarse con Wompi") from error
        if respuesta.status_code >= 400:  # noqa: PLR2004
            raise ServicioNoDisponible(
                "WOMPI", f"Wompi rechazó la solicitud (HTTP {respuesta.status_code})"
            )
        cuerpo: dict[str, Any] = respuesta.json()
        return cuerpo

    async def _token_aceptacion(self, cuenta: CuentaWompi) -> str:
        cuerpo = await self._pedir("GET", self._url(cuenta, f"/merchants/{cuenta.llave_publica}"))
        token = _valor_en(cuerpo, "data.presigned_acceptance.acceptance_token")
        if not isinstance(token, str):
            raise ServicioNoDisponible("WOMPI", "Wompi no entregó el token de aceptación")
        return token

    async def cobrar_nequi(
        self,
        cuenta: CuentaWompi,
        referencia: str,
        monto_centavos: int,
        celular: str,
        email_cliente: str,
    ) -> TransaccionWompi:
        token = await self._token_aceptacion(cuenta)
        cuerpo = await self._pedir(
            "POST",
            self._url(cuenta, "/transactions"),
            llave=cuenta.llave_publica,
            json={
                "acceptance_token": token,
                "amount_in_cents": monto_centavos,
                "currency": _MONEDA,
                "customer_email": email_cliente,
                "reference": referencia,
                "signature": firma_integridad(
                    referencia, monto_centavos, cuenta.secretos.secreto_integridad
                ),
                "payment_method": {"type": "NEQUI", "phone_number": celular},
            },
        )
        return _transaccion(cuerpo["data"])

    def url_checkout(
        self,
        cuenta: CuentaWompi,
        referencia: str,
        monto_centavos: int,
        url_retorno: str,
        expira: datetime,
    ) -> str:
        expiracion = expira.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.000Z")
        parametros = {
            "public-key": cuenta.llave_publica,
            "currency": _MONEDA,
            "amount-in-cents": str(monto_centavos),
            "reference": referencia,
            "signature:integrity": firma_integridad(
                referencia, monto_centavos, cuenta.secretos.secreto_integridad, expiracion
            ),
            "redirect-url": url_retorno,
            "expiration-time": expiracion,
        }
        return f"{self._checkout}?{urlencode(parametros)}"

    async def consultar(self, cuenta: CuentaWompi, transaccion_id: str) -> TransaccionWompi:
        cuerpo = await self._pedir("GET", self._url(cuenta, f"/transactions/{transaccion_id}"))
        return _transaccion(cuerpo["data"])

    async def transaccion_por_referencia(
        self, cuenta: CuentaWompi, referencia: str
    ) -> TransaccionWompi | None:
        cuerpo = await self._pedir(
            "GET",
            self._url(cuenta, "/transactions"),
            llave=cuenta.secretos.llave_privada,
            params={"reference": referencia},
        )
        datos = cuerpo.get("data")
        if not isinstance(datos, list) or not datos:
            return None
        # Si hubo varios intentos con la misma referencia, gana el aprobado o el último.
        aprobadas = [d for d in datos if d.get("status") == EstadoTransaccion.APPROVED]
        return _transaccion(aprobadas[0] if aprobadas else datos[-1])

    def leer_evento(self, cuenta: CuentaWompi, cuerpo: dict[str, object]) -> EventoWompi | None:
        esperado = checksum_evento(cuerpo, cuenta.secretos.secreto_eventos)
        firma = cuerpo.get("signature")
        recibido = firma.get("checksum") if isinstance(firma, dict) else None
        if esperado is None or not isinstance(recibido, str):
            return None
        if not hmac.compare_digest(esperado, recibido.lower()):
            return None
        transaccion = _valor_en(cuerpo.get("data"), "transaction")
        if not isinstance(transaccion, dict) or "id" not in transaccion:
            return None
        referencia = transaccion.get("reference")
        return EventoWompi(
            transaccion_id=str(transaccion["id"]),
            estado=str(transaccion.get("status", "")),
            referencia=str(referencia) if referencia is not None else None,
            checksum=esperado,
        )
