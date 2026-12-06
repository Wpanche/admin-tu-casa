import json
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from app.application.eventos_correo import interpretar
from app.domain.enums import MotivoSupresion
from app.domain.mensajeria import (
    HOSTS_PUSH_CONOCIDOS,
    PoliticaReintentos,
    host_push_permitido,
    normalizar_correo,
)
from app.infrastructure.pdf.generador import _fecha

INSTANTE = datetime(2026, 3, 10, 15, 0, tzinfo=UTC)


@pytest.mark.parametrize(
    "endpoint",
    [
        "https://fcm.googleapis.com/fcm/send/abc",
        "https://web.push.apple.com/QGx",
        "https://updates.push.services.mozilla.com/wpush/v2/x",
        "https://wns2-by3p.notify.windows.com/w/?token=1",
        "https://fcm.googleapis.com:443/fcm/send/abc",
        "https://FCM.googleapis.com./fcm/send/abc",
    ],
)
def test_servicios_de_push_conocidos(endpoint: str) -> None:
    assert host_push_permitido(endpoint, HOSTS_PUSH_CONOCIDOS)


@pytest.mark.parametrize(
    "endpoint",
    [
        # Esquema, puerto, usuario o IP literal: posibles intentos de SSRF.
        "http://fcm.googleapis.com/fcm/send/abc",
        "https://fcm.googleapis.com:8443/fcm/send/abc",
        "https://usuario@fcm.googleapis.com/fcm/send/abc",
        "https://169.254.169.254/latest/meta-data/",
        "https://[::1]/x",
        "https://127.0.0.1/x",
        # Hosts que solo se parecen a los admitidos.
        "https://fcm.googleapis.com.atacante.example/x",
        "https://atacantefcm.googleapis.com/x",
        "https://push.apple.com/x",
        "https://interno.local/x",
        "no-es-una-url",
        "https://fcm.googleapis.com:puerto/x",
    ],
)
def test_endpoints_rechazados(endpoint: str) -> None:
    assert not host_push_permitido(endpoint, HOSTS_PUSH_CONOCIDOS)


def test_lista_de_hosts_configurable() -> None:
    propio = ("push.propio.example",)
    assert host_push_permitido("https://push.propio.example/x", propio)
    assert not host_push_permitido("https://fcm.googleapis.com/x", propio)
    assert not host_push_permitido("https://push.propio.example/x", ())


def test_espera_exponencial_con_tope() -> None:
    politica = PoliticaReintentos(max_intentos=4, segundos_base=30, max_segundos=100)
    esperas = [
        (politica.proximo_intento(intentos, INSTANTE) - INSTANTE).total_seconds()
        for intentos in (1, 2, 3, 4, 50)
    ]
    assert esperas == [30, 60, 100, 100, 100]
    assert not politica.agotado(3)
    assert politica.agotado(4)


def test_normalizar_correo() -> None:
    assert normalizar_correo("  Persona@Ejemplo.COM ") == "persona@ejemplo.com"


def test_hora_del_pdf_en_la_zona_de_operacion() -> None:
    # 03:00 UTC del 1 de enero son las 22:00 del 31 de diciembre en Bogotá.
    instante = datetime(2026, 1, 1, 3, 0, tzinfo=UTC)
    assert _fecha(instante, ZoneInfo("America/Bogota")) == "31/12/2025 22:00"
    assert _fecha(instante.date() - timedelta(days=1), ZoneInfo("America/Bogota")) == "31/12/2025"


def _evento(tipo: str, bloque: dict[str, object]) -> str:
    return json.dumps({"eventType": tipo, "mail": {"messageId": "m-1"}, **bloque})


def test_solo_rebotes_permanentes_y_quejas_suprimen() -> None:
    permanente = interpretar(
        _evento(
            "Bounce",
            {
                "bounce": {
                    "bounceType": "Permanent",
                    "bouncedRecipients": [{"emailAddress": "no-existe@ejemplo.com"}],
                }
            },
        )
    )
    assert permanente is not None
    assert permanente.supresion == MotivoSupresion.REBOTE
    assert permanente.destinatarios == ("no-existe@ejemplo.com",)

    transitorio = interpretar(
        _evento(
            "Bounce",
            {
                "bounce": {
                    "bounceType": "Transient",
                    "bouncedRecipients": [{"emailAddress": "lleno@ejemplo.com"}],
                }
            },
        )
    )
    assert transitorio is not None
    assert transitorio.supresion is None

    queja = interpretar(
        _evento(
            "Complaint",
            {"complaint": {"complainedRecipients": [{"emailAddress": "spam@ejemplo.com"}]}},
        )
    )
    assert queja is not None
    assert queja.supresion == MotivoSupresion.QUEJA
    assert queja.destinatarios == ("spam@ejemplo.com",)
