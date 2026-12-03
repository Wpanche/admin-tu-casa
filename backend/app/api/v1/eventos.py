"""Flujo de eventos en tiempo real (Server-Sent Events).

La conexión a la base de datos se usa solo para verificar quién se conecta: el flujo no
retiene ninguna conexión del pool mientras está abierto.
"""

import json
import time
from collections.abc import AsyncIterator
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Header
from fastapi.responses import StreamingResponse

from app.api.deps import Deps, IdentidadActual
from app.application import habeas_data
from app.application.identidad import contexto_en_conjunto, usuario_actual
from app.application.parqueaderos import unidades_habitadas
from app.application.tiempo_real import Audiencia, Suscripcion
from app.domain.puertos import EventoTiempoReal
from app.infrastructure.repositories.postgres import UnidadDeTrabajoPostgres

router = APIRouter(tags=["eventos"])


def _mensaje(evento: EventoTiempoReal) -> str:
    datos = json.dumps({"tipo": evento.tipo, "datos": evento.datos or {}}, separators=(",", ":"))
    return f"event: {evento.tipo}\ndata: {datos}\n\n"


async def _flujo(suscripcion: Suscripcion, keepalive: float, maximo: float) -> AsyncIterator[str]:
    fin = time.monotonic() + maximo
    # Indica al navegador cuánto esperar antes de reconectarse.
    yield "retry: 3000\n: conectado\n\n"
    while (restante := fin - time.monotonic()) > 0:
        evento = await suscripcion.siguiente(min(keepalive, restante))
        yield _mensaje(evento) if evento is not None else ": keepalive\n\n"


@router.get(
    "/eventos",
    response_class=StreamingResponse,
    responses={200: {"content": {"text/event-stream": {}}, "description": "Flujo SSE"}},
)
async def eventos(
    deps: Deps,
    identidad: IdentidadActual,
    conjunto_id: Annotated[UUID, Header(alias="X-Conjunto-Id")],
) -> StreamingResponse:
    """Avisos de cambios para las pantallas del conjunto. Los eventos solo traen el tipo:
    cada pantalla vuelve a pedir los datos con sus permisos."""
    async with deps.pool.connection() as conexion, conexion.transaction():
        uow = UnidadDeTrabajoPostgres(conexion)
        usuario = await usuario_actual(uow, identidad)
        await habeas_data.exigir_consentimiento(uow, deps.reloj, usuario)
        contexto = await contexto_en_conjunto(uow, usuario, conjunto_id)
    audiencia = Audiencia(
        conjunto_id=conjunto_id,
        roles=frozenset(contexto.roles),
        unidad_ids=frozenset(unidades_habitadas(contexto)),
    )

    async def cuerpo() -> AsyncIterator[str]:
        async with deps.difusion.suscribir(audiencia) as suscripcion:
            async for parte in _flujo(
                suscripcion, deps.pagos.sse_keepalive_segundos, deps.pagos.sse_max_segundos
            ):
                yield parte

    return StreamingResponse(
        cuerpo(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
