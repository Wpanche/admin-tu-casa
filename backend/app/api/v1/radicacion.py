"""Radicación de facturas electrónicas y cuentas de cobro de proveedores (Fase 14).

``router`` atiende a la administración y a los órganos de control; ``publico`` atiende al
proveedor con su enlace (sin sesión: el token del enlace es la credencial).
"""

from datetime import date
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, File, Form, Path, Query, UploadFile

from app.api.archivos import leer_limitado
from app.api.deps import Contexto, Deps, Uow
from app.api.schemas.radicacion import (
    DevolucionRadicadoEntrada,
    EgresoDesdeRadicadoEntrada,
    EnlaceCreadoSalida,
    EnlaceRadicacionEntrada,
    EnlaceRadicacionSalida,
    PortalProveedorSalida,
    RadicadoConEgresoSalida,
    RadicadoProveedorSalida,
    RadicadoSalida,
)
from app.api.schemas.registros import DescargaSalida
from app.application import radicacion
from app.domain.enums import EstadoRadicado, TipoDocumentoProveedor

router = APIRouter(tags=["radicacion"])
publico = APIRouter(tags=["publico"])

# El token lo genera ``secrets.token_urlsafe(32)``: 43 caracteres del alfabeto URL.
Token = Annotated[str, Path(min_length=20, max_length=100, pattern=r"^[A-Za-z0-9_-]+$")]


async def _opcional(archivo: UploadFile | None, max_bytes: int) -> tuple[str, bytes] | None:
    if archivo is None:
        return None
    return archivo.filename or "documento", await leer_limitado(archivo, max_bytes)


async def _archivos(
    documento: UploadFile | None, factura: UploadFile | None, max_bytes: int
) -> radicacion.ArchivosRadicacion:
    return radicacion.ArchivosRadicacion(
        documento=await _opcional(documento, max_bytes),
        factura=await _opcional(factura, max_bytes),
    )


def _digitado(
    tipo: TipoDocumentoProveedor,
    numero: str | None,
    fecha_emision: date | None,
    fecha_vencimiento: date | None,
    valor: int | None,
    concepto: str | None,
) -> radicacion.DocumentoDigitado | None:
    """Solo la cuenta de cobro lleva datos digitados; la factura los trae en el XML."""
    if tipo != TipoDocumentoProveedor.CUENTA_COBRO:
        return None
    if numero is None or fecha_emision is None or valor is None or concepto is None:
        return None
    return radicacion.DocumentoDigitado(
        numero=numero,
        fecha_emision=fecha_emision,
        fecha_vencimiento=fecha_vencimiento,
        valor=valor,
        concepto=concepto,
    )


# -- bandeja de la administración ------------------------------------------------------------


@router.get("/radicados", response_model=list[RadicadoSalida])
async def listar(
    uow: Uow,
    contexto: Contexto,
    estado: Annotated[list[EstadoRadicado] | None, Query()] = None,
) -> list[RadicadoSalida]:
    estados = frozenset(estado) if estado else None
    return [RadicadoSalida.desde(r) for r in await radicacion.listar(uow, contexto, estados)]


@router.post("/radicados", response_model=RadicadoSalida, status_code=201)
async def radicar(
    uow: Uow,
    deps: Deps,
    contexto: Contexto,
    tipo: Annotated[TipoDocumentoProveedor, Form()],
    proveedor_id: Annotated[UUID | None, Form(alias="proveedorId")] = None,
    documento: Annotated[UploadFile | None, File()] = None,
    factura: Annotated[UploadFile | None, File()] = None,
    numero: Annotated[str | None, Form(max_length=50)] = None,
    fecha_emision: Annotated[date | None, Form(alias="fechaEmision")] = None,
    fecha_vencimiento: Annotated[date | None, Form(alias="fechaVencimiento")] = None,
    valor: Annotated[int | None, Form(gt=0)] = None,
    concepto: Annotated[str | None, Form(max_length=500)] = None,
) -> RadicadoSalida:
    radicado = await radicacion.radicar(
        uow,
        deps.almacen,
        deps.lector_factura,
        contexto,
        tipo,
        proveedor_id,
        await _archivos(documento, factura, deps.archivo_max_bytes),
        _digitado(tipo, numero, fecha_emision, fecha_vencimiento, valor, concepto),
        deps.archivo_max_bytes,
        deps.hoy(),
        deps.reloj.ahora(),
    )
    return RadicadoSalida.desde(radicado)


@router.get("/radicados/{radicado_id}/documento", response_model=DescargaSalida)
async def documento(radicado_id: UUID, uow: Uow, deps: Deps, contexto: Contexto) -> DescargaSalida:
    url = await radicacion.url_archivo(uow, deps.almacen, contexto, radicado_id, xml=False)
    return DescargaSalida(url=url)


