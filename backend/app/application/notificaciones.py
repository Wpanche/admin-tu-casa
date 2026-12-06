"""Servicio de notificaciones inmediatas (sección 6.25).

Cada aviso va por Web Push a todos los dispositivos de la persona. Si no tiene push activo
(o ningún envío llega), se intenta por los canales adicionales configurados (WhatsApp, cuando
exista un proveedor) y, como último recurso, por correo, si el aviso lo admite.
"""

import json
import logging
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Protocol
from uuid import UUID

from app.domain.entidades import NuevoCorreo, Usuario
from app.domain.puertos import (
    AvisoInmediato,
    CanalAdicional,
    CanalPush,
    Reloj,
    ResultadoPush,
    UnidadDeTrabajo,
)

_log = logging.getLogger(__name__)

_FIRMA = "\n\n—\ntuCasa · Este es un mensaje automático; no respondas a este correo."


def contenido_push(aviso: AvisoInmediato) -> str:
    """Carga útil en el formato que entiende el service worker de Angular."""
    separador = "&" if "?" in aviso.ruta else "?"
    acciones = {
        accion: {
            "operation": "navigateLastFocusedOrOpen",
            "url": f"{aviso.ruta}{separador}accion={accion}",
        }
        for accion, _ in aviso.acciones
    }
    return json.dumps(
        {
            "notification": {
                "title": aviso.titulo,
                "body": aviso.cuerpo,
                "tag": aviso.etiqueta,
                "renotify": True,
                "icon": "icons/icono-192.png",
                "actions": [{"action": a, "title": t} for a, t in aviso.acciones],
                "data": {
                    "tipo": aviso.tipo,
                    "onActionClick": {
                        "default": {"operation": "navigateLastFocusedOrOpen", "url": aviso.ruta},
                        **acciones,
                    },
                },
            }
        },
        ensure_ascii=False,
    )


class ServicioNotificaciones:
    def __init__(
        self,
        push: CanalPush,
        reloj: Reloj,
        url_app: str,
        adicionales: Sequence[CanalAdicional] = (),
    ) -> None:
        self._push = push
        self._reloj = reloj
        self._url = url_app.rstrip("/")
        self._adicionales = tuple(adicionales)

    @property
    def llave_publica(self) -> str:
        return self._push.llave_publica

    async def _por_push(self, uow: UnidadDeTrabajo, usuario: Usuario, contenido: str) -> bool:
        entregado = False
        for suscripcion in await uow.suscripciones_push.de_usuario(usuario.id):
            resultado = await self._push.enviar(suscripcion, contenido)
            if resultado == ResultadoPush.CADUCADA:
                await uow.suscripciones_push.eliminar_por_id(suscripcion.id)
            elif resultado == ResultadoPush.ENTREGADO:
                await uow.suscripciones_push.marcar_usada(suscripcion.id, self._reloj.ahora())
                entregado = True
        return entregado

    async def notificar(
        self,
        uow: UnidadDeTrabajo,
        conjunto_id: UUID | None,
        usuarios: Iterable[Usuario],
        aviso: AvisoInmediato,
    ) -> int:
        """Envía el aviso a cada persona una sola vez. Devuelve cuántas lo recibieron por push."""
        contenido = contenido_push(aviso)
        por_push = 0
        vistos: set[UUID] = set()
        for usuario in usuarios:
            if usuario.id in vistos or not usuario.activo:
                continue
            vistos.add(usuario.id)
            if await self._por_push(uow, usuario, contenido):
                por_push += 1
                continue
            if await self._por_adicionales(usuario, aviso):
                continue
            if aviso.respaldo_correo:
                await uow.correos.encolar(
                    NuevoCorreo(
                        conjunto_id=conjunto_id,
                        tipo=aviso.tipo,
                        destinatario=usuario.email,
                        asunto=aviso.titulo,
                        cuerpo=(
                            f"{aviso.cuerpo}\n\nÁbrelo en {self._url}{aviso.ruta}\n\n"
                            "Activa las notificaciones de tuCasa en tu celular para recibir "
                            "estos avisos al instante." + _FIRMA
                        ),
                    )
                )
        return por_push

    async def _por_adicionales(self, usuario: Usuario, aviso: AvisoInmediato) -> bool:
        for canal in self._adicionales:
            if await canal.notificar(usuario, aviso):
                return True
        return False


class Notificador(Protocol):
    """Quien entrega (o acumula para después) un aviso inmediato."""

    async def notificar(
        self,
        uow: UnidadDeTrabajo,
        conjunto_id: UUID | None,
        usuarios: Iterable[Usuario],
        aviso: AvisoInmediato,
    ) -> int: ...


@dataclass(frozen=True, slots=True)
class _AvisoPendiente:
    conjunto_id: UUID | None
    usuarios: tuple[Usuario, ...]
    aviso: AvisoInmediato


class AvisosDiferidos:
    """Acumula avisos para enviarlos cuando lo que anuncian ya quedó guardado.

    Las tareas periódicas procesan cada ítem en un punto de guardado y entregan sus avisos
    solo si el ítem se guardó; ``main`` entrega los de la tarea después de confirmar su
    transacción, así nadie recibe un push de un cambio que luego se revirtió.
    """

    def __init__(self) -> None:
        self._pendientes: list[_AvisoPendiente] = []

    def __len__(self) -> int:
        return len(self._pendientes)

    async def notificar(
        self,
        uow: UnidadDeTrabajo,
        conjunto_id: UUID | None,
        usuarios: Iterable[Usuario],
        aviso: AvisoInmediato,
    ) -> int:
        del uow
        self._pendientes.append(_AvisoPendiente(conjunto_id, tuple(usuarios), aviso))
        return 0

    def descartar(self) -> None:
        self._pendientes.clear()

    async def entregar(self, uow: UnidadDeTrabajo, destino: Notificador) -> int:
        """Pasa los avisos a ``destino``; cada uno en su punto de guardado, para que un envío
        que falla no deshaga los demás ni lo ya guardado. Devuelve cuántos entregó."""
        entregados = 0
        while self._pendientes:
            pendiente = self._pendientes.pop(0)
            try:
                async with uow.punto_de_guardado():
                    await destino.notificar(
                        uow, pendiente.conjunto_id, pendiente.usuarios, pendiente.aviso
                    )
                entregados += 1
            except Exception:
                _log.exception("No se pudo enviar el aviso %s", pendiente.aviso.tipo)
        return entregados


_MAX_EXTRACTO = 140


def extracto(texto: str, maximo: int = _MAX_EXTRACTO) -> str:
    """Primeros caracteres de un texto para el cuerpo de una notificación."""
    return texto if len(texto) <= maximo else f"{texto[: maximo - 3]}..."
