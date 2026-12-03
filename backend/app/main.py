"""Fábrica de la aplicación FastAPI."""

import asyncio
import contextlib
import logging
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from typing import Any
from zoneinfo import ZoneInfo

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from psycopg import errors as pg_errors

from app.api.deps import Dependencias, ParametrosCorreo, ParametrosPagos, ParametrosPorteria
from app.api.v1 import (
    censo,
    configuracion,
    conjunto,
    cuenta,
    eventos,
    llamadas,
    parqueaderos,
    plataforma,
    porteria,
    push,
    registros,
    residentes,
    trasteos,
    visitas,
)
from app.application.avisos import Avisos, despachar_correos
from app.application.cobros import Pasarela, anonimizar_cobros, conciliar_pagos_wompi
from app.application.parqueaderos import (
    alertar_tiempos_excedidos,
    finalizar_prestamos,
    vencer_asignaciones_sorteo,
    vencer_avisos_llegada,
)
from app.application.registros import recordar_vencimientos
from app.application.residentes import cerrar_arriendos_vencidos
from app.application.tiempo_real import Difusion
from app.application.visitas import anonimizar_visitantes, vencer_visitas
from app.core.config import Settings, obtener_settings
from app.core.errores import ErrorDominio
from app.domain.puertos import UnidadDeTrabajo
from app.infrastructure.aws.almacen_s3 import AlmacenS3
from app.infrastructure.aws.correo_ses import EnviadorSes
from app.infrastructure.aws.llamadas_chime import ProveedorLlamadasChime
from app.infrastructure.aws.secretos import AlmacenSecretosManager
from app.infrastructure.cognito.proveedor import ProveedorIdentidadCognito
from app.infrastructure.cognito.verificador import (
    ProveedorLlavesJwks,
    VerificadorAccessTokenCognito,
)
from app.infrastructure.db.oyente import OyenteEventosPostgres
from app.infrastructure.db.pool import crear_pool
from app.infrastructure.push.web_push import CanalWebPush
from app.infrastructure.reloj import RelojSistema
from app.infrastructure.repositories.postgres import UnidadDeTrabajoPostgres
from app.infrastructure.wompi.cliente import PasarelaWompiHttp

_log = logging.getLogger("tucasa")


def dependencias_de_produccion(settings: Settings) -> Dependencias:
    difusion = Difusion()
    return Dependencias(
        pool=crear_pool(settings.dsn, settings.db_pool_min, settings.db_pool_max),
        verificador_tokens=VerificadorAccessTokenCognito(
            ProveedorLlavesJwks(settings.cognito_jwks_url),
            issuer=settings.cognito_issuer,
            client_id=settings.cognito_app_client_id,
        ),
        proveedor_identidad=ProveedorIdentidadCognito(
            settings.aws_region, settings.cognito_user_pool_id
        ),
        reloj=RelojSistema(),
        almacen=AlmacenS3(settings.aws_region, settings.s3_bucket, settings.s3_endpoint_url),
        enviador_correo=EnviadorSes(settings.aws_region, settings.ses_remitente),
        avisos=Avisos(settings.app_url),
        correo=ParametrosCorreo(
            intervalo_segundos=settings.correo_intervalo_segundos,
            lote=settings.correo_lote,
            max_intentos=settings.correo_max_intentos,
            despachar_en_segundo_plano=settings.despachar_correos,
        ),
        archivo_max_bytes=settings.archivo_max_bytes,
        push=CanalWebPush(
            settings.vapid_llave_publica,
            settings.vapid_llave_privada.get_secret_value(),
            settings.vapid_contacto,
            settings.push_timeout_segundos,
        ),
        llamadas=ProveedorLlamadasChime(settings.aws_region),
        porteria=ParametrosPorteria(
            intentos_por_minuto=settings.porteria_intentos_por_minuto,
            timbre_segundos=settings.llamada_timbre_segundos,
        ),
        zona_horaria=ZoneInfo(settings.zona_horaria),
        secretos=AlmacenSecretosManager(
            settings.aws_region, settings.secretos_prefijo, settings.secretos_endpoint_url
        ),
        wompi=PasarelaWompiHttp(
            settings.wompi_url_pruebas,
            settings.wompi_url_produccion,
            settings.wompi_url_checkout,
            settings.wompi_timeout_segundos,
        ),
        pagos=ParametrosPagos(
            minutos_enlace=settings.wompi_minutos_enlace,
            sse_keepalive_segundos=settings.sse_keepalive_segundos,
            sse_max_segundos=settings.sse_max_segundos,
        ),
        difusion=difusion,
        oyente=OyenteEventosPostgres(settings.dsn, difusion),
        mfa_cache_segundos=settings.mfa_cache_segundos,
    )


async def despachar_cola(dependencias: Dependencias) -> int:
    """Envía un lote de la cola de correos en su propia transacción."""
    async with dependencias.pool.connection() as conexion, conexion.transaction():
        return await despachar_correos(
            UnidadDeTrabajoPostgres(conexion),
            dependencias.enviador_correo,
            dependencias.almacen,
            dependencias.reloj,
            dependencias.correo.lote,
            dependencias.correo.max_intentos,
        )


