"""Vitrina pública del conjunto: edición en el portal y lectura sin sesión (README, 6.28)."""

from typing import Annotated
from urllib.parse import quote
from uuid import UUID

from fastapi import APIRouter, File, Form, Path, Response, UploadFile

from app.api.archivos import leer_limitado
from app.api.deps import Contexto, Deps, Uow
from app.api.schemas.vitrina import (
    OrdenFotosEntrada,
    VacanteEntrada,
    VitrinaEntrada,
    VitrinaPublicaSalida,
    VitrinaSalida,
)
from app.application import anuncios, licitaciones, logo_conjunto, vitrina

router = APIRouter(tags=["vitrina"])
publico = APIRouter(tags=["publico"])

DireccionWeb = Annotated[str, Path(min_length=3, max_length=60, pattern=r"^[A-Za-z0-9-]+$")]
# Las fotos públicas cambian de id si se reemplazan: pueden quedar en cache un día.
# Corto: una foto retirada o de un anuncio que dejó de publicarse no debe seguir en cachés.
_CACHE_FOTO_PUBLICA = "public, max-age=300, must-revalidate"


@router.get("/vitrina", response_model=VitrinaSalida)
async def consultar(uow: Uow, contexto: Contexto) -> VitrinaSalida:
    return VitrinaSalida.desde(await vitrina.consultar(uow, contexto))


@router.put("/vitrina", response_model=VitrinaSalida)
async def guardar(
    entrada: VitrinaEntrada, uow: Uow, deps: Deps, contexto: Contexto
) -> VitrinaSalida:
    vista = await vitrina.guardar(
        uow,
        contexto,
        vitrina.DatosVitrina(
            direccion_web=entrada.direccion_web,
            publicada=entrada.publicada,
            descripcion=entrada.descripcion,
            servicios=entrada.servicios,
            mostrar_direccion=entrada.mostrar_direccion,
            correo_contacto=entrada.correo_contacto,
            telefono_contacto=entrada.telefono_contacto,
            horario_atencion=entrada.horario_atencion,
            sector=entrada.sector,
            documentos_publicos=entrada.documentos_publicos,
            color_principal=entrada.color_principal,
            lema=entrada.lema,
            foto_portada_id=entrada.foto_portada_id,
            whatsapp_contacto=entrada.whatsapp_contacto,
            anio_construccion=entrada.anio_construccion,
            mostrar_total_unidades=entrada.mostrar_total_unidades,
            usar_color_en_portal=entrada.usar_color_en_portal,
            enviados=frozenset(entrada.model_fields_set),
        ),
        deps.reloj.ahora(),
    )
    return VitrinaSalida.desde(vista)


@router.post("/vitrina/fotos", response_model=VitrinaSalida, status_code=201)
async def agregar_foto(
    uow: Uow,
    deps: Deps,
    contexto: Contexto,
    descripcion: Annotated[str, Form(max_length=150)],
    foto: Annotated[UploadFile, File()],
) -> VitrinaSalida:
    vista = await vitrina.agregar_foto(
        uow,
        deps.almacen,
        deps.imagenes,
        contexto,
        descripcion,
        (foto.filename or "foto", await leer_limitado(foto, deps.archivo_max_bytes)),
        deps.archivo_max_bytes,
        deps.reloj.ahora(),
    )
    return VitrinaSalida.desde(vista)


@router.put("/vitrina/banner", response_model=VitrinaSalida)
async def poner_banner(
    uow: Uow, deps: Deps, contexto: Contexto, imagen: Annotated[UploadFile, File()]
) -> VitrinaSalida:
    """Imagen de portada de la página pública; reemplaza la anterior."""
    vista = await vitrina.cambiar_banner(
        uow,
        deps.almacen,
        deps.imagenes,
        contexto,
        (imagen.filename or "portada", await leer_limitado(imagen, deps.archivo_max_bytes)),
        deps.archivo_max_bytes,
    )
    return VitrinaSalida.desde(vista)


@router.delete("/vitrina/banner", response_model=VitrinaSalida)
async def quitar_banner(uow: Uow, deps: Deps, contexto: Contexto) -> VitrinaSalida:
    vista = await vitrina.cambiar_banner(
        uow, deps.almacen, deps.imagenes, contexto, None, deps.archivo_max_bytes
    )
    return VitrinaSalida.desde(vista)


@router.get(
    "/vitrina/banner",
    responses={200: {"content": {"image/png": {}, "image/jpeg": {}}}},
    response_class=Response,
)
async def banner(uow: Uow, deps: Deps, contexto: Contexto) -> Response:
    leida = await vitrina.banner_interno(uow, deps.almacen, contexto)
    return Response(
        leida.contenido,
        media_type=leida.tipo_contenido,
        headers={"Cache-Control": "private, no-store"},
    )


@router.put("/vitrina/fotos/orden", response_model=VitrinaSalida)
async def ordenar_fotos(entrada: OrdenFotosEntrada, uow: Uow, contexto: Contexto) -> VitrinaSalida:
    return VitrinaSalida.desde(await vitrina.ordenar_fotos(uow, contexto, entrada.ids))


@router.get("/vitrina/fotos/{foto_id}")
async def foto(foto_id: UUID, uow: Uow, deps: Deps, contexto: Contexto) -> Response:
    leida = await vitrina.foto_interna(uow, deps.almacen, contexto, foto_id)
    return Response(
        leida.contenido,
        media_type=leida.tipo_contenido,
        headers={"Cache-Control": "private, no-store"},
    )


