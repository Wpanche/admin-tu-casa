"""Llamadas de audio entre la portería y las unidades."""

from uuid import UUID

from fastapi import APIRouter

from app.api.deps import Contexto, Deps, Uow
from app.api.schemas.porteria import ConexionLlamadaSalida, LlamadaEntrada, LlamadaSalida
from app.application import llamadas
from app.application.llamadas import Conexion

router = APIRouter(tags=["llamadas"])


def _conexion(conexion: Conexion, timbre_segundos: int) -> ConexionLlamadaSalida:
    return ConexionLlamadaSalida(
        llamada=LlamadaSalida.desde(conexion.llamada),
        sala=conexion.sala,
        participante=conexion.participante,
        timbre_segundos=timbre_segundos,
    )


@router.post("/llamadas", response_model=ConexionLlamadaSalida, status_code=201)
async def llamar(
    uow: Uow, deps: Deps, contexto: Contexto, entrada: LlamadaEntrada
) -> ConexionLlamadaSalida:
    conexion = await llamadas.llamar(
        uow,
        deps.llamadas,
        deps.notificaciones,
        contexto,
        entrada.unidad_id,
        entrada.autorizacion_id,
        deps.reloj.ahora(),
    )
    return _conexion(conexion, deps.porteria.timbre_segundos)


@router.get("/llamadas/entrantes", response_model=list[LlamadaSalida])
async def entrantes(uow: Uow, deps: Deps, contexto: Contexto) -> list[LlamadaSalida]:
    encontradas = await llamadas.entrantes(
        uow, contexto, deps.reloj.ahora(), deps.porteria.timbre_segundos
    )
    return [LlamadaSalida.desde(l) for l in encontradas]  # noqa: E741


@router.get("/llamadas", response_model=list[LlamadaSalida])
async def historial(
    uow: Uow, contexto: Contexto, unidad_id: UUID | None = None
) -> list[LlamadaSalida]:
    return [LlamadaSalida.desde(l) for l in await llamadas.historial(uow, contexto, unidad_id)]  # noqa: E741


@router.get("/llamadas/{llamada_id}", response_model=LlamadaSalida)
async def obtener(llamada_id: UUID, uow: Uow, contexto: Contexto) -> LlamadaSalida:
    return LlamadaSalida.desde(await llamadas.obtener(uow, contexto, llamada_id))


@router.post("/llamadas/{llamada_id}/contestar", response_model=ConexionLlamadaSalida)
async def contestar(
    llamada_id: UUID, uow: Uow, deps: Deps, contexto: Contexto
) -> ConexionLlamadaSalida:
    conexion = await llamadas.contestar(
        uow,
        deps.llamadas,
        contexto,
        llamada_id,
        deps.reloj.ahora(),
        deps.porteria.timbre_segundos,
    )
    return _conexion(conexion, deps.porteria.timbre_segundos)


@router.post("/llamadas/{llamada_id}/rechazar", response_model=LlamadaSalida)
async def rechazar(llamada_id: UUID, uow: Uow, deps: Deps, contexto: Contexto) -> LlamadaSalida:
    llamada = await llamadas.rechazar(uow, deps.llamadas, contexto, llamada_id, deps.reloj.ahora())
    return LlamadaSalida.desde(llamada)


@router.post("/llamadas/{llamada_id}/colgar", response_model=LlamadaSalida)
async def colgar(llamada_id: UUID, uow: Uow, deps: Deps, contexto: Contexto) -> LlamadaSalida:
    llamada = await llamadas.colgar(uow, deps.llamadas, contexto, llamada_id, deps.reloj.ahora())
    return LlamadaSalida.desde(llamada)
