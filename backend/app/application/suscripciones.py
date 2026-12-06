"""Suscripción de cada conjunto a tuCasa (README, sección 6.9).

El SUPER_ADMIN define la tarifa base (con versiones), los datos de tuCasa como emisor, la
suscripción de cada conjunto y sus condiciones negociadas, y registra los pagos a mano. La
tarea diaria emite las facturas de cada periodo, las vence y mueve el estado de la suscripción
(ACTIVA, EN_MORA, SUSPENDIDA). La administración del conjunto ve su estado y sus facturas.
"""

import logging
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal
from uuid import UUID

from app.application.cartera import ROLES_LECTURA
from app.application.notificaciones import ServicioNotificaciones
from app.core.errores import AccesoDenegado, Conflicto, DatosInvalidos, NoEncontrado
from app.domain.entidades import ContextoConjunto, EventoAuditoria, Usuario
from app.domain.enums import (
    ROLES_ADMINISTRACION,
    EstadoFacturaSuscripcion,
    EstadoSuscripcion,
    MetodoPagoSuscripcion,
    Periodicidad,
    Rol,
    TipoCondicion,
    TipoDocumentoGenerado,
)
from app.domain.puertos import AvisoInmediato, Reloj, UnidadDeTrabajo
from app.domain.puertos_suscripciones import MetricasPlataforma
from app.domain.suscripciones import (
    CondicionNegociada,
    DatosFacturacion,
    FacturaSuscripcion,
    NuevaCondicion,
    NuevaFacturaSuscripcion,
    NuevaSuscripcion,
    NuevoPagoSuscripcion,
    NuevoPlanTarifario,
    PagoSuscripcion,
    PlanTarifario,
    Suscripcion,
    Tramo,
    dias_de,
    estado_segun_facturas,
    fin_de_periodo,
    fin_de_prueba,
    liquidar,
    plan_vigente,
    problema_condicion,
    problema_tramos,
    vigentes_en,
)

_log = logging.getLogger("tucasa.suscripciones")

# Tope de periodos que una sola revisión emite al ponerse al día (protege ante un error de
# fechas; la tarea siguiente continúa donde quedó).
_MAX_PERIODOS_POR_REVISION = 24
_FACTURAS_ABIERTAS = frozenset(
    {EstadoFacturaSuscripcion.PENDIENTE, EstadoFacturaSuscripcion.VENCIDA}
)


async def _auditar(
    uow: UnidadDeTrabajo,
    accion: str,
    entidad: str,
    entidad_id: UUID,
    usuario_id: UUID | None,
    conjunto_id: UUID | None,
    datos: dict[str, object],
) -> None:
    await uow.auditoria.registrar(
        EventoAuditoria(
            accion=accion,
            entidad=entidad,
            entidad_id=str(entidad_id),
            usuario_id=usuario_id,
            conjunto_id=conjunto_id,
            datos=datos,
        )
    )


# -- acceso según la suscripción ------------------------------------------------------------


async def verificar_acceso(
    uow: UnidadDeTrabajo, conjunto_id: UUID, roles: frozenset[Rol], escritura: bool
) -> frozenset[Rol]:
    """Devuelve los roles con los que se puede actuar.

    Cancelada: nadie del conjunto entra. Suspendida: la administración queda en solo lectura;
    portería, residentes y órganos de control siguen operando. Si quien escribe tiene además
    otro rol, actúa solo con ese rol."""
    estado = await uow.suscripciones.estado_de(conjunto_id)
    if estado == EstadoSuscripcion.CANCELADA:
        raise AccesoDenegado(
            "SUSCRIPCION_CANCELADA", "La suscripción de este conjunto a tuCasa está cancelada"
        )
    if estado != EstadoSuscripcion.SUSPENDIDA or not escritura:
        return roles
    efectivos = roles - ROLES_ADMINISTRACION
    if not efectivos:
        raise AccesoDenegado(
            "SUSCRIPCION_SUSPENDIDA",
            "La suscripción a tuCasa está suspendida: la administración queda en solo lectura "
            "hasta que se pague",
        )
    return efectivos


