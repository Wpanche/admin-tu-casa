"""Esquemas de la Fase 8: tarifa base, suscripciones, facturas de suscripción y métricas."""

from datetime import date, datetime
from decimal import Decimal
from typing import Annotated
from uuid import UUID

from pydantic import EmailStr, Field, StringConstraints

from app.api.schemas.base import Esquema
from app.api.schemas.esquemas import Nit, Texto
from app.application.suscripciones import (
    DetalleFactura,
    DetalleSuscripcion,
    SuscripcionDelConjunto,
)
from app.domain.enums import (
    EstadoFacturaSuscripcion,
    EstadoSuscripcion,
    MetodoPagoSuscripcion,
    Periodicidad,
    TipoCondicion,
)
from app.domain.puertos_suscripciones import MetricasPlataforma
from app.domain.suscripciones import (
    CondicionNegociada,
    DatosFacturacion,
    FacturaSuscripcion,
    PagoSuscripcion,
    ParametrosSuscripcion,
    PlanTarifario,
    Suscripcion,
    Tramo,
)

Motivo = Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=500)]
Porcentaje = Annotated[Decimal, Field(ge=0, lt=100, max_digits=5, decimal_places=2)]
Dias = Annotated[int, Field(ge=0, le=365)]
Pesos = Annotated[int, Field(ge=0, le=10_000_000_000_000)]

# -- tarifa base ----------------------------------------------------------------------------


class TramoEsquema(Esquema):
    viviendas_desde: int = Field(ge=1, le=1_000_000)
    viviendas_hasta: int | None = Field(default=None, ge=1, le=1_000_000)
    valor_por_vivienda: int = Field(gt=0, le=100_000_000)

    @classmethod
    def desde(cls, t: Tramo) -> "TramoEsquema":
        return cls(
            viviendas_desde=t.viviendas_desde,
            viviendas_hasta=t.viviendas_hasta,
            valor_por_vivienda=t.valor_por_vivienda,
        )

    def a_tramo(self) -> Tramo:
        return Tramo(self.viviendas_desde, self.viviendas_hasta, self.valor_por_vivienda)


class TarifaEntrada(Esquema):
    nombre: Texto
    vigente_desde: date
    valor_minimo_mensual: Pesos
    descuento_pago_anual_pct: Porcentaje
    dias_prueba: Dias
    dias_gracia: Dias
    dias_pago: int = Field(ge=1, le=90)
    tramos: list[TramoEsquema] = Field(min_length=1, max_length=50)


class TarifaSalida(Esquema):
    id: UUID
    nombre: str
    vigente_desde: date
    valor_minimo_mensual: int
    descuento_pago_anual_pct: Decimal
    dias_prueba: int
    dias_gracia: int
    dias_pago: int
    tramos: list[TramoEsquema]
    creado_en: datetime

    @classmethod
    def desde(cls, p: PlanTarifario) -> "TarifaSalida":
        return cls(
            id=p.id,
            nombre=p.nombre,
            vigente_desde=p.vigente_desde,
            valor_minimo_mensual=p.valor_minimo_mensual,
            descuento_pago_anual_pct=p.descuento_pago_anual_pct,
            dias_prueba=p.dias_prueba,
            dias_gracia=p.dias_gracia,
            dias_pago=p.dias_pago,
            tramos=[TramoEsquema.desde(t) for t in p.tramos],
            creado_en=p.creado_en,
        )


class DatosFacturacionEsquema(Esquema):
    razon_social: Texto
    nit: Nit
    direccion: Texto
    ciudad: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
    telefono: Annotated[str, StringConstraints(strip_whitespace=True, max_length=30)] | None = None
    email: EmailStr
    instrucciones_pago: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)
    ]

    @classmethod
    def desde(cls, d: DatosFacturacion) -> "DatosFacturacionEsquema":
        return cls(
            razon_social=d.razon_social,
            nit=d.nit,
            direccion=d.direccion,
            ciudad=d.ciudad,
            telefono=d.telefono,
            email=d.email,
            instrucciones_pago=d.instrucciones_pago,
        )

    def a_datos(self) -> DatosFacturacion:
        return DatosFacturacion(
            razon_social=self.razon_social,
            nit=self.nit,
            direccion=self.direccion,
            ciudad=self.ciudad,
            telefono=self.telefono or None,
            email=str(self.email),
            instrucciones_pago=self.instrucciones_pago,
        )


