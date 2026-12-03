"""Egresos con aprobación del consejo y alertas de control (Fase 7)."""

from datetime import date
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, File, Form, Query, UploadFile

from app.api.archivos import leer_limitado
from app.api.deps import Contexto, Deps, Uow
from app.api.schemas.cartera import MovimientoSalida
from app.api.schemas.registros import DescargaSalida
from app.api.schemas.transparencia import (
    AlertaSalida,
    CategoriaEgresoSalida,
    DetalleEgresoSalida,
    EgresoSalida,
    LigarDebitoEntrada,
    MotivoEntrada,
    VotoEgresoEntrada,
)
from app.application import alertas, egresos
from app.application.egresos import DatosPago
from app.domain.enums import EstadoEgreso, MedioPagoEgreso, TipoAlertaControl
from app.domain.transparencia import DatosEgreso

router = APIRouter(tags=["transparencia"])


async def _archivo(archivo: UploadFile, max_bytes: int) -> tuple[str, bytes]:
    return archivo.filename or "documento.pdf", await leer_limitado(archivo, max_bytes)


# -- egresos ---------------------------------------------------------------------------------


@router.get("/egresos/categorias", response_model=list[CategoriaEgresoSalida])
async def categorias(uow: Uow, contexto: Contexto) -> list[CategoriaEgresoSalida]:
    return [CategoriaEgresoSalida.desde(c) for c in await egresos.categorias(uow, contexto)]


@router.get("/egresos/debitos", response_model=list[MovimientoSalida])
async def debitos_pendientes(uow: Uow, contexto: Contexto) -> list[MovimientoSalida]:
    return [MovimientoSalida.desde(m) for m in await egresos.debitos_pendientes(uow, contexto)]


@router.get("/egresos", response_model=list[EgresoSalida])
async def listar(
    uow: Uow,
    contexto: Contexto,
    estado: Annotated[list[EstadoEgreso] | None, Query()] = None,
    desde: date | None = None,
    hasta: date | None = None,
) -> list[EgresoSalida]:
    estados = frozenset(estado) if estado else None
    return [
        EgresoSalida.desde(e) for e in await egresos.listar(uow, contexto, estados, desde, hasta)
    ]


@router.post("/egresos", response_model=EgresoSalida, status_code=201)
async def registrar(
    uow: Uow,
    deps: Deps,
    contexto: Contexto,
    fecha: Annotated[date, Form()],
    categoria_id: Annotated[UUID, Form(alias="categoriaId")],
    proveedor_id: Annotated[UUID, Form(alias="proveedorId")],
    descripcion: Annotated[str, Form(min_length=1, max_length=1000)],
    valor: Annotated[int, Form(gt=0)],
    medio_pago: Annotated[MedioPagoEgreso, Form(alias="medioPago")],
    soporte: Annotated[UploadFile, File()],
    contrato_id: Annotated[UUID | None, Form(alias="contratoId")] = None,
) -> EgresoSalida:
    datos = DatosEgreso(
        fecha=fecha,
        categoria_id=categoria_id,
        proveedor_id=proveedor_id,
        contrato_id=contrato_id,
        descripcion=descripcion,
        valor=valor,
        medio_pago=medio_pago,
    )
    egreso = await egresos.registrar(
        uow,
        deps.almacen,
        deps.notificaciones,
        contexto,
        datos,
        await _archivo(soporte, deps.archivo_max_bytes),
        deps.archivo_max_bytes,
        deps.hoy(),
        deps.reloj.ahora(),
    )
    return EgresoSalida.desde(egreso)


@router.get("/egresos/{egreso_id}", response_model=DetalleEgresoSalida)
async def detalle(egreso_id: UUID, uow: Uow, contexto: Contexto) -> DetalleEgresoSalida:
    return DetalleEgresoSalida.desde(await egresos.detalle(uow, contexto, egreso_id))


@router.post("/egresos/{egreso_id}/envio", response_model=DetalleEgresoSalida)
async def enviar(egreso_id: UUID, uow: Uow, deps: Deps, contexto: Contexto) -> DetalleEgresoSalida:
    return DetalleEgresoSalida.desde(
        await egresos.enviar(uow, deps.notificaciones, contexto, egreso_id, deps.reloj.ahora())
    )


