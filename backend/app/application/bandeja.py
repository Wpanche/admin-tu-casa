"""Bandeja de la web: notificaciones de la persona y trámites que esperan una acción suya.

Las notificaciones son las mismas que salen por push o correo (``ServicioNotificaciones``); aquí
se leen y se marcan. Los pendientes se calculan en el momento según los roles de la persona en el
conjunto activo: a la administración, lo que debe responder o aprobar; al consejo, lo que espera
su voto.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from app.core.errores import NoEncontrado
from app.domain.entidades import ContextoConjunto, Usuario
from app.domain.enums import Rol
from app.domain.puertos import ConteosPendientes, Notificacion, UnidadDeTrabajo

LIMITE_BANDEJA = 30


@dataclass(frozen=True, slots=True)
class Bandeja:
    sin_leer: int
    notificaciones: Sequence[Notificacion]


@dataclass(frozen=True, slots=True)
class Pendiente:
    """Un grupo de trámites por resolver, con la ruta del menú donde se atienden."""

    clave: str
    texto: str
    cantidad: int
    ruta: str


# (campo de ConteosPendientes, roles que lo ven, texto, ruta del menú)
RUTA_CARTERA = "/admin/cartera"

_PENDIENTES: tuple[tuple[str, frozenset[Rol], str, str], ...] = (
    ("pqrs_por_responder", frozenset({Rol.ADMIN}), "PQRS por resolver", "/pqrs"),
    ("reservas_por_aprobar", frozenset({Rol.ADMIN}), "Reservas por aprobar", "/zonas-comunes"),
    ("trasteos_por_aprobar", frozenset({Rol.ADMIN}), "Trasteos por aprobar", "/trasteos"),
    ("hallazgos_por_responder", frozenset({Rol.ADMIN}), "Hallazgos por responder", "/control"),
    (
        "vehiculos_por_revisar",
        frozenset({Rol.ADMIN}),
        "Vehículos por revisar",
        "/vehiculos-mascotas",
    ),
    ("anuncios_por_revisar", frozenset({Rol.ADMIN}), "Anuncios por revisar", "/pagina-publica"),
    (
        "pagos_por_revisar",
        frozenset({Rol.ADMIN}),
        "Pagos por revisar",
        f"{RUTA_CARTERA}?pestana=pagos",
    ),
    (
        "certificados_por_emitir",
        frozenset({Rol.ADMIN}),
        "Paz y salvos y certificados por emitir",
        f"{RUTA_CARTERA}?pestana=certificados",
    ),
    (
        "solicitudes_por_votar",
        frozenset({Rol.CONSEJO}),
        "Solicitudes esperando tu voto",
        "/consejo",
    ),
    (
        "cambios_consejo_por_votar",
        frozenset({Rol.CONSEJO}),
        "Cambio de consejo esperando tu voto",
        "/consejo-administracion",
    ),
)


async def bandeja(uow: UnidadDeTrabajo, usuario: Usuario, conjunto_id: UUID | None) -> Bandeja:
    return Bandeja(
        sin_leer=await uow.notificaciones.sin_leer(usuario.id, conjunto_id),
        notificaciones=await uow.notificaciones.recientes(usuario.id, conjunto_id, LIMITE_BANDEJA),
    )


async def marcar_leida(
    uow: UnidadDeTrabajo, usuario: Usuario, notificacion_id: UUID, ahora: datetime
) -> None:
    if not await uow.notificaciones.marcar_leida(notificacion_id, usuario.id, ahora):
        raise NoEncontrado("NOTIFICACION_NO_ENCONTRADA", "La notificación no existe")


async def marcar_todas(
    uow: UnidadDeTrabajo, usuario: Usuario, conjunto_id: UUID | None, ahora: datetime
) -> int:
    return await uow.notificaciones.marcar_todas(usuario.id, conjunto_id, ahora)


async def pendientes(uow: UnidadDeTrabajo, contexto: ContextoConjunto) -> list[Pendiente]:
    """Solo los grupos que la persona puede atender y que tienen al menos un trámite."""
    visibles = [p for p in _PENDIENTES if contexto.tiene_rol(*p[1])]
    if not visibles:
        return []
    conteos: ConteosPendientes = await uow.notificaciones.pendientes(
        contexto.conjunto_id, contexto.usuario.id
    )
    return [
        Pendiente(clave=campo, texto=texto, cantidad=getattr(conteos, campo), ruta=ruta)
        for campo, _, texto, ruta in visibles
        if getattr(conteos, campo) > 0
    ]
