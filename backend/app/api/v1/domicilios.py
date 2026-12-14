"""Integración abierta de domicilios (Fase 18): consola de plataforma, vistas del conjunto y
las rutas firmadas que llaman las apps de domicilios."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query, Request, Response

from app.api.deps import Contexto, Deps, SuperAdmin, Uow
from app.api.schemas.domicilios import (
    AppConSecretoSalida,
    AppDomiciliosEntrada,
    AppDomiciliosSalida,
    AppEnConjuntoSalida,
    CanjeSalida,
    CodigoVinculacionSalida,
    DomicilioSalida,
    EsperaEntrada,
    EventoDomiciliosSalida,
    IngresoDomicilioEntrada,
    ResultadoEventoSalida,
    VinculacionEntrada,
    VinculacionSalida,
)
from app.application import domicilios
from app.core.errores import CuerpoDemasiadoGrande, ServicioNoDisponible
from app.domain.domicilios import DomicilioEsperado
from app.domain.entidades import ContextoConjunto
from app.domain.enums import EstadoAppDomicilios
from app.domain.puertos_domicilios import ProveedorDomicilios

router = APIRouter(tags=["domicilios"])

_PLATAFORMA = "/plataforma/domicilios"
_INTEGRACION = "/integraciones/domicilios"
# Tamaño máximo del cuerpo de una petición firmada de una app (README, contrato estándar).
MAX_BYTES_EVENTO = 64 * 1024


def _proveedor(deps: Deps) -> ProveedorDomicilios:
    if deps.domicilios is None:
        raise ServicioNoDisponible(
            "DOMICILIOS_NO_CONFIGURADO", "La integración de domicilios no está disponible"
        )
    return deps.domicilios


def _demasiado_grande() -> CuerpoDemasiadoGrande:
    return CuerpoDemasiadoGrande(
        "CUERPO_DEMASIADO_GRANDE", f"El cuerpo supera el máximo de {MAX_BYTES_EVENTO} bytes"
    )


async def _cuerpo_limitado(request: Request) -> bytes:
    """Lee el cuerpo por partes y corta en cuanto pasa del máximo, sin cargarlo completo."""
    declarado = request.headers.get("content-length", "")
    if declarado.isdigit() and int(declarado) > MAX_BYTES_EVENTO:
        raise _demasiado_grande()
    partes = bytearray()
    async for parte in request.stream():
        partes.extend(parte)
        if len(partes) > MAX_BYTES_EVENTO:
            raise _demasiado_grande()
    return bytes(partes)


def _salida(d: DomicilioEsperado, contexto: ContextoConjunto) -> DomicilioSalida:
    return DomicilioSalida.desde_dominio(d, domicilios.ve_documento(contexto))


# -- plataforma (SUPER_ADMIN) -------------------------------------------------------------


@router.get(f"{_PLATAFORMA}/apps", response_model=list[AppDomiciliosSalida])
async def apps(uow: Uow, _: SuperAdmin) -> list[AppDomiciliosSalida]:
    return [AppDomiciliosSalida.desde(a) for a in await domicilios.apps(uow)]


@router.post(f"{_PLATAFORMA}/apps", response_model=AppConSecretoSalida, status_code=201)
async def crear_app(
    uow: Uow, deps: Deps, super_admin: SuperAdmin, entrada: AppDomiciliosEntrada
) -> AppConSecretoSalida:
    return AppConSecretoSalida.desde(
        await domicilios.crear_app(
            uow,
            deps.secretos,
            super_admin,
            entrada.nombre,
            entrada.url_eventos,
            deps.reloj.ahora(),
        )
    )


@router.put(f"{_PLATAFORMA}/apps/{{app_id}}", response_model=AppDomiciliosSalida)
async def actualizar_app(
    app_id: UUID, uow: Uow, super_admin: SuperAdmin, entrada: AppDomiciliosEntrada
) -> AppDomiciliosSalida:
    return AppDomiciliosSalida.desde(
        await domicilios.actualizar_app(
            uow, super_admin, app_id, entrada.nombre, entrada.url_eventos
        )
    )


@router.post(f"{_PLATAFORMA}/apps/{{app_id}}/suspension", response_model=AppDomiciliosSalida)
async def suspender_app(app_id: UUID, uow: Uow, super_admin: SuperAdmin) -> AppDomiciliosSalida:
    return AppDomiciliosSalida.desde(
        await domicilios.cambiar_estado_app(
            uow, super_admin, app_id, EstadoAppDomicilios.SUSPENDIDO
        )
    )


@router.post(f"{_PLATAFORMA}/apps/{{app_id}}/activacion", response_model=AppDomiciliosSalida)
async def activar_app(app_id: UUID, uow: Uow, super_admin: SuperAdmin) -> AppDomiciliosSalida:
    return AppDomiciliosSalida.desde(
        await domicilios.cambiar_estado_app(uow, super_admin, app_id, EstadoAppDomicilios.ACTIVO)
    )


@router.post(f"{_PLATAFORMA}/apps/{{app_id}}/secreto", response_model=AppConSecretoSalida)
async def rotar_secreto(
    app_id: UUID, uow: Uow, deps: Deps, super_admin: SuperAdmin
) -> AppConSecretoSalida:
    return AppConSecretoSalida.desde(
        await domicilios.rotar_secreto(
            uow, deps.secretos, deps.firmas_domicilios, super_admin, app_id
        )
    )


@router.get(f"{_PLATAFORMA}/eventos", response_model=list[EventoDomiciliosSalida])
async def eventos(
    uow: Uow, _: SuperAdmin, app_id: Annotated[UUID | None, Query(alias="appId")] = None
) -> list[EventoDomiciliosSalida]:
    return [EventoDomiciliosSalida.desde(e) for e in await domicilios.eventos(uow, app_id)]


# -- conjunto -----------------------------------------------------------------------------


@router.get("/domicilios/apps", response_model=list[AppEnConjuntoSalida])
async def apps_del_conjunto(uow: Uow, contexto: Contexto) -> list[AppEnConjuntoSalida]:
    return [AppEnConjuntoSalida.desde(a) for a in await domicilios.apps_del_conjunto(uow, contexto)]


@router.get("/domicilios/vinculaciones", response_model=list[VinculacionSalida])
async def vinculaciones(uow: Uow, contexto: Contexto) -> list[VinculacionSalida]:
    return [VinculacionSalida.desde(v) for v in await domicilios.vinculaciones(uow, contexto)]


@router.post("/domicilios/vinculaciones", response_model=CodigoVinculacionSalida, status_code=201)
async def vincular(
    uow: Uow, deps: Deps, contexto: Contexto, entrada: VinculacionEntrada
) -> CodigoVinculacionSalida:
    resultado = await domicilios.vincular(
        uow, deps.reloj, contexto, entrada.unidad_id, entrada.app_id, entrada.consentimiento
    )
    return CodigoVinculacionSalida(
        vinculacion=VinculacionSalida.desde(resultado.vinculacion), codigo=resultado.codigo
    )


@router.post("/domicilios/vinculaciones/{vinculacion_id}/revocacion", status_code=204)
async def desvincular(vinculacion_id: UUID, uow: Uow, deps: Deps, contexto: Contexto) -> Response:
    await domicilios.desvincular(uow, deps.reloj, contexto, vinculacion_id)
    return Response(status_code=204)


@router.get("/domicilios/esperados", response_model=list[DomicilioSalida])
async def esperados(uow: Uow, deps: Deps, contexto: Contexto) -> list[DomicilioSalida]:
    return [_salida(d, contexto) for d in await domicilios.esperados(uow, deps.reloj, contexto)]


@router.post("/domicilios/esperados", response_model=DomicilioSalida, status_code=201)
async def esperar(
    uow: Uow, deps: Deps, contexto: Contexto, entrada: EsperaEntrada
) -> DomicilioSalida:
    return _salida(await domicilios.esperar(uow, deps.reloj, contexto, entrada.a_datos()), contexto)


@router.post("/domicilios/esperados/{domicilio_id}/cancelacion", response_model=DomicilioSalida)
async def cancelar(domicilio_id: UUID, uow: Uow, contexto: Contexto) -> DomicilioSalida:
    return _salida(await domicilios.cancelar(uow, contexto, domicilio_id), contexto)


@router.post("/domicilios/esperados/{domicilio_id}/ingreso", response_model=DomicilioSalida)
async def registrar_ingreso(
    domicilio_id: UUID,
    uow: Uow,
    deps: Deps,
    contexto: Contexto,
    entrada: IngresoDomicilioEntrada,
) -> DomicilioSalida:
    domicilio, _ = await domicilios.registrar_ingreso(
        uow, deps.reloj, deps.notificaciones, contexto, domicilio_id, entrada.a_datos()
    )
    return _salida(domicilio, contexto)


@router.post("/domicilios/esperados/{domicilio_id}/salida", response_model=DomicilioSalida)
async def registrar_salida(
    domicilio_id: UUID, uow: Uow, deps: Deps, contexto: Contexto
) -> DomicilioSalida:
    return _salida(
        await domicilios.registrar_salida_domicilio(uow, deps.reloj, contexto, domicilio_id),
        contexto,
    )


# -- integración: llamadas firmadas de las apps -------------------------------------------


@router.post(f"{_INTEGRACION}/{{app_id}}/vinculaciones", response_model=CanjeSalida)
async def canjear(app_id: UUID, request: Request, uow: Uow, deps: Deps) -> CanjeSalida:
    """Sin sesión: la autenticidad se verifica con la firma HMAC del cuerpo."""
    identificador = await domicilios.canjear(
        uow,
        _proveedor(deps),
        deps.firmas_domicilios,
        app_id,
        dict(request.headers),
        await _cuerpo_limitado(request),
        deps.reloj.ahora(),
    )
    return CanjeSalida(identificador_entrega=identificador)


@router.post(f"{_INTEGRACION}/{{app_id}}/eventos", response_model=ResultadoEventoSalida)
async def recibir_evento(
    app_id: UUID, request: Request, uow: Uow, deps: Deps
) -> ResultadoEventoSalida:
    """Sin sesión: la autenticidad se verifica con la firma HMAC del cuerpo. Un evento repetido
    responde ``EVENTO_REPETIDO`` sin efectos."""
    return ResultadoEventoSalida.desde(
        await domicilios.recibir_evento(
            uow,
            _proveedor(deps),
            deps.firmas_domicilios,
            deps.notificaciones,
            app_id,
            dict(request.headers),
            await _cuerpo_limitado(request),
            deps.reloj.ahora(),
        )
    )
