"""Fábrica de la aplicación FastAPI."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from psycopg import errors as pg_errors

from app.api.deps import Dependencias
from app.api.v1 import conjunto, cuenta, plataforma
from app.core.config import Settings, obtener_settings
from app.core.errores import ErrorDominio
from app.infrastructure.cognito.proveedor import ProveedorIdentidadCognito
from app.infrastructure.cognito.verificador import (
    ProveedorLlavesJwks,
    VerificadorAccessTokenCognito,
)
from app.infrastructure.db.pool import crear_pool
from app.infrastructure.reloj import RelojSistema


def dependencias_de_produccion(settings: Settings) -> Dependencias:
    return Dependencias(
        pool=crear_pool(str(settings.database_url), settings.db_pool_min, settings.db_pool_max),
        verificador_tokens=VerificadorAccessTokenCognito(
            ProveedorLlavesJwks(settings.cognito_jwks_url),
            issuer=settings.cognito_issuer,
            client_id=settings.cognito_app_client_id,
        ),
        proveedor_identidad=ProveedorIdentidadCognito(
            settings.aws_region, settings.cognito_user_pool_id
        ),
        reloj=RelojSistema(),
        mfa_cache_segundos=settings.mfa_cache_segundos,
    )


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

    for router in (cuenta.router, plataforma.router, conjunto.router):
        app.include_router(router, prefix="/api/v1")
    return app


_TITULO = "tuCasa API"
_VERSION = "1.0.0"


def crear_app(dependencias: Dependencias, cors_origins: list[str]) -> FastAPI:
    @asynccontextmanager
    async def ciclo_de_vida(app: FastAPI) -> AsyncIterator[None]:
        await dependencias.pool.open(wait=True)
        try:
            yield
        finally:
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
