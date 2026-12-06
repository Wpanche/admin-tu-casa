"""Suscripciones de notificaciones push de cada dispositivo."""

from typing import Annotated

from fastapi import APIRouter, Depends, Header

from app.api.deps import Deps, Uow, UsuarioConsentido, requiere_roles
from app.api.schemas.porteria import (
    BajaPushEntrada,
    CoberturaPushSalida,
    LlavePublicaSalida,
    SuscripcionPushEntrada,
)
from app.core.errores import DatosInvalidos
from app.domain.entidades import ContextoConjunto
from app.domain.enums import Rol
from app.domain.mensajeria import host_push_permitido

router = APIRouter(tags=["push"])

SoloAdmin = Annotated[ContextoConjunto, Depends(requiere_roles(Rol.ADMIN))]


@router.get("/push/llave-publica", response_model=LlavePublicaSalida)
async def llave_publica(deps: Deps, _: UsuarioConsentido) -> LlavePublicaSalida:
    return LlavePublicaSalida(llave=deps.notificaciones.llave_publica)


@router.post("/push/suscripciones", status_code=204)
async def suscribir(
    uow: Uow,
    deps: Deps,
    usuario: UsuarioConsentido,
    entrada: SuscripcionPushEntrada,
    user_agent: Annotated[str | None, Header()] = None,
) -> None:
    # El servidor hace peticiones a esta URL al enviar avisos: solo se admiten los servicios de
    # push de los navegadores (nunca una IP ni un host interno).
    if not host_push_permitido(entrada.endpoint, deps.parametros_push.hosts_permitidos):
        raise DatosInvalidos(
            "SERVICIO_PUSH_NO_PERMITIDO", "La suscripción no es de un servicio de push admitido"
        )
    await uow.suscripciones_push.guardar(
        usuario.id,
        entrada.endpoint,
        entrada.keys.p256dh,
        entrada.keys.auth,
        user_agent[:300] if user_agent else None,
    )


@router.post("/push/suscripciones/baja", status_code=204)
async def dar_de_baja(uow: Uow, usuario: UsuarioConsentido, entrada: BajaPushEntrada) -> None:
    await uow.suscripciones_push.eliminar(usuario.id, entrada.endpoint)


@router.get("/push/cobertura", response_model=CoberturaPushSalida)
async def cobertura(uow: Uow, contexto: SoloAdmin) -> CoberturaPushSalida:
    con_push, total = await uow.suscripciones_push.cobertura(contexto.conjunto_id, Rol.RESIDENT)
    return CoberturaPushSalida(con_push=con_push, total=total)
