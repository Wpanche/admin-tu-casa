"""Datos del conjunto activo (encabezado ``X-Conjunto-Id``)."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, File, Header, Response, UploadFile

from app.api.archivos import leer_limitado
from app.api.deps import Contexto, Deps, Uow, requiere_roles
from app.api.schemas.esquemas import ConjuntoSalida, MiembroSalida, UnidadSalida
from app.application import conjuntos, logo_conjunto, unidades, usuarios, vitrina
from app.domain.entidades import ContextoConjunto
from app.domain.enums import Rol

router = APIRouter(tags=["conjunto"])

SoloAdmin = Annotated[ContextoConjunto, Depends(requiere_roles(Rol.ADMIN))]


@router.get("/conjunto", response_model=ConjuntoSalida)
async def conjunto_actual(uow: Uow, contexto: Contexto) -> ConjuntoSalida:
    return ConjuntoSalida.desde(
        await conjuntos.obtener_conjunto(uow, contexto.conjunto_id),
        await vitrina.identidad_portal(uow, contexto.conjunto_id),
    )


@router.get(
    "/conjunto/logo",
    responses={200: {"content": {"image/png": {}, "image/jpeg": {}}}, 304: {}},
    response_class=Response,
)
async def logo(
    uow: Uow,
    deps: Deps,
    contexto: Contexto,
    si_cambio: Annotated[str | None, Header(alias="If-None-Match")] = None,
) -> Response:
    """Logo del conjunto activo para el portal; 404 si no tiene. Se revalida con ETag."""
    leido = await logo_conjunto.obtener(uow, deps.almacen, contexto.conjunto_id)
    etiqueta = f'"{leido.version}"'
    cabeceras = {
        "ETag": etiqueta,
        "Cache-Control": "private, no-cache",
        "X-Content-Type-Options": "nosniff",
    }
    if si_cambio == etiqueta:
        return Response(status_code=304, headers=cabeceras)
    return Response(leido.contenido, media_type=leido.tipo_contenido, headers=cabeceras)


@router.put("/conjunto/logo", status_code=204)
async def cambiar_logo(
    uow: Uow, deps: Deps, contexto: SoloAdmin, logo: Annotated[UploadFile, File()]
) -> None:
    contenido = await leer_limitado(logo, logo_conjunto.MAX_BYTES_LOGO)
    await logo_conjunto.cambiar(
        uow,
        deps.almacen,
        deps.imagenes,
        contexto,
        (logo.filename or "logo", contenido),
        deps.reloj.ahora(),
    )


@router.delete("/conjunto/logo", status_code=204)
async def quitar_logo(uow: Uow, deps: Deps, contexto: SoloAdmin) -> None:
    await logo_conjunto.quitar(uow, deps.almacen, contexto)


@router.get("/unidades", response_model=list[UnidadSalida])
async def listar_unidades(uow: Uow, contexto: Contexto) -> list[UnidadSalida]:
    return [UnidadSalida.desde(u) for u in await unidades.listar_unidades(uow, contexto)]


@router.get("/unidades/{unidad_id}", response_model=UnidadSalida)
async def obtener_unidad(unidad_id: UUID, uow: Uow, contexto: Contexto) -> UnidadSalida:
    return UnidadSalida.desde(await unidades.obtener_unidad(uow, contexto, unidad_id))


@router.get("/usuarios", response_model=list[MiembroSalida])
async def listar_usuarios(uow: Uow, contexto: SoloAdmin) -> list[MiembroSalida]:
    miembros = await usuarios.listar_miembros(uow, contexto)
    suprimidos = await usuarios.correos_suprimidos(uow, miembros)
    return [MiembroSalida.desde(m, suprimidos) for m in miembros]


@router.post("/usuarios/{membresia_id}/quitar-supresion-correo", status_code=204)
async def quitar_supresion_correo(membresia_id: UUID, uow: Uow, contexto: SoloAdmin) -> None:
    """Vuelve a enviar correos a la persona (su dirección rebotó o se quejó y ya la corrigió)."""
    await usuarios.quitar_supresion_de_miembro(uow, contexto, membresia_id)


@router.post("/usuarios/{membresia_id}/reenviar-invitacion", status_code=204)
async def reenviar_invitacion(
    membresia_id: UUID, uow: Uow, deps: Deps, contexto: SoloAdmin
) -> None:
    await usuarios.reenviar_invitacion(uow, deps.proveedor_identidad, contexto, membresia_id)


@router.post("/usuarios/{membresia_id}/restablecer-contrasena", status_code=204)
async def restablecer_contrasena(
    membresia_id: UUID, uow: Uow, deps: Deps, contexto: SoloAdmin
) -> None:
    await usuarios.restablecer_contrasena(uow, deps.proveedor_identidad, contexto, membresia_id)


@router.post("/usuarios/{membresia_id}/restablecer-mfa", status_code=204)
async def restablecer_mfa(membresia_id: UUID, uow: Uow, deps: Deps, contexto: SoloAdmin) -> None:
    sub = await usuarios.restablecer_mfa(uow, deps.proveedor_identidad, contexto, membresia_id)
    deps.verificador_mfa.olvidar(sub)


@router.post("/usuarios/{membresia_id}/desactivar", status_code=204)
async def desactivar(membresia_id: UUID, uow: Uow, deps: Deps, contexto: SoloAdmin) -> None:
    await usuarios.desactivar_membresia(
        uow,
        deps.proveedor_identidad,
        deps.motor,
        deps.avisos,
        contexto,
        membresia_id,
        deps.hoy(),
        deps.reloj.ahora(),
    )


@router.post("/usuarios/{membresia_id}/reactivar", status_code=204)
async def reactivar(membresia_id: UUID, uow: Uow, deps: Deps, contexto: SoloAdmin) -> None:
    await usuarios.reactivar_membresia(
        uow, deps.proveedor_identidad, contexto, membresia_id, deps.hoy()
    )
