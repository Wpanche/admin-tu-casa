"""Ocupantes de las unidades, guardas y estado de las cuentas."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends

from app.api.deps import Contexto, Deps, Uow, requiere_roles
from app.api.schemas.esquemas import MiembroSalida
from app.api.schemas.registros import (
    CambioResidenciaEntrada,
    EstadoCuentaSalida,
    FinArriendoEntrada,
    InvitacionGuardaEntrada,
    InvitacionResidenteEntrada,
    OcupanteSalida,
    ResidenciaUnidadSalida,
    TraspasoPropiedadEntrada,
    VeFinanzasEntrada,
)
from app.application import residencia, residentes
from app.domain.entidades import ContextoConjunto
from app.domain.enums import Rol

router = APIRouter(tags=["residentes"])

SoloAdmin = Annotated[ContextoConjunto, Depends(requiere_roles(Rol.ADMIN))]


@router.get("/unidades/{unidad_id}/ocupantes", response_model=list[OcupanteSalida])
async def ocupantes(unidad_id: UUID, uow: Uow, contexto: Contexto) -> list[OcupanteSalida]:
    return [
        OcupanteSalida.desde(m, con_datos_de_cuenta=residentes.ve_datos_de_cuenta(contexto, m))
        for m in await residentes.ocupantes(uow, contexto, unidad_id)
    ]


@router.post("/unidades/{unidad_id}/ocupantes", response_model=OcupanteSalida, status_code=201)
async def invitar_ocupante(
    unidad_id: UUID,
    uow: Uow,
    deps: Deps,
    contexto: Contexto,
    entrada: InvitacionResidenteEntrada,
) -> OcupanteSalida:
    miembro = await residentes.invitar_residente(
        uow,
        deps.proveedor_identidad,
        deps.avisos,
        contexto,
        unidad_id,
        residentes.Invitacion(
            email=str(entrada.email),
            nombre_completo=entrada.nombre_completo,
            tipo=entrada.tipo,
            reside_en_unidad=entrada.reside_en_unidad,
            fecha_inicio=entrada.fecha_inicio,
            fecha_fin=entrada.fecha_fin,
            hogar_de_id=entrada.hogar_de_id,
        ),
        deps.hoy(),
    )
    return OcupanteSalida.desde(
        miembro, con_datos_de_cuenta=residentes.ve_datos_de_cuenta(contexto, miembro)
    )


@router.post("/unidades/{unidad_id}/traspaso", response_model=list[OcupanteSalida], status_code=201)
async def traspasar_propiedad(
    unidad_id: UUID,
    uow: Uow,
    deps: Deps,
    contexto: SoloAdmin,
    entrada: TraspasoPropiedadEntrada,
) -> list[OcupanteSalida]:
    """Registra la venta: entran los nuevos propietarios y salen los que venden, con su hogar."""
    nuevos = await residentes.traspasar_propiedad(
        uow,
        deps.proveedor_identidad,
        deps.motor,
        deps.avisos,
        contexto,
        unidad_id,
        entrada.salientes,
        [
            residentes.NuevoPropietario(
                email=str(n.email),
                nombre_completo=n.nombre_completo,
                reside_en_unidad=n.reside_en_unidad,
            )
            for n in entrada.nuevos
        ],
        entrada.fecha,
        deps.hoy(),
        deps.reloj.ahora(),
    )
    return [OcupanteSalida.desde(m) for m in nuevos]


@router.post("/ocupantes/{membresia_id}/terminar", status_code=204)
async def terminar_ocupante(membresia_id: UUID, uow: Uow, deps: Deps, contexto: Contexto) -> None:
    await residentes.terminar_ocupante(
        uow,
        deps.proveedor_identidad,
        deps.motor,
        deps.avisos,
        contexto,
        membresia_id,
        deps.hoy(),
        deps.reloj.ahora(),
    )


@router.put("/ocupantes/{membresia_id}/fin-arriendo", response_model=OcupanteSalida)
async def cambiar_fin_arriendo(
    membresia_id: UUID, uow: Uow, deps: Deps, contexto: Contexto, entrada: FinArriendoEntrada
) -> OcupanteSalida:
    """Prorroga (o acorta) el arriendo: el propietario de la unidad o la administración."""
    miembro = await residentes.cambiar_fin_arriendo(
        uow, deps.avisos, contexto, membresia_id, entrada.fecha_fin, deps.hoy()
    )
    return OcupanteSalida.desde(
        miembro, con_datos_de_cuenta=residentes.ve_datos_de_cuenta(contexto, miembro)
    )


@router.put("/ocupantes/{membresia_id}/ve-finanzas", status_code=204)
async def cambiar_ve_finanzas(
    membresia_id: UUID, uow: Uow, contexto: Contexto, entrada: VeFinanzasEntrada
) -> None:
    await residentes.cambiar_ve_finanzas(uow, contexto, membresia_id, entrada.ve_finanzas)


@router.get("/unidades/{unidad_id}/residencia", response_model=ResidenciaUnidadSalida)
async def residencia_de_unidad(
    unidad_id: UUID, uow: Uow, contexto: Contexto
) -> ResidenciaUnidadSalida:
    return ResidenciaUnidadSalida.desde(
        await residencia.residencia_de_unidad(uow, contexto, unidad_id)
    )


@router.put("/ocupantes/{membresia_id}/residencia", status_code=204)
async def cambiar_residencia(
    membresia_id: UUID,
    uow: Uow,
    deps: Deps,
    contexto: SoloAdmin,
    entrada: CambioResidenciaEntrada,
) -> None:
    await residencia.cambiar_residencia(
        uow,
        contexto,
        membresia_id,
        residencia.CambioResidencia(
            reside=entrada.reside_en_unidad,
            motivo=entrada.motivo,
            fecha_efectiva=entrada.fecha_efectiva,
        ),
        deps.hoy(),
    )


@router.post("/usuarios/guardas", response_model=MiembroSalida, status_code=201)
async def invitar_guarda(
    uow: Uow, deps: Deps, contexto: SoloAdmin, entrada: InvitacionGuardaEntrada
) -> MiembroSalida:
    miembro = await residentes.invitar_guarda(
        uow, deps.proveedor_identidad, contexto, str(entrada.email), entrada.nombre_completo
    )
    return MiembroSalida.desde(miembro)


@router.get("/usuarios/{membresia_id}/cuenta", response_model=EstadoCuentaSalida)
async def estado_cuenta(
    membresia_id: UUID, uow: Uow, deps: Deps, contexto: SoloAdmin
) -> EstadoCuentaSalida:
    return EstadoCuentaSalida.desde(
        await residentes.estado_cuenta(uow, deps.proveedor_identidad, contexto, membresia_id)
    )
