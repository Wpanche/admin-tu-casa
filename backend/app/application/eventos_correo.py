"""Eventos de entrega de SES (vía SNS → SQS): evidencia de entrega de los documentos.

SES publica con un configuration set (``eventType``) o con notificaciones de identidad
(``notificationType``); se aceptan ambos. Un rebote o una queja no los reemplaza una
entrega que llegue después.
"""

import json
from datetime import datetime

from app.domain.enums import EstadoCorreo
from app.domain.puertos import UnidadDeTrabajo

_ESTADOS = {
    "Delivery": EstadoCorreo.ENTREGADO,
    "Bounce": EstadoCorreo.REBOTADO,
    "Complaint": EstadoCorreo.QUEJA,
}
_MAX_DETALLE = 500


def _detalle(tipo: str, evento: dict[str, object]) -> str | None:
    if tipo == "Bounce":
        rebote = evento.get("bounce")
        if isinstance(rebote, dict):
            receptores = rebote.get("bouncedRecipients") or []
            diagnostico = next(
                (
                    str(r.get("diagnosticCode"))
                    for r in receptores
                    if isinstance(r, dict) and r.get("diagnosticCode")
                ),
                None,
            )
            partes = [str(rebote.get("bounceType") or ""), str(rebote.get("bounceSubType") or "")]
            texto = " / ".join(p for p in partes if p)
            return (f"{texto}: {diagnostico}" if diagnostico else texto)[:_MAX_DETALLE] or None
    if tipo == "Complaint":
        queja = evento.get("complaint")
        if isinstance(queja, dict) and queja.get("complaintFeedbackType"):
            return str(queja["complaintFeedbackType"])[:_MAX_DETALLE]
    return None


def interpretar(cuerpo: str) -> tuple[str, EstadoCorreo, str | None] | None:
    """(id del mensaje, estado, detalle), o ``None`` si el mensaje no es un evento útil."""
    try:
        datos = json.loads(cuerpo)
        if isinstance(datos, dict) and datos.get("Type") == "Notification":
            datos = json.loads(str(datos.get("Message", "")))
    except ValueError:
        return None
    if not isinstance(datos, dict):
        return None
    tipo = str(datos.get("eventType") or datos.get("notificationType") or "")
    estado = _ESTADOS.get(tipo)
    correo = datos.get("mail")
    if estado is None or not isinstance(correo, dict) or not correo.get("messageId"):
        return None
    return str(correo["messageId"]), estado, _detalle(tipo, datos)


async def registrar_evento(uow: UnidadDeTrabajo, cuerpo: str, ahora: datetime) -> bool:
    evento = interpretar(cuerpo)
    if evento is None:
        return False
    mensaje_id, estado, detalle = evento
    return await uow.documentos_generados.registrar_evento_correo(
        mensaje_id, estado, detalle, ahora
    )
