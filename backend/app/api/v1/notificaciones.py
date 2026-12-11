"""Bandeja de notificaciones de la web (la campana) y trámites pendientes del conjunto."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Header

from app.api.deps import Contexto, Deps, Uow, UsuarioConsentido
from app.api.schemas.notificaciones import BandejaSalida, NovedadSalida, PendienteSalida
from app.application import bandeja, novedades

router = APIRouter(tags=["notificaciones"])

# Opcional: sin conjunto activo (plataforma) se ven todas las notificaciones de la persona. Con
# él, las de ese conjunto y las de la plataforma. Cada quien solo ve las suyas.
ConjuntoActivo = Annotated[UUID | None, Header(alias="X-Conjunto-Id")]


@router.get("/notificaciones", response_model=BandejaSalida)
async def notificaciones(
    uow: Uow, usuario: UsuarioConsentido, conjunto_id: ConjuntoActivo = None
) -> BandejaSalida:
    return BandejaSalida.desde(await bandeja.bandeja(uow, usuario, conjunto_id))


@router.post("/notificaciones/{notificacion_id}/leida", status_code=204)
async def marcar_leida(
    uow: Uow, deps: Deps, usuario: UsuarioConsentido, notificacion_id: UUID
) -> None:
    await bandeja.marcar_leida(uow, usuario, notificacion_id, deps.reloj.ahora())


@router.post("/notificaciones/leidas", status_code=204)
async def marcar_todas(
    uow: Uow, deps: Deps, usuario: UsuarioConsentido, conjunto_id: ConjuntoActivo = None
) -> None:
    await bandeja.marcar_todas(uow, usuario, conjunto_id, deps.reloj.ahora())


@router.get("/pendientes", response_model=list[PendienteSalida])
async def pendientes(uow: Uow, contexto: Contexto) -> list[PendienteSalida]:
    """Trámites que esperan una acción de la persona en el conjunto activo."""
    return [PendienteSalida.desde(p) for p in await bandeja.pendientes(uow, contexto)]


@router.get("/novedades", response_model=list[NovedadSalida])
async def listar_novedades(uow: Uow, deps: Deps, contexto: Contexto) -> list[NovedadSalida]:
    """Novedades de interés común del conjunto activo para la pantalla de inicio."""
    return [
        NovedadSalida.desde(n) for n in await novedades.listar(uow, contexto, deps.reloj.ahora())
    ]
