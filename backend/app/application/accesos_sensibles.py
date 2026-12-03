"""Control del control (sección 6.12): cada consulta de datos financieros de las unidades que
hace un consejero, el auditor o el revisor fiscal queda registrada, salvo que consulte su propia
unidad. La administración y los órganos de control pueden revisar el registro."""

from collections.abc import Sequence
from datetime import datetime
from uuid import UUID

from app.application.cartera import unidades_con_finanzas
from app.core.errores import AccesoDenegado
from app.domain.entidades import ContextoConjunto
from app.domain.enums import ROLES_DE_CONTROL, Rol
from app.domain.puertos import UnidadDeTrabajo
from app.domain.transparencia import AccesoSensible

# Orden en que se atribuye la consulta si la persona tiene varios roles de control.
ROLES_VIGILADOS = (Rol.CONSEJO, Rol.AUDITOR, Rol.REVISOR_FISCAL)


def rol_vigilado(contexto: ContextoConjunto) -> Rol | None:
    """Rol con el que se registra la consulta; la administración opera la cartera y no se
    registra."""
    if contexto.tiene_rol(Rol.ADMIN):
        return None
    return next((r for r in ROLES_VIGILADOS if r in contexto.roles), None)


async def registrar(
    uow: UnidadDeTrabajo,
    contexto: ContextoConjunto,
    recurso: str,
    entidad_id: UUID,
    unidad_id: UUID | None,
    ahora: datetime,
) -> None:
    """``unidad_id`` es la unidad consultada; sin ella, la consulta abarca varias unidades."""
    rol = rol_vigilado(contexto)
    if rol is None or (unidad_id is not None and unidad_id in unidades_con_finanzas(contexto)):
        return
    await uow.accesos_sensibles.registrar(
        contexto.conjunto_id, contexto.usuario.id, rol, recurso, entidad_id, ahora
    )


async def listar(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, desde: datetime, hasta: datetime
) -> Sequence[AccesoSensible]:
    if not contexto.tiene_rol(*ROLES_DE_CONTROL):
        raise AccesoDenegado("ROL_INSUFICIENTE", "No tienes permiso para ver este registro")
    return await uow.accesos_sensibles.listar(contexto.conjunto_id, desde, hasta)
