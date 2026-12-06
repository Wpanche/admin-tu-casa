"""Reglas comunes de las bandejas de salida (correos, avisos push y trabajos de documentos):
reintentos con espera exponencial, retención, lista de supresión y servicios de push
admitidos."""

import ipaddress
from dataclasses import dataclass
from datetime import datetime, timedelta
from urllib.parse import urlsplit

# Retención (README, «Revisión del módulo de documentos y notificaciones»): pasados estos días se
# vacían el asunto y el cuerpo de los correos ya despachados (se conservan el estado, el
# destinatario, el tipo y las fechas como evidencia), y se borran los avisos push cerrados.
DIAS_RETENCION_CUERPO_CORREO = 90
DIAS_RETENCION_AVISOS_PUSH = 30

# Servicios de push de los navegadores (protocolo Web Push, RFC 8030): Chrome y Edge (FCM),
# Safari (Apple), Firefox (Mozilla) y Edge heredado (WNS). Un nombre que empieza con «.»
# admite cualquier subdominio. Es el valor por defecto de ``PUSH_HOSTS_PERMITIDOS``.
HOSTS_PUSH_CONOCIDOS = (
    "fcm.googleapis.com",
    ".push.apple.com",
    "updates.push.services.mozilla.com",
    ".notify.windows.com",
)


@dataclass(frozen=True, slots=True)
class PoliticaReintentos:
    """Intentos antes de dar algo por fallido y espera exponencial entre ellos: ``base``,
    ``2·base``, ``4·base``… hasta ``maximo`` segundos."""

    max_intentos: int
    segundos_base: int
    max_segundos: int

    def proximo_intento(self, intentos: int, ahora: datetime) -> datetime:
        """Momento del siguiente intento tras ``intentos`` fallidos (contando el actual)."""
        exponente = min(max(intentos - 1, 0), 30)
        return ahora + timedelta(seconds=min(self.segundos_base * 2**exponente, self.max_segundos))

    def agotado(self, intentos: int) -> bool:
        return intentos >= self.max_intentos


def normalizar_correo(correo: str) -> str:
    """Forma con que se compara una dirección en la lista de supresión."""
    return correo.strip().lower()


def _es_ip(host: str) -> bool:
    try:
        ipaddress.ip_address(host)
    except ValueError:
        return False
    return True


def _coincide(host: str, permitido: str) -> bool:
    """``permitido`` que empieza con «.» admite cualquier subdominio (no el dominio solo)."""
    if permitido.startswith("."):
        return host.endswith(permitido) and len(host) > len(permitido)
    return bool(permitido) and host == permitido


def host_push_permitido(endpoint: str, hosts: tuple[str, ...]) -> bool:
    """Si la URL de la suscripción apunta a un servicio de push admitido: HTTPS, sin usuario ni
    puerto distinto de 443, con nombre de host (no una IP literal) que coincide con la lista."""
    try:
        partes = urlsplit(endpoint)
        puerto = partes.port
    except ValueError:
        return False
    host = (partes.hostname or "").rstrip(".").lower()
    valida = (
        partes.scheme == "https"
        and bool(host)
        and partes.username is None
        and partes.password is None
        and puerto in (None, 443)
        and not _es_ip(host)
    )
    return valida and any(_coincide(host, h.strip().lower()) for h in hosts)
