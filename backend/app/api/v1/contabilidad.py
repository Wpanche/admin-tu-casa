"""Contabilidad: catálogo de mapeos al PUC, exportación mensual y facturas electrónicas."""

from uuid import UUID

from fastapi import APIRouter

from app.api.deps import Contexto, Deps, Uow
from app.api.schemas.contabilidad import (
    ElementoCatalogoSalida,
    ExportacionEntrada,
    ExportacionGeneradaSalida,
    ExportacionSalida,
    FacturaSalida,
)
from app.api.schemas.registros import DescargaSalida
from app.application import contabilidad
from app.domain.enums import EstadoFactura

router = APIRouter(prefix="/contabilidad", tags=["contabilidad"])


@router.get("/catalogo", response_model=list[ElementoCatalogoSalida])
async def catalogo(uow: Uow, contexto: Contexto) -> list[ElementoCatalogoSalida]:
    return [ElementoCatalogoSalida.desde(e) for e in await contabilidad.catalogo(uow, contexto)]


@router.get("/exportaciones", response_model=list[ExportacionSalida])
async def exportaciones(uow: Uow, contexto: Contexto) -> list[ExportacionSalida]:
    return [ExportacionSalida.desde(x) for x in await contabilidad.exportaciones(uow, contexto)]


@router.post("/exportaciones", response_model=ExportacionGeneradaSalida, status_code=201)
async def exportar(
    entrada: ExportacionEntrada, uow: Uow, deps: Deps, contexto: Contexto
) -> ExportacionGeneradaSalida:
    generada = await contabilidad.exportar(
        uow,
        deps.almacen,
        deps.escritores_contables,
        contexto,
        entrada.periodo,
        entrada.formato,
        deps.reloj.ahora(),
        deps.zona_horaria,
    )
    return ExportacionGeneradaSalida.desde(generada)


@router.get("/exportaciones/{exportacion_id}/archivo", response_model=DescargaSalida)
async def archivo(exportacion_id: UUID, uow: Uow, deps: Deps, contexto: Contexto) -> DescargaSalida:
    return DescargaSalida(
        url=await contabilidad.url_exportacion(uow, deps.almacen, contexto, exportacion_id)
    )


@router.get("/facturas", response_model=list[FacturaSalida])
async def facturas(
    uow: Uow, contexto: Contexto, estado: EstadoFactura | None = None
) -> list[FacturaSalida]:
    return [FacturaSalida.desde(f) for f in await contabilidad.facturas(uow, contexto, estado)]
