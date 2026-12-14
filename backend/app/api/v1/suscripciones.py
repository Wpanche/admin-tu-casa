"""Suscripciones SaaS: la plataforma (SUPER_ADMIN) y la vista de la administración del conjunto."""

import logging
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query

from app.api.deps import Contexto, Deps, SuperAdmin, Uow
from app.api.schemas.registros import DescargaSalida
from app.api.schemas.suscripciones import (
    CondicionEntrada,
    CondicionSalida,
    DatosFacturacionEsquema,
    DetalleFacturaSalida,
    DetalleSuscripcionSalida,
    FinCondicionEntrada,
    MetricasSalida,
    MotivoSuscripcionEntrada,
    PagoEntrada,
    ParametrosSuscripcionEsquema,
    PeriodicidadEntrada,
    SuscripcionConjuntoSalida,
    SuscripcionEntrada,
    SuscripcionSalida,
    TarifaEntrada,
    TarifaSalida,
)
from app.api.schemas.tarifa_publica import (
    CotizacionSalida,
    PresenciaComercialEsquema,
    TarifaPublicaSalida,
)
from app.application import documentos_pdf, suscripciones, tarifa_publica
from app.application.tarifa_publica import MAX_VIVIENDAS_COTIZACION
from app.core.errores import NoEncontrado
from app.domain.enums import TipoDocumentoGenerado

router = APIRouter(tags=["suscripciones"])
publico = APIRouter(tags=["publico"])
_log = logging.getLogger("tucasa.suscripciones")

# -- tarifa base y emisor (SUPER_ADMIN) --------------------------------------------------------


@router.get("/plataforma/tarifas", response_model=list[TarifaSalida])
async def listar_tarifas(uow: Uow, _: SuperAdmin) -> list[TarifaSalida]:
    return [TarifaSalida.desde(p) for p in await suscripciones.planes(uow)]


@router.post("/plataforma/tarifas", response_model=TarifaSalida, status_code=201)
async def crear_tarifa(
    uow: Uow, deps: Deps, super_admin: SuperAdmin, entrada: TarifaEntrada
) -> TarifaSalida:
    plan = await suscripciones.crear_plan(
        uow,
        super_admin,
        suscripciones.DatosPlan(
            nombre=entrada.nombre,
            vigente_desde=entrada.vigente_desde,
            valor_minimo_mensual=entrada.valor_minimo_mensual,
            descuento_pago_anual_pct=entrada.descuento_pago_anual_pct,
            dias_prueba=entrada.dias_prueba,
            dias_gracia=entrada.dias_gracia,
            dias_pago=entrada.dias_pago,
            tramos=tuple(t.a_tramo() for t in entrada.tramos),
        ),
        deps.hoy(),
    )
    return TarifaSalida.desde(plan)


@router.get("/plataforma/datos-facturacion", response_model=DatosFacturacionEsquema | None)
async def obtener_datos_facturacion(uow: Uow, _: SuperAdmin) -> DatosFacturacionEsquema | None:
    datos = await suscripciones.datos_facturacion(uow)
    return DatosFacturacionEsquema.desde(datos) if datos else None


@router.put("/plataforma/datos-facturacion", response_model=DatosFacturacionEsquema)
async def guardar_datos_facturacion(
    uow: Uow, deps: Deps, super_admin: SuperAdmin, entrada: DatosFacturacionEsquema
) -> DatosFacturacionEsquema:
    datos = await suscripciones.guardar_datos_facturacion(
        uow, deps.reloj, super_admin, entrada.a_datos()
    )
    return DatosFacturacionEsquema.desde(datos)


@router.get("/plataforma/presencia-comercial", response_model=PresenciaComercialEsquema)
async def obtener_presencia_comercial(uow: Uow, _: SuperAdmin) -> PresenciaComercialEsquema:
    """WhatsApp, enlace de demostración y cifras de la página de venta."""
    return PresenciaComercialEsquema.desde(await tarifa_publica.presencia_comercial(uow))


@router.put("/plataforma/presencia-comercial", response_model=PresenciaComercialEsquema)
async def guardar_presencia_comercial(
    uow: Uow, deps: Deps, super_admin: SuperAdmin, entrada: PresenciaComercialEsquema
) -> PresenciaComercialEsquema:
    datos = await tarifa_publica.guardar_presencia_comercial(
        uow, deps.reloj, super_admin, entrada.a_datos()
    )
    return PresenciaComercialEsquema.desde(datos)


@router.get("/plataforma/parametros-suscripcion", response_model=ParametrosSuscripcionEsquema)
async def obtener_parametros(uow: Uow, _: SuperAdmin) -> ParametrosSuscripcionEsquema:
    return ParametrosSuscripcionEsquema.desde(await suscripciones.parametros(uow))


@router.put("/plataforma/parametros-suscripcion", response_model=ParametrosSuscripcionEsquema)
async def guardar_parametros(
    uow: Uow, deps: Deps, super_admin: SuperAdmin, entrada: ParametrosSuscripcionEsquema
) -> ParametrosSuscripcionEsquema:
    guardados = await suscripciones.guardar_parametros(
        uow, deps.reloj, super_admin, entrada.a_parametros()
    )
    return ParametrosSuscripcionEsquema.desde(guardados)


