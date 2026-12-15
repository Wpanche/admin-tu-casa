"""«Mis datos»: derechos de los titulares de datos personales (Ley 1581 de 2012).

- ``/me/datos``: el titular (cualquier usuario con el consentimiento aceptado, también el
  SUPER_ADMIN y quien ya terminó su residencia y no tiene acceso a ningún conjunto) pide
  copias de sus datos y radica consultas y reclamos.
- ``/solicitudes-titular``: la administración del conjunto atiende las del conjunto.
- ``/plataforma/solicitudes-titular``: el SUPER_ADMIN atiende las de la plataforma.
"""

from collections.abc import Sequence
from uuid import UUID

from fastapi import APIRouter

from app.api.deps import ContextoBase, Deps, SuperAdmin, TitularConsentido, Uow
from app.api.schemas.derechos_titular import (
    CopiaDatosSalida,
    DetalleSolicitudTitularSalida,
    MisDatosSalida,
    ProrrogaSolicitudEntrada,
    RespuestaSolicitudEntrada,
    SolicitudTitularEntrada,
    SolicitudTitularSalida,
)
from app.api.schemas.registros import DescargaSalida
from app.application import derechos_titular as casos
from app.domain.derechos_titular import EstadoSolicitudTitular
from app.domain.entidades import Usuario
from app.domain.enums import GRUPO_SUPER_ADMIN
from app.domain.puertos import UnidadDeTrabajo

router = APIRouter(tags=["mis-datos"])


def _correos_super_admin(deps: Deps) -> casos.CorreosSuperAdmin:
    async def correos() -> Sequence[str]:
        return await deps.proveedor_identidad.correos_del_grupo(GRUPO_SUPER_ADMIN)

    return correos


def _servicios(deps: Deps) -> casos.ServiciosSupresion:
    return casos.ServiciosSupresion(
        identidad=deps.proveedor_identidad,
        motor=deps.motor,
        avisos=deps.avisos,
        almacen=deps.almacen,
    )


# -- titular -------------------------------------------------------------------------------


@router.get("/me/datos", response_model=MisDatosSalida)
async def mis_datos(uow: Uow, usuario: TitularConsentido) -> MisDatosSalida:
    return MisDatosSalida.desde(await casos.mis_datos(uow, usuario))


@router.post("/me/datos/copias", response_model=CopiaDatosSalida, status_code=202)
async def pedir_copia(uow: Uow, deps: Deps, usuario: TitularConsentido) -> CopiaDatosSalida:
    return CopiaDatosSalida.desde(await casos.solicitar_copia(uow, usuario, deps.reloj.ahora()))


@router.get("/me/datos/copias/{copia_id}/descarga", response_model=DescargaSalida)
async def descargar_copia(
    uow: Uow, deps: Deps, usuario: TitularConsentido, copia_id: UUID
) -> DescargaSalida:
    url = await casos.url_copia(uow, deps.almacen, usuario, copia_id, deps.reloj.ahora())
    return DescargaSalida(url=url)


@router.post("/me/datos/solicitudes", response_model=SolicitudTitularSalida, status_code=201)
async def radicar_solicitud(
    uow: Uow, deps: Deps, usuario: TitularConsentido, entrada: SolicitudTitularEntrada
) -> SolicitudTitularSalida:
    solicitud = await casos.radicar(
        uow,
        deps.notificaciones,
        _correos_super_admin(deps),
        usuario,
        entrada.conjunto_id,
        entrada.tipo,
        entrada.descripcion,
        deps.reloj.ahora(),
        deps.hoy(),
    )
    return SolicitudTitularSalida.desde(solicitud)


@router.get("/me/datos/solicitudes/{solicitud_id}", response_model=SolicitudTitularSalida)
async def mi_solicitud(
    uow: Uow, usuario: TitularConsentido, solicitud_id: UUID
) -> SolicitudTitularSalida:
    return SolicitudTitularSalida.desde(await casos.mi_solicitud(uow, usuario, solicitud_id))


# -- atención: comunes al conjunto y a la plataforma --------------------------------------


async def _listar(
    uow: UnidadDeTrabajo,
    deps: Deps,
    conjunto_id: UUID | None,
    estado: EstadoSolicitudTitular | None,
) -> list[DetalleSolicitudTitularSalida]:
    return [
        DetalleSolicitudTitularSalida.desde(d)
        for d in await casos.listar(uow, conjunto_id, estado, deps.hoy())
    ]


async def _detalle(
    uow: UnidadDeTrabajo, deps: Deps, conjunto_id: UUID | None, solicitud_id: UUID
) -> DetalleSolicitudTitularSalida:
    return DetalleSolicitudTitularSalida.desde(
        await casos.detalle(uow, conjunto_id, solicitud_id, deps.hoy())
    )


async def _tramitar(
    uow: UnidadDeTrabajo, deps: Deps, actor: Usuario, conjunto_id: UUID | None, solicitud_id: UUID
) -> DetalleSolicitudTitularSalida:
    await casos.tramitar(uow, actor, conjunto_id, solicitud_id)
    return await _detalle(uow, deps, conjunto_id, solicitud_id)


async def _prorrogar(
    uow: UnidadDeTrabajo,
    deps: Deps,
    actor: Usuario,
    conjunto_id: UUID | None,
    solicitud_id: UUID,
    entrada: ProrrogaSolicitudEntrada,
) -> DetalleSolicitudTitularSalida:
    await casos.prorrogar(
        uow,
        deps.notificaciones,
        actor,
        conjunto_id,
        solicitud_id,
        entrada.motivo,
        deps.hoy(),
        deps.reloj.ahora(),
    )
    return await _detalle(uow, deps, conjunto_id, solicitud_id)