@router.delete("/vitrina/fotos/{foto_id}", response_model=VitrinaSalida)
async def quitar_foto(foto_id: UUID, uow: Uow, deps: Deps, contexto: Contexto) -> VitrinaSalida:
    return VitrinaSalida.desde(await vitrina.quitar_foto(uow, deps.almacen, contexto, foto_id))


@router.post("/vitrina/vacantes", response_model=VitrinaSalida, status_code=201)
async def crear_vacante(
    entrada: VacanteEntrada, uow: Uow, deps: Deps, contexto: Contexto
) -> VitrinaSalida:
    vista = await vitrina.crear_vacante(
        uow, contexto, entrada.datos(), deps.hoy(), deps.reloj.ahora()
    )
    return VitrinaSalida.desde(vista)


@router.put("/vitrina/vacantes/{vacante_id}", response_model=VitrinaSalida)
async def actualizar_vacante(
    vacante_id: UUID, entrada: VacanteEntrada, uow: Uow, deps: Deps, contexto: Contexto
) -> VitrinaSalida:
    vista = await vitrina.actualizar_vacante(
        uow, contexto, vacante_id, entrada.datos(), deps.hoy(), deps.reloj.ahora()
    )
    return VitrinaSalida.desde(vista)


@router.post("/vitrina/vacantes/{vacante_id}/cierre", response_model=VitrinaSalida)
async def cerrar_vacante(
    vacante_id: UUID, uow: Uow, deps: Deps, contexto: Contexto
) -> VitrinaSalida:
    return VitrinaSalida.desde(
        await vitrina.cerrar_vacante(uow, contexto, vacante_id, deps.reloj.ahora())
    )


# -- público, sin sesión ------------------------------------------------------------------------


@publico.get("/publico/conjuntos/{direccion_web}", response_model=VitrinaPublicaSalida)
async def publica(direccion_web: DireccionWeb, uow: Uow, deps: Deps) -> VitrinaPublicaSalida:
    vista = await vitrina.publica(uow, direccion_web, deps.hoy())
    ahora = deps.reloj.ahora()
    return VitrinaPublicaSalida.desde(
        vista,
        await licitaciones.publicas(uow, vista.conjunto.id, ahora),
        await anuncios.publicos(uow, vista.conjunto.id, ahora),
        await logo_conjunto.version(uow, vista.conjunto.id),
    )


@publico.get(
    "/publico/conjuntos/{direccion_web}/logo",
    responses={200: {"content": {"image/png": {}, "image/jpeg": {}}}},
    response_class=Response,
)
async def logo_publico(direccion_web: DireccionWeb, uow: Uow, deps: Deps) -> Response:
    """Logo de la página pública. El enlace lleva la versión (``?v=``): puede guardarse un día."""
    leido = await vitrina.logo_publico(uow, deps.almacen, direccion_web)
    return Response(
        leido.contenido,
        media_type=leido.tipo_contenido,
        headers={"Cache-Control": "public, max-age=86400", "X-Content-Type-Options": "nosniff"},
    )


@publico.get(
    "/publico/conjuntos/{direccion_web}/banner",
    responses={200: {"content": {"image/png": {}, "image/jpeg": {}}}},
    response_class=Response,
)
async def banner_publico(direccion_web: DireccionWeb, uow: Uow, deps: Deps) -> Response:
    """Portada de la página pública. El enlace lleva la versión (``?v=``): puede guardarse un
    día."""
    leida = await vitrina.banner_publico(uow, deps.almacen, direccion_web)
    return Response(
        leida.contenido,
        media_type=leida.tipo_contenido,
        headers={"Cache-Control": "public, max-age=86400", "X-Content-Type-Options": "nosniff"},
    )


@publico.get(
    "/publico/conjuntos/{direccion_web}/documentos/{documento_id}",
    responses={200: {"content": {"application/pdf": {}}}},
    response_class=Response,
)
async def documento_publico(
    direccion_web: DireccionWeb, documento_id: UUID, uow: Uow, deps: Deps
) -> Response:
    """Documento que la administración publicó (reglamento, manual de convivencia)."""
    documento, contenido = await vitrina.documento_publico(
        uow, deps.almacen, direccion_web, documento_id
    )
    nombre = quote(
        f"{documento.titulo}.pdf"
        if documento.archivo.tipo_contenido == "application/pdf"
        else documento.archivo.nombre
    )
    return Response(
        contenido,
        media_type=documento.archivo.tipo_contenido,
        headers={
            "Cache-Control": _CACHE_FOTO_PUBLICA,
            "X-Content-Type-Options": "nosniff",
            "Content-Disposition": f"inline; filename*=UTF-8''{nombre}",
        },
    )


@publico.get("/publico/conjuntos/{direccion_web}/fotos/{foto_id}")
async def foto_publica(
    direccion_web: DireccionWeb, foto_id: UUID, uow: Uow, deps: Deps
) -> Response:
    leida = await vitrina.foto_publica(uow, deps.almacen, direccion_web, foto_id)
    return Response(
        leida.contenido,
        media_type=leida.tipo_contenido,
        headers={"Cache-Control": _CACHE_FOTO_PUBLICA, "X-Content-Type-Options": "nosniff"},
    )