class ParametrosSuscripcionEsquema(Esquema):
    """Conjuntos sin suscripción: días de prueba cuando no había tarifa vigente al crearlos y
    días de anticipación del aviso a la administración."""

    dias_gracia_sin_suscripcion: Dias
    dias_aviso_fin_gracia: int = Field(ge=1, le=60)

    @classmethod
    def desde(cls, p: ParametrosSuscripcion) -> "ParametrosSuscripcionEsquema":
        return cls(
            dias_gracia_sin_suscripcion=p.dias_gracia_sin_suscripcion,
            dias_aviso_fin_gracia=p.dias_aviso_fin_gracia,
        )

    def a_parametros(self) -> ParametrosSuscripcion:
        return ParametrosSuscripcion(
            dias_gracia_sin_suscripcion=self.dias_gracia_sin_suscripcion,
            dias_aviso_fin_gracia=self.dias_aviso_fin_gracia,
        )


# -- suscripciones ----------------------------------------------------------------------------


class SuscripcionEntrada(Esquema):
    conjunto_id: UUID
    periodicidad: Periodicidad
    fecha_inicio: date


class PeriodicidadEntrada(Esquema):
    periodicidad: Periodicidad


class MotivoSuscripcionEntrada(Esquema):
    motivo: Motivo


class SuscripcionSalida(Esquema):
    id: UUID
    conjunto_id: UUID
    conjunto_nombre: str
    estado: EstadoSuscripcion
    periodicidad: Periodicidad
    fecha_inicio: date
    fin_prueba: date | None
    creada_en: datetime
    cancelada_en: datetime | None
    motivo_cancelacion: str | None
    # Primer día que se cobra (después de la prueba o de la última reactivación).
    inicio_cobro: date
    reanudada_desde: date | None

    @classmethod
    def desde(cls, s: Suscripcion) -> "SuscripcionSalida":
        return cls(
            id=s.id,
            conjunto_id=s.conjunto_id,
            conjunto_nombre=s.conjunto_nombre,
            estado=s.estado,
            periodicidad=s.periodicidad,
            fecha_inicio=s.fecha_inicio,
            fin_prueba=s.fin_prueba,
            creada_en=s.creada_en,
            cancelada_en=s.cancelada_en,
            motivo_cancelacion=s.motivo_cancelacion,
            inicio_cobro=s.inicio_cobro,
            reanudada_desde=s.reanudada_desde,
        )


class CondicionEntrada(Esquema):
    tipo: TipoCondicion
    valor: Decimal = Field(ge=0, le=10_000_000_000_000, decimal_places=2)
    vigente_desde: date
    vigente_hasta: date | None = None
    motivo: Motivo


class FinCondicionEntrada(Esquema):
    vigente_hasta: date


class CondicionSalida(Esquema):
    id: UUID
    tipo: TipoCondicion
    valor: Decimal
    vigente_desde: date
    vigente_hasta: date | None
    motivo: str
    aprobada_por_nombre: str
    registrada_en: datetime

    @classmethod
    def desde(cls, c: CondicionNegociada) -> "CondicionSalida":
        return cls(
            id=c.id,
            tipo=c.tipo,
            valor=c.valor,
            vigente_desde=c.vigente_desde,
            vigente_hasta=c.vigente_hasta,
            motivo=c.motivo,
            aprobada_por_nombre=c.aprobada_por_nombre,
            registrada_en=c.registrada_en,
        )


class PasoSalida(Esquema):
    concepto: str
    valor: int
    negociado: bool


class FacturaSuscripcionSalida(Esquema):
    id: UUID
    numero: int
    suscripcion_id: UUID
    conjunto_id: UUID
    conjunto_nombre: str
    periodo_desde: date
    periodo_hasta: date
    periodicidad: Periodicidad
    cantidad_viviendas: int
    valor_base: int
    pasos: list[PasoSalida]
    valor_total: int
    valor_pagado: int
    saldo: int
    fecha_emision: date
    fecha_vencimiento: date
    estado: EstadoFacturaSuscripcion
    anulada_en: datetime | None
    motivo_anulacion: str | None

    @classmethod
    def desde(cls, f: FacturaSuscripcion) -> "FacturaSuscripcionSalida":
        return cls(
            id=f.id,
            numero=f.numero,
            suscripcion_id=f.suscripcion_id,
            conjunto_id=f.conjunto_id,
            conjunto_nombre=f.conjunto_nombre,
            periodo_desde=f.periodo_desde,
            periodo_hasta=f.periodo_hasta,
            periodicidad=f.periodicidad,
            cantidad_viviendas=f.cantidad_viviendas,
            valor_base=f.valor_base,
            pasos=[
                PasoSalida(concepto=p.concepto, valor=p.valor, negociado=p.negociado)
                for p in f.pasos
            ],
            valor_total=f.valor_total,
            valor_pagado=f.valor_pagado,
            saldo=f.saldo,
            fecha_emision=f.fecha_emision,
            fecha_vencimiento=f.fecha_vencimiento,
            estado=f.estado,
            anulada_en=f.anulada_en,
            motivo_anulacion=f.motivo_anulacion,
        )


