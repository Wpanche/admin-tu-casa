"""Lectura pública de la tarifa vigente para la página de venta del portal.

Todo sale de la tarifa base que el SUPER_ADMIN registra en la plataforma (``PlanTarifario``) y de
los datos de tuCasa (``DatosFacturacion``): la página no tiene precios propios. La cotización usa
el mismo cálculo de la factura (``liquidar``) sin condiciones negociadas.
"""

from dataclasses import dataclass
from datetime import date

from app.core.errores import NoEncontrado
from app.domain.enums import Periodicidad
from app.domain.puertos import UnidadDeTrabajo
from app.domain.suscripciones import (
    DatosFacturacion,
    Liquidacion,
    PlanTarifario,
    liquidar,
    plan_vigente,
)

MAX_VIVIENDAS_COTIZACION = 100_000


@dataclass(frozen=True, slots=True)
class TarifaPublica:
    plan: PlanTarifario | None
    contacto: DatosFacturacion | None


@dataclass(frozen=True, slots=True)
class Cotizacion:
    viviendas: int
    mensual: Liquidacion
    anual: Liquidacion


async def tarifa_publica(uow: UnidadDeTrabajo, hoy: date) -> TarifaPublica:
    return TarifaPublica(
        plan=plan_vigente(await uow.suscripciones.planes(), hoy),
        contacto=await uow.suscripciones.datos_facturacion(),
    )


async def cotizar(uow: UnidadDeTrabajo, hoy: date, viviendas: int) -> Cotizacion:
    plan = plan_vigente(await uow.suscripciones.planes(), hoy)
    if plan is None:
        raise NoEncontrado("SIN_TARIFA", "Todavía no hay una tarifa publicada")
    return Cotizacion(
        viviendas=viviendas,
        mensual=liquidar(viviendas, plan, {}, Periodicidad.MENSUAL),
        anual=liquidar(viviendas, plan, {}, Periodicidad.ANUAL),
    )
