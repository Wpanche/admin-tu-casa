"""Escucha los avisos de PostgreSQL (``LISTEN``) con una conexión propia, fuera del pool."""

import asyncio
import contextlib
import json
import logging
from uuid import UUID

from psycopg import AsyncConnection, sql

from app.application.tiempo_real import Difusion
from app.domain.enums import Rol
from app.domain.puertos import EventoTiempoReal
from app.infrastructure.repositories.parqueaderos import CANAL_EVENTOS

_log = logging.getLogger("tucasa.oyente")
_ESPERA_REINTENTO_MAXIMA = 30.0


def leer_carga(carga: str) -> EventoTiempoReal:
    datos = json.loads(carga)
    return EventoTiempoReal(
        conjunto_id=UUID(datos["conjuntoId"]),
        tipo=str(datos["tipo"]),
        roles=frozenset(Rol(r) for r in datos["roles"]),
        unidad_ids=frozenset(UUID(u) for u in datos["unidadIds"]),
        usuario_ids=frozenset(UUID(u) for u in datos.get("usuarioIds", [])),
        datos={str(k): str(v) for k, v in (datos.get("datos") or {}).items()} or None,
    )


class OyenteEventosPostgres:
    def __init__(self, dsn: str, difusion: Difusion) -> None:
        self._dsn = dsn
        self._difusion = difusion
        self._tarea: asyncio.Task[None] | None = None
        self._listo = asyncio.Event()

    async def iniciar(self) -> None:
        if self._tarea is None:
            self._tarea = asyncio.create_task(self._escuchar())
            await self._listo.wait()

    async def detener(self) -> None:
        if self._tarea is not None:
            self._tarea.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._tarea
            self._tarea = None
            self._listo.clear()

    async def _escuchar(self) -> None:
        espera = 1.0
        primera = True
        while True:
            try:
                async with await AsyncConnection.connect(self._dsn, autocommit=True) as conexion:
                    await conexion.execute(
                        sql.SQL("LISTEN {}").format(sql.Identifier(CANAL_EVENTOS))
                    )
                    if not primera:
                        self._difusion.reconectado()
                    primera = False
                    espera = 1.0
                    self._listo.set()
                    async for aviso in conexion.notifies():
                        try:
                            self._difusion.entregar(leer_carga(aviso.payload))
                        except (ValueError, KeyError, TypeError, AttributeError):
                            _log.exception("Aviso de evento con formato inválido")
            except asyncio.CancelledError:
                raise
            except Exception:
                _log.exception("Se perdió la escucha de eventos; se reintenta en %.0f s", espera)
                self._listo.set()
                await asyncio.sleep(espera)
                espera = min(espera * 2, _ESPERA_REINTENTO_MAXIMA)
