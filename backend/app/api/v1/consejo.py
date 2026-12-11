"""Cambio del consejo de administración: la administración lo registra con el acta, el consejo
vigente lo aprueba por mayoría y tuCasa valida el primero (o resuelve si el consejo no responde).
"""

from collections.abc import Sequence
from datetime import date
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, File, Form, UploadFile

from app.api.archivos import leer_limitado
from app.api.deps import Contexto, Deps, SuperAdmin, Uow
from app.api.schemas.consejo import (
    CambioConsejoSalida,
    ConsejoSalida,
    ResolucionCambioConsejoEntrada,
    ResultadoVotoSalida,
    VotoCambioConsejoEntrada,
)
from app.api.schemas.registros import DescargaSalida
from app.application import consejo
from app.domain.enums import GRUPO_SUPER_ADMIN

router = APIRouter(tags=["consejo"])


def _servicios(deps: Deps) -> consejo.Servicios:
    return consejo.Servicios(deps.proveedor_identidad, deps.motor, deps.avisos)


def _correos_super_admin(deps: Deps) -> consejo.CorreosSuperAdmin:
    async def correos() -> Sequence[str]:
        return await deps.proveedor_identidad.correos_del_grupo(GRUPO_SUPER_ADMIN)

    return correos


@router.get("/consejo", response_model=ConsejoSalida)
async def consultar(uow: Uow, deps: Deps, contexto: Contexto) -> ConsejoSalida:
    return ConsejoSalida.desde(await consejo.consultar(uow, contexto, deps.hoy()))


@router.post("/consejo/cambios", response_model=CambioConsejoSalida, status_code=201)
async def proponer(
    uow: Uow,
    deps: Deps,
    contexto: Contexto,
    acta: Annotated[UploadFile, File()],
    fecha_asamblea: Annotated[date, Form(alias="fechaAsamblea")],
    periodo_hasta: Annotated[date, Form(alias="periodoHasta")],
    entrantes: Annotated[list[UUID] | None, Form()] = None,
    salientes: Annotated[list[UUID] | None, Form()] = None,
    eleccion_id: Annotated[UUID | None, Form(alias="eleccionId")] = None,
) -> CambioConsejoSalida:
    detalle = await consejo.proponer(
        uow,
        deps.almacen,
        deps.avisos,
        _correos_super_admin(deps),
        contexto,
        (acta.filename or "acta.pdf", await leer_limitado(acta, deps.archivo_max_bytes)),
        fecha_asamblea,
        periodo_hasta,
        entrantes or [],
        salientes or [],
        deps.archivo_max_bytes,
        deps.hoy(),
        deps.reloj.ahora(),
        eleccion_id,
    )
    return CambioConsejoSalida.desde(detalle)


@router.post("/consejo/cambios/{cambio_id}/cancelar", status_code=204)
async def cancelar(cambio_id: UUID, uow: Uow, deps: Deps, contexto: Contexto) -> None:
    await consejo.cancelar(uow, contexto, cambio_id, deps.reloj.ahora())


@router.post("/consejo/cambios/{cambio_id}/votos", response_model=ResultadoVotoSalida)
async def votar(
    cambio_id: UUID, entrada: VotoCambioConsejoEntrada, uow: Uow, deps: Deps, contexto: Contexto
) -> ResultadoVotoSalida:
    estado = await consejo.votar(
        uow,
        _servicios(deps),
        contexto,
        cambio_id,
        entrada.voto,
        entrada.comentario,
        deps.hoy(),
        deps.reloj.ahora(),
    )
    return ResultadoVotoSalida(estado=estado)


@router.get("/consejo/cambios/{cambio_id}/acta", response_model=DescargaSalida)
async def acta(cambio_id: UUID, uow: Uow, deps: Deps, contexto: Contexto) -> DescargaSalida:
    return DescargaSalida(
        url=await consejo.url_acta_conjunto(uow, deps.almacen, contexto, cambio_id)
    )


@router.get("/plataforma/cambios-consejo", response_model=list[CambioConsejoSalida])
async def pendientes(uow: Uow, _: SuperAdmin) -> list[CambioConsejoSalida]:
    return [CambioConsejoSalida.desde(d) for d in await consejo.pendientes_plataforma(uow)]


@router.post("/plataforma/cambios-consejo/{cambio_id}/resolver", status_code=204)
async def resolver(
    cambio_id: UUID,
    entrada: ResolucionCambioConsejoEntrada,
    uow: Uow,
    deps: Deps,
    super_admin: SuperAdmin,
) -> None:
    await consejo.resolver_plataforma(
        uow,
        _servicios(deps),
        super_admin,
        cambio_id,
        entrada.aprobar,
        entrada.motivo,
        deps.hoy(),
        deps.reloj.ahora(),
    )


@router.get("/plataforma/cambios-consejo/{cambio_id}/acta", response_model=DescargaSalida)
async def acta_plataforma(cambio_id: UUID, uow: Uow, deps: Deps, _: SuperAdmin) -> DescargaSalida:
    return DescargaSalida(url=await consejo.url_acta_plataforma(uow, deps.almacen, cambio_id))
