"""Revisión de fraude con IA: habilitación y revisiones (SUPER_ADMIN, sin el contenido de las
señales) y bandeja de señales para el consejo y el auditor del mes."""

from uuid import UUID

from fastapi import APIRouter, Query

from app.api.deps import Contexto, Deps, SuperAdmin, Uow
from app.api.schemas.fraude import (
    ConsumoMensualSalida,
    ConversionSenalEntrada,
    DescarteSenalEntrada,
    DeshabilitacionIAEntrada,
    DisponibilidadSenalesSalida,
    EntradaBitacoraSalida,
    EstadoIASalida,
    HabilitacionIAEntrada,
    HabilitacionIASalida,
    RevisionIASalida,
    RevisionManualEntrada,
    SenalSalida,
)
from app.api.schemas.transparencia import HallazgoSalida
from app.application import fraude
from app.domain.enums import EstadoSenal

router = APIRouter(tags=["fraude"])

# -- plataforma (SUPER_ADMIN) ------------------------------------------------------------------


@router.get("/plataforma/ia", response_model=EstadoIASalida)
async def estado_ia(deps: Deps, _: SuperAdmin) -> EstadoIASalida:
    analizador = deps.analizador_ia
    return EstadoIASalida(
        configurada=analizador is not None,
        modelo=analizador.modelo if analizador is not None else None,
    )


@router.get("/plataforma/ia/habilitaciones", response_model=list[HabilitacionIASalida])
async def listar_habilitaciones(uow: Uow, deps: Deps, _: SuperAdmin) -> list[HabilitacionIASalida]:
    return [
        HabilitacionIASalida.desde(e)
        for e in await fraude.habilitaciones(uow, deps.hoy(), deps.zona_horaria)
    ]


async def _estado(uow: Uow, deps: Deps, conjunto_id: UUID) -> HabilitacionIASalida:
    return HabilitacionIASalida.desde(
        await fraude.estado(uow, conjunto_id, deps.hoy(), deps.zona_horaria)
    )


@router.put("/plataforma/ia/habilitaciones/{conjunto_id}", response_model=HabilitacionIASalida)
async def habilitar(
    conjunto_id: UUID,
    uow: Uow,
    deps: Deps,
    super_admin: SuperAdmin,
    entrada: HabilitacionIAEntrada,
) -> HabilitacionIASalida:
    await fraude.habilitar(
        uow,
        deps.notificaciones,
        super_admin,
        conjunto_id,
        fraude.DatosHabilitacion(
            motivo=entrada.motivo,
            limite_mensual_usd=entrada.limite_mensual_usd,
            frecuencia=entrada.frecuencia,
            parametros=entrada.parametros.a_dominio() if entrada.parametros else None,
        ),
        deps.analizador_ia is not None,
        deps.reloj.ahora(),
    )
    return await _estado(uow, deps, conjunto_id)


@router.post(
    "/plataforma/ia/habilitaciones/{conjunto_id}/deshabilitacion",
    response_model=HabilitacionIASalida,
)
async def deshabilitar(
    conjunto_id: UUID,
    uow: Uow,
    deps: Deps,
    super_admin: SuperAdmin,
    entrada: DeshabilitacionIAEntrada,
) -> HabilitacionIASalida:
    await fraude.deshabilitar(uow, super_admin, conjunto_id, entrada.motivo, deps.reloj.ahora())
    return await _estado(uow, deps, conjunto_id)


@router.get(
    "/plataforma/ia/habilitaciones/{conjunto_id}/bitacora",
    response_model=list[EntradaBitacoraSalida],
)
async def bitacora(conjunto_id: UUID, uow: Uow, _: SuperAdmin) -> list[EntradaBitacoraSalida]:
    return [EntradaBitacoraSalida.desde(e) for e in await fraude.bitacora(uow, conjunto_id)]


@router.get("/plataforma/ia/consumo", response_model=list[ConsumoMensualSalida])
async def consumo(
    uow: Uow, deps: Deps, _: SuperAdmin, meses: int = Query(default=6)
) -> list[ConsumoMensualSalida]:
    return [
        ConsumoMensualSalida.desde(c)
        for c in await fraude.consumo(uow, deps.hoy(), deps.zona_horaria, meses)
    ]


@router.get(
    "/plataforma/ia/habilitaciones/{conjunto_id}/revisiones",
    response_model=list[RevisionIASalida],
)
async def listar_revisiones(conjunto_id: UUID, uow: Uow, _: SuperAdmin) -> list[RevisionIASalida]:
    return [RevisionIASalida.desde(r) for r in await fraude.revisiones(uow, conjunto_id)]


@router.post(
    "/plataforma/ia/habilitaciones/{conjunto_id}/revisiones",
    response_model=RevisionIASalida,
    status_code=201,
)
async def solicitar_revision(
    conjunto_id: UUID,
    uow: Uow,
    deps: Deps,
    super_admin: SuperAdmin,
    entrada: RevisionManualEntrada,
) -> RevisionIASalida:
    revision = await fraude.solicitar_revision(
        uow,
        super_admin,
        conjunto_id,
        entrada.desde,
        entrada.hasta,
        deps.hoy(),
        deps.reloj.ahora(),
    )
    return RevisionIASalida.desde(revision)


# -- bandeja de señales (consejo, auditor y revisor fiscal) -------------------------------------


@router.get("/senales/disponibilidad", response_model=DisponibilidadSenalesSalida)
async def disponibilidad(uow: Uow, contexto: Contexto) -> DisponibilidadSenalesSalida:
    return DisponibilidadSenalesSalida(puede_revisar=await fraude.disponibilidad(uow, contexto))


@router.get("/senales", response_model=list[SenalSalida])
async def listar_senales(
    uow: Uow, contexto: Contexto, estado: EstadoSenal | None = None
) -> list[SenalSalida]:
    return [SenalSalida.desde(s) for s in await fraude.senales(uow, contexto, estado)]


@router.get("/senales/{senal_id}", response_model=SenalSalida)
async def detalle_senal(senal_id: UUID, uow: Uow, contexto: Contexto) -> SenalSalida:
    return SenalSalida.desde(await fraude.senal(uow, contexto, senal_id))


@router.post("/senales/{senal_id}/revision", response_model=SenalSalida)
async def tomar_senal(senal_id: UUID, uow: Uow, deps: Deps, contexto: Contexto) -> SenalSalida:
    return SenalSalida.desde(await fraude.tomar_senal(uow, contexto, senal_id, deps.reloj.ahora()))


@router.post("/senales/{senal_id}/descarte", response_model=SenalSalida)
async def descartar_senal(
    senal_id: UUID, uow: Uow, deps: Deps, contexto: Contexto, entrada: DescarteSenalEntrada
) -> SenalSalida:
    return SenalSalida.desde(
        await fraude.descartar(uow, contexto, senal_id, entrada.motivo, deps.reloj.ahora())
    )


@router.post("/senales/{senal_id}/hallazgo", response_model=HallazgoSalida, status_code=201)
async def convertir_senal(
    senal_id: UUID, uow: Uow, deps: Deps, contexto: Contexto, entrada: ConversionSenalEntrada
) -> HallazgoSalida:
    hallazgo = await fraude.convertir(
        uow,
        deps.notificaciones,
        contexto,
        senal_id,
        entrada.titulo,
        entrada.descripcion,
        entrada.severidad,
        deps.hoy(),
        deps.reloj.ahora(),
    )
    return HallazgoSalida.desde(hallazgo)
