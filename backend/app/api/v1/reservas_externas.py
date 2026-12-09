"""Reservas de zonas comunes y celdas de visitantes para externos (README, 6.31).

``publico`` atiende al externo: la oferta y el calendario de la página del conjunto, la
solicitud y, con su enlace, la consulta, el pago y la cancelación. ``router`` atiende a la
administración (revisión, cancelación y verificación de transferencias) y a portería.
"""

from datetime import date
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Path, Query

from app.api.deps import Contexto, Deps, Uow
from app.api.schemas.reservas_externas import (
    EnlacePagoExternoSalida,
    FranjaOcupadaExternaSalida,
    MotivoReservaExternaEntrada,
    OfertaExternaSalida,
    ReservaExternaPublicaSalida,
    ReservaExternaSalida,
    RevisionTransferenciaExternaEntrada,
    SolicitudExternaCreadaSalida,
    SolicitudExternaEntrada,
    TransferenciaExternaEntrada,
)
from app.application import reservas_externas
from app.application.cobros import Pasarela
from app.domain.enums import Rol
from app.domain.reservas_externas import RecursoExterno

router = APIRouter(tags=["reservas-externas"])
publico = APIRouter(tags=["publico"])

DireccionWeb = Annotated[str, Path(min_length=3, max_length=60, pattern=r"^[A-Za-z0-9-]+$")]
Token = Annotated[str, Path(min_length=20, max_length=100, pattern=r"^[A-Za-z0-9_-]+$")]


def _pasarela(deps: Deps) -> Pasarela:
    return Pasarela(
        wompi=deps.wompi, secretos=deps.secretos, minutos_enlace=deps.pagos.minutos_enlace
    )


# -- público ------------------------------------------------------------------------------


@publico.get(
    "/publico/conjuntos/{direccion_web}/reservas-externas", response_model=OfertaExternaSalida
)
async def oferta(direccion_web: DireccionWeb, uow: Uow) -> OfertaExternaSalida:
    return OfertaExternaSalida.desde(await reservas_externas.oferta(uow, direccion_web))


@publico.get(
    "/publico/conjuntos/{direccion_web}/reservas-externas/ocupacion",
    response_model=list[FranjaOcupadaExternaSalida],
)
async def ocupacion(
    direccion_web: DireccionWeb,
    uow: Uow,
    deps: Deps,
    recurso: RecursoExterno,
    recurso_id: Annotated[UUID, Query(alias="recursoId")],
    desde: date,
    hasta: date,
) -> list[FranjaOcupadaExternaSalida]:
    return [
        FranjaOcupadaExternaSalida.desde_franja(f)
        for f in await reservas_externas.ocupacion_publica(
            uow, direccion_web, recurso, recurso_id, desde, hasta, deps.ahora_local()
        )
    ]


@publico.post(
    "/publico/conjuntos/{direccion_web}/reservas-externas",
    response_model=SolicitudExternaCreadaSalida,
    status_code=201,
)
async def solicitar(
    direccion_web: DireccionWeb, entrada: SolicitudExternaEntrada, uow: Uow, deps: Deps
) -> SolicitudExternaCreadaSalida:
    creada = await reservas_externas.solicitar(
        uow,
        deps.avisos,
        deps.notificaciones,
        direccion_web,
        entrada.solicitud(),
        deps.ahora_local(),
    )
    return SolicitudExternaCreadaSalida(token=creada.token, estado=creada.reserva.estado)


@publico.get("/publico/reservas-externas/{token}", response_model=ReservaExternaPublicaSalida)
async def consultar(token: Token, uow: Uow, deps: Deps) -> ReservaExternaPublicaSalida:
    return ReservaExternaPublicaSalida.de(
        await reservas_externas.consultar(uow, token, deps.ahora_local())
    )


@publico.post("/publico/reservas-externas/{token}/wompi", response_model=EnlacePagoExternoSalida)
async def pagar_con_wompi(token: Token, uow: Uow, deps: Deps) -> EnlacePagoExternoSalida:
    return EnlacePagoExternoSalida.desde(
        await reservas_externas.pagar_con_wompi(
            uow, _pasarela(deps), token, deps.avisos.url_app, deps.ahora_local()
        )
    )