# -- tarifa base ----------------------------------------------------------------------------


async def planes(uow: UnidadDeTrabajo) -> Sequence[PlanTarifario]:
    return await uow.suscripciones.planes()


@dataclass(frozen=True, slots=True)
class DatosPlan:
    nombre: str
    vigente_desde: date
    valor_minimo_mensual: int
    descuento_pago_anual_pct: Decimal
    dias_prueba: int
    dias_gracia: int
    dias_pago: int
    tramos: tuple[Tramo, ...]


async def crear_plan(
    uow: UnidadDeTrabajo, super_admin: Usuario, datos: DatosPlan, hoy: date
) -> PlanTarifario:
    """Una versión nueva de la tarifa base. No puede empezar en el pasado: las facturas ya
    emitidas no cambian y una versión pasada reescribiría la historia."""
    if datos.vigente_desde < hoy:
        raise DatosInvalidos("VIGENCIA_PASADA", "La nueva tarifa no puede empezar antes de hoy")
    problema = problema_tramos(datos.tramos)
    if problema is not None:
        raise DatosInvalidos("TRAMOS_INVALIDOS", problema)
    if any(p.vigente_desde == datos.vigente_desde for p in await uow.suscripciones.planes()):
        raise Conflicto("TARIFA_EXISTENTE", "Ya hay una versión de la tarifa con esa fecha")
    plan = await uow.suscripciones.crear_plan(
        NuevoPlanTarifario(
            nombre=datos.nombre.strip(),
            vigente_desde=datos.vigente_desde,
            valor_minimo_mensual=datos.valor_minimo_mensual,
            descuento_pago_anual_pct=datos.descuento_pago_anual_pct,
            dias_prueba=datos.dias_prueba,
            dias_gracia=datos.dias_gracia,
            dias_pago=datos.dias_pago,
            tramos=datos.tramos,
            creado_por_id=super_admin.id,
        )
    )
    await _auditar(
        uow,
        "CREAR_TARIFA_BASE",
        "plan_tarifario",
        plan.id,
        super_admin.id,
        None,
        {
            "vigenteDesde": plan.vigente_desde.isoformat(),
            "minimoMensual": plan.valor_minimo_mensual,
            "descuentoAnual": str(plan.descuento_pago_anual_pct),
            "tramos": [
                [t.viviendas_desde, t.viviendas_hasta, t.valor_por_vivienda] for t in plan.tramos
            ],
        },
    )
    return plan


async def datos_facturacion(uow: UnidadDeTrabajo) -> DatosFacturacion | None:
    return await uow.suscripciones.datos_facturacion()


async def guardar_datos_facturacion(
    uow: UnidadDeTrabajo, reloj: Reloj, super_admin: Usuario, datos: DatosFacturacion
) -> DatosFacturacion:
    limpios = DatosFacturacion(
        razon_social=datos.razon_social.strip(),
        nit=datos.nit.strip(),
        direccion=datos.direccion.strip(),
        ciudad=datos.ciudad.strip(),
        telefono=datos.telefono.strip() if datos.telefono else None,
        email=datos.email.strip(),
        instrucciones_pago=datos.instrucciones_pago.strip(),
    )
    await uow.suscripciones.guardar_datos_facturacion(limpios, super_admin.id, reloj.ahora())
    await uow.auditoria.registrar(
        EventoAuditoria(
            accion="DATOS_FACTURACION_PLATAFORMA",
            entidad="datos_facturacion_plataforma",
            entidad_id=None,
            usuario_id=super_admin.id,
            datos={"razonSocial": limpios.razon_social, "nit": limpios.nit},
        )
    )
    return limpios