@router.post("/egresos/{egreso_id}/votos", response_model=DetalleEgresoSalida)
async def votar(
    egreso_id: UUID, uow: Uow, deps: Deps, contexto: Contexto, entrada: VotoEgresoEntrada
) -> DetalleEgresoSalida:
    resultado = await egresos.votar(
        uow,
        deps.notificaciones,
        contexto,
        egreso_id,
        entrada.decision,
        entrada.comentario,
        deps.hoy(),
        deps.reloj.ahora(),
    )
    return DetalleEgresoSalida.desde(resultado)


@router.post("/egresos/{egreso_id}/pago", response_model=DetalleEgresoSalida)
async def pagar(
    egreso_id: UUID,
    uow: Uow,
    deps: Deps,
    contexto: Contexto,
    fecha_pago: Annotated[date, Form(alias="fechaPago")],
    comprobante: Annotated[UploadFile, File()],
    movimiento_id: Annotated[UUID | None, Form(alias="movimientoId")] = None,
) -> DetalleEgresoSalida:
    resultado = await egresos.pagar(
        uow,
        deps.almacen,
        contexto,
        egreso_id,
        DatosPago(fecha_pago=fecha_pago, movimiento_bancario_id=movimiento_id),
        await _archivo(comprobante, deps.archivo_max_bytes),
        deps.archivo_max_bytes,
        deps.hoy(),
        deps.reloj.ahora(),
    )
    return DetalleEgresoSalida.desde(resultado)


@router.post("/egresos/{egreso_id}/pago-urgente", response_model=DetalleEgresoSalida)
async def pagar_urgente(
    egreso_id: UUID,
    uow: Uow,
    deps: Deps,
    contexto: Contexto,
    motivo: Annotated[str, Form(min_length=1, max_length=1000)],
    fecha_pago: Annotated[date, Form(alias="fechaPago")],
    comprobante: Annotated[UploadFile, File()],
    movimiento_id: Annotated[UUID | None, Form(alias="movimientoId")] = None,
) -> DetalleEgresoSalida:
    resultado = await egresos.pagar_urgente(
        uow,
        deps.almacen,
        deps.notificaciones,
        contexto,
        egreso_id,
        motivo,
        DatosPago(fecha_pago=fecha_pago, movimiento_bancario_id=movimiento_id),
        await _archivo(comprobante, deps.archivo_max_bytes),
        deps.archivo_max_bytes,
        deps.hoy(),
        deps.reloj.ahora(),
    )
    return DetalleEgresoSalida.desde(resultado)


@router.post("/egresos/{egreso_id}/debito", response_model=DetalleEgresoSalida)
async def ligar_debito(
    egreso_id: UUID, uow: Uow, contexto: Contexto, entrada: LigarDebitoEntrada
) -> DetalleEgresoSalida:
    return DetalleEgresoSalida.desde(
        await egresos.ligar_movimiento(uow, contexto, egreso_id, entrada.movimiento_id)
    )


@router.post("/egresos/{egreso_id}/anulacion", response_model=DetalleEgresoSalida)
async def anular(
    egreso_id: UUID, uow: Uow, deps: Deps, contexto: Contexto, entrada: MotivoEntrada
) -> DetalleEgresoSalida:
    return DetalleEgresoSalida.desde(
        await egresos.anular(uow, contexto, egreso_id, entrada.motivo, deps.reloj.ahora())
    )


@router.get("/egresos/{egreso_id}/soporte", response_model=DescargaSalida)
async def soporte(egreso_id: UUID, uow: Uow, deps: Deps, contexto: Contexto) -> DescargaSalida:
    return DescargaSalida(
        url=await egresos.url_archivo(uow, deps.almacen, contexto, egreso_id, comprobante=False)
    )


@router.get("/egresos/{egreso_id}/comprobante", response_model=DescargaSalida)
async def comprobante_pago(
    egreso_id: UUID, uow: Uow, deps: Deps, contexto: Contexto
) -> DescargaSalida:
    return DescargaSalida(
        url=await egresos.url_archivo(uow, deps.almacen, contexto, egreso_id, comprobante=True)
    )


# -- alertas de control ----------------------------------------------------------------------


@router.get("/alertas", response_model=list[AlertaSalida])
async def listar_alertas(
    uow: Uow,
    contexto: Contexto,
    tipo: TipoAlertaControl | None = None,
    desde: date | None = None,
    hasta: date | None = None,
) -> list[AlertaSalida]:
    return [AlertaSalida.desde(a) for a in await alertas.listar(uow, contexto, tipo, desde, hasta)]
