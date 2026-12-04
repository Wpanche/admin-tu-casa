"""Asambleas de copropietarios: convocatoria, poderes, asistencia, quórum y votaciones.

Reglas de la Ley 675 de 2001 que aplica el dominio:

- **Quórum deliberatorio (art. 45):** más de la mitad de los coeficientes de copropiedad.
  Se mide siempre por coeficiente, aunque el reglamento disponga votar por unidad.
- **Segunda convocatoria (art. 41):** decide con cualquier número plural de propietarios.
- **Mayoría simple (art. 45):** la mitad más uno de lo representado en la sesión.
- **Mayoría calificada (art. 46):** el 70 % del total de la copropiedad.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from uuid import UUID

from app.domain.enums import (
    Convocatoria,
    EstadoAsamblea,
    EstadoVotacion,
    MayoriaVotacion,
    ModalidadAsamblea,
    Representacion,
    SistemaVotacion,
    TipoAsamblea,
)

CIEN = Decimal(100)
# Porcentaje del total que exige la mayoría calificada (art. 46).
PORCENTAJE_CALIFICADA = Decimal(70)
# Un número plural: al menos dos unidades representadas (art. 41).
MINIMO_PLURAL = 2


def peso_de(sistema: SistemaVotacion, coeficiente: Decimal) -> Decimal:
    """Lo que vale el voto de una unidad según el sistema del reglamento."""
    return coeficiente if sistema == SistemaVotacion.COEFICIENTE else Decimal(1)


def porcentaje(parte: Decimal, total: Decimal) -> Decimal:
    if total <= 0:
        return Decimal(0)
    return (parte * CIEN / total).quantize(Decimal("0.01"))


@dataclass(frozen=True, slots=True)
class DatosAsamblea:
    tipo: TipoAsamblea
    modalidad: ModalidadAsamblea
    titulo: str
    orden_del_dia: tuple[str, ...]
    fecha_hora: datetime
    lugar: str | None
    enlace_reunion: str | None
    sistema_votacion: SistemaVotacion
    # Poderes que puede recibir una misma persona (``None``: sin límite en el reglamento).
    max_poderes: int | None


@dataclass(frozen=True, slots=True)
class NuevaAsamblea:
    conjunto_id: UUID
    datos: DatosAsamblea
    convocatoria: Convocatoria
    asamblea_previa_id: UUID | None
    convocada_por_id: UUID
    convocada_en: datetime


@dataclass(frozen=True, slots=True)
class Asamblea:
    id: UUID
    conjunto_id: UUID
    datos: DatosAsamblea
    convocatoria: Convocatoria
    asamblea_previa_id: UUID | None
    estado: EstadoAsamblea
    convocada_por_nombre: str
    convocada_en: datetime
    iniciada_en: datetime | None
    cerrada_en: datetime | None
    motivo_cancelacion: str | None
    recordada_en: datetime | None
    acta_archivo_id: UUID | None

    @property
    def abierta_a_poderes(self) -> bool:
        """Los poderes se otorgan o revocan antes de instalar la reunión."""
        return self.estado == EstadoAsamblea.CONVOCADA


@dataclass(frozen=True, slots=True)
class UnidadAsamblea:
    """Unidad privada con el coeficiente que cuenta para el quórum y los votos."""

    id: UUID
    etiqueta: str
    coeficiente: Decimal


@dataclass(frozen=True, slots=True)
class NuevoPoder:
    conjunto_id: UUID
    asamblea_id: UUID
    unidad_id: UUID
    otorgado_por_id: UUID | None
    apoderado_usuario_id: UUID | None
    apoderado_nombre: str
    apoderado_documento: str
    documento_archivo_id: UUID | None
    registrado_por_id: UUID
    registrado_en: datetime


@dataclass(frozen=True, slots=True)
class Poder:
    id: UUID
    asamblea_id: UUID
    unidad_id: UUID
    unidad_etiqueta: str
    otorgado_por_id: UUID | None
    otorgado_por_nombre: str | None
    apoderado_usuario_id: UUID | None
    apoderado_nombre: str
    apoderado_documento: str
    documento_archivo_id: UUID | None
    registrado_en: datetime
    revocado_en: datetime | None


@dataclass(frozen=True, slots=True)
class NuevaAsistencia:
    conjunto_id: UUID
    asamblea_id: UUID
    unidad_id: UUID
    representacion: Representacion
    poder_id: UUID | None
    usuario_id: UUID | None
    coeficiente: Decimal
    registrada_por_id: UUID
    llegada_en: datetime


@dataclass(frozen=True, slots=True)
class Asistencia:
    id: UUID
    asamblea_id: UUID
    unidad_id: UUID
    unidad_etiqueta: str
    representacion: Representacion
    poder_id: UUID | None
    usuario_id: UUID | None
    # Quien asiste: el usuario conectado o, si la mesa la registró, el apoderado o "Propietario".
    asistente_nombre: str | None
    coeficiente: Decimal
    llegada_en: datetime
    retiro_en: datetime | None


@dataclass(frozen=True, slots=True)
class Quorum:
    """Lo representado en un momento de la sesión."""

    unidades_presentes: int
    coeficiente_presente: Decimal
    unidades_total: int
    coeficiente_total: Decimal

    @property
    def porcentaje(self) -> Decimal:
        return porcentaje(self.coeficiente_presente, self.coeficiente_total)

    @property
    def deliberatorio(self) -> bool:
        """Más de la mitad de los coeficientes de copropiedad (art. 45)."""
        return self.coeficiente_presente * 2 > self.coeficiente_total

    def peso_presente(self, sistema: SistemaVotacion) -> Decimal:
        if sistema == SistemaVotacion.COEFICIENTE:
            return self.coeficiente_presente
        return Decimal(self.unidades_presentes)

    def peso_total(self, sistema: SistemaVotacion) -> Decimal:
        if sistema == SistemaVotacion.COEFICIENTE:
            return self.coeficiente_total
        return Decimal(self.unidades_total)

    def permite_decidir(self, convocatoria: Convocatoria) -> bool:
        if convocatoria == Convocatoria.SEGUNDA:
            return self.unidades_presentes >= MINIMO_PLURAL
        return self.deliberatorio


def quorum(presentes: Sequence[Asistencia], unidades: Sequence[UnidadAsamblea]) -> Quorum:
    return Quorum(
        unidades_presentes=len(presentes),
        coeficiente_presente=sum((a.coeficiente for a in presentes), Decimal(0)),
        unidades_total=len(unidades),
        coeficiente_total=sum((u.coeficiente for u in unidades), Decimal(0)),
    )


@dataclass(frozen=True, slots=True)
class NuevaVotacion:
    conjunto_id: UUID
    asamblea_id: UUID
    enunciado: str
    opciones: tuple[str, ...]
    mayoria: MayoriaVotacion
    creada_por_id: UUID
    creada_en: datetime


@dataclass(frozen=True, slots=True)
class ConteoOpcion:
    unidades: int
    peso: Decimal


@dataclass(frozen=True, slots=True)
class Votacion:
    id: UUID
    asamblea_id: UUID
    orden: int
    enunciado: str
    opciones: tuple[str, ...]
    mayoria: MayoriaVotacion
    estado: EstadoVotacion
    abierta_en: datetime | None
    cerrada_en: datetime | None
    presentes_apertura: int | None
    peso_apertura: Decimal | None
    presentes_cierre: int | None
    peso_cierre: Decimal | None
    # Conteo por opción, en el mismo orden de ``opciones``.
    conteo: tuple[ConteoOpcion, ...]


@dataclass(frozen=True, slots=True)
class Voto:
    votacion_id: UUID
    unidad_id: UUID
    unidad_etiqueta: str
    opcion: int
    peso: Decimal
    votante_nombre: str | None
    registrado_por_nombre: str
    emitido_en: datetime


@dataclass(frozen=True, slots=True)
class NuevoVoto:
    conjunto_id: UUID
    asamblea_id: UUID
    votacion_id: UUID
    unidad_id: UUID
    opcion: int
    peso: Decimal
    asistencia_id: UUID
    usuario_id: UUID | None
    registrado_por_id: UUID
    emitido_en: datetime


@dataclass(frozen=True, slots=True)
class Resultado:
    # Opción con más peso; ``None`` si no hay votos o hay empate en el primer lugar.
    opcion_ganadora: int | None
    # Si la opción ganadora alcanzó la mayoría exigida.
    decision_adoptada: bool
    # Peso sobre el que se calcula la mayoría y el mínimo que debía superar o alcanzar.
    base: Decimal
    umbral: Decimal


def resultado(
    votacion: Votacion,
    peso_presente: Decimal,
    peso_total: Decimal,
) -> Resultado:
    """Resultado de una votación con el quórum al cierre (o el actual, si sigue abierta).

    Mayoría simple: más de la mitad de lo representado en la sesión. Calificada: al menos
    el 70 % del total de la copropiedad. Los pesos vienen ya según el sistema de votación
    (coeficientes o unidades).
    """
    if votacion.mayoria == MayoriaVotacion.SIMPLE:
        base = peso_presente
        umbral = base / 2
    else:
        base = peso_total
        umbral = base * PORCENTAJE_CALIFICADA / CIEN
    pesos = [c.peso for c in votacion.conteo]
    maximo = max(pesos, default=Decimal(0))
    ganadoras = [i for i, p in enumerate(pesos) if p == maximo and p > 0]
    if len(ganadoras) != 1:
        return Resultado(None, False, base, umbral)
    # La simple exige superar la mitad; la calificada, alcanzar el 70 %.
    simple = votacion.mayoria == MayoriaVotacion.SIMPLE
    adoptada = maximo > umbral if simple else maximo >= umbral
    return Resultado(ganadoras[0], adoptada and base > 0, base, umbral)