# -- suscripciones -----------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class DetalleSuscripcion:
    suscripcion: Suscripcion
    condiciones: tuple[CondicionNegociada, ...]
    facturas: tuple[FacturaSuscripcion, ...]
    viviendas: int


async def _suscripcion(
    uow: UnidadDeTrabajo, suscripcion_id: UUID, bloquear: bool = False
) -> Suscripcion:
    suscripcion = await uow.suscripciones.por_id(suscripcion_id, bloquear=bloquear)
    if suscripcion is None:
        raise NoEncontrado("SUSCRIPCION_NO_ENCONTRADA", "La suscripción no existe")
    return suscripcion


def _abierta(suscripcion: Suscripcion) -> None:
    if suscripcion.estado == EstadoSuscripcion.CANCELADA:
        raise Conflicto("SUSCRIPCION_CANCELADA", "La suscripción está cancelada")


async def listar(uow: UnidadDeTrabajo) -> Sequence[Suscripcion]:
    return await uow.suscripciones.listar()


async def detalle(uow: UnidadDeTrabajo, suscripcion_id: UUID) -> DetalleSuscripcion:
    suscripcion = await _suscripcion(uow, suscripcion_id)
    return DetalleSuscripcion(
        suscripcion=suscripcion,
        condiciones=tuple(await uow.suscripciones.condiciones(suscripcion.id)),
        facturas=tuple(await uow.suscripciones.facturas(suscripcion_id=suscripcion.id)),
        viviendas=await uow.suscripciones.viviendas_activas(suscripcion.conjunto_id),
    )


async def crear_suscripcion(
    uow: UnidadDeTrabajo,
    reloj: Reloj,
    super_admin: Usuario,
    conjunto_id: UUID,
    periodicidad: Periodicidad,
    fecha_inicio: date,
    hoy: date,
) -> Suscripcion:
    """La suscripción empieza en prueba si la tarifa vigente da días de prueba; si no, se
    factura desde el primer día."""
    conjunto = await uow.conjuntos.por_id(conjunto_id)
    if conjunto is None:
        raise NoEncontrado("CONJUNTO_NO_ENCONTRADO", "El conjunto no existe")
    if await uow.suscripciones.por_conjunto(conjunto_id) is not None:
        raise Conflicto("SUSCRIPCION_EXISTENTE", "El conjunto ya tiene una suscripción")
    if fecha_inicio < hoy:
        raise DatosInvalidos("INICIO_PASADO", "La suscripción no puede empezar antes de hoy")
    plan = plan_vigente(await uow.suscripciones.planes(), fecha_inicio)
    if plan is None:
        raise Conflicto("SIN_TARIFA_BASE", "No hay una tarifa base vigente en la fecha de inicio")
    if await uow.suscripciones.datos_facturacion() is None:
        raise Conflicto(
            "SIN_DATOS_FACTURACION",
            "Registra los datos de facturación de tuCasa antes de crear suscripciones",
        )
    fin = fin_de_prueba(fecha_inicio, plan.dias_prueba)
    suscripcion = await uow.suscripciones.crear(
        NuevaSuscripcion(
            conjunto_id=conjunto_id,
            periodicidad=periodicidad,
            fecha_inicio=fecha_inicio,
            fin_prueba=fin,
            creada_por_id=super_admin.id,
            creada_en=reloj.ahora(),
        ),
        EstadoSuscripcion.PRUEBA if fin is not None else EstadoSuscripcion.ACTIVA,
    )
    await _auditar(
        uow,
        "CREAR_SUSCRIPCION",
        "suscripcion",
        suscripcion.id,
        super_admin.id,
        conjunto_id,
        {
            "periodicidad": periodicidad.value,
            "fechaInicio": fecha_inicio.isoformat(),
            "finPrueba": fin.isoformat() if fin else None,
        },
    )
    await revisar(uow, None, suscripcion.id, hoy, reloj.ahora())
    return await _suscripcion(uow, suscripcion.id)


