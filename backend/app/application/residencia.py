"""Residencia: si cada residente vive en su unidad, con su historial.

- La administración cambia la residencia del propietario («Cambiar residencia») con motivo y
  fecha efectiva; queda en la auditoría (antes y después) y en el historial de la unidad. El
  arrendatario y el familiar siempre viven en la unidad: no se les cambia.
- Un arriendo vigente pasa a no residentes a los propietarios que residían en la unidad.
- Cuando ese arriendo termina no se revierte solo: la administración recibe un aviso y la ficha
  de la unidad lo muestra por confirmar hasta que use «Cambiar residencia».
- Los familiares siguen la residencia del titular de su hogar.
- Nadie agenda reservas ni visitas para después de su último día en la unidad
  (``exigir_dentro_de_residencia``): llegada la fecha, ya no puede usarlas ni recibirlas.
"""

import logging
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from uuid import UUID

from app.application.avisos import Avisos
from app.core.errores import AccesoDenegado, Conflicto, DatosInvalidos, NoEncontrado
from app.domain.entidades import (
    ContextoConjunto,
    EventoAuditoria,
    Membresia,
    MiembroConjunto,
    PeriodoResidencia,
)
from app.domain.enums import OrigenResidencia, Rol, TipoResidente
from app.domain.puertos import UnidadDeTrabajo

_log = logging.getLogger(__name__)


def exigir_dentro_de_residencia(contexto: ContextoConjunto, unidad_id: UUID, fecha: date) -> None:
    """La fecha de una reserva o visita no pasa del último día del usuario en la unidad."""
    fin = contexto.fin_de_residencia(unidad_id)
    if fin is None or fecha <= fin:
        return
    if contexto.es_arriendo(unidad_id):
        raise DatosInvalidos(
            "FECHA_POSTERIOR_AL_ARRIENDO",
            f"Tu arriendo termina el {fin:%d/%m/%Y}. Si lo renovaste, pide al propietario o a la "
            "administración que actualicen la fecha.",
        )
    raise DatosInvalidos(
        "FECHA_POSTERIOR_A_LA_RESIDENCIA",
        f"Tu periodo en la unidad termina el {fin:%d/%m/%Y}",
    )


@dataclass(frozen=True, slots=True)
class CambioResidencia:
    reside: bool
    motivo: str
    fecha_efectiva: date


@dataclass(frozen=True, slots=True)
class ResidenciaUnidad:
    """Quién vive hoy en la unidad y cómo ha cambiado."""

    residentes: Sequence[MiembroConjunto]
    historial: Sequence[PeriodoResidencia]

    @property
    def por_confirmar(self) -> list[PeriodoResidencia]:
        return [p for p in self.historial if p.por_confirmar]


async def residencia_de_unidad(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, unidad_id: UUID
) -> ResidenciaUnidad:
    """La ven la administración y los propietarios de la unidad (que ven su historial completo)."""
    if not contexto.tiene_rol(Rol.ADMIN):
        propias = contexto.residencias(unidad_id)
        if not propias:
            raise NoEncontrado("UNIDAD_NO_ENCONTRADA", "La unidad no existe")
        if not any(m.tipo_residente == TipoResidente.PROPIETARIO for m in propias):
            raise AccesoDenegado(
                "SOLO_PROPIETARIO", "Solo la administración y el propietario ven la residencia"
            )
    if await uow.unidades.por_id(contexto.conjunto_id, unidad_id) is None:
        raise NoEncontrado("UNIDAD_NO_ENCONTRADA", "La unidad no existe")
    miembros = await uow.membresias.buscar(
        contexto.conjunto_id, rol=Rol.RESIDENT, unidad_id=unidad_id
    )
    return ResidenciaUnidad(
        residentes=[m for m in miembros if m.membresia.reside_en_unidad],
        historial=await uow.membresias.historial_residencia(contexto.conjunto_id, unidad_id),
    )


async def _desde_efectivo(uow: UnidadDeTrabajo, membresia: Membresia, desde: date) -> date:
    """Un periodo nuevo no empieza antes de la membresía ni del periodo que cierra."""
    abierta = await uow.membresias.residencia_abierta(membresia.conjunto_id, membresia.id)
    return max(desde, membresia.fecha_inicio, abierta.desde if abierta else desde)