@router.get("/plataforma/metricas", response_model=MetricasSalida)
async def metricas(uow: Uow, deps: Deps, _: SuperAdmin) -> MetricasSalida:
    return MetricasSalida.desde(await suscripciones.metricas(uow, deps.hoy()))


# -- suscripciones (SUPER_ADMIN) -------------------------------------------------------------


@router.get("/plataforma/suscripciones", response_model=list[SuscripcionSalida])
async def listar_suscripciones(uow: Uow, _: SuperAdmin) -> list[SuscripcionSalida]:
    return [SuscripcionSalida.desde(s) for s in await suscripciones.listar(uow)]


@router.post("/plataforma/suscripciones", response_model=SuscripcionSalida, status_code=201)
async def crear_suscripcion(
    uow: Uow, deps: Deps, super_admin: SuperAdmin, entrada: SuscripcionEntrada
) -> SuscripcionSalida:
    suscripcion = await suscripciones.crear_suscripcion(
        uow,
        deps.reloj,
        super_admin,
        entrada.conjunto_id,
        entrada.periodicidad,
        entrada.fecha_inicio,
        deps.hoy(),
    )
    return SuscripcionSalida.desde(suscripcion)


@router.get("/plataforma/suscripciones/{suscripcion_id}", response_model=DetalleSuscripcionSalida)
async def detalle_suscripcion(
    suscripcion_id: UUID, uow: Uow, _: SuperAdmin
) -> DetalleSuscripcionSalida:
    return DetalleSuscripcionSalida.desde(await suscripciones.detalle(uow, suscripcion_id))


@router.put(
    "/plataforma/suscripciones/{suscripcion_id}/periodicidad", response_model=SuscripcionSalida
)
async def cambiar_periodicidad(
    suscripcion_id: UUID, uow: Uow, super_admin: SuperAdmin, entrada: PeriodicidadEntrada
) -> SuscripcionSalida:
    suscripcion = await suscripciones.cambiar_periodicidad(
        uow, super_admin, suscripcion_id, entrada.periodicidad
    )
    return SuscripcionSalida.desde(suscripcion)


@router.post(
    "/plataforma/suscripciones/{suscripcion_id}/cancelacion", response_model=SuscripcionSalida
)
async def cancelar_suscripcion(
    suscripcion_id: UUID,
    uow: Uow,
    deps: Deps,
    super_admin: SuperAdmin,
    entrada: MotivoSuscripcionEntrada,
) -> SuscripcionSalida:
    suscripcion = await suscripciones.cancelar(
        uow, deps.reloj, super_admin, suscripcion_id, entrada.motivo
    )
    return SuscripcionSalida.desde(suscripcion)


@router.post(
    "/plataforma/suscripciones/{suscripcion_id}/reactivacion", response_model=SuscripcionSalida
)
async def reactivar_suscripcion(
    suscripcion_id: UUID,
    deps: Deps,
    super_admin: SuperAdmin,
    entrada: MotivoSuscripcionEntrada,
) -> SuscripcionSalida:
    """Reactiva una suscripción cancelada sin facturas vencidas con saldo
    (``409 FACTURAS_PENDIENTES``). Va en su propia transacción y el aviso a la administración
    sale en otra, después de confirmarla: un aviso nunca anuncia algo que se revirtió."""
    async with deps.transaccion() as uow:
        reactivacion = await suscripciones.reactivar(
            uow, deps.reloj, super_admin, suscripcion_id, entrada.motivo, deps.hoy()
        )
    try:
        async with deps.transaccion() as uow:
            await suscripciones.avisar_cambios(uow, deps.notificaciones, (reactivacion.aviso,))
    except Exception:
        _log.exception("No se pudo avisar la reactivación de la suscripción %s", suscripcion_id)
    return SuscripcionSalida.desde(reactivacion.suscripcion)


@router.post(
    "/plataforma/suscripciones/{suscripcion_id}/condiciones",
    response_model=CondicionSalida,
    status_code=201,
)
async def registrar_condicion(
    suscripcion_id: UUID,
    uow: Uow,
    deps: Deps,
    super_admin: SuperAdmin,
    entrada: CondicionEntrada,
) -> CondicionSalida:
    condicion = await suscripciones.registrar_condicion(
        uow,
        deps.reloj,
        super_admin,
        suscripcion_id,
        suscripciones.DatosCondicion(
            tipo=entrada.tipo,
            valor=entrada.valor,
            vigente_desde=entrada.vigente_desde,
            vigente_hasta=entrada.vigente_hasta,
            motivo=entrada.motivo,
        ),
        deps.hoy(),
    )
    return CondicionSalida.desde(condicion)


