"""Configuración del conjunto y solicitudes de cambio aprobadas por el consejo."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends

from app.api.deps import Deps, Uow, requiere_roles
from app.api.schemas.configuracion import (
    ConfiguracionSalida,
    MotivoEntrada,
    PropuestaEntrada,
    SolicitudSalida,
    VotoEntrada,
)
from app.api.schemas.primeros_pasos import PrimerosPasosSalida
from app.application import primeros_pasos
from app.domain.entidades import ContextoConjunto
from app.domain.enums import EstadoSolicitud, Rol

router = APIRouter(prefix="/configuracion", tags=["configuracion"])

SoloAdmin = Annotated[ContextoConjunto, Depends(requiere_roles(Rol.ADMIN))]
SoloConsejo = Annotated[ContextoConjunto, Depends(requiere_roles(Rol.CONSEJO))]
# El auditor del mes lee la configuración y su historial (README, matriz de roles).
Lectura = Annotated[ContextoConjunto, Depends(requiere_roles(Rol.ADMIN, Rol.CONSEJO, Rol.AUDITOR))]


@router.get("", response_model=ConfiguracionSalida)
async def configuracion(uow: Uow, deps: Deps, contexto: Lectura) -> ConfiguracionSalida:
    return ConfiguracionSalida.desde(await deps.motor.configuracion(uow, contexto.conjunto_id))


@router.get("/primeros-pasos", response_model=PrimerosPasosSalida)
async def primeros_pasos_conjunto(uow: Uow, contexto: Lectura) -> PrimerosPasosSalida:
    """Lo que falta para pasar el conjunto a operación y quién lo completa."""
    return PrimerosPasosSalida.desde(await primeros_pasos.pasos_conjunto(uow, contexto.conjunto_id))


@router.post("/cambios", response_model=SolicitudSalida, status_code=201)
async def proponer(
    uow: Uow, deps: Deps, contexto: SoloAdmin, entrada: PropuestaEntrada
) -> SolicitudSalida:
    solicitud = await deps.motor.proponer(
        uow, contexto, entrada.motivo, [(c.parametro, c.valor) for c in entrada.cambios]
    )
    return SolicitudSalida.desde(solicitud)


@router.post("/operacion", response_model=SolicitudSalida, status_code=201)
async def solicitar_operacion(
    uow: Uow, deps: Deps, contexto: SoloAdmin, entrada: MotivoEntrada
) -> SolicitudSalida:
    return SolicitudSalida.desde(
        await deps.motor.solicitar_operacion(uow, contexto, entrada.motivo)
    )


@router.get("/solicitudes", response_model=list[SolicitudSalida])
async def listar_solicitudes(
    uow: Uow, deps: Deps, contexto: Lectura, estado: EstadoSolicitud | None = None
) -> list[SolicitudSalida]:
    return [
        SolicitudSalida.desde(s) for s in await deps.motor.listar(uow, contexto.conjunto_id, estado)
    ]


@router.get("/solicitudes/{solicitud_id}", response_model=SolicitudSalida)
async def obtener_solicitud(
    solicitud_id: UUID, uow: Uow, deps: Deps, contexto: Lectura
) -> SolicitudSalida:
    return SolicitudSalida.desde(await deps.motor.obtener(uow, contexto.conjunto_id, solicitud_id))


@router.post("/solicitudes/{solicitud_id}/votos", response_model=SolicitudSalida)
async def votar(
    solicitud_id: UUID, uow: Uow, deps: Deps, contexto: SoloConsejo, entrada: VotoEntrada
) -> SolicitudSalida:
    return SolicitudSalida.desde(
        await deps.motor.votar(uow, contexto, solicitud_id, entrada.voto, entrada.comentario)
    )


@router.post("/solicitudes/{solicitud_id}/cancelar", response_model=SolicitudSalida)
async def cancelar(
    solicitud_id: UUID, uow: Uow, deps: Deps, contexto: SoloAdmin
) -> SolicitudSalida:
    return SolicitudSalida.desde(await deps.motor.cancelar(uow, contexto, solicitud_id))
