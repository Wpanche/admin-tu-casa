"""Perfil del usuario y consentimiento de datos personales."""

from fastapi import APIRouter, Request

from app.api.deps import Deps, IdentidadActual, Uow, UsuarioActual, UsuarioTitular
from app.api.schemas.esquemas import (
    AceptacionEntrada,
    MembresiaSalida,
    PerfilEntrada,
    PerfilSalida,
    PoliticaSalida,
    PoliticaVigenteSalida,
    UsuarioSalida,
)
from app.application import habeas_data, perfil
from app.application.identidad import es_super_admin
from app.domain.enums import ROLES_CON_MFA

router = APIRouter(tags=["cuenta"])


@router.get("/me", response_model=PerfilSalida)
async def consultar_perfil(
    uow: Uow, deps: Deps, identidad: IdentidadActual, usuario: UsuarioTitular
) -> PerfilSalida:
    """También para quien terminó su residencia (sin membresías vigentes): ve por qué ya no
    entra (``arriendoTerminadoEl``) y llega a «Mis datos»."""
    datos = await perfil.consultar_perfil(uow, usuario)
    consentimiento = await habeas_data.estado_consentimiento(uow, deps.reloj, usuario)
    super_admin = es_super_admin(identidad)
    requiere_mfa = super_admin or any(d.membresia.rol in ROLES_CON_MFA for d in datos.membresias)
    return PerfilSalida(
        usuario=UsuarioSalida.desde(datos.usuario),
        super_admin=super_admin,
        membresias=[MembresiaSalida.desde(d) for d in datos.membresias],
        politica_datos_aceptada=consentimiento.aceptada,
        politica_datos_publicada=consentimiento.politica is not None,
        mfa_requerido=requiere_mfa,
        arriendo_terminado_el=datos.arriendo_terminado_el,
        conjuntos_con_poder=sorted(datos.conjuntos_con_poder, key=str),
    )


@router.put("/me", response_model=UsuarioSalida)
async def actualizar_perfil(
    uow: Uow, usuario: UsuarioActual, entrada: PerfilEntrada
) -> UsuarioSalida:
    actualizado = await perfil.actualizar_perfil(
        uow, usuario, entrada.nombre_completo, entrada.telefono, entrada.documento_identidad
    )
    return UsuarioSalida.desde(actualizado)


@router.post("/me/sincronizar-email", response_model=UsuarioSalida)
async def sincronizar_email(uow: Uow, deps: Deps, usuario: UsuarioActual) -> UsuarioSalida:
    actualizado = await perfil.sincronizar_email(uow, deps.proveedor_identidad, usuario)
    return UsuarioSalida.desde(actualizado)


@router.get("/politica-datos/vigente", response_model=PoliticaVigenteSalida)
async def politica_vigente(uow: Uow, deps: Deps, usuario: UsuarioTitular) -> PoliticaVigenteSalida:
    estado = await habeas_data.estado_consentimiento(uow, deps.reloj, usuario)
    return PoliticaVigenteSalida(
        politica=PoliticaSalida.desde(estado.politica) if estado.politica else None,
        aceptada=estado.aceptada,
    )


@router.post("/politica-datos/aceptaciones", status_code=204)
async def aceptar_politica(
    request: Request, uow: Uow, deps: Deps, usuario: UsuarioTitular, entrada: AceptacionEntrada
) -> None:
    await habeas_data.aceptar_politica(
        uow,
        deps.reloj,
        usuario,
        entrada.politica_id,
        ip=request.client.host if request.client else None,
        user_agent=request.headers.get("user-agent"),
    )
