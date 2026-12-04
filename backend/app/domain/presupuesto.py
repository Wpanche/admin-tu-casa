"""Presupuesto anual de la copropiedad y su ejecución (Fase 13).

La asamblea aprueba cada año el presupuesto de gastos (Art. 38 Ley 675), que define la cuota
ordinaria: lo que falta después de los otros ingresos se reparte en doce cuotas mensuales y
cada unidad paga según su coeficiente. El administrador informa su ejecución: lo pagado en cada
categoría frente a lo presupuestado a la fecha y en el año.

Todo es entero en pesos: los repartos (por mes o por unidad) suman exactamente el total.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal
from enum import StrEnum
from uuid import UUID

from app.domain.cartera import valor_fondo
from app.domain.entidades import Archivo

MESES = 12
_CENTESIMAS = Decimal("0.01")


class EstadoRubro(StrEnum):
    # Lo pagado va al ritmo del presupuesto (o por debajo).
    EN_RANGO = "EN_RANGO"
    # Se ha pagado más de lo presupuestado hasta el mes de corte, sin pasar el año.
    POR_ENCIMA = "POR_ENCIMA"
    # Lo pagado más lo aprobado sin pagar supera el presupuesto del año.
    EXCEDIDO = "EXCEDIDO"
    # Hay pagos en una categoría sin presupuesto.
    SIN_PRESUPUESTO = "SIN_PRESUPUESTO"


@dataclass(frozen=True, slots=True)
class RubroGasto:
    categoria_id: UUID
    nombre: str
    valor: int


@dataclass(frozen=True, slots=True)
class IngresoPresupuesto:
    nombre: str
    valor: int


@dataclass(frozen=True, slots=True)
class Proyecto:
    """Las cifras de un presupuesto (el borrador vigente o una versión aprobada)."""

    gastos: tuple[RubroGasto, ...]
    ingresos: tuple[IngresoPresupuesto, ...]
    porcentaje_fondo: Decimal

    @property
    def total_gastos(self) -> int:
        return sum(r.valor for r in self.gastos)

    @property
    def total_ingresos(self) -> int:
        return sum(i.valor for i in self.ingresos)

    @property
    def a_repartir(self) -> int:
        """Lo que se cubre con cuotas ordinarias en el año."""
        return max(self.total_gastos - self.total_ingresos, 0)

    @property
    def cuota_mensual(self) -> int:
        """Cuota ordinaria mensual de todo el conjunto, redondeada hacia arriba al peso para
        que las doce cuotas cubran el año."""
        return -(-self.a_repartir // MESES)

    @property
    def fondo_mensual(self) -> int:
        """Aporte mensual al fondo de imprevistos (Art. 35), como lo factura la cartera."""
        return valor_fondo(self.cuota_mensual, self.porcentaje_fondo)


@dataclass(frozen=True, slots=True)
class PresupuestoAprobado:
    id: UUID
    conjunto_id: UUID
    anio: int
    version: int
    fecha_asamblea: date
    acta: Archivo
    proyecto: Proyecto
    cuota_mensual: int
    observaciones: str | None
    aprobado_por_nombre: str
    aprobado_en: datetime


@dataclass(frozen=True, slots=True)
class NuevoPresupuestoAprobado:
    conjunto_id: UUID
    anio: int
    fecha_asamblea: date
    acta_archivo_id: UUID
    proyecto: Proyecto
    observaciones: str | None
    aprobado_por_id: UUID
    aprobado_en: datetime


def repartir_en_meses(valor: int) -> tuple[int, ...]:
    """Reparte un valor anual en doce meses enteros que suman exactamente el valor; los
    pesos que sobran van a los primeros meses."""
    base, resto = divmod(valor, MESES)
    return tuple(base + (1 if mes < resto else 0) for mes in range(MESES))


def mes_de_corte(anio: int, hoy: date) -> int:
    """Meses del año ya transcurridos (incluido el actual) para comparar la ejecución."""
    if anio < hoy.year:
        return MESES
    if anio > hoy.year:
        return 0
    return hoy.month


def porcentaje(parte: int, total: int) -> Decimal | None:
    if total <= 0:
        return None
    return (Decimal(parte) * 100 / Decimal(total)).quantize(_CENTESIMAS, ROUND_HALF_UP)


@dataclass(frozen=True, slots=True)
class LineaEjecucion:
    categoria_id: UUID
    nombre: str
    presupuesto_anual: int
    presupuesto_a_la_fecha: int
    # Pagado en cada mes del año (enero = índice 0).
    pagado_por_mes: tuple[int, ...]
    # Aprobado por el consejo y aún sin pagar.
    comprometido: int
    # En votación del consejo.
    en_tramite: int

    @property
    def ejecutado(self) -> int:
        return sum(self.pagado_por_mes)

    @property
    def disponible(self) -> int:
        return self.presupuesto_anual - self.ejecutado - self.comprometido

    @property
    def porcentaje_anual(self) -> Decimal | None:
        return porcentaje(self.ejecutado, self.presupuesto_anual)

    @property
    def desviacion(self) -> int:
        """Pagado menos presupuestado a la fecha: positivo si se va por encima."""
        return self.ejecutado - self.presupuesto_a_la_fecha

    @property
    def estado(self) -> EstadoRubro:
        if self.presupuesto_anual == 0:
            return EstadoRubro.SIN_PRESUPUESTO if self.ejecutado else EstadoRubro.EN_RANGO
        if self.ejecutado + self.comprometido > self.presupuesto_anual:
            return EstadoRubro.EXCEDIDO
        if self.ejecutado > self.presupuesto_a_la_fecha:
            return EstadoRubro.POR_ENCIMA
        return EstadoRubro.EN_RANGO


@dataclass(frozen=True, slots=True)
class MovimientosCategoria:
    """Lo que los egresos de una categoría suman en el año."""

    nombre: str
    pagado_por_mes: Mapping[int, int]
    comprometido: int = 0
    en_tramite: int = 0


def ejecutar(
    gastos: Sequence[RubroGasto],
    movimientos: Mapping[UUID, MovimientosCategoria],
    corte: int,
) -> tuple[LineaEjecucion, ...]:
    """Una línea por rubro del presupuesto, y otra por cada categoría con egresos fuera de él.

    ``corte`` es el número de meses transcurridos: el presupuesto a la fecha es la suma de los
    primeros ``corte`` meses del reparto mensual de cada rubro.
    """
    lineas: list[LineaEjecucion] = []
    vistos: set[UUID] = set()
    for rubro in gastos:
        vistos.add(rubro.categoria_id)
        datos = movimientos.get(rubro.categoria_id)
        lineas.append(_linea(rubro.categoria_id, rubro.nombre, rubro.valor, datos, corte))
    for categoria_id, datos in sorted(movimientos.items(), key=lambda par: par[1].nombre):
        if categoria_id in vistos:
            continue
        if not (sum(datos.pagado_por_mes.values()) or datos.comprometido or datos.en_tramite):
            continue
        lineas.append(_linea(categoria_id, datos.nombre, 0, datos, corte))
    return tuple(lineas)


def _linea(
    categoria_id: UUID,
    nombre: str,
    anual: int,
    datos: MovimientosCategoria | None,
    corte: int,
) -> LineaEjecucion:
    por_mes = datos.pagado_por_mes if datos else {}
    return LineaEjecucion(
        categoria_id=categoria_id,
        nombre=nombre,
        presupuesto_anual=anual,
        presupuesto_a_la_fecha=sum(repartir_en_meses(anual)[:corte]),
        pagado_por_mes=tuple(por_mes.get(mes, 0) for mes in range(1, MESES + 1)),
        comprometido=datos.comprometido if datos else 0,
        en_tramite=datos.en_tramite if datos else 0,
    )