async def _cambiar(
    uow: UnidadDeTrabajo,
    titular: Membresia,
    reside: bool,
    desde: date,
    origen: OrigenResidencia,
    motivo: str | None,
    arriendo_id: UUID | None,
    actor_id: UUID | None,
) -> list[str]:
    """Cambia la residencia del titular y la de los familiares de su hogar; devuelve los ids de
    los familiares que cambiaron."""
    conjunto_id = titular.conjunto_id
    await uow.membresias.cambiar_residencia(
        conjunto_id, titular.id, reside, desde, origen, motivo, arriendo_id, actor_id
    )
    familiares: list[str] = []
    for familiar in await uow.membresias.buscar(
        conjunto_id, hogar_de_id=titular.id, incluir_fuera_de_vigencia=True
    ):
        m = familiar.membresia
        if m.id == titular.id or m.reside_en_unidad == reside:
            continue
        await uow.membresias.cambiar_residencia(
            conjunto_id,
            m.id,
            reside,
            await _desde_efectivo(uow, m, desde),
            OrigenResidencia.HOGAR,
            None,
            None,
            actor_id,
        )
        familiares.append(str(m.id))
    return familiares


async def cambiar_residencia(
    uow: UnidadDeTrabajo,
    contexto: ContextoConjunto,
    membresia_id: UUID,
    cambio: CambioResidencia,
    hoy: date,
) -> None:
    """«Cambiar residencia»: la administración marca si el propietario vive en la unidad.

    También confirma un periodo por confirmar (terminó el arriendo que lo pasó a no residente),
    aunque el propietario siga sin vivir ahí."""
    if not contexto.tiene_rol(Rol.ADMIN):
        raise AccesoDenegado("SOLO_ADMIN", "Solo la administración cambia la residencia")
    miembro = await uow.membresias.miembro(contexto.conjunto_id, membresia_id)
    if (
        miembro is None
        or miembro.membresia.rol != Rol.RESIDENT
        or miembro.membresia.unidad_id is None
    ):
        raise NoEncontrado("MEMBRESIA_NO_ENCONTRADA", "La membresía no existe en este conjunto")
    m = miembro.membresia
    if m.tipo_residente != TipoResidente.PROPIETARIO:
        raise Conflicto(
            "RESIDENCIA_SOLO_PROPIETARIO",
            "Solo se cambia la residencia del propietario: el arrendatario y el familiar "
            "siempre viven en la unidad",
        )
    if not m.activo:
        raise Conflicto("MEMBRESIA_INACTIVA", "La membresía no está activa")
    motivo = cambio.motivo.strip()
    if not motivo:
        raise DatosInvalidos("MOTIVO_REQUERIDO", "Indica el motivo del cambio")
    if cambio.fecha_efectiva > hoy:
        raise DatosInvalidos("FECHA_EFECTIVA_FUTURA", "La fecha efectiva no puede ser futura")
    abierta = await uow.membresias.residencia_abierta(contexto.conjunto_id, m.id)
    minimo = max(m.fecha_inicio, abierta.desde if abierta else m.fecha_inicio)
    if cambio.fecha_efectiva < minimo:
        raise DatosInvalidos(
            "FECHA_EFECTIVA_INVALIDA",
            f"La fecha efectiva no puede ser anterior al {minimo:%d/%m/%Y}, "
            "cuando empezó la residencia vigente",
        )
    por_confirmar = abierta is not None and abierta.por_confirmar
    if cambio.reside == m.reside_en_unidad and not por_confirmar:
        raise Conflicto("RESIDENCIA_SIN_CAMBIO", "La residencia ya está así")
    familiares = await _cambiar(
        uow,
        m,
        cambio.reside,
        cambio.fecha_efectiva,
        OrigenResidencia.ADMIN,
        motivo,
        None,
        contexto.usuario.id,
    )
    await uow.auditoria.registrar(
        EventoAuditoria(
            accion="CAMBIAR_RESIDENCIA",
            entidad="membresia",
            entidad_id=str(m.id),
            usuario_id=contexto.usuario.id,
            conjunto_id=contexto.conjunto_id,
            datos={
                "unidadId": str(m.unidad_id),
                "antes": {"resideEnUnidad": m.reside_en_unidad},
                "despues": {"resideEnUnidad": cambio.reside},
                "motivo": motivo,
                "fechaEfectiva": cambio.fecha_efectiva.isoformat(),
                "confirmaFinDeArriendo": por_confirmar,
                "familiares": familiares,
            },
        )
    )


