"""Visitas registradas por el residente y su respuesta a los visitantes en portería."""

from uuid import UUID

from fastapi import APIRouter

from app.api.deps import Contexto, Deps, Uow
from app.api.schemas.porteria import RespuestaVisitaEntrada, VisitaEntrada, VisitaSalida
from app.application import visitas
from app.application.visitas import DatosVisitante

router = APIRouter(tags=["visitas"])


@router.post("/visitas", response_model=VisitaSalida, status_code=201)
async def registrar(
    uow: Uow, deps: Deps, contexto: Contexto, entrada: VisitaEntrada
) -> VisitaSalida:
    visita = await visitas.registrar_visita(
        uow,
        deps.reloj,
        contexto,
        entrada.unidad_id,
        DatosVisitante(
            nombre=entrada.nombre_visitante,
            documento=entrada.documento_visitante,
            telefono=entrada.telefono_visitante,
            placa=entrada.placa_vehiculo,
        ),
        entrada.fecha_inicio,
        entrada.fecha_fin,
        deps.zona_horaria,
    )
    return VisitaSalida.desde(visita, deps.reloj.ahora())


@router.get("/visitas", response_model=list[VisitaSalida])
async def historial(
    uow: Uow, deps: Deps, contexto: Contexto, unidad_id: UUID
) -> list[VisitaSalida]:
    ahora = deps.reloj.ahora()
    return [VisitaSalida.desde(v, ahora) for v in await visitas.historial(uow, contexto, unidad_id)]


@router.get("/visitas/en-porteria", response_model=list[VisitaSalida])
async def en_porteria(uow: Uow, deps: Deps, contexto: Contexto) -> list[VisitaSalida]:
    ahora = deps.reloj.ahora()
    return [
        VisitaSalida.desde(v, ahora) for v in await visitas.en_porteria(uow, deps.reloj, contexto)
    ]


@router.get("/visitas/{visita_id}", response_model=VisitaSalida)
async def obtener(visita_id: UUID, uow: Uow, deps: Deps, contexto: Contexto) -> VisitaSalida:
    return VisitaSalida.desde(
        await visitas.visita_de_residente(uow, contexto, visita_id), deps.reloj.ahora()
    )


@router.post("/visitas/{visita_id}/cancelar", status_code=204)
async def cancelar(visita_id: UUID, uow: Uow, contexto: Contexto) -> None:
    await visitas.cancelar_visita(uow, contexto, visita_id)


@router.post("/visitas/{visita_id}/respuesta", response_model=VisitaSalida)
async def responder(
    visita_id: UUID, uow: Uow, deps: Deps, contexto: Contexto, entrada: RespuestaVisitaEntrada
) -> VisitaSalida:
    visita = await visitas.responder_visita(uow, deps.reloj, contexto, visita_id, entrada.aprobar)
    return VisitaSalida.desde(visita, deps.reloj.ahora())
