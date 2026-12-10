"""Reparto de los eventos en tiempo real entre las pantallas conectadas (SSE).

Cada proceso de la API escucha los avisos de PostgreSQL con una sola conexión y los reparte
en memoria a sus suscriptores. Un suscriptor recibe un evento si alguno de sus roles en el
conjunto está en la audiencia o si habita alguna de las unidades afectadas.
"""

import asyncio
import contextlib
import logging
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from uuid import UUID

from app.domain.enums import Rol
from app.domain.puertos import EventoTiempoReal

_log = logging.getLogger("tucasa.tiempo_real")

# Evento que pide a la pantalla volver a cargar todo: se perdieron avisos.
EVENTO_RESINCRONIZAR = "RESINCRONIZAR"
_PENDIENTES_MAXIMOS = 100


@dataclass(frozen=True, slots=True)
class Audiencia:
    conjunto_id: UUID
    roles: frozenset[Rol]
    unidad_ids: frozenset[UUID]
    usuario_id: UUID | None = None

    def incluye(self, evento: EventoTiempoReal) -> bool:
        if evento.conjunto_id != self.conjunto_id:
            return False
        return (
            bool(self.roles & evento.roles)
            or bool(self.unidad_ids & evento.unidad_ids)
            or (self.usuario_id is not None and self.usuario_id in evento.usuario_ids)
        )


@dataclass(eq=False)
class Suscripcion:
    audiencia: Audiencia
    _cola: asyncio.Queue[EventoTiempoReal] = field(
        default_factory=lambda: asyncio.Queue(maxsize=_PENDIENTES_MAXIMOS)
    )
    _desbordada: bool = False

    def entregar(self, evento: EventoTiempoReal) -> None:
        if self._desbordada:
            return
        try:
            self._cola.put_nowait(evento)
        except asyncio.QueueFull:
            # La pantalla no está leyendo: se descartan los pendientes y se le pide recargar.
            self._desbordada = True
            while not self._cola.empty():
                self._cola.get_nowait()
            self._cola.put_nowait(
                EventoTiempoReal(conjunto_id=self.audiencia.conjunto_id, tipo=EVENTO_RESINCRONIZAR)
            )

    async def siguiente(self, espera_segundos: float) -> EventoTiempoReal | None:
        """El siguiente evento, o ``None`` si no llega ninguno en el tiempo indicado."""
        try:
            evento = await asyncio.wait_for(self._cola.get(), timeout=espera_segundos)
        except TimeoutError:
            return None
        if evento.tipo == EVENTO_RESINCRONIZAR:
            self._desbordada = False
        return evento


class Difusion:
    """Suscriptores de este proceso. El oyente de PostgreSQL llama a ``entregar``."""

    def __init__(self) -> None:
        self._suscripciones: set[Suscripcion] = set()

    @property
    def suscriptores(self) -> int:
        return len(self._suscripciones)

    @contextlib.asynccontextmanager
    async def suscribir(self, audiencia: Audiencia) -> AsyncIterator[Suscripcion]:
        suscripcion = Suscripcion(audiencia)
        self._suscripciones.add(suscripcion)
        try:
            yield suscripcion
        finally:
            self._suscripciones.discard(suscripcion)

    def entregar(self, evento: EventoTiempoReal) -> None:
        for suscripcion in list(self._suscripciones):
            if suscripcion.audiencia.incluye(evento):
                suscripcion.entregar(evento)

    def reconectado(self) -> None:
        """Tras perder la conexión de escucha, todas las pantallas deben recargar."""
        _log.warning("Se restableció la escucha de eventos; se pide resincronizar")
        for suscripcion in list(self._suscripciones):
            suscripcion.entregar(
                EventoTiempoReal(
                    conjunto_id=suscripcion.audiencia.conjunto_id, tipo=EVENTO_RESINCRONIZAR
                )
            )
