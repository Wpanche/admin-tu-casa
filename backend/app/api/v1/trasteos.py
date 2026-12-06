"""Trasteos: solicitud del residente, aprobación de la administración y control en portería."""

from datetime import date
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, File, Form, UploadFile

from app.api.archivos import leer_limitado
from app.api.deps import Contexto, Deps, Uow
from app.api.schemas.porteria import (
    InicioTrasteoEntrada,
    ResolucionTrasteoEntrada,
    TrasteoEntrada,
    TrasteoSalida,
)
from app.api.schemas.registros import DescargaSalida
from app.application import trasteos
from app.domain.enums import EstadoTrasteo
from app.domain.porteria import DatosTrasteo, PersonaTrasteo

router = APIRouter(tags=["trasteos"])


@router.post("/trasteos", response_model=TrasteoSalida, status_code=201)
async def solicitar(
    uow: Uow, deps: Deps, contexto: Contexto, entrada: TrasteoEntrada
) -> TrasteoSalida:
    datos = DatosTrasteo(
        tipo=entrada.tipo,
        fecha=entrada.fecha,
        hora_inicio=entrada.hora_inicio,
        hora_fin=entrada.hora_fin,
        placa_vehiculo=entrada.placa_vehiculo,
        empresa=entrada.empresa,
        personal=tuple(PersonaTrasteo(p.nombre, p.documento) for p in entrada.personal),
    )
    ahora = deps.ahora_local()
    trasteo = await trasteos.solicitar(
        uow, deps.notificaciones, contexto, entrada.unidad_id, datos, ahora.date(), ahora.time()
    )
    return TrasteoSalida.desde(trasteo)


@router.get("/trasteos", response_model=list[TrasteoSalida])
async def listar(
    uow: Uow, contexto: Contexto, fecha: date | None = None, estado: EstadoTrasteo | None = None
) -> list[TrasteoSalida]:
    return [TrasteoSalida.desde(t) for t in await trasteos.listar(uow, contexto, fecha, estado)]


@router.get("/porteria/trasteos", response_model=list[TrasteoSalida])
async def del_dia(uow: Uow, deps: Deps, contexto: Contexto) -> list[TrasteoSalida]:
    return [TrasteoSalida.desde(t) for t in await trasteos.del_dia(uow, contexto, deps.hoy())]


@router.get("/trasteos/{trasteo_id}", response_model=TrasteoSalida)
async def obtener(trasteo_id: UUID, uow: Uow, contexto: Contexto) -> TrasteoSalida:
    return TrasteoSalida.desde(await trasteos.obtener(uow, contexto, trasteo_id))


@router.post("/trasteos/{trasteo_id}/resolucion", response_model=TrasteoSalida)
async def resolver(
    trasteo_id: UUID, uow: Uow, deps: Deps, contexto: Contexto, entrada: ResolucionTrasteoEntrada
) -> TrasteoSalida:
    ahora = deps.ahora_local()
    trasteo = await trasteos.resolver(
        uow,
        deps.notificaciones,
        contexto,
        trasteo_id,
        entrada.aprobar,
        entrada.motivo,
        ahora.date(),
        ahora.time(),
    )
    return TrasteoSalida.desde(trasteo)


@router.post("/trasteos/{trasteo_id}/cancelar", status_code=204)
async def cancelar(trasteo_id: UUID, uow: Uow, contexto: Contexto) -> None:
    await trasteos.cancelar(uow, contexto, trasteo_id)


@router.post("/trasteos/{trasteo_id}/inicio", response_model=TrasteoSalida)
async def iniciar(
    trasteo_id: UUID, uow: Uow, deps: Deps, contexto: Contexto, entrada: InicioTrasteoEntrada
) -> TrasteoSalida:
    local = deps.ahora_local()
    trasteo = await trasteos.iniciar(
        uow,
        contexto,
        trasteo_id,
        entrada.personal_verificado,
        entrada.observaciones,
        deps.reloj.ahora(),
        local.date(),
        local.time(),
    )
    return TrasteoSalida.desde(trasteo)


@router.post("/trasteos/{trasteo_id}/fin", response_model=TrasteoSalida)
async def terminar(
    trasteo_id: UUID,
    uow: Uow,
    deps: Deps,
    contexto: Contexto,
    observaciones: Annotated[str | None, Form(max_length=2000)] = None,
    novedades_danos: Annotated[str | None, Form(alias="novedadesDanos", max_length=2000)] = None,
    foto: Annotated[UploadFile | None, File()] = None,
) -> TrasteoSalida:
    adjunto = (
        (foto.filename, await leer_limitado(foto, deps.archivo_max_bytes))
        if foto is not None and foto.filename
        else None
    )
    trasteo = await trasteos.terminar(
        uow,
        deps.almacen,
        deps.imagenes,
        deps.notificaciones,
        contexto,
        trasteo_id,
        observaciones,
        novedades_danos,
        adjunto,
        deps.archivo_max_bytes,
        deps.reloj.ahora(),
    )
    return TrasteoSalida.desde(trasteo)


@router.get("/trasteos/{trasteo_id}/foto", response_model=DescargaSalida)
async def foto(trasteo_id: UUID, uow: Uow, deps: Deps, contexto: Contexto) -> DescargaSalida:
    return DescargaSalida(url=await trasteos.foto_novedad(uow, deps.almacen, contexto, trasteo_id))
