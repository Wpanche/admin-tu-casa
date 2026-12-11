"""Cambio del consejo de administración (Ley 675, art. 53).

La asamblea elige el consejo y la administración registra el cambio con el acta. El primer
consejo lo valida tuCasa; los cambios siguientes, el consejo vigente por mayoría de sus miembros
(los que salen también votan). tuCasa puede resolver un cambio si el consejo no responde.
"""

from dataclasses import dataclass
from datetime import date, datetime
from enum import StrEnum
from uuid import UUID


class RevisorCambioConsejo(StrEnum):
    PLATAFORMA = "PLATAFORMA"
    CONSEJO = "CONSEJO"


class EstadoCambioConsejo(StrEnum):
    PENDIENTE = "PENDIENTE"
    APROBADO = "APROBADO"
    RECHAZADO = "RECHAZADO"
    CANCELADO = "CANCELADO"


class VotoCambioConsejo(StrEnum):
    APROBADO = "APROBADO"
    RECHAZADO = "RECHAZADO"


@dataclass(frozen=True, slots=True)
class VotoConsejero:
    usuario_id: UUID
    nombre_completo: str
    voto: VotoCambioConsejo
    comentario: str | None
    votado_en: datetime


@dataclass(frozen=True, slots=True)
class NuevoCambioConsejo:
    conjunto_id: UUID
    acta_documento_id: UUID
    fecha_asamblea: date
    periodo_hasta: date
    entrantes: tuple[UUID, ...]
    salientes: tuple[UUID, ...]
    revisa: RevisorCambioConsejo
    propuesto_por_id: UUID
    propuesto_en: datetime
    # Elección de la asamblea de la que sale el cambio, si se hizo en tuCasa.
    eleccion_id: UUID | None = None


@dataclass(frozen=True, slots=True)
class CambioConsejo:
    id: UUID
    conjunto_id: UUID
    acta_documento_id: UUID
    fecha_asamblea: date
    periodo_hasta: date
    # Usuarios que entran y membresías CONSEJO que salen.
    entrantes: tuple[UUID, ...]
    salientes: tuple[UUID, ...]
    revisa: RevisorCambioConsejo
    estado: EstadoCambioConsejo
    motivo_rechazo: str | None
    propuesto_por_id: UUID
    propuesto_en: datetime
    resuelto_en: datetime | None
    votos: tuple[VotoConsejero, ...] = ()
    eleccion_id: UUID | None = None


def mayoria(consejeros: int) -> int:
    """Votos que aprueban el cambio: más de la mitad del consejo vigente."""
    return consejeros // 2 + 1


def resultado_votacion(consejeros: int, aprobados: int, rechazados: int) -> EstadoCambioConsejo:
    """PENDIENTE mientras la mayoría aún sea posible en un sentido u otro."""
    necesarios = mayoria(consejeros)
    if aprobados >= necesarios:
        return EstadoCambioConsejo.APROBADO
    if consejeros - rechazados < necesarios:
        return EstadoCambioConsejo.RECHAZADO
    return EstadoCambioConsejo.PENDIENTE
