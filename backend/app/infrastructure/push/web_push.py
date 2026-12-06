"""Envío de notificaciones Web Push con llaves VAPID (RFC 8030 y RFC 8292)."""

import asyncio
import logging

import requests
from pywebpush import WebPushException, webpush

from app.domain.mensajeria import host_push_permitido
from app.domain.porteria import SuscripcionPush
from app.domain.puertos import ResultadoPush

_log = logging.getLogger("tucasa.push")
# El servicio de push responde 404 o 410 cuando la suscripción ya no existe.
_CADUCADA = frozenset({404, 410})
# Segundos que el servicio de push guarda el aviso si el dispositivo está desconectado.
_TTL_SEGUNDOS = 600


def _sesion_sin_redirecciones() -> requests.Session:
    """Un servicio de push legítimo responde 201: la sesión no sigue redirecciones (lanza
    ``TooManyRedirects`` antes de pedir el destino) para que una suscripción no lleve al
    servidor a otra dirección (SSRF)."""
    sesion = requests.Session()
    sesion.max_redirects = 0
    return sesion


class CanalWebPush:
    def __init__(
        self,
        llave_publica: str,
        llave_privada: str,
        contacto: str,
        timeout_segundos: float,
        hosts_permitidos: tuple[str, ...],
    ) -> None:
        self._llave_publica = llave_publica
        self._llave_privada = llave_privada
        self._contacto = contacto
        self._timeout = timeout_segundos
        self._hosts = hosts_permitidos

    @property
    def llave_publica(self) -> str:
        return self._llave_publica

    def _enviar(self, suscripcion: SuscripcionPush, contenido: str) -> ResultadoPush:
        if not host_push_permitido(suscripcion.endpoint, self._hosts):
            # Suscripción anterior a la validación o a un cambio de la lista: se descarta.
            _log.warning("Suscripción push a un servicio no admitido; se elimina")
            return ResultadoPush.CADUCADA
        try:
            with _sesion_sin_redirecciones() as sesion:
                self._webpush(sesion, suscripcion, contenido)
        except WebPushException as error:
            estado = error.response.status_code if error.response is not None else None
            if estado in _CADUCADA:
                return ResultadoPush.CADUCADA
            _log.warning("Falló un envío push (estado %s)", estado)
            return ResultadoPush.FALLO
        except OSError:
            # Incluye los errores de requests (conexión, tiempo agotado, redirección).
            _log.warning("No se pudo contactar el servicio de push")
            return ResultadoPush.FALLO
        return ResultadoPush.ENTREGADO

    def _webpush(
        self, sesion: requests.Session, suscripcion: SuscripcionPush, contenido: str
    ) -> None:
        # pywebpush lanza ``WebPushException`` con cualquier estado mayor que 202.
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
            requests_session=sesion,
        )

    async def enviar(self, suscripcion: SuscripcionPush, contenido: str) -> ResultadoPush:
        return await asyncio.to_thread(self._enviar, suscripcion, contenido)