async def cambiar_periodicidad(
    uow: UnidadDeTrabajo, super_admin: Usuario, suscripcion_id: UUID, periodicidad: Periodicidad
) -> Suscripcion:
    """Rige desde el siguiente periodo: la factura ya emitida no cambia."""
    suscripcion = await _suscripcion(uow, suscripcion_id, bloquear=True)
    _abierta(suscripcion)
    if suscripcion.periodicidad != periodicidad:
        await uow.suscripciones.cambiar_periodicidad(suscripcion.id, periodicidad)
        await _auditar(
            uow,
            "CAMBIAR_PERIODICIDAD_SUSCRIPCION",
            "suscripcion",
            suscripcion.id,
            super_admin.id,
            suscripcion.conjunto_id,
            {"anterior": suscripcion.periodicidad.value, "nueva": periodicidad.value},
        )
    return await _suscripcion(uow, suscripcion.id)


async def cancelar(
    uow: UnidadDeTrabajo, reloj: Reloj, super_admin: Usuario, suscripcion_id: UUID, motivo: str
) -> Suscripcion:
    """Sin acceso para el conjunto; los datos se conservan y no se emiten más facturas."""
    suscripcion = await _suscripcion(uow, suscripcion_id, bloquear=True)
    _abierta(suscripcion)
    await uow.suscripciones.cancelar(suscripcion.id, motivo.strip(), reloj.ahora())
    await _auditar(
        uow,
        "CANCELAR_SUSCRIPCION",
        "suscripcion",
        suscripcion.id,
        super_admin.id,
        suscripcion.conjunto_id,
        {"motivo": motivo.strip(), "estadoAnterior": suscripcion.estado.value},
    )
    return await _suscripcion(uow, suscripcion.id)


# -- condiciones negociadas --------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class DatosCondicion:
    tipo: TipoCondicion
    valor: Decimal
    vigente_desde: date
    vigente_hasta: date | None
    motivo: str


def _se_cruzan(a_desde: date, a_hasta: date | None, b_desde: date, b_hasta: date | None) -> bool:
    return (b_hasta is None or a_desde <= b_hasta) and (a_hasta is None or b_desde <= a_hasta)


async def registrar_condicion(
    uow: UnidadDeTrabajo,
    reloj: Reloj,
    super_admin: Usuario,
    suscripcion_id: UUID,
    datos: DatosCondicion,
    hoy: date,
) -> CondicionNegociada:
    """Una condición negociada reemplaza el valor de la tarifa base mientras está vigente; no
    cambia las facturas ya emitidas. Los días de prueba solo se negocian durante la prueba y
    recalculan su fin desde el inicio de la suscripción."""
    suscripcion = await _suscripcion(uow, suscripcion_id, bloquear=True)
    _abierta(suscripcion)
    problema = problema_condicion(datos.tipo, datos.valor)
    if problema is not None:
        raise DatosInvalidos("CONDICION_INVALIDA", problema)
    if datos.vigente_desde < hoy:
        raise DatosInvalidos("VIGENCIA_PASADA", "La condición no puede empezar antes de hoy")
    if datos.vigente_hasta is not None and datos.vigente_hasta < datos.vigente_desde:
        raise DatosInvalidos("VIGENCIA_INVALIDA", "La condición termina antes de empezar")
    if datos.tipo == TipoCondicion.DIAS_PRUEBA and suscripcion.estado != EstadoSuscripcion.PRUEBA:
        raise Conflicto(
            "PRUEBA_TERMINADA", "Los días de prueba solo se negocian mientras dura la prueba"
        )
    existentes = await uow.suscripciones.condiciones(suscripcion.id)
    if any(
        c.tipo == datos.tipo
        and _se_cruzan(c.vigente_desde, c.vigente_hasta, datos.vigente_desde, datos.vigente_hasta)
        for c in existentes
    ):
        raise Conflicto(
            "CONDICION_CRUZADA",
            "Ya hay una condición de ese tipo vigente en esas fechas; termínala primero",
        )
    condicion = await uow.suscripciones.crear_condicion(
        NuevaCondicion(
            suscripcion_id=suscripcion.id,
            tipo=datos.tipo,
            valor=datos.valor,
            vigente_desde=datos.vigente_desde,
            vigente_hasta=datos.vigente_hasta,
            motivo=datos.motivo.strip(),
            aprobada_por_id=super_admin.id,
            registrada_en=reloj.ahora(),
        )
    )
    if datos.tipo == TipoCondicion.DIAS_PRUEBA:
        await uow.suscripciones.fijar_fin_prueba(
            suscripcion.id, fin_de_prueba(suscripcion.fecha_inicio, int(datos.valor))
        )
    await _auditar(
        uow,
        "REGISTRAR_CONDICION_NEGOCIADA",
        "condicion_negociada",
        condicion.id,
        super_admin.id,
        suscripcion.conjunto_id,
        {
            "tipo": datos.tipo.value,
            "valor": str(datos.valor),
            "vigenteDesde": datos.vigente_desde.isoformat(),
            "vigenteHasta": datos.vigente_hasta.isoformat() if datos.vigente_hasta else None,
            "motivo": condicion.motivo,
        },
    )
    await revisar(uow, None, suscripcion.id, hoy, reloj.ahora())
    return condicion