async def aplicar_arriendo(
    uow: UnidadDeTrabajo, arriendo: Membresia, hoy: date, actor_id: UUID | None
) -> list[MiembroConjunto]:
    """Arriendo vigente ⇒ los propietarios que residen en la unidad pasan a no residentes.

    Se aplica una sola vez por propietario y arriendo: si después la administración marca que
    el propietario sí reside, el mismo arriendo no lo vuelve a cambiar."""
    if (
        not arriendo.activo
        or arriendo.tipo_residente != TipoResidente.ARRENDATARIO
        or arriendo.unidad_id is None
        or arriendo.fecha_inicio > hoy
        or (arriendo.fecha_fin is not None and arriendo.fecha_fin < hoy)
    ):
        return []
    conjunto_id = arriendo.conjunto_id
    aplicados = {
        p.membresia_id
        for p in await uow.membresias.residencias_por_arriendo(conjunto_id, arriendo.id)
    }
    propietarios = [
        p
        for p in await uow.membresias.buscar(
            conjunto_id,
            unidad_id=arriendo.unidad_id,
            tipo_residente=TipoResidente.PROPIETARIO,
            incluir_fuera_de_vigencia=True,
        )
        if p.membresia.reside_en_unidad and p.membresia.id not in aplicados
    ]
    for propietario in propietarios:
        m = propietario.membresia
        desde = await _desde_efectivo(uow, m, arriendo.fecha_inicio)
        familiares = await _cambiar(
            uow, m, False, desde, OrigenResidencia.ARRIENDO, None, arriendo.id, actor_id
        )
        await uow.auditoria.registrar(
            EventoAuditoria(
                accion="RESIDENCIA_POR_ARRIENDO",
                entidad="membresia",
                entidad_id=str(m.id),
                usuario_id=actor_id,
                conjunto_id=conjunto_id,
                datos={
                    "unidadId": str(arriendo.unidad_id),
                    "arriendoId": str(arriendo.id),
                    "antes": {"resideEnUnidad": True},
                    "despues": {"resideEnUnidad": False},
                    "fechaEfectiva": desde.isoformat(),
                    "familiares": familiares,
                },
            )
        )
    return propietarios


async def aplicar_arriendos_vigentes(uow: UnidadDeTrabajo, hoy: date) -> int:
    """Tarea periódica: aplica los arriendos que empezaron después de registrarse.

    Cada arriendo va en su propio punto de guardado: si uno falla, los demás siguen."""
    aplicados = 0
    for arriendo in await uow.membresias.arriendos_por_aplicar(hoy):
        try:
            async with uow.punto_de_guardado():
                if await aplicar_arriendo(uow, arriendo, hoy, None):
                    aplicados += 1
        except Exception:
            _log.exception("No se pudo aplicar el arriendo %s a la residencia", arriendo.id)
    return aplicados


async def avisar_fin_de_arriendo(
    uow: UnidadDeTrabajo, avisos: Avisos, arriendo: MiembroConjunto
) -> None:
    """Terminó un arriendo: si pasó propietarios a no residentes, la administración confirma si
    vuelven a vivir en la unidad (la ficha lo muestra por confirmar)."""
    m = arriendo.membresia
    if m.tipo_residente != TipoResidente.ARRENDATARIO or m.unidad_id is None:
        return
    pendientes = [
        p
        for p in await uow.membresias.residencias_por_arriendo(m.conjunto_id, m.id)
        if p.por_confirmar
    ]
    if not pendientes:
        return
    conjunto = await uow.conjuntos.por_id(m.conjunto_id)
    if conjunto is None:
        return
    await avisos.residencia_por_confirmar(
        uow,
        conjunto,
        m.unidad_id,
        arriendo.unidad_etiqueta or "",
        sorted({p.nombre_completo for p in pendientes}),
    )
