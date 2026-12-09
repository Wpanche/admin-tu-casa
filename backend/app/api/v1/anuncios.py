"""Unidades en arriendo y en venta (README, 6.30).

``router`` atiende al propietario que publica y a la administración que revisa; ``publico``
sirve las fotos de los anuncios aprobados en la página del conjunto.
"""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, File, Form, Path, Response, UploadFile

from app.api.archivos import leer_limitado
from app.api.deps import Contexto, Deps, Uow
from app.api.schemas.anuncios import (
    AnuncioDatosEntrada,
    AnuncioSalida,
    MisAnunciosSalida,
    NuevoAnuncioEntrada,
    RechazoAnuncioEntrada,
    RetiroAnuncioEntrada,
)
from app.application import anuncios

router = APIRouter(tags=["anuncios"])
publico = APIRouter(tags=["publico"])

DireccionWeb = Annotated[str, Path(min_length=3, max_length=60, pattern=r"^[A-Za-z0-9-]+$")]
# Una foto no cambia de contenido: si el propietario la reemplaza, cambia su id.
# Corto: una foto retirada o de un anuncio que dejó de publicarse no debe seguir en cachés.
_CACHE_FOTO_PUBLICA = "public, max-age=300, must-revalidate"


@router.get("/anuncios/mios", response_model=MisAnunciosSalida)
async def mios(uow: Uow, contexto: Contexto) -> MisAnunciosSalida:
    return MisAnunciosSalida.desde(await anuncios.mis_anuncios(uow, contexto))


@router.post("/anuncios", response_model=AnuncioSalida, status_code=201)
async def crear(
    entrada: NuevoAnuncioEntrada, uow: Uow, deps: Deps, contexto: Contexto
) -> AnuncioSalida:
    return AnuncioSalida.desde(
        await anuncios.crear(
            uow,
            deps.notificaciones,
            contexto,
            entrada.unidad_id,
            entrada.tipo,
            entrada.datos(),
            deps.reloj.ahora(),
        )
    )


@router.put("/anuncios/{anuncio_id}", response_model=AnuncioSalida)
async def actualizar(
    anuncio_id: UUID, entrada: AnuncioDatosEntrada, uow: Uow, deps: Deps, contexto: Contexto
) -> AnuncioSalida:
    return AnuncioSalida.desde(
        await anuncios.actualizar(
            uow, deps.notificaciones, contexto, anuncio_id, entrada.datos(), deps.reloj.ahora()
        )
    )


@router.post("/anuncios/{anuncio_id}/fotos", response_model=AnuncioSalida, status_code=201)
async def agregar_foto(
    anuncio_id: UUID,
    uow: Uow,
    deps: Deps,
    contexto: Contexto,
    descripcion: Annotated[str, Form(max_length=150)],
    foto: Annotated[UploadFile, File()],
) -> AnuncioSalida:
    return AnuncioSalida.desde(
        await anuncios.agregar_foto(
            uow,
            deps.almacen,
            deps.imagenes,
            deps.notificaciones,
            contexto,
            anuncio_id,
            descripcion,
            (foto.filename or "foto", await leer_limitado(foto, deps.archivo_max_bytes)),
            deps.archivo_max_bytes,
            deps.reloj.ahora(),
        )
    )


@router.get("/anuncios/{anuncio_id}/fotos/{foto_id}")
async def foto(
    anuncio_id: UUID, foto_id: UUID, uow: Uow, deps: Deps, contexto: Contexto
) -> Response:
    leida = await anuncios.foto(uow, deps.almacen, contexto, anuncio_id, foto_id)
    return Response(
        leida.contenido,
        media_type=leida.tipo_contenido,
        headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"},
    )


@router.delete("/anuncios/{anuncio_id}/fotos/{foto_id}", response_model=AnuncioSalida)
async def quitar_foto(
    anuncio_id: UUID, foto_id: UUID, uow: Uow, deps: Deps, contexto: Contexto
) -> AnuncioSalida:
    return AnuncioSalida.desde(
        await anuncios.quitar_foto(
            uow,
            deps.almacen,
            deps.notificaciones,
            contexto,
            anuncio_id,
            foto_id,
            deps.reloj.ahora(),
        )
    )


@router.post("/anuncios/{anuncio_id}/renovacion", response_model=AnuncioSalida)
async def renovar(anuncio_id: UUID, uow: Uow, deps: Deps, contexto: Contexto) -> AnuncioSalida:
    return AnuncioSalida.desde(
        await anuncios.renovar(uow, deps.notificaciones, contexto, anuncio_id, deps.reloj.ahora())
    )


@router.post("/anuncios/{anuncio_id}/retiro", response_model=AnuncioSalida)
async def retirar(
    anuncio_id: UUID, entrada: RetiroAnuncioEntrada, uow: Uow, deps: Deps, contexto: Contexto
) -> AnuncioSalida:
    return AnuncioSalida.desde(
        await anuncios.retirar(
            uow, deps.notificaciones, contexto, anuncio_id, entrada.motivo, deps.reloj.ahora()
        )
    )


# -- administración ---------------------------------------------------------------------------


@router.get("/anuncios", response_model=list[AnuncioSalida])
async def listar(uow: Uow, contexto: Contexto) -> list[AnuncioSalida]:
    return [AnuncioSalida.desde(a) for a in await anuncios.listar(uow, contexto)]


@router.post("/anuncios/{anuncio_id}/aprobacion", response_model=AnuncioSalida)
async def aprobar(anuncio_id: UUID, uow: Uow, deps: Deps, contexto: Contexto) -> AnuncioSalida:
    return AnuncioSalida.desde(
        await anuncios.aprobar(uow, deps.notificaciones, contexto, anuncio_id, deps.reloj.ahora())
    )


@router.post("/anuncios/{anuncio_id}/rechazo", response_model=AnuncioSalida)
async def rechazar(
    anuncio_id: UUID, entrada: RechazoAnuncioEntrada, uow: Uow, deps: Deps, contexto: Contexto
) -> AnuncioSalida:
    return AnuncioSalida.desde(
        await anuncios.rechazar(
            uow, deps.notificaciones, contexto, anuncio_id, entrada.motivo, deps.reloj.ahora()
        )
    )


# -- público, sin sesión ----------------------------------------------------------------------


@publico.get("/publico/conjuntos/{direccion_web}/anuncios/{anuncio_id}/fotos/{foto_id}")
async def foto_publica(
    direccion_web: DireccionWeb, anuncio_id: UUID, foto_id: UUID, uow: Uow, deps: Deps
) -> Response:
    leida = await anuncios.foto_publica(
        uow, deps.almacen, direccion_web, anuncio_id, foto_id, deps.reloj.ahora()
    )
    return Response(
        leida.contenido,
        media_type=leida.tipo_contenido,
        headers={"Cache-Control": _CACHE_FOTO_PUBLICA, "X-Content-Type-Options": "nosniff"},
    )