async def terminar_condicion(
    uow: UnidadDeTrabajo,
    super_admin: Usuario,
    suscripcion_id: UUID,
    condicion_id: UUID,
    hasta: date,
    hoy: date,
) -> CondicionNegociada:
    """Adelanta el fin de una condición. No se puede terminar en el pasado."""
    suscripcion = await _suscripcion(uow, suscripcion_id, bloquear=True)
    _abierta(suscripcion)
    condicion = next(
        (c for c in await uow.suscripciones.condiciones(suscripcion.id) if c.id == condicion_id),
        None,
    )
    if condicion is None:
        raise NoEncontrado("CONDICION_NO_ENCONTRADA", "La condición no existe")
    if hasta < hoy or hasta < condicion.vigente_desde:
        raise DatosInvalidos(
            "FIN_INVALIDO", "La condición debe terminar hoy o después, y no antes de empezar"
        )
    if condicion.vigente_hasta is not None and hasta >= condicion.vigente_hasta:
        raise DatosInvalidos("FIN_INVALIDO", "Solo se puede adelantar el fin de la condición")
    await uow.suscripciones.terminar_condicion(condicion.id, hasta)
    await _auditar(
        uow,
        "TERMINAR_CONDICION_NEGOCIADA",
        "condicion_negociada",
        condicion.id,
        super_admin.id,
        suscripcion.conjunto_id,
        {
            "tipo": condicion.tipo.value,
            "hastaAnterior": condicion.vigente_hasta.isoformat()
            if condicion.vigente_hasta
            else None,
            "hasta": hasta.isoformat(),
        },
    )
    terminada = next(
        c for c in await uow.suscripciones.condiciones(suscripcion.id) if c.id == condicion_id
    )
    return terminada


# -- facturas y pagos --------------------------------------------------------------------------


async def _factura(
    uow: UnidadDeTrabajo, factura_id: UUID, bloquear: bool = False
) -> FacturaSuscripcion:
    factura = await uow.suscripciones.factura(factura_id, bloquear=bloquear)
    if factura is None:
        raise NoEncontrado("FACTURA_NO_ENCONTRADA", "La factura no existe")
    return factura


@dataclass(frozen=True, slots=True)
class DetalleFactura:
    factura: FacturaSuscripcion
    pagos: tuple[PagoSuscripcion, ...]


async def detalle_factura(uow: UnidadDeTrabajo, factura_id: UUID) -> DetalleFactura:
    factura = await _factura(uow, factura_id)
    return DetalleFactura(factura, tuple(await uow.suscripciones.pagos(factura.id)))


