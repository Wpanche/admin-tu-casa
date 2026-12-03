"""Consulta de unidades según el rol dentro del conjunto."""

from collections.abc import Sequence
from uuid import UUID

from app.core.errores import NoEncontrado
from app.domain.entidades import ContextoConjunto, Unidad
from app.domain.enums import Rol
from app.domain.puertos import UnidadDeTrabajo

# Roles que ven todas las unidades del conjunto.
_ROLES_CON_VISTA_COMPLETA = (Rol.ADMIN, Rol.CONSEJO, Rol.AUDITOR, Rol.REVISOR_FISCAL, Rol.GUARD)


def _alcance(contexto: ContextoConjunto) -> frozenset[UUID] | None:
    """``None`` significa todas las unidades; si no, solo las del residente."""
    if contexto.tiene_rol(*_ROLES_CON_VISTA_COMPLETA):
        return None
    return contexto.unidad_ids


async def listar_unidades(uow: UnidadDeTrabajo, contexto: ContextoConjunto) -> Sequence[Unidad]:
    return await uow.unidades.listar(contexto.conjunto_id, _alcance(contexto))


async def obtener_unidad(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, unidad_id: UUID
) -> Unidad:
    alcance = _alcance(contexto)
    unidad = None
    if alcance is None or unidad_id in alcance:
        unidad = await uow.unidades.por_id(contexto.conjunto_id, unidad_id)
    if unidad is None:
        # Mismo error si no existe o si no es suya: no revela qué unidades existen.
        raise NoEncontrado("UNIDAD_NO_ENCONTRADA", "La unidad no existe")
    return unidad
