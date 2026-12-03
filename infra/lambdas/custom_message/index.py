"""Mensajes de Cognito en español con enlaces a las pantallas propias de tuCasa.

La URL de la aplicación llega por la variable de entorno APP_URL (parámetro del
stack); el código no contiene direcciones ni datos de ningún ambiente.
"""

import html
import os
from typing import Any

APP_URL = os.environ["APP_URL"].rstrip("/")


def _plantilla(titulo: str, cuerpo: str) -> str:
    return (
        '<div style="font-family:Arial,sans-serif;max-width:560px;margin:auto">'
        f"<h2>{titulo}</h2>{cuerpo}"
        "<p style=\"color:#666;font-size:12px\">Si no esperabas este mensaje, ignóralo.</p>"
        "</div>"
    )


def _invitacion(evento: dict[str, Any]) -> tuple[str, str]:
    atributos = evento["request"]["userAttributes"]
    nombre = html.escape(atributos.get("name", ""))
    usuario = evento["request"]["usernameParameter"]
    codigo = evento["request"]["codeParameter"]
    cuerpo = (
        f"<p>Hola {nombre}, te invitaron a <strong>tuCasa</strong>.</p>"
        f"<p>Usuario: <strong>{usuario}</strong><br>Contraseña temporal: <strong>{codigo}</strong></p>"
        f'<p>Ingresa en <a href="{APP_URL}/auth/login">{APP_URL}/auth/login</a> y define tu contraseña. '
        "La contraseña temporal vence en 7 días.</p>"
    )
    return "Tu invitación a tuCasa", _plantilla("Bienvenido a tuCasa", cuerpo)


def _recuperacion(evento: dict[str, Any]) -> tuple[str, str]:
    codigo = evento["request"]["codeParameter"]
    cuerpo = (
        f"<p>Tu código para restablecer la contraseña es <strong>{codigo}</strong>.</p>"
        f'<p>Úsalo en <a href="{APP_URL}/auth/recuperar/confirmar">{APP_URL}/auth/recuperar/confirmar</a>.</p>'
    )
    return "Restablece tu contraseña de tuCasa", _plantilla("Restablecer contraseña", cuerpo)


def _verificacion(evento: dict[str, Any]) -> tuple[str, str]:
    codigo = evento["request"]["codeParameter"]
    cuerpo = f"<p>Tu código de verificación es <strong>{codigo}</strong>.</p>"
    return "Verifica tu correo en tuCasa", _plantilla("Verificación de correo", cuerpo)


_MENSAJES = {
    "CustomMessage_AdminCreateUser": _invitacion,
    "CustomMessage_ForgotPassword": _recuperacion,
    "CustomMessage_UpdateUserAttribute": _verificacion,
    "CustomMessage_VerifyUserAttribute": _verificacion,
    "CustomMessage_ResendCode": _verificacion,
}


def handler(evento: dict[str, Any], _contexto: object) -> dict[str, Any]:
    constructor = _MENSAJES.get(evento["triggerSource"])
    if constructor is not None:
        asunto, mensaje = constructor(evento)
        evento["response"]["emailSubject"] = asunto
        evento["response"]["emailMessage"] = mensaje
    return evento
