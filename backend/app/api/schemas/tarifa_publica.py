"""Esquemas públicos de la tarifa vigente (sin datos internos como ids o quién la creó)."""

from datetime import date
from decimal import Decimal

from app.api.schemas.base import Esquema
from app.api.schemas.suscripciones import PasoSalida, TramoEsquema
from app.application.tarifa_publica import Cotizacion, TarifaPublica
from app.domain.suscripciones import Liquidacion


class PlanPublicoSalida(Esquema):
    nombre: str
    vigente_desde: date
    valor_minimo_mensual: int
    descuento_pago_anual_pct: Decimal
    dias_prueba: int
    tramos: list[TramoEsquema]


class ContactoPublicoSalida(Esquema):
    nombre: str
    ciudad: str
    telefono: str | None
    email: str


class TarifaPublicaSalida(Esquema):
    plan: PlanPublicoSalida | None
    contacto: ContactoPublicoSalida | None

    @classmethod
    def desde(cls, t: TarifaPublica) -> "TarifaPublicaSalida":
        p, c = t.plan, t.contacto
        return cls(
            plan=PlanPublicoSalida(
                nombre=p.nombre,
                vigente_desde=p.vigente_desde,
                valor_minimo_mensual=p.valor_minimo_mensual,
                descuento_pago_anual_pct=p.descuento_pago_anual_pct,
                dias_prueba=p.dias_prueba,
                tramos=[
                    TramoEsquema.desde(tr)
                    for tr in sorted(p.tramos, key=lambda tr: tr.viviendas_desde)
                ],
            )
            if p
            else None,
            contacto=ContactoPublicoSalida(
                nombre=c.razon_social, ciudad=c.ciudad, telefono=c.telefono, email=c.email
            )
            if c
            else None,
        )


class LiquidacionPublicaSalida(Esquema):
    valor_total: int
    pasos: list[PasoSalida]

    @classmethod
    def desde(cls, liquidacion: Liquidacion) -> "LiquidacionPublicaSalida":
        return cls(
            valor_total=liquidacion.valor_total,
            pasos=[
                PasoSalida(concepto=p.concepto, valor=p.valor, negociado=p.negociado)
                for p in liquidacion.pasos
            ],
        )


class CotizacionSalida(Esquema):
    viviendas: int
    mensual: LiquidacionPublicaSalida
    anual: LiquidacionPublicaSalida

    @classmethod
    def desde(cls, c: Cotizacion) -> "CotizacionSalida":
        return cls(
            viviendas=c.viviendas,
            mensual=LiquidacionPublicaSalida.desde(c.mensual),
            anual=LiquidacionPublicaSalida.desde(c.anual),
        )
