"""Lectura pública de la tarifa vigente para la página de venta del portal.

Todo sale de la tarifa base que el SUPER_ADMIN registra en la plataforma (``PlanTarifario``) y de
los datos de tuCasa (``DatosFacturacion``): la página no tiene precios propios. La cotización usa
el mismo cálculo de la factura (``liquidar``) sin condiciones negociadas.
"""

from dataclasses import dataclass, field
from datetime import date

from app.core.errores import NoEncontrado
from app.domain.entidades import EventoAuditoria, Usuario
from app.domain.enums import Periodicidad
from app.domain.puertos import Reloj, UnidadDeTrabajo
from app.domain.suscripciones import (
    MIN_CONJUNTOS_CIFRAS_PUBLICAS,
    DatosFacturacion,
    Liquidacion,
    PlanTarifario,
    PresenciaComercial,
    ResumenPlataforma,
    limpiar_url_demo,
    liquidar,
    plan_vigente,
)
from app.domain.vitrina import limpiar_whatsapp

MAX_VIVIENDAS_COTIZACION = 100_000


@dataclass(frozen=True, slots=True)
class TarifaPublica:
    plan: PlanTarifario | None
    contacto: DatosFacturacion | None
    presencia: PresenciaComercial = field(default_factory=PresenciaComercial)
    # Cifras reales de la plataforma; None si el SUPER_ADMIN no las publica o aún son pocas.
    resumen: ResumenPlataforma | None = None


@dataclass(frozen=True, slots=True)
class Cotizacion:
    viviendas: int
    mensual: Liquidacion
    anual: Liquidacion


async def _resumen_publico(
    uow: UnidadDeTrabajo, presencia: PresenciaComercial
) -> ResumenPlataforma | None:
    """Las cifras salen de los datos reales y solo si el SUPER_ADMIN lo habilitó y superan el
    mínimo: la página nunca muestra números inventados ni ridículos."""
    if not presencia.mostrar_cifras_publicas:
        return None
    resumen = await uow.suscripciones.resumen_plataforma()
    return resumen if resumen.conjuntos_activos >= MIN_CONJUNTOS_CIFRAS_PUBLICAS else None


async def tarifa_publica(uow: UnidadDeTrabajo, hoy: date) -> TarifaPublica:
    presencia = await uow.suscripciones.presencia_comercial() or PresenciaComercial()
    return TarifaPublica(
        plan=plan_vigente(await uow.suscripciones.planes(), hoy),
        contacto=await uow.suscripciones.datos_facturacion(),
        presencia=presencia,
        resumen=await _resumen_publico(uow, presencia),
    )


async def presencia_comercial(uow: UnidadDeTrabajo) -> PresenciaComercial:
    return await uow.suscripciones.presencia_comercial() or PresenciaComercial()


async def guardar_presencia_comercial(
    uow: UnidadDeTrabajo, reloj: Reloj, super_admin: Usuario, datos: PresenciaComercial
) -> PresenciaComercial:
    """El SUPER_ADMIN guarda el WhatsApp, el enlace de demostración y si se publican las
    cifras. Cada cambio queda en la auditoría con el antes y el después."""
    limpios = PresenciaComercial(
        whatsapp=limpiar_whatsapp(datos.whatsapp),
        url_demo=limpiar_url_demo(datos.url_demo),
        mostrar_cifras_publicas=datos.mostrar_cifras_publicas,
    )
    anterior = await presencia_comercial(uow)
    await uow.suscripciones.guardar_presencia_comercial(limpios, super_admin.id, reloj.ahora())
    antes, despues = _campos(anterior), _campos(limpios)
    await uow.auditoria.registrar(
        EventoAuditoria(
            accion="PRESENCIA_COMERCIAL_PLATAFORMA",
            entidad="presencia_comercial_plataforma",
            entidad_id=None,
            usuario_id=super_admin.id,
            datos={
                "antes": antes,
                "despues": despues,
                "cambios": sorted(c for c, v in despues.items() if antes.get(c) != v),
            },
        )
    )
    return limpios


def _campos(p: PresenciaComercial) -> dict[str, str | bool | None]:
    return {
        "whatsapp": p.whatsapp,
        "urlDemo": p.url_demo,
        "mostrarCifrasPublicas": p.mostrar_cifras_publicas,
    }


async def cotizar(uow: UnidadDeTrabajo, hoy: date, viviendas: int) -> Cotizacion:
    plan = plan_vigente(await uow.suscripciones.planes(), hoy)
    if plan is None:
        raise NoEncontrado("SIN_TARIFA", "Todavía no hay una tarifa publicada")
    return Cotizacion(
        viviendas=viviendas,
        mensual=liquidar(viviendas, plan, {}, Periodicidad.MENSUAL),
        anual=liquidar(viviendas, plan, {}, Periodicidad.ANUAL),
    )
