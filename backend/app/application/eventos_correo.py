"""Eventos de entrega de SES (vía SNS → SQS): evidencia de entrega de los documentos.

SES publica con un configuration set (``eventType``) o con notificaciones de identidad
(``notificationType``); se aceptan ambos. Un rebote o una queja no los reemplaza una
entrega que llegue después.

Un rebote permanente (la dirección no existe) o una queja (la persona marcó el correo como
spam) agregan la dirección a la lista de supresión: no se le vuelve a escribir hasta que el
ADMIN o el SUPER_ADMIN la quiten. Los rebotes transitorios (buzón lleno, servidor caído) no
cuentan.
"""

import json
from dataclasses import dataclass
from datetime import datetime

from app.domain.enums import EstadoCorreo, MotivoSupresion
from app.domain.puertos import UnidadDeTrabajo

_ESTADOS = {
    "Delivery": EstadoCorreo.ENTREGADO,
    "Bounce": EstadoCorreo.REBOTADO,
    "Complaint": EstadoCorreo.QUEJA,
}
_MAX_DETALLE = 500
_REBOTE_PERMANENTE = "Permanent"


@dataclass(frozen=True, slots=True)
class EventoCorreo:
    mensaje_id: str
    estado: EstadoCorreo
    detalle: str | None
    # Motivo para la lista de supresión (``None``: el evento no suprime la dirección).
    supresion: MotivoSupresion | None = None
    # Direcciones que reporta el evento (las que rebotaron o se quejaron).
    destinatarios: tuple[str, ...] = ()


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


def _direcciones(bloque: object, lista: str) -> tuple[str, ...]:
    if not isinstance(bloque, dict):
        return ()
    receptores = bloque.get(lista) or []
    if not isinstance(receptores, list):
        return ()
    return tuple(
        str(r["emailAddress"])
        for r in receptores
        if isinstance(r, dict) and isinstance(r.get("emailAddress"), str)
    )


def _supresion(
    tipo: str, evento: dict[str, object]
) -> tuple[MotivoSupresion | None, tuple[str, ...]]:
    if tipo == "Bounce":
        rebote = evento.get("bounce")
        if isinstance(rebote, dict) and rebote.get("bounceType") == _REBOTE_PERMANENTE:
            return MotivoSupresion.REBOTE, _direcciones(rebote, "bouncedRecipients")
    if tipo == "Complaint":
        return MotivoSupresion.QUEJA, _direcciones(evento.get("complaint"), "complainedRecipients")
    return None, ()


def interpretar(cuerpo: str) -> EventoCorreo | None:
    """El evento de entrega, o ``None`` si el mensaje no es un evento útil."""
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
    supresion, destinatarios = _supresion(tipo, datos)
    return EventoCorreo(
        mensaje_id=str(correo["messageId"]),
        estado=estado,
        detalle=_detalle(tipo, datos),
        supresion=supresion,
        destinatarios=destinatarios,
    )


async def registrar_evento(uow: UnidadDeTrabajo, cuerpo: str, ahora: datetime) -> bool:
    evento = interpretar(cuerpo)
    if evento is None:
        return False
    registrado = await uow.documentos_generados.registrar_evento_correo(
        evento.mensaje_id, evento.estado, evento.detalle, ahora
    )
    if evento.supresion is not None:
        destinatarios = evento.destinatarios
        if not destinatarios:
            propio = await uow.correos.destinatario_de_mensaje(evento.mensaje_id)
            destinatarios = (propio,) if propio else ()
        for destinatario in destinatarios:
            await uow.correos.suprimir(destinatario, evento.supresion, evento.detalle, ahora)
    return registrado