class DetalleSuscripcionSalida(Esquema):
    suscripcion: SuscripcionSalida
    condiciones: list[CondicionSalida]
    facturas: list[FacturaSuscripcionSalida]
    viviendas: int

    @classmethod
    def desde(cls, d: DetalleSuscripcion) -> "DetalleSuscripcionSalida":
        return cls(
            suscripcion=SuscripcionSalida.desde(d.suscripcion),
            condiciones=[CondicionSalida.desde(c) for c in d.condiciones],
            facturas=[FacturaSuscripcionSalida.desde(f) for f in d.facturas],
            viviendas=d.viviendas,
        )


class PagoEntrada(Esquema):
    monto: int = Field(gt=0, le=10_000_000_000_000)
    metodo: MetodoPagoSuscripcion
    referencia: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)
    ]
    fecha_pago: date


class PagoSuscripcionSalida(Esquema):
    id: UUID
    monto: int
    metodo: MetodoPagoSuscripcion
    referencia: str
    fecha_pago: date
    registrado_por_nombre: str
    registrado_en: datetime

    @classmethod
    def desde(cls, p: PagoSuscripcion) -> "PagoSuscripcionSalida":
        return cls(
            id=p.id,
            monto=p.monto,
            metodo=p.metodo,
            referencia=p.referencia,
            fecha_pago=p.fecha_pago,
            registrado_por_nombre=p.registrado_por_nombre,
            registrado_en=p.registrado_en,
        )


class DetalleFacturaSalida(Esquema):
    factura: FacturaSuscripcionSalida
    pagos: list[PagoSuscripcionSalida]

    @classmethod
    def desde(cls, d: DetalleFactura) -> "DetalleFacturaSalida":
        return cls(
            factura=FacturaSuscripcionSalida.desde(d.factura),
            pagos=[PagoSuscripcionSalida.desde(p) for p in d.pagos],
        )


class ConjuntoSinSuscripcionSalida(Esquema):
    id: UUID
    nombre: str
    creado_el: date
    # Último día con acceso completo; después, la administración queda en solo lectura.
    gracia_hasta: date | None


class MetricasSalida(Esquema):
    conjuntos_activos: int
    viviendas_totales: int
    suscripciones: dict[EstadoSuscripcion, int]
    ingresos_recurrentes_mensuales: int
    saldo_vencido: int
    recaudado_mes: int
    # Conjuntos activos sin suscripción: en prueba desde su creación hasta ``graciaHasta``.
    sin_suscripcion: list[ConjuntoSinSuscripcionSalida]

    @classmethod
    def desde(cls, m: MetricasPlataforma) -> "MetricasSalida":
        return cls(
            conjuntos_activos=m.conjuntos_activos,
            viviendas_totales=m.viviendas_totales,
            suscripciones=m.suscripciones,
            ingresos_recurrentes_mensuales=int(m.ingresos_recurrentes_mensuales),
            saldo_vencido=m.saldo_vencido,
            recaudado_mes=m.recaudado_mes,
            sin_suscripcion=[
                ConjuntoSinSuscripcionSalida(
                    id=c.id, nombre=c.nombre, creado_el=c.creado_el, gracia_hasta=c.gracia_hasta
                )
                for c in m.sin_suscripcion
            ],
        )


class SuscripcionConjuntoSalida(Esquema):
    """Lo que ve la administración del conjunto."""

    estado: EstadoSuscripcion | None
    periodicidad: Periodicidad | None
    fin_prueba: date | None
    facturas: list[FacturaSuscripcionSalida]
    # Sin suscripción: último día de la prueba contada desde la creación del conjunto, si ya
    # hay que avisar que está por terminar y si terminó (administración en solo lectura).
    gracia_hasta: date | None = None
    gracia_por_vencer: bool = False
    gracia_vencida: bool = False

    @classmethod
    def desde(cls, d: SuscripcionDelConjunto) -> "SuscripcionConjuntoSalida":
        s = d.suscripcion
        return cls(
            estado=s.estado if s else None,
            periodicidad=s.periodicidad if s else None,
            fin_prueba=s.fin_prueba if s else None,
            facturas=[FacturaSuscripcionSalida.desde(f) for f in d.facturas],
            gracia_hasta=d.gracia.hasta if d.gracia else None,
            gracia_por_vencer=d.gracia_por_vencer,
            gracia_vencida=d.gracia_vencida,
        )
