"""Resolución del usuario actual y de su contexto en un conjunto."""

from datetime import date
from uuid import UUID

from app.core.errores import AccesoDenegado, NoEncontrado
from app.domain.entidades import ContextoConjunto, Identidad, Usuario
from app.domain.enums import GRUPO_SUPER_ADMIN, EstadoSuscripcion
from app.domain.puertos import UnidadDeTrabajo


async def usuario_actual(uow: UnidadDeTrabajo, identidad: Identidad) -> Usuario:
    usuario = await uow.usuarios.por_sub(identidad.sub)
    if usuario is None:
        raise AccesoDenegado("USUARIO_NO_REGISTRADO", "La cuenta no está registrada en tuCasa")
    if not usuario.activo:
        raise AccesoDenegado("USUARIO_INACTIVO", "La cuenta está desactivada")
    return usuario


async def usuario_titular(uow: UnidadDeTrabajo, identidad: Identidad) -> Usuario:
    """Usuario registrado aunque esté inactivo, para su perfil y «Mis datos»: quien terminó
    su residencia sigue siendo titular de sus datos (``cuentas.deshabilitar_si_sin_membresias``).
    Sin membresías vigentes no llega a ningún conjunto."""
    usuario = await uow.usuarios.por_sub(identidad.sub)
    if usuario is None:
        raise AccesoDenegado("USUARIO_NO_REGISTRADO", "La cuenta no está registrada en tuCasa")
    # Una cuenta que desactivó la administración o se suprimió no entra ni a esto.
    if not usuario.activo and not await uow.usuarios.acceso_solo_titular(usuario.id):
        raise AccesoDenegado("USUARIO_INACTIVO", "La cuenta está desactivada")
    return usuario


def mensaje_arriendo_terminado(fin: date) -> str:
    return (
        f"Tu arriendo terminó el {fin:%d/%m/%Y}. Si lo renovaste, pide al propietario o a la "
        "administración que lo actualicen."
    )


def es_super_admin(identidad: Identidad) -> bool:
    return GRUPO_SUPER_ADMIN in identidad.grupos


async def contexto_en_conjunto(
    uow: UnidadDeTrabajo, usuario: Usuario, conjunto_id: UUID
) -> ContextoConjunto:
    membresias = await uow.membresias.activas_en_conjunto(usuario.id, conjunto_id)
    if not membresias:
        # Al cancelar la suscripción el conjunto queda inactivo: a quien pertenecía se le
        # explica el motivo; a los demás, el mismo error que si no existiera.
        if (
            await uow.membresias.vigente_en_conjunto_inactivo(usuario.id, conjunto_id)
            and await uow.suscripciones.estado_de(conjunto_id) == EstadoSuscripcion.CANCELADA
        ):
            raise AccesoDenegado(
                "SUSCRIPCION_CANCELADA", "La suscripción de este conjunto a tuCasa está cancelada"
            )
        # Al arrendatario (o su familiar) cuyo arriendo terminó se le dice desde cuándo, en vez
        # del error genérico: solo lo ve quien vivió allí, no revela nada a un extraño.
        fin_arriendo = await uow.membresias.fin_de_arriendo_terminado(usuario.id, conjunto_id)
        if fin_arriendo is not None:
            raise AccesoDenegado("ARRIENDO_TERMINADO", mensaje_arriendo_terminado(fin_arriendo))
        # Mismo error si el conjunto no existe o si no pertenece a él:
        # no revela qué conjuntos existen.
        raise NoEncontrado("CONJUNTO_NO_ENCONTRADO", "No tienes acceso a este conjunto")
    return ContextoConjunto(
        usuario=usuario,
        conjunto_id=conjunto_id,
        roles=frozenset(m.rol for m in membresias),
        unidad_ids=frozenset(m.unidad_id for m in membresias if m.unidad_id is not None),
        membresias=tuple(membresias),
    )
