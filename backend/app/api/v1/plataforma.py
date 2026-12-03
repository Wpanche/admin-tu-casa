"""Operaciones de plataforma reservadas al SUPER_ADMIN."""

from uuid import UUID

from fastapi import APIRouter

from app.api.deps import Deps, SuperAdmin, SuperAdminSinConsentimiento, Uow
from app.api.schemas.esquemas import (
    ConjuntoEntrada,
    ConjuntoSalida,
    InvitacionAdministradorEntrada,
    MembresiaCreadaSalida,
    PoliticaEntrada,
    PoliticaSalida,
)
from app.application import conjuntos, habeas_data, usuarios

router = APIRouter(prefix="/plataforma", tags=["plataforma"])


@router.get("/politicas-datos", response_model=list[PoliticaSalida])
async def listar_politicas(uow: Uow, _: SuperAdminSinConsentimiento) -> list[PoliticaSalida]:
    return [PoliticaSalida.desde(p) for p in await habeas_data.listar_politicas(uow)]


@router.post("/politicas-datos", response_model=PoliticaSalida, status_code=201)
async def publicar_politica(
    uow: Uow, deps: Deps, super_admin: SuperAdminSinConsentimiento, entrada: PoliticaEntrada
) -> PoliticaSalida:
    politica = await habeas_data.publicar_politica(
        uow, deps.reloj, super_admin, entrada.version, entrada.texto, entrada.vigente_desde
    )
    return PoliticaSalida.desde(politica)


@router.get("/conjuntos", response_model=list[ConjuntoSalida])
async def listar_conjuntos(uow: Uow, _: SuperAdmin) -> list[ConjuntoSalida]:
    return [ConjuntoSalida.desde(c) for c in await conjuntos.listar_conjuntos(uow)]


@router.post("/conjuntos", response_model=ConjuntoSalida, status_code=201)
async def crear_conjunto(
    uow: Uow, super_admin: SuperAdmin, entrada: ConjuntoEntrada
) -> ConjuntoSalida:
    conjunto = await conjuntos.crear_conjunto(
        uow,
        super_admin,
        entrada.nombre,
        entrada.nit,
        entrada.direccion,
        entrada.ciudad,
        entrada.telefono,
        str(entrada.email_administracion) if entrada.email_administracion else None,
    )
    return ConjuntoSalida.desde(conjunto)


@router.post(
    "/conjuntos/{conjunto_id}/administradores",
    response_model=MembresiaCreadaSalida,
    status_code=201,
)
async def invitar_administrador(
    conjunto_id: UUID,
    uow: Uow,
    deps: Deps,
    super_admin: SuperAdmin,
    entrada: InvitacionAdministradorEntrada,
) -> MembresiaCreadaSalida:
    membresia = await usuarios.invitar_administrador(
        uow,
        deps.proveedor_identidad,
        super_admin,
        conjunto_id,
        str(entrada.email),
        entrada.nombre_completo,
    )
    return MembresiaCreadaSalida(
        id=membresia.id,
        usuario_id=membresia.usuario_id,
        conjunto_id=membresia.conjunto_id,
        rol=membresia.rol,
    )
