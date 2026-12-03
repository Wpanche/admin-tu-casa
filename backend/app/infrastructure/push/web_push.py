"""Envío de notificaciones Web Push con llaves VAPID (RFC 8030 y RFC 8292)."""

import asyncio
import logging

from pywebpush import WebPushException, webpush

from app.domain.porteria import SuscripcionPush
from app.domain.puertos import ResultadoPush

_log = logging.getLogger("tucasa.push")
# El servicio de push responde 404 o 410 cuando la suscripción ya no existe.
_CADUCADA = frozenset({404, 410})
# Segundos que el servicio de push guarda el aviso si el dispositivo está desconectado.
_TTL_SEGUNDOS = 600


class CanalWebPush:
    def __init__(
        self, llave_publica: str, llave_privada: str, contacto: str, timeout_segundos: float
    ) -> None:
        self._llave_publica = llave_publica
        self._llave_privada = llave_privada
        self._contacto = contacto
        self._timeout = timeout_segundos

    @property
    def llave_publica(self) -> str:
        return self._llave_publica

    def _enviar(self, suscripcion: SuscripcionPush, contenido: str) -> ResultadoPush:
        try:
            webpush(
                subscription_info={
                    "endpoint": suscripcion.endpoint,
                    "keys": {"p256dh": suscripcion.p256dh, "auth": suscripcion.auth},
                },
                data=contenido,
                vapid_private_key=self._llave_privada,
                vapid_claims={"sub": self._contacto},
                timeout=self._timeout,
                ttl=_TTL_SEGUNDOS,
            )
        except WebPushException as error:
            estado = error.response.status_code if error.response is not None else None
            if estado in _CADUCADA:
                return ResultadoPush.CADUCADA
            _log.warning("Falló un envío push (estado %s)", estado)
            return ResultadoPush.FALLO
        except OSError:
            _log.warning("No se pudo contactar el servicio de push")
            return ResultadoPush.FALLO
        return ResultadoPush.ENTREGADO

    async def enviar(self, suscripcion: SuscripcionPush, contenido: str) -> ResultadoPush:
        return await asyncio.to_thread(self._enviar, suscripcion, contenido)
