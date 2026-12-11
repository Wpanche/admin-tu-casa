"""Novedades de interés común para la pantalla de inicio.

Reúne lo que cualquier propietario o residente debería ver al entrar, sin buscarlo en el menú:
comunicados fijados o recientes, asambleas por venir o en curso, postulaciones abiertas al
consejo, actas recién adjuntas y el consejo recién aprobado. Cada fuente respeta quién puede
verla: las asambleas solo las ven los propietarios, sus apoderados y los órganos de control.
Los trámites que esperan una acción de la persona (por ejemplo, los votos del consejo) no van
aquí: son los pendientes de la bandeja.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum

from app.application import asambleas, comunicados
from app.application.consejo import propietarios_activos
from app.core.errores import AccesoDenegado
from app.domain.asambleas import Asamblea
from app.domain.entidades import ContextoConjunto
from app.domain.enums import EstadoAsamblea
from app.domain.puertos import UnidadDeTrabajo

# Comunicados sin fijar que se muestran, y hasta cuándo un comunicado es reciente.
MAX_COMUNICADOS = 3
DIAS_COMUNICADO_RECIENTE = 15
# Cuánto tiempo se anuncian el acta adjunta y el consejo aprobado.
DIAS_RECIENTE = 30
MAX_NOVEDADES = 8


class TipoNovedad(StrEnum):
    COMUNICADO = "COMUNICADO"
    ASAMBLEA = "ASAMBLEA"
    POSTULACION_CONSEJO = "POSTULACION_CONSEJO"
    ACTA = "ACTA"
    CONSEJO = "CONSEJO"


@dataclass(frozen=True, slots=True)
class Novedad:
    clave: str
    tipo: TipoNovedad
    titulo: str
    detalle: str | None
    fecha: datetime
    # Pantalla donde se ve el detalle (``None`` si es solo informativa).
    ruta: str | None
    # Pide atención: una asamblea en curso o las postulaciones abiertas.
    destacada: bool = False


async def _comunicados(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, ahora: datetime
) -> list[Novedad]:
    desde = ahora - timedelta(days=DIAS_COMUNICADO_RECIENTE)
    muro = await comunicados.listar(uow, contexto, None)
    fijados = [c for c in muro if c.datos.fijado]
    recientes = [c for c in muro if not c.datos.fijado and c.publicado_en >= desde]
    return [
        Novedad(
            clave=f"comunicado:{c.id}",
            tipo=TipoNovedad.COMUNICADO,
            titulo=c.datos.titulo,
            detalle=f"Comunicado de {c.autor_nombre}" + (" · fijado" if c.datos.fijado else ""),
            fecha=c.publicado_en,
            ruta="/comunicados",
        )
        for c in [*fijados, *recientes[:MAX_COMUNICADOS]]
    ]


async def _asambleas_visibles(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto
) -> Sequence[Asamblea]:
    try:
        return await asambleas.listar(uow, contexto)
    except AccesoDenegado:
        # Arrendatarios y familiares no participan en las asambleas.
        return ()


async def _asambleas(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, ahora: datetime
) -> list[Novedad]:
    novedades: list[Novedad] = []
    hace = ahora - timedelta(days=DIAS_RECIENTE)
    for a in await _asambleas_visibles(uow, contexto):
        ruta = f"/asambleas/{a.id}"
        cuando = a.datos.fecha_hora
        if a.estado == EstadoAsamblea.EN_CURSO:
            novedades.append(
                Novedad(
                    f"asamblea:{a.id}",
                    TipoNovedad.ASAMBLEA,
                    f"En curso: {a.datos.titulo}",
                    "Registra tu asistencia y vota desde la app",
                    cuando,
                    ruta,
                    destacada=True,
                )
            )
        elif a.estado == EstadoAsamblea.CONVOCADA and cuando >= ahora - timedelta(hours=12):
            novedades.append(
                Novedad(
                    f"asamblea:{a.id}",
                    TipoNovedad.ASAMBLEA,
                    a.datos.titulo,
                    "Asamblea convocada: revisa el orden del día o da tu poder",
                    cuando,
                    ruta,
                )
            )
        elif (
            a.estado == EstadoAsamblea.CERRADA
            and a.acta_adjuntada_en is not None
            and a.acta_adjuntada_en >= hace
        ):
            novedades.append(
                Novedad(
                    f"acta:{a.id}",
                    TipoNovedad.ACTA,
                    f"Acta de {a.datos.titulo}",
                    "Ya puedes consultar el acta firmada",
                    a.acta_adjuntada_en,
                    ruta,
                )
            )
        if (
            a.elige_consejo
            and a.estado in (EstadoAsamblea.CONVOCADA, EstadoAsamblea.EN_CURSO)
            and contexto.es_propietario
            and not any(v.es_eleccion for v in await uow.asambleas.votaciones(a.id))
        ):
            novedades.append(
                Novedad(
                    f"postulacion:{a.id}",
                    TipoNovedad.POSTULACION_CONSEJO,
                    "Postúlate al consejo de administración",
                    f"La asamblea «{a.datos.titulo}» elige consejo",
                    cuando,
                    ruta,
                    destacada=True,
                )
            )
    return novedades


async def _consejo(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, ahora: datetime
) -> list[Novedad]:
    cambio = await uow.cambios_consejo.ultimo_aprobado(contexto.conjunto_id)
    if cambio is None or cambio.resuelto_en is None:
        return []
    if cambio.resuelto_en < ahora - timedelta(days=DIAS_RECIENTE) or not cambio.entrantes:
        return []
    propietarios = await propietarios_activos(uow, contexto.conjunto_id)
    nombres = [propietarios[u].nombre_completo for u in cambio.entrantes if u in propietarios]
    return [
        Novedad(
            f"consejo:{cambio.id}",
            TipoNovedad.CONSEJO,
            "Hay cambios en el consejo de administración",
            ("Entran: " + ", ".join(nombres)) if nombres else None,
            cambio.resuelto_en,
            None,
        )
    ]


async def listar(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, ahora: datetime
) -> list[Novedad]:
    """Primero lo que pide atención; luego lo más reciente."""
    novedades = [
        *await _comunicados(uow, contexto, ahora),
        *await _asambleas(uow, contexto, ahora),
        *await _consejo(uow, contexto, ahora),
    ]
    novedades.sort(key=lambda n: n.fecha, reverse=True)
    novedades.sort(key=lambda n: not n.destacada)
    return novedades[:MAX_NOVEDADES]