async def ejecutar_tareas_periodicas(dependencias: Dependencias) -> dict[str, int]:
    """Cada tarea corre en su propia transacción: si una falla, las demás siguen."""
    ahora = dependencias.reloj.ahora()
    motor = dependencias.motor
    tareas: dict[str, Callable[[UnidadDeTrabajo], Awaitable[int]]] = {
        "solicitudesVencidas": lambda uow: motor.vencer(uow, ahora),
        "recordatoriosSolicitudes": lambda uow: motor.recordar(uow, ahora),
        "arriendosCerrados": lambda uow: cerrar_arriendos_vencidos(
            uow, dependencias.proveedor_identidad, dependencias.avisos, ahora.date(), ahora
        ),
        "recordatoriosMascotas": lambda uow: recordar_vencimientos(
            uow, dependencias.avisos, ahora.date()
        ),
        "visitasVencidas": lambda uow: vencer_visitas(uow, ahora),
        "datosVisitantesAnonimizados": lambda uow: anonimizar_visitantes(uow, ahora),
        "tiemposExcedidos": lambda uow: alertar_tiempos_excedidos(
            uow, dependencias.notificaciones, ahora
        ),
        "avisosLlegadaVencidos": lambda uow: vencer_avisos_llegada(uow, ahora),
        "prestamosFinalizados": lambda uow: finalizar_prestamos(uow, ahora),
        "asignacionesSorteoVencidas": lambda uow: vencer_asignaciones_sorteo(
            uow, dependencias.hoy(), ahora
        ),
        "pagosWompiConciliados": lambda uow: conciliar_pagos_wompi(
            uow,
            dependencias.reloj,
            dependencias.notificaciones,
            Pasarela(
                wompi=dependencias.wompi,
                secretos=dependencias.secretos,
                minutos_enlace=dependencias.pagos.minutos_enlace,
            ),
            ahora,
        ),
        "placasParqueaderoAnonimizadas": lambda uow: anonimizar_cobros(uow, ahora),
    }
    resultado: dict[str, int] = {}
    for nombre, tarea in tareas.items():
        try:
            async with dependencias.pool.connection() as conexion, conexion.transaction():
                resultado[nombre] = await tarea(UnidadDeTrabajoPostgres(conexion))
        except Exception:
            _log.exception("Falló la tarea periódica %s", nombre)
            resultado[nombre] = -1
    resultado["correosEnviados"] = await despachar_cola(dependencias)
    return resultado


async def _despachador(dependencias: Dependencias) -> None:
    while True:
        try:
            await despachar_cola(dependencias)
        except Exception:
            _log.exception("Falló el despacho de la cola de correos")
        await asyncio.sleep(dependencias.correo.intervalo_segundos)


def _construir(app: FastAPI) -> FastAPI:
    """Rutas y manejadores de error, comunes a la app real y a la exportación del contrato."""

    @app.exception_handler(ErrorDominio)
    async def manejar_error_dominio(_: Request, error: ErrorDominio) -> JSONResponse:
        return JSONResponse(
            status_code=error.estado_http,
            content={"codigo": error.codigo, "mensaje": error.mensaje},
        )

    @app.exception_handler(pg_errors.UniqueViolation)
    async def manejar_duplicado(_: Request, __: pg_errors.UniqueViolation) -> JSONResponse:
        return JSONResponse(
            status_code=409,
            content={"codigo": "DATO_DUPLICADO", "mensaje": "El registro ya existe"},
        )

    @app.get("/health", tags=["operacion"])
    async def salud(request: Request) -> dict[str, str]:
        dependencias: Dependencias = request.app.state.dependencias
        async with dependencias.pool.connection() as conexion:
            await conexion.execute("SELECT 1")
        return {"estado": "ok"}

    for router in (
        cuenta.router,
        plataforma.router,
        conjunto.router,
        censo.router,
        configuracion.router,
        residentes.router,
        registros.router,
        push.router,
        visitas.router,
        porteria.router,
        trasteos.router,
        llamadas.router,
        parqueaderos.router,
        eventos.router,
    ):
        app.include_router(router, prefix="/api/v1")
    return app


_TITULO = "tuCasa API"
_VERSION = "1.0.0"


def crear_app(dependencias: Dependencias, cors_origins: list[str]) -> FastAPI:
    @asynccontextmanager
    async def ciclo_de_vida(app: FastAPI) -> AsyncIterator[None]:
        await dependencias.pool.open(wait=True)
        await dependencias.oyente.iniciar()
        tarea = (
            asyncio.create_task(_despachador(dependencias))
            if dependencias.correo.despachar_en_segundo_plano
            else None
        )
        try:
            yield
        finally:
            if tarea is not None:
                tarea.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await tarea
            await dependencias.oyente.detener()
            await dependencias.pool.close()

    app = FastAPI(title=_TITULO, version=_VERSION, lifespan=ciclo_de_vida)
    app.state.dependencias = dependencias
    app.add_middleware(
        CORSMiddleware,
        allow_origins=cors_origins,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["Authorization", "Content-Type", "X-Conjunto-Id"],
    )
    return _construir(app)


def contrato_openapi() -> dict[str, Any]:
    """Esquema OpenAPI sin conectarse a nada: lo usa el frontend para generar su cliente."""
    return _construir(FastAPI(title=_TITULO, version=_VERSION)).openapi()


def crear_app_de_produccion() -> FastAPI:
    settings = obtener_settings()
    return crear_app(dependencias_de_produccion(settings), settings.cors_origins)