@dataclass(frozen=True, slots=True)
class DatosPago:
    monto: int
    metodo: MetodoPagoSuscripcion
    referencia: str
    fecha_pago: date


async def registrar_pago(
    uow: UnidadDeTrabajo,
    reloj: Reloj,
    notificaciones: ServicioNotificaciones,
    super_admin: Usuario,
    factura_id: UUID,
    datos: DatosPago,
    hoy: date,
) -> DetalleFactura:
    """Pago por transferencia o consignación que el SUPER_ADMIN verificó en la cuenta de
    tuCasa. Admite abonos; al quedar al día, la suscripción vuelve a ACTIVA."""
    previa = await _factura(uow, factura_id)
    # Primero la suscripción y luego la factura, en el mismo orden que la tarea diaria.
    await _suscripcion(uow, previa.suscripcion_id, bloquear=True)
    factura = await _factura(uow, factura_id, bloquear=True)
    if factura.estado not in _FACTURAS_ABIERTAS:
        raise Conflicto("FACTURA_CERRADA", "La factura no tiene saldo pendiente")
    if datos.monto > factura.saldo:
        raise DatosInvalidos(
            "PAGO_EXCEDE_SALDO", f"El pago supera el saldo de la factura ({factura.saldo})"
        )
    if datos.fecha_pago > hoy:
        raise DatosInvalidos("FECHA_FUTURA", "La fecha del pago no puede ser futura")
    pago = await uow.suscripciones.crear_pago(
        NuevoPagoSuscripcion(
            factura_id=factura.id,
            monto=datos.monto,
            metodo=datos.metodo,
            referencia=datos.referencia.strip(),
            fecha_pago=datos.fecha_pago,
            registrado_por_id=super_admin.id,
            registrado_en=reloj.ahora(),
        )
    )
    await uow.suscripciones.abonar(factura.id, datos.monto)
    await _auditar(
        uow,
        "REGISTRAR_PAGO_SUSCRIPCION",
        "pago_suscripcion",
        pago.id,
        super_admin.id,
        factura.conjunto_id,
        {
            "factura": factura.numero,
            "monto": datos.monto,
            "metodo": datos.metodo.value,
            "referencia": pago.referencia,
        },
    )
    await revisar(uow, notificaciones, factura.suscripcion_id, hoy, reloj.ahora())
    return await detalle_factura(uow, factura.id)


async def anular_factura(
    uow: UnidadDeTrabajo,
    reloj: Reloj,
    notificaciones: ServicioNotificaciones,
    super_admin: Usuario,
    factura_id: UUID,
    motivo: str,
    hoy: date,
) -> DetalleFactura:
    """Corrige una factura sin pagos: se anula y el periodo se factura de nuevo con los datos
    vigentes (la anulada queda como evidencia)."""
    previa = await _factura(uow, factura_id)
    await _suscripcion(uow, previa.suscripcion_id, bloquear=True)
    factura = await _factura(uow, factura_id, bloquear=True)
    if factura.estado not in _FACTURAS_ABIERTAS or factura.valor_pagado > 0:
        raise Conflicto("FACTURA_NO_ANULABLE", "Solo se anula una factura abierta y sin pagos")
    await uow.suscripciones.anular_factura(factura.id, motivo.strip(), reloj.ahora())
    await _auditar(
        uow,
        "ANULAR_FACTURA_SUSCRIPCION",
        "factura_suscripcion",
        factura.id,
        super_admin.id,
        factura.conjunto_id,
        {"factura": factura.numero, "motivo": motivo.strip()},
    )
    await revisar(uow, notificaciones, factura.suscripcion_id, hoy, reloj.ahora())
    return await detalle_factura(uow, factura.id)


# -- tarea diaria --------------------------------------------------------------------------------


