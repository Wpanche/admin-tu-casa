"""Datos del conjunto activo (encabezado ``X-Conjunto-Id``)."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends

from app.api.deps import Contexto, Deps, Uow, requiere_roles
from app.api.schemas.esquemas import ConjuntoSalida, MiembroSalida, UnidadSalida
from app.application import conjuntos, unidades, usuarios
from app.domain.entidades import ContextoConjunto
from app.domain.enums import Rol

router = APIRouter(tags=["conjunto"])

SoloAdmin = Annotated[ContextoConjunto, Depends(requiere_roles(Rol.ADMIN))]


@router.get("/conjunto", response_model=ConjuntoSalida)
async def conjunto_actual(uow: Uow, contexto: Contexto) -> ConjuntoSalida:
    return ConjuntoSalida.desde(await conjuntos.obtener_conjunto(uow, contexto.conjunto_id))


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
