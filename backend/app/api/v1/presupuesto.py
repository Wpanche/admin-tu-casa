"""Presupuesto anual aprobado por la asamblea y su ejecución (Fase 13)."""

from datetime import date
from typing import Annotated

from fastapi import APIRouter, File, Form, Path, UploadFile

from app.api.archivos import leer_limitado
from app.api.deps import Contexto, Deps, Uow
from app.api.schemas.presupuesto import (
    EjecucionPresupuestoSalida,
    IngresosPresupuestoEntrada,
    PresupuestoSalida,
    SimulacionSalida,
)
from app.api.schemas.registros import DescargaSalida
from app.application import presupuesto

router = APIRouter(tags=["presupuesto"])

Anio = Annotated[int, Path(ge=2000, le=2100)]


@router.get("/presupuestos/{anio}", response_model=PresupuestoSalida)
async def consultar(anio: Anio, uow: Uow, deps: Deps, contexto: Contexto) -> PresupuestoSalida:
    return PresupuestoSalida.desde(await presupuesto.consultar(uow, contexto, anio, deps.hoy()))


@router.put("/presupuestos/{anio}/ingresos", response_model=PresupuestoSalida)
async def guardar_ingresos(
    anio: Anio, entrada: IngresosPresupuestoEntrada, uow: Uow, deps: Deps, contexto: Contexto
) -> PresupuestoSalida:
    vista = await presupuesto.guardar_ingresos(
        uow, contexto, anio, [(i.nombre, i.valor) for i in entrada.ingresos], deps.hoy()
    )
    return PresupuestoSalida.desde(vista)


@router.post("/presupuestos/{anio}/aprobaciones", response_model=PresupuestoSalida, status_code=201)
async def aprobar(
    anio: Anio,
    uow: Uow,
    deps: Deps,
    contexto: Contexto,
    fecha_asamblea: Annotated[date, Form(alias="fechaAsamblea")],
    acta: Annotated[UploadFile, File()],
    observaciones: Annotated[str | None, Form(max_length=2000)] = None,
) -> PresupuestoSalida:
    vista = await presupuesto.aprobar(
        uow,
        deps.almacen,
        deps.notificaciones,
        contexto,
        anio,
        fecha_asamblea,
        observaciones,
        (acta.filename or "acta.pdf", await leer_limitado(acta, deps.archivo_max_bytes)),
        deps.archivo_max_bytes,
        deps.hoy(),
        deps.reloj.ahora(),
    )
    return PresupuestoSalida.desde(vista)


@router.get("/presupuestos/{anio}/versiones/{version}/acta", response_model=DescargaSalida)
async def acta(
    anio: Anio,
    version: Annotated[int, Path(ge=1)],
    uow: Uow,
    deps: Deps,
    contexto: Contexto,
) -> DescargaSalida:
    return DescargaSalida(
        url=await presupuesto.url_acta(uow, deps.almacen, contexto, anio, version, deps.hoy())
    )


@router.get("/presupuestos/{anio}/cuotas", response_model=SimulacionSalida)
async def cuotas(anio: Anio, uow: Uow, deps: Deps, contexto: Contexto) -> SimulacionSalida:
    return SimulacionSalida.desde(await presupuesto.simular_cuotas(uow, contexto, anio, deps.hoy()))


@router.get("/presupuestos/{anio}/ejecucion", response_model=EjecucionPresupuestoSalida)
async def ejecucion(
    anio: Anio, uow: Uow, deps: Deps, contexto: Contexto
) -> EjecucionPresupuestoSalida:
    return EjecucionPresupuestoSalida.desde(
        await presupuesto.ejecucion(uow, contexto, anio, deps.hoy())
    )
