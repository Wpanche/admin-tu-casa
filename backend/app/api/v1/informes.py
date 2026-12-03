"""Informes de transparencia para los propietarios."""

from uuid import UUID

from fastapi import APIRouter

from app.api.deps import Contexto, Deps, Uow
from app.api.schemas.informes import DetalleInformeSalida, InformeSalida, PublicacionInformeEntrada
from app.api.schemas.registros import DescargaSalida
from app.application import documentos_pdf, informes
from app.domain.enums import TipoDocumentoGenerado

router = APIRouter(prefix="/transparencia/informes", tags=["transparencia"])


@router.get("", response_model=list[InformeSalida])
async def listar(uow: Uow, contexto: Contexto) -> list[InformeSalida]:
    return [InformeSalida.desde(i) for i in await informes.listar(uow, contexto)]


@router.post("", response_model=InformeSalida, status_code=201)
async def generar(
    entrada: PublicacionInformeEntrada, uow: Uow, deps: Deps, contexto: Contexto
) -> InformeSalida:
    informe = await informes.generar(
        uow,
        deps.documentos,
        contexto,
        entrada.tipo,
        entrada.periodo,
        deps.reloj.ahora(),
        deps.hoy(),
    )
    return InformeSalida.desde(informe)


@router.get("/{informe_id}", response_model=DetalleInformeSalida)
async def detalle(informe_id: UUID, uow: Uow, contexto: Contexto) -> DetalleInformeSalida:
    return DetalleInformeSalida.detalle(await informes.detalle(uow, contexto, informe_id))


@router.get("/{informe_id}/pdf", response_model=DescargaSalida)
async def pdf(informe_id: UUID, uow: Uow, deps: Deps, contexto: Contexto) -> DescargaSalida:
    informe = await informes.detalle(uow, contexto, informe_id)
    documento = await documentos_pdf.ultimo_de(
        uow, contexto, TipoDocumentoGenerado.INFORME_TRANSPARENCIA, informe.id
    )
    return DescargaSalida(url=await documentos_pdf.url_documento(uow, deps.almacen, documento))