_AVISO_ESTADO = {
    EstadoSuscripcion.EN_MORA: (
        "Suscripción de tuCasa en mora",
        "La factura de la suscripción a tuCasa está vencida. Si no se paga, la administración "
        "quedará en solo lectura al terminar los días de gracia.",
    ),
    EstadoSuscripcion.SUSPENDIDA: (
        "Suscripción de tuCasa suspendida",
        "Pasaron los días de gracia sin pago: la administración queda en solo lectura hasta "
        "que se pague. Portería y residentes siguen funcionando.",
    ),
    EstadoSuscripcion.ACTIVA: (
        "Suscripción de tuCasa al día",
        "Registramos el pago de la suscripción. La administración vuelve a operar con normalidad.",
    ),
}


async def _emitir_pendientes(
    uow: UnidadDeTrabajo,
    suscripcion: Suscripcion,
    planes: Sequence[PlanTarifario],
    condiciones: Sequence[CondicionNegociada],
    hoy: date,
    ahora: datetime,
) -> int:
    """Emite las facturas de los periodos que ya empezaron y aún no tienen factura."""
    ultima = await uow.suscripciones.ultima_factura(suscripcion.id)
    inicio = ultima.periodo_hasta + timedelta(days=1) if ultima else suscripcion.inicio_cobro
    emitidas = 0
    while inicio <= hoy and emitidas < _MAX_PERIODOS_POR_REVISION:
        plan = plan_vigente(planes, inicio)
        if plan is None:
            _log.warning("Sin tarifa base vigente para facturar la suscripción %s", suscripcion.id)
            break
        hasta = fin_de_periodo(inicio, suscripcion.periodicidad, suscripcion.inicio_cobro)
        liquidacion = liquidar(
            await uow.suscripciones.viviendas_activas(suscripcion.conjunto_id),
            plan,
            vigentes_en(condiciones, inicio),
            suscripcion.periodicidad,
        )
        factura = await uow.suscripciones.crear_factura(
            NuevaFacturaSuscripcion(
                suscripcion_id=suscripcion.id,
                conjunto_id=suscripcion.conjunto_id,
                periodo_desde=inicio,
                periodo_hasta=hasta,
                periodicidad=suscripcion.periodicidad,
                liquidacion=liquidacion,
                fecha_emision=hoy,
                fecha_vencimiento=hoy + timedelta(days=plan.dias_pago),
                emitida_en=ahora,
            )
        )
        await uow.documentos_generados.encolar_trabajo(
            suscripcion.conjunto_id,
            TipoDocumentoGenerado.FACTURA_SUSCRIPCION,
            factura.id,
            True,
            ahora,
        )
        emitidas += 1
        inicio = hasta + timedelta(days=1)
    return emitidas


async def _avisar_estado(
    uow: UnidadDeTrabajo,
    notificaciones: ServicioNotificaciones,
    suscripcion: Suscripcion,
    estado: EstadoSuscripcion,
) -> None:
    aviso = _AVISO_ESTADO.get(estado)
    if aviso is None:
        return
    administradores = [
        m.usuario for m in await uow.membresias.buscar(suscripcion.conjunto_id, rol=Rol.ADMIN)
    ]
    await notificaciones.notificar(
        uow,
        suscripcion.conjunto_id,
        administradores,
        AvisoInmediato(
            tipo="SUSCRIPCION",
            titulo=aviso[0],
            cuerpo=aviso[1],
            ruta="/suscripcion",
            etiqueta=f"suscripcion-{suscripcion.id}",
        ),
    )


