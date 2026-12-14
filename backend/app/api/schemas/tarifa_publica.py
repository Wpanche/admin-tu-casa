"""Esquemas públicos de la tarifa vigente (sin datos internos como ids o quién la creó)."""

from datetime import date
from decimal import Decimal

from pydantic import Field

from app.api.schemas.base import Esquema
from app.api.schemas.suscripciones import PasoSalida, TramoEsquema
from app.application.tarifa_publica import Cotizacion, TarifaPublica
from app.domain.suscripciones import MAX_URL_DEMO, Liquidacion, PresenciaComercial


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
    # Solo dígitos con indicativo, listo para ``https://wa.me/<numero>``.
    whatsapp: str | None = None
    # Enlace https para agendar una demostración.
    url_demo: str | None = None


class ResumenPlataformaSalida(Esquema):
    conjuntos_activos: int
    viviendas_gestionadas: int


class PresenciaComercialEsquema(Esquema):
    """Lo que el SUPER_ADMIN configura para la página de venta."""

    # Acepta «+57 300 123 4567»; se guarda en solo dígitos con indicativo.
    whatsapp: str | None = Field(default=None, max_length=20)
    url_demo: str | None = Field(default=None, max_length=MAX_URL_DEMO)
    # Publica cuántos conjuntos y viviendas atiende tuCasa (si son al menos 3 conjuntos).
    mostrar_cifras_publicas: bool = False

    @classmethod
    def desde(cls, p: PresenciaComercial) -> "PresenciaComercialEsquema":
        return cls(
            whatsapp=p.whatsapp,
            url_demo=p.url_demo,
            mostrar_cifras_publicas=p.mostrar_cifras_publicas,
        )

    def a_datos(self) -> PresenciaComercial:
        return PresenciaComercial(self.whatsapp, self.url_demo, self.mostrar_cifras_publicas)


class TarifaPublicaSalida(Esquema):
    plan: PlanPublicoSalida | None
    contacto: ContactoPublicoSalida | None
    # Cifras reales de la plataforma; None si no se publican.
    resumen_plataforma: ResumenPlataformaSalida | None = None

    @classmethod
    def desde(cls, t: TarifaPublica) -> "TarifaPublicaSalida":
        p, c, r = t.plan, t.contacto, t.resumen
        return cls(
            resumen_plataforma=ResumenPlataformaSalida(
                conjuntos_activos=r.conjuntos_activos,
                viviendas_gestionadas=r.viviendas_gestionadas,
            )
            if r
            else None,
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
                nombre=c.razon_social,
                ciudad=c.ciudad,
                telefono=c.telefono,
                email=c.email,
                whatsapp=t.presencia.whatsapp,
                url_demo=t.presencia.url_demo,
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