@router.get("/radicados/{radicado_id}/xml", response_model=DescargaSalida)
async def xml(radicado_id: UUID, uow: Uow, deps: Deps, contexto: Contexto) -> DescargaSalida:
    url = await radicacion.url_archivo(uow, deps.almacen, contexto, radicado_id, xml=True)
    return DescargaSalida(url=url)


@router.post(
    "/radicados/{radicado_id}/egreso", response_model=RadicadoConEgresoSalida, status_code=201
)
async def crear_egreso(
    radicado_id: UUID,
    entrada: EgresoDesdeRadicadoEntrada,
    uow: Uow,
    deps: Deps,
    contexto: Contexto,
) -> RadicadoConEgresoSalida:
    radicado, egreso = await radicacion.crear_egreso(
        uow,
        deps.notificaciones,
        contexto,
        radicado_id,
        entrada.categoria_id,
        entrada.medio_pago,
        entrada.descripcion,
        entrada.contrato_id,
        deps.hoy(),
        deps.reloj.ahora(),
    )
    return RadicadoConEgresoSalida.desde(radicado, egreso)


@router.post("/radicados/{radicado_id}/devolucion", response_model=RadicadoSalida)
async def devolver(
    radicado_id: UUID,
    entrada: DevolucionRadicadoEntrada,
    uow: Uow,
    deps: Deps,
    contexto: Contexto,
) -> RadicadoSalida:
    radicado = await radicacion.devolver(
        uow, deps.avisos, contexto, radicado_id, entrada.motivo, deps.reloj.ahora()
    )
    return RadicadoSalida.desde(radicado)


# -- enlaces de los proveedores --------------------------------------------------------------


@router.get("/radicacion/enlaces", response_model=list[EnlaceRadicacionSalida])
async def enlaces(uow: Uow, deps: Deps, contexto: Contexto) -> list[EnlaceRadicacionSalida]:
    return [
        EnlaceRadicacionSalida.desde(e)
        for e in await radicacion.enlaces(uow, contexto, deps.reloj.ahora())
    ]


@router.post("/radicacion/enlaces", response_model=EnlaceCreadoSalida, status_code=201)
async def crear_enlace(
    entrada: EnlaceRadicacionEntrada, uow: Uow, deps: Deps, contexto: Contexto
) -> EnlaceCreadoSalida:
    creado = await radicacion.crear_enlace(
        uow,
        deps.avisos,
        contexto,
        entrada.proveedor_id,
        entrada.correo,
        entrada.dias,
        deps.reloj.ahora(),
    )
    return EnlaceCreadoSalida.desde(creado)


@router.delete("/radicacion/enlaces/{enlace_id}", status_code=204)
async def revocar_enlace(enlace_id: UUID, uow: Uow, deps: Deps, contexto: Contexto) -> None:
    await radicacion.revocar_enlace(uow, contexto, enlace_id, deps.reloj.ahora())


# -- página pública del proveedor ------------------------------------------------------------


@publico.get("/publico/radicacion/{token}", response_model=PortalProveedorSalida)
async def portal(token: Token, uow: Uow, deps: Deps) -> PortalProveedorSalida:
    return PortalProveedorSalida.desde(await radicacion.portal(uow, token, deps.reloj.ahora()))


@publico.post(
    "/publico/radicacion/{token}", response_model=RadicadoProveedorSalida, status_code=201
)
async def radicar_como_proveedor(
    token: Token,
    uow: Uow,
    deps: Deps,
    tipo: Annotated[TipoDocumentoProveedor, Form()],
    documento: Annotated[UploadFile | None, File()] = None,
    factura: Annotated[UploadFile | None, File()] = None,
    numero: Annotated[str | None, Form(max_length=50)] = None,
    fecha_emision: Annotated[date | None, Form(alias="fechaEmision")] = None,
    fecha_vencimiento: Annotated[date | None, Form(alias="fechaVencimiento")] = None,
    valor: Annotated[int | None, Form(gt=0)] = None,
    concepto: Annotated[str | None, Form(max_length=500)] = None,
) -> RadicadoProveedorSalida:
    radicado = await radicacion.radicar_como_proveedor(
        uow,
        deps.almacen,
        deps.lector_factura,
        deps.notificaciones,
        token,
        tipo,
        await _archivos(documento, factura, deps.archivo_max_bytes),
        _digitado(tipo, numero, fecha_emision, fecha_vencimiento, valor, concepto),
        deps.archivo_max_bytes,
        deps.hoy(),
        deps.reloj.ahora(),
    )
    return RadicadoProveedorSalida.desde(radicado)
