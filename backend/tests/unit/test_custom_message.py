"""Lambda CustomMessage de Cognito: los correos usan la plantilla y los enlaces de tuCasa."""

import importlib.util
from collections.abc import Iterator
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

RUTA_LAMBDA = (
    Path(__file__).resolve().parents[3] / "infra" / "lambdas" / "custom_message" / "index.py"
)
APP_URL = "https://app.pruebas.invalid"


@pytest.fixture
def lambda_mensajes(monkeypatch: pytest.MonkeyPatch) -> Iterator[ModuleType]:
    monkeypatch.setenv("APP_URL", f"{APP_URL}/")
    especificacion = importlib.util.spec_from_file_location("custom_message_lambda", RUTA_LAMBDA)
    assert especificacion is not None and especificacion.loader is not None
    modulo = importlib.util.module_from_spec(especificacion)
    especificacion.loader.exec_module(modulo)
    yield modulo


def _evento(origen: str, atributos: dict[str, str] | None = None) -> dict[str, Any]:
    return {
        "triggerSource": origen,
        "request": {
            "userAttributes": atributos or {},
            "usernameParameter": "{username}",
            "codeParameter": "{####}",
        },
        "response": {"emailSubject": None, "emailMessage": None},
    }


def _sin_dominio_aws(mensaje: str) -> None:
    assert "amazoncognito.com" not in mensaje
    assert "amazonaws.com" not in mensaje


def test_invitacion_lleva_a_la_pantalla_de_ingreso_de_tucasa(lambda_mensajes: ModuleType) -> None:
    evento = lambda_mensajes.handler(
        _evento("CustomMessage_AdminCreateUser", {"name": "Ana <b>"}), None
    )

    respuesta = evento["response"]
    assert "tuCasa" in respuesta["emailSubject"]
    mensaje = respuesta["emailMessage"]
    assert "Bienvenido a tuCasa" in mensaje
    assert f'href="{APP_URL}/auth/login"' in mensaje
    # Cognito exige que el mensaje conserve los marcadores del usuario y del código.
    assert "{username}" in mensaje and "{####}" in mensaje
    assert "Ana &lt;b&gt;" in mensaje
    _sin_dominio_aws(mensaje)


def test_recuperacion_lleva_a_la_pantalla_de_confirmacion_de_tucasa(
    lambda_mensajes: ModuleType,
) -> None:
    evento = lambda_mensajes.handler(_evento("CustomMessage_ForgotPassword"), None)

    respuesta = evento["response"]
    assert respuesta["emailSubject"] == "Restablece tu contraseña de tuCasa"
    mensaje = respuesta["emailMessage"]
    assert "Restablecer contraseña" in mensaje
    assert f'href="{APP_URL}/auth/recuperar/confirmar"' in mensaje
    assert "{####}" in mensaje
    _sin_dominio_aws(mensaje)


@pytest.mark.parametrize(
    "origen",
    [
        "CustomMessage_UpdateUserAttribute",
        "CustomMessage_VerifyUserAttribute",
        "CustomMessage_ResendCode",
    ],
)
def test_verificacion_de_correo_usa_la_plantilla(lambda_mensajes: ModuleType, origen: str) -> None:
    respuesta = lambda_mensajes.handler(_evento(origen), None)["response"]

    assert respuesta["emailSubject"] == "Verifica tu correo en tuCasa"
    assert "{####}" in respuesta["emailMessage"]
    assert "Si no esperabas este mensaje" in respuesta["emailMessage"]


def test_otros_mensajes_quedan_intactos(lambda_mensajes: ModuleType) -> None:
    respuesta = lambda_mensajes.handler(_evento("CustomMessage_Authentication"), None)["response"]

    assert respuesta == {"emailSubject": None, "emailMessage": None}