@publico.post(
    "/publico/reservas-externas/{token}/verificacion",
    response_model=ReservaExternaPublicaSalida,
)
async def verificar_pago(token: Token, uow: Uow, deps: Deps) -> ReservaExternaPublicaSalida:
    """Al volver del checkout: consulta en Wompi si el pago ya se aprobó."""
    return ReservaExternaPublicaSalida.de(
        await reservas_externas.verificar_pago(
            uow, _pasarela(deps), deps.avisos, deps.notificaciones, token, deps.ahora_local()
        )
    )


@publico.post(
    "/publico/reservas-externas/{token}/transferencia",
    response_model=ReservaExternaPublicaSalida,
)
async def reportar_transferencia(
    token: Token, entrada: TransferenciaExternaEntrada, uow: Uow, deps: Deps
) -> ReservaExternaPublicaSalida:
    ahora = deps.ahora_local()
    await reservas_externas.reportar_transferencia(
        uow, deps.notificaciones, token, entrada.referencia, ahora
    )
    return ReservaExternaPublicaSalida.de(await reservas_externas.consultar(uow, token, ahora))


@publico.post(
    "/publico/reservas-externas/{token}/cancelacion",
    response_model=ReservaExternaPublicaSalida,
)
async def cancelar_por_externo(token: Token, uow: Uow, deps: Deps) -> ReservaExternaPublicaSalida:
    ahora = deps.ahora_local()
    await reservas_externas.cancelar_por_externo(uow, deps.notificaciones, token, ahora)
    return ReservaExternaPublicaSalida.de(await reservas_externas.consultar(uow, token, ahora))


# -- administración y portería ------------------------------------------------------------


@router.get("/reservas-externas", response_model=list[ReservaExternaSalida])
async def panel(uow: Uow, deps: Deps, contexto: Contexto) -> list[ReservaExternaSalida]:
    return ReservaExternaSalida.lista(
        await reservas_externas.panel(uow, contexto, deps.ahora_local())
    )


@router.get("/reservas-externas/hoy", response_model=list[ReservaExternaSalida])
async def del_dia(uow: Uow, deps: Deps, contexto: Contexto) -> list[ReservaExternaSalida]:
    return [
        ReservaExternaSalida.de(r, contacto=contexto.tiene_rol(Rol.ADMIN))
        for r in await reservas_externas.del_dia(uow, contexto, deps.ahora_local())
    ]


@router.post("/reservas-externas/{reserva_id}/aprobacion", response_model=ReservaExternaSalida)
async def aprobar(
    reserva_id: UUID, uow: Uow, deps: Deps, contexto: Contexto
) -> ReservaExternaSalida:
    return ReservaExternaSalida.de(
        await reservas_externas.aprobar(uow, deps.avisos, contexto, reserva_id, deps.ahora_local())
    )


@router.post("/reservas-externas/{reserva_id}/rechazo", response_model=ReservaExternaSalida)
async def rechazar(
    reserva_id: UUID,
    entrada: MotivoReservaExternaEntrada,
    uow: Uow,
    deps: Deps,
    contexto: Contexto,
) -> ReservaExternaSalida:
    return ReservaExternaSalida.de(
        await reservas_externas.rechazar(
            uow, deps.avisos, contexto, reserva_id, entrada.motivo, deps.ahora_local()
        )
    )


@router.post("/reservas-externas/{reserva_id}/cancelacion", response_model=ReservaExternaSalida)
async def cancelar(
    reserva_id: UUID,
    entrada: MotivoReservaExternaEntrada,
    uow: Uow,
    deps: Deps,
    contexto: Contexto,
) -> ReservaExternaSalida:
    return ReservaExternaSalida.de(
        await reservas_externas.cancelar(
            uow, deps.avisos, contexto, reserva_id, entrada.motivo, deps.ahora_local()
        )
    )


@router.post("/reservas-externas/pagos/{pago_id}/revision", response_model=ReservaExternaSalida)
async def revisar_transferencia(
    pago_id: UUID,
    entrada: RevisionTransferenciaExternaEntrada,
    uow: Uow,
    deps: Deps,
    contexto: Contexto,
) -> ReservaExternaSalida:
    return ReservaExternaSalida.de(
        await reservas_externas.revisar_transferencia(
            uow,
            deps.avisos,
            deps.notificaciones,
            contexto,
            pago_id,
            entrada.aprobado,
            entrada.motivo,
            deps.ahora_local(),
        )
    )