@router.post(
    "/plataforma/suscripciones/{suscripcion_id}/condiciones/{condicion_id}/fin",
    response_model=CondicionSalida,
)
async def terminar_condicion(
    suscripcion_id: UUID,
    condicion_id: UUID,
    uow: Uow,
    deps: Deps,
    super_admin: SuperAdmin,
    entrada: FinCondicionEntrada,
) -> CondicionSalida:
    condicion = await suscripciones.terminar_condicion(
        uow, super_admin, suscripcion_id, condicion_id, entrada.vigente_hasta, deps.hoy()
    )
    return CondicionSalida.desde(condicion)


# -- facturas y pagos (SUPER_ADMIN) -------------------------------------------------------------


@router.get("/plataforma/facturas-suscripcion/{factura_id}", response_model=DetalleFacturaSalida)
async def detalle_factura(factura_id: UUID, uow: Uow, _: SuperAdmin) -> DetalleFacturaSalida:
    return DetalleFacturaSalida.desde(await suscripciones.detalle_factura(uow, factura_id))


@router.post(
    "/plataforma/facturas-suscripcion/{factura_id}/pagos",
    response_model=DetalleFacturaSalida,
    status_code=201,
)
async def registrar_pago(
    factura_id: UUID, uow: Uow, deps: Deps, super_admin: SuperAdmin, entrada: PagoEntrada
) -> DetalleFacturaSalida:
    detalle = await suscripciones.registrar_pago(
        uow,
        deps.reloj,
        deps.notificaciones,
        super_admin,
        factura_id,
        suscripciones.DatosPago(
            monto=entrada.monto,
            metodo=entrada.metodo,
            referencia=entrada.referencia,
            fecha_pago=entrada.fecha_pago,
        ),
        deps.hoy(),
    )
    return DetalleFacturaSalida.desde(detalle)


@router.post(
    "/plataforma/facturas-suscripcion/{factura_id}/anulacion", response_model=DetalleFacturaSalida
)
async def anular_factura(
    factura_id: UUID,
    uow: Uow,
    deps: Deps,
    super_admin: SuperAdmin,
    entrada: MotivoSuscripcionEntrada,
) -> DetalleFacturaSalida:
    detalle = await suscripciones.anular_factura(
        uow,
        deps.reloj,
        deps.notificaciones,
        super_admin,
        factura_id,
        entrada.motivo,
        deps.hoy(),
    )
    return DetalleFacturaSalida.desde(detalle)


@router.get("/plataforma/facturas-suscripcion/{factura_id}/pdf", response_model=DescargaSalida)
async def pdf_factura_plataforma(
    factura_id: UUID, uow: Uow, deps: Deps, _: SuperAdmin
) -> DescargaSalida:
    factura = (await suscripciones.detalle_factura(uow, factura_id)).factura
    documento = await uow.documentos_generados.ultimo(
        factura.conjunto_id, TipoDocumentoGenerado.FACTURA_SUSCRIPCION, factura.id
    )
    if documento is None:
        raise NoEncontrado(
            "DOCUMENTO_EN_PROCESO", "El documento aún se está generando; intenta en unos segundos"
        )
    return DescargaSalida(url=await documentos_pdf.url_documento(uow, deps.almacen, documento))


# -- vista del conjunto ---------------------------------------------------------------------


@router.get("/suscripcion", response_model=SuscripcionConjuntoSalida)
async def suscripcion_del_conjunto(
    uow: Uow, deps: Deps, contexto: Contexto
) -> SuscripcionConjuntoSalida:
    return SuscripcionConjuntoSalida.desde(
        await suscripciones.del_conjunto(uow, contexto, deps.hoy())
    )


@router.get("/suscripcion/facturas/{factura_id}/pdf", response_model=DescargaSalida)
async def pdf_factura_conjunto(
    factura_id: UUID, uow: Uow, deps: Deps, contexto: Contexto
) -> DescargaSalida:
    documento = await documentos_pdf.ultimo_de(
        uow, contexto, TipoDocumentoGenerado.FACTURA_SUSCRIPCION, factura_id
    )
    return DescargaSalida(url=await documentos_pdf.url_documento(uow, deps.almacen, documento))


# -- página de venta (pública) -----------------------------------------------------------------


@publico.get("/publico/tarifa", response_model=TarifaPublicaSalida)
async def tarifa_vigente(uow: Uow, deps: Deps) -> TarifaPublicaSalida:
    """Tarifa base vigente y contacto de tuCasa, tal como los registró el SUPER_ADMIN."""
    return TarifaPublicaSalida.desde(await tarifa_publica.tarifa_publica(uow, deps.hoy()))


@publico.get("/publico/tarifa/cotizacion", response_model=CotizacionSalida)
async def cotizar(
    viviendas: Annotated[int, Query(ge=1, le=MAX_VIVIENDAS_COTIZACION)], uow: Uow, deps: Deps
) -> CotizacionSalida:
    """Valor mensual y anual para una cantidad de viviendas, con el cálculo de la factura."""
    return CotizacionSalida.desde(await tarifa_publica.cotizar(uow, deps.hoy(), viviendas))