async def revisar(
    uow: UnidadDeTrabajo,
    notificaciones: ServicioNotificaciones | None,
    suscripcion_id: UUID,
    hoy: date,
    ahora: datetime,
) -> int:
    """Termina la prueba si ya pasó, emite las facturas pendientes, vence las que pasaron su
    fecha y ajusta el estado. Devuelve cuántas facturas emitió. Avisa a la administración
    cuando el estado cambia (si recibe el servicio de notificaciones)."""
    suscripcion = await _suscripcion(uow, suscripcion_id, bloquear=True)
    if suscripcion.estado == EstadoSuscripcion.CANCELADA:
        return 0
    if suscripcion.estado == EstadoSuscripcion.PRUEBA:
        if suscripcion.fin_prueba is not None and hoy <= suscripcion.fin_prueba:
            return 0
        await uow.suscripciones.cambiar_estado(suscripcion.id, EstadoSuscripcion.ACTIVA)
        await _auditar(
            uow,
            "FIN_PRUEBA_SUSCRIPCION",
            "suscripcion",
            suscripcion.id,
            None,
            suscripcion.conjunto_id,
            {"finPrueba": suscripcion.fin_prueba.isoformat() if suscripcion.fin_prueba else None},
        )
        suscripcion = await _suscripcion(uow, suscripcion.id)
    planes_tarifa = await uow.suscripciones.planes()
    condiciones = await uow.suscripciones.condiciones(suscripcion.id)
    emitidas = 0
    if await uow.suscripciones.datos_facturacion() is None:
        _log.warning("Sin datos de facturación de la plataforma: no se emiten facturas")
    else:
        emitidas = await _emitir_pendientes(
            uow, suscripcion, planes_tarifa, condiciones, hoy, ahora
        )
    await uow.suscripciones.vencer_facturas(suscripcion.id, hoy)
    plan = plan_vigente(planes_tarifa, hoy)
    dias_gracia = (
        dias_de(TipoCondicion.DIAS_GRACIA, plan, vigentes_en(condiciones, hoy)) if plan else 0
    )
    nuevo = estado_segun_facturas(
        suscripcion.estado,
        await uow.suscripciones.vencidas_con_saldo(suscripcion.id),
        hoy,
        dias_gracia,
    )
    if nuevo != suscripcion.estado:
        await uow.suscripciones.cambiar_estado(suscripcion.id, nuevo)
        await _auditar(
            uow,
            "CAMBIO_ESTADO_SUSCRIPCION",
            "suscripcion",
            suscripcion.id,
            None,
            suscripcion.conjunto_id,
            {"anterior": suscripcion.estado.value, "nuevo": nuevo.value},
        )
        if notificaciones is not None:
            await _avisar_estado(uow, notificaciones, suscripcion, nuevo)
    return emitidas


async def facturar_suscripciones(
    uow: UnidadDeTrabajo, notificaciones: ServicioNotificaciones, hoy: date, ahora: datetime
) -> int:
    """Tarea diaria sobre todas las suscripciones no canceladas."""
    emitidas = 0
    for suscripcion_id in await uow.suscripciones.cobrables():
        emitidas += await revisar(uow, notificaciones, suscripcion_id, hoy, ahora)
    return emitidas


# -- métricas y vista del conjunto ---------------------------------------------------------------


async def metricas(uow: UnidadDeTrabajo, hoy: date) -> MetricasPlataforma:
    desde = hoy.replace(day=1)
    return await uow.suscripciones.metricas(desde, hoy)


@dataclass(frozen=True, slots=True)
class SuscripcionDelConjunto:
    suscripcion: Suscripcion | None
    facturas: tuple[FacturaSuscripcion, ...]


async def del_conjunto(uow: UnidadDeTrabajo, contexto: ContextoConjunto) -> SuscripcionDelConjunto:
    """Estado y facturas de la suscripción, para la administración y los órganos de control."""
    if not contexto.tiene_rol(*ROLES_LECTURA):
        raise AccesoDenegado("ROL_INSUFICIENTE", "No tienes permiso para ver la suscripción")
    suscripcion = await uow.suscripciones.por_conjunto(contexto.conjunto_id)
    facturas = (
        await uow.suscripciones.facturas(conjunto_id=contexto.conjunto_id) if suscripcion else ()
    )
    return SuscripcionDelConjunto(suscripcion, tuple(facturas))
