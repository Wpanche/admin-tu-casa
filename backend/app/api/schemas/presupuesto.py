"""Esquemas de la Fase 13: presupuesto anual, cuotas por unidad y ejecución presupuestal."""

from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from pydantic import Field

from app.api.schemas.base import Esquema
from app.application.presupuesto import (
    CuotaUnidad,
    EjecucionPresupuestal,
    IngresoMes,
    SimulacionCuotas,
    VistaPresupuesto,
)
from app.domain.presupuesto import (
    EstadoRubro,
    IngresoPresupuesto,
    LineaEjecucion,
    PresupuestoAprobado,
    Proyecto,
    RubroGasto,
)


class RubroSalida(Esquema):
    categoria_id: UUID
    nombre: str
    valor: int

    @classmethod
    def desde(cls, r: RubroGasto) -> "RubroSalida":
        return cls(categoria_id=r.categoria_id, nombre=r.nombre, valor=r.valor)


class IngresoSalida(Esquema):
    nombre: str
    valor: int

    @classmethod
    def desde(cls, i: IngresoPresupuesto) -> "IngresoSalida":
        return cls(nombre=i.nombre, valor=i.valor)


class ProyectoSalida(Esquema):
    gastos: list[RubroSalida]
    ingresos: list[IngresoSalida]
    total_gastos: int
    total_ingresos: int
    a_repartir: int
    cuota_mensual: int
    porcentaje_fondo: Decimal
    fondo_mensual: int

    @classmethod
    def desde(cls, p: Proyecto) -> "ProyectoSalida":
        return cls(
            gastos=[RubroSalida.desde(r) for r in p.gastos],
            ingresos=[IngresoSalida.desde(i) for i in p.ingresos],
            total_gastos=p.total_gastos,
            total_ingresos=p.total_ingresos,
            a_repartir=p.a_repartir,
            cuota_mensual=p.cuota_mensual,
            porcentaje_fondo=p.porcentaje_fondo,
            fondo_mensual=p.fondo_mensual,
        )


class VersionSalida(Esquema):
    version: int
    fecha_asamblea: date
    proyecto: ProyectoSalida
    observaciones: str | None
    aprobado_por: str
    aprobado_en: datetime

    @classmethod
    def desde(cls, v: PresupuestoAprobado) -> "VersionSalida":
        return cls(
            version=v.version,
            fecha_asamblea=v.fecha_asamblea,
            proyecto=ProyectoSalida.desde(v.proyecto),
            observaciones=v.observaciones,
            aprobado_por=v.aprobado_por_nombre,
            aprobado_en=v.aprobado_en,
        )


class PresupuestoSalida(Esquema):
    anio: int
    borrador: ProyectoSalida | None
    borrador_difiere: bool
    versiones: list[VersionSalida]
    cuota_vigente: int | None

    @classmethod
    def desde(cls, v: VistaPresupuesto) -> "PresupuestoSalida":
        return cls(
            anio=v.anio,
            borrador=ProyectoSalida.desde(v.borrador) if v.borrador else None,
            borrador_difiere=v.borrador_difiere,
            versiones=[VersionSalida.desde(x) for x in v.versiones],
            cuota_vigente=v.cuota_vigente,
        )


class IngresoPresupuestoEntrada(Esquema):
    nombre: str = Field(min_length=1, max_length=100)
    valor: int = Field(gt=0)


class IngresosPresupuestoEntrada(Esquema):
    ingresos: list[IngresoPresupuestoEntrada] = Field(max_length=50)


class CuotaUnidadSalida(Esquema):
    unidad_id: UUID
    unidad: str
    coeficiente: Decimal
    ordinaria: int
    fondo: int
    total: int
    vigente: int
    diferencia: int

    @classmethod
    def desde(cls, c: CuotaUnidad) -> "CuotaUnidadSalida":
        return cls(
            unidad_id=c.unidad_id,
            unidad=c.unidad_etiqueta,
            coeficiente=c.coeficiente,
            ordinaria=c.ordinaria,
            fondo=c.fondo,
            total=c.total,
            vigente=c.vigente,
            diferencia=c.diferencia,
        )


class SimulacionSalida(Esquema):
    anio: int
    cuota_mensual: int
    fondo_mensual: int
    suma_coeficientes: Decimal
    cuotas: list[CuotaUnidadSalida]

    @classmethod
    def desde(cls, s: SimulacionCuotas) -> "SimulacionSalida":
        return cls(
            anio=s.anio,
            cuota_mensual=s.proyecto.cuota_mensual,
            fondo_mensual=s.proyecto.fondo_mensual,
            suma_coeficientes=s.suma_coeficientes,
            cuotas=[CuotaUnidadSalida.desde(c) for c in s.cuotas],
        )


class LineaEjecucionSalida(Esquema):
    categoria_id: UUID
    nombre: str
    presupuesto_anual: int
    presupuesto_a_la_fecha: int
    ejecutado: int
    comprometido: int
    en_tramite: int
    disponible: int
    desviacion: int
    porcentaje: Decimal | None
    estado: EstadoRubro
    pagado_por_mes: list[int]

    @classmethod
    def desde(cls, linea: LineaEjecucion) -> "LineaEjecucionSalida":
        return cls(
            categoria_id=linea.categoria_id,
            nombre=linea.nombre,
            presupuesto_anual=linea.presupuesto_anual,
            presupuesto_a_la_fecha=linea.presupuesto_a_la_fecha,
            ejecutado=linea.ejecutado,
            comprometido=linea.comprometido,
            en_tramite=linea.en_tramite,
            disponible=linea.disponible,
            desviacion=linea.desviacion,
            porcentaje=linea.porcentaje_anual,
            estado=linea.estado,
            pagado_por_mes=list(linea.pagado_por_mes),
        )


class IngresoMesSalida(Esquema):
    mes: int
    presupuestado: int
    facturado: int
    recaudado: int

    @classmethod
    def desde(cls, i: IngresoMes) -> "IngresoMesSalida":
        return cls(
            mes=i.mes, presupuestado=i.presupuestado, facturado=i.facturado, recaudado=i.recaudado
        )


class EjecucionPresupuestoSalida(Esquema):
    anio: int
    version: int | None
    corte: int
    total_presupuesto: int
    total_a_la_fecha: int
    total_ejecutado: int
    total_comprometido: int
    lineas: list[LineaEjecucionSalida]
    ingresos: list[IngresoMesSalida]

    @classmethod
    def desde(cls, e: EjecucionPresupuestal) -> "EjecucionPresupuestoSalida":
        return cls(
            anio=e.anio,
            version=e.version,
            corte=e.corte,
            total_presupuesto=sum(x.presupuesto_anual for x in e.lineas),
            total_a_la_fecha=sum(x.presupuesto_a_la_fecha for x in e.lineas),
            total_ejecutado=sum(x.ejecutado for x in e.lineas),
            total_comprometido=sum(x.comprometido for x in e.lineas),
            lineas=[LineaEjecucionSalida.desde(x) for x in e.lineas],
            ingresos=[IngresoMesSalida.desde(i) for i in e.ingresos],
        )