async def _responder(
    uow: UnidadDeTrabajo,
    deps: Deps,
    actor: Usuario,
    conjunto_id: UUID | None,
    solicitud_id: UUID,
    entrada: RespuestaSolicitudEntrada,
) -> DetalleSolicitudTitularSalida:
    await casos.responder(
        uow,
        deps.notificaciones,
        _servicios(deps),
        actor,
        conjunto_id,
        solicitud_id,
        entrada.procede,
        entrada.respuesta,
        deps.hoy(),
        deps.reloj.ahora(),
    )
    return await _detalle(uow, deps, conjunto_id, solicitud_id)


# -- administración del conjunto -----------------------------------------------------------
# Con ``ContextoBase`` y no ``Contexto``: atender a los titulares es un deber legal que sigue
# aunque la suscripción del conjunto esté suspendida.


@router.get("/solicitudes-titular", response_model=list[DetalleSolicitudTitularSalida])
async def listar_del_conjunto(
    uow: Uow, deps: Deps, contexto: ContextoBase, estado: EstadoSolicitudTitular | None = None
) -> list[DetalleSolicitudTitularSalida]:
    casos.exigir_admin(contexto)
    return await _listar(uow, deps, contexto.conjunto_id, estado)


@router.get("/solicitudes-titular/{solicitud_id}", response_model=DetalleSolicitudTitularSalida)
async def detalle_del_conjunto(
    uow: Uow, deps: Deps, contexto: ContextoBase, solicitud_id: UUID
) -> DetalleSolicitudTitularSalida:
    casos.exigir_admin(contexto)
    return await _detalle(uow, deps, contexto.conjunto_id, solicitud_id)


@router.post(
    "/solicitudes-titular/{solicitud_id}/tramite", response_model=DetalleSolicitudTitularSalida
)
async def tramitar_del_conjunto(
    uow: Uow, deps: Deps, contexto: ContextoBase, solicitud_id: UUID
) -> DetalleSolicitudTitularSalida:
    casos.exigir_admin(contexto)
    return await _tramitar(uow, deps, contexto.usuario, contexto.conjunto_id, solicitud_id)


@router.post(
    "/solicitudes-titular/{solicitud_id}/prorroga", response_model=DetalleSolicitudTitularSalida
)
async def prorrogar_del_conjunto(
    uow: Uow,
    deps: Deps,
    contexto: ContextoBase,
    solicitud_id: UUID,
    entrada: ProrrogaSolicitudEntrada,
) -> DetalleSolicitudTitularSalida:
    casos.exigir_admin(contexto)
    return await _prorrogar(
        uow, deps, contexto.usuario, contexto.conjunto_id, solicitud_id, entrada
    )


@router.post(
    "/solicitudes-titular/{solicitud_id}/respuesta", response_model=DetalleSolicitudTitularSalida
)
async def responder_del_conjunto(
    uow: Uow,
    deps: Deps,
    contexto: ContextoBase,
    solicitud_id: UUID,
    entrada: RespuestaSolicitudEntrada,
) -> DetalleSolicitudTitularSalida:
    casos.exigir_admin(contexto)
    return await _responder(
        uow, deps, contexto.usuario, contexto.conjunto_id, solicitud_id, entrada
    )


# -- plataforma (SUPER_ADMIN) --------------------------------------------------------------


@router.get("/plataforma/solicitudes-titular", response_model=list[DetalleSolicitudTitularSalida])
async def listar_de_plataforma(
    uow: Uow, deps: Deps, _: SuperAdmin, estado: EstadoSolicitudTitular | None = None
) -> list[DetalleSolicitudTitularSalida]:
    return await _listar(uow, deps, None, estado)


@router.get(
    "/plataforma/solicitudes-titular/{solicitud_id}",
    response_model=DetalleSolicitudTitularSalida,
)
async def detalle_de_plataforma(
    uow: Uow, deps: Deps, _: SuperAdmin, solicitud_id: UUID
) -> DetalleSolicitudTitularSalida:
    return await _detalle(uow, deps, None, solicitud_id)


@router.post(
    "/plataforma/solicitudes-titular/{solicitud_id}/tramite",
    response_model=DetalleSolicitudTitularSalida,
)
async def tramitar_de_plataforma(
    uow: Uow, deps: Deps, super_admin: SuperAdmin, solicitud_id: UUID
) -> DetalleSolicitudTitularSalida:
    return await _tramitar(uow, deps, super_admin, None, solicitud_id)


@router.post(
    "/plataforma/solicitudes-titular/{solicitud_id}/prorroga",
    response_model=DetalleSolicitudTitularSalida,
)
async def prorrogar_de_plataforma(
    uow: Uow,
    deps: Deps,
    super_admin: SuperAdmin,
    solicitud_id: UUID,
    entrada: ProrrogaSolicitudEntrada,
) -> DetalleSolicitudTitularSalida:
    return await _prorrogar(uow, deps, super_admin, None, solicitud_id, entrada)


@router.post(
    "/plataforma/solicitudes-titular/{solicitud_id}/respuesta",
    response_model=DetalleSolicitudTitularSalida,
)
async def responder_de_plataforma(
    uow: Uow,
    deps: Deps,
    super_admin: SuperAdmin,
    solicitud_id: UUID,
    entrada: RespuestaSolicitudEntrada,
) -> DetalleSolicitudTitularSalida:
    return await _responder(uow, deps, super_admin, None, solicitud_id, entrada)
