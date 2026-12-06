"""Consulta de unidades según el rol dentro del conjunto."""

from collections.abc import Sequence
from uuid import UUID

from app.application.configuracion.coeficientes import validar_ubicacion
from app.core.errores import Conflicto, DatosInvalidos, NoEncontrado
from app.domain.entidades import ContextoConjunto, EventoAuditoria, Torre, Unidad
from app.domain.enums import Rol, TipoUnidad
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


def _limpiar_ubicacion(torre: str, numero: str) -> tuple[str, str]:
    torre_limpia = torre.strip()
    numero_limpio = numero.strip()
    if not numero_limpio:
        raise DatosInvalidos("NUMERO_REQUERIDO", "El número de la unidad es obligatorio")
    validar_ubicacion(torre_limpia, numero_limpio)
    return torre_limpia, numero_limpio


async def actualizar_unidad(
    uow: UnidadDeTrabajo,
    contexto: ContextoConjunto,
    unidad_id: UUID,
    torre_bloque: str,
    numero: str,
    tipo: TipoUnidad,
) -> Unidad:
    """Ubicación y tipo se corrigen directamente; el coeficiente pasa por el motor."""
    unidad = await uow.unidades.por_id(contexto.conjunto_id, unidad_id)
    if unidad is None:
        raise NoEncontrado("UNIDAD_NO_ENCONTRADA", "La unidad no existe")
    torre_bloque, numero = _limpiar_ubicacion(torre_bloque, numero)
    otra = await uow.unidades.por_ubicacion(contexto.conjunto_id, torre_bloque, numero)
    if otra is not None and otra.id != unidad.id:
        raise Conflicto("UNIDAD_EXISTENTE", "Ya existe una unidad con esa torre y número")
    actualizada = await uow.unidades.actualizar(
        contexto.conjunto_id, unidad.id, torre_bloque, numero, tipo
    )
    await uow.auditoria.registrar(
        EventoAuditoria(
            accion="ACTUALIZAR_UNIDAD",
            entidad="unidad",
            entidad_id=str(unidad.id),
            usuario_id=contexto.usuario.id,
            conjunto_id=contexto.conjunto_id,
            datos={
                "antes": [unidad.torre_bloque, unidad.numero, str(unidad.tipo)],
                "despues": [torre_bloque, numero, str(tipo)],
            },
        )
    )
    return actualizada


async def listar_torres(uow: UnidadDeTrabajo, contexto: ContextoConjunto) -> Sequence[Torre]:
    return await uow.unidades.torres(contexto.conjunto_id)


async def renombrar_torre(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, actual: str, nueva: str
) -> int:
    nueva = nueva.strip()
    if actual == nueva:
        return 0
    validar_ubicacion(nueva, "")
    torres = {t.nombre for t in await uow.unidades.torres(contexto.conjunto_id)}
    if actual not in torres:
        raise NoEncontrado("TORRE_NO_ENCONTRADA", "La torre no existe")
    if nueva in torres:
        raise Conflicto("TORRE_EXISTENTE", "Ya existe una torre con ese nombre")
    cantidad = await uow.unidades.renombrar_torre(contexto.conjunto_id, actual, nueva)
    await uow.auditoria.registrar(
        EventoAuditoria(
            accion="RENOMBRAR_TORRE",
            entidad="torre",
            entidad_id=None,
            usuario_id=contexto.usuario.id,
            conjunto_id=contexto.conjunto_id,
            datos={"antes": actual, "despues": nueva, "unidades": cantidad},
        )
    )
    return cantidad
