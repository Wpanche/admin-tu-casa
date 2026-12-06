"""Suscripción de cada conjunto a tuCasa (README, sección 6.9).

El SUPER_ADMIN define la tarifa base (con versiones), los datos de tuCasa como emisor, la
suscripción de cada conjunto (desde el alta del conjunto) y sus condiciones negociadas, registra
los pagos a mano y puede reactivar una suscripción cancelada sin deudas. La tarea diaria emite
las facturas de cada periodo, las vence, mueve el estado de la suscripción (ACTIVA, EN_MORA,
SUSPENDIDA) y avisa a los conjuntos sin suscripción que su prueba está por vencer o venció. La
administración del conjunto ve su estado y sus facturas.
"""

import logging
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, replace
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
from app.domain.puertos_suscripciones import MetricasPlataforma, NuevaReactivacion
from app.domain.suscripciones import (
    CondicionNegociada,
    DatosFacturacion,
    FacturaSuscripcion,
    GraciaSinSuscripcion,
    NuevaCondicion,
    NuevaFacturaSuscripcion,
    NuevaSuscripcion,
    NuevoPagoSuscripcion,
    NuevoPlanTarifario,
    PagoSuscripcion,
    ParametrosSuscripcion,
    PlanTarifario,
    Suscripcion,
    Tramo,
    dias_de,
    estado_segun_facturas,
    fin_de_periodo,
    fin_de_prueba,
    gracia_sin_suscripcion,
    liquidar,
    plan_vigente,
    problema_condicion,
    problema_tramos,
    reanudacion_del_cobro,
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


async def gracia_del_conjunto(
    uow: UnidadDeTrabajo, conjunto_id: UUID
) -> GraciaSinSuscripcion | None:
    """Prueba de un conjunto que no tiene suscripción (``None`` si la tiene o no existe)."""
    if await uow.suscripciones.estado_de(conjunto_id) is not None:
        return None
    creado_el = await uow.suscripciones.creado_el(conjunto_id)
    if creado_el is None:
        return None
    return gracia_sin_suscripcion(
        creado_el, await uow.suscripciones.planes(), await uow.suscripciones.parametros()
    )


async def verificar_acceso(
    uow: UnidadDeTrabajo, conjunto_id: UUID, roles: frozenset[Rol], escritura: bool, hoy: date
) -> frozenset[Rol]:
    """Devuelve los roles con los que se puede actuar.

    Cancelada: nadie del conjunto entra. Suspendida, o sin suscripción con la prueba vencida: la
    administración queda en solo lectura; portería, residentes y órganos de control siguen
    operando. Si quien escribe tiene además otro rol, actúa solo con ese rol."""
    estado = await uow.suscripciones.estado_de(conjunto_id)
    if estado == EstadoSuscripcion.CANCELADA:
        raise AccesoDenegado(
            "SUSCRIPCION_CANCELADA", "La suscripción de este conjunto a tuCasa está cancelada"
        )
    if not escritura or roles.isdisjoint(ROLES_ADMINISTRACION):
        return roles
    if estado == EstadoSuscripcion.SUSPENDIDA:
        codigo, mensaje = (
            "SUSCRIPCION_SUSPENDIDA",
            "La suscripción a tuCasa está suspendida: la administración queda en solo lectura "
            "hasta que se pague",
        )
    elif estado is None:
        gracia = await gracia_del_conjunto(uow, conjunto_id)
        if gracia is None or not gracia.vencida(hoy):
            return roles
        codigo, mensaje = (
            "SIN_SUSCRIPCION",
            "Terminó la prueba de tuCasa y el conjunto aún no tiene suscripción: la "
            "administración queda en solo lectura hasta que se registre",
        )
    else:
        return roles
    efectivos = roles - ROLES_ADMINISTRACION
    if not efectivos:
        raise AccesoDenegado(codigo, mensaje)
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
    anterior = await uow.suscripciones.datos_facturacion()
    await uow.suscripciones.guardar_datos_facturacion(limpios, super_admin.id, reloj.ahora())
    antes = _campos_facturacion(anterior)
    despues = _campos_facturacion(limpios)
    await uow.auditoria.registrar(
        EventoAuditoria(
            accion="DATOS_FACTURACION_PLATAFORMA",
            entidad="datos_facturacion_plataforma",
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


async def parametros(uow: UnidadDeTrabajo) -> ParametrosSuscripcion:
    return await uow.suscripciones.parametros()


async def guardar_parametros(
    uow: UnidadDeTrabajo, reloj: Reloj, super_admin: Usuario, nuevos: ParametrosSuscripcion
) -> ParametrosSuscripcion:
    """Días de gracia de los conjuntos sin suscripción (cuando no había tarifa al crearlos) y
    anticipación del aviso. Queda en la auditoría con el antes y el después."""
    anteriores = await uow.suscripciones.parametros()
    await uow.suscripciones.guardar_parametros(nuevos, super_admin.id, reloj.ahora())
    await uow.auditoria.registrar(
        EventoAuditoria(
            accion="PARAMETROS_SUSCRIPCION",
            entidad="parametros_suscripcion",
            entidad_id=None,
            usuario_id=super_admin.id,
            datos={
                "antes": {
                    "diasGraciaSinSuscripcion": anteriores.dias_gracia_sin_suscripcion,
                    "diasAvisoFinGracia": anteriores.dias_aviso_fin_gracia,
                },
                "despues": {
                    "diasGraciaSinSuscripcion": nuevos.dias_gracia_sin_suscripcion,
                    "diasAvisoFinGracia": nuevos.dias_aviso_fin_gracia,
                },
            },
        )
    )
    return nuevos


def _campos_facturacion(datos: DatosFacturacion | None) -> dict[str, str | None]:
    """Todos los campos de los datos del emisor, para auditar el antes y el después (las
    instrucciones de pago incluyen la cuenta a la que los conjuntos consignan)."""
    if datos is None:
        return {}
    return {
        "razonSocial": datos.razon_social,
        "nit": datos.nit,
        "direccion": datos.direccion,
        "ciudad": datos.ciudad,
        "telefono": datos.telefono,
        "email": datos.email,
        "instruccionesPago": datos.instrucciones_pago,
    }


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
    tarifa_id: UUID | None = None,
) -> Suscripcion:
    """La suscripción empieza en prueba si la tarifa vigente da días de prueba; si no, se
    factura desde el primer día. Con ``tarifa_id`` (alta del conjunto) exige que sea la versión
    de la tarifa vigente en la fecha de inicio: el SUPER_ADMIN confirma la que eligió."""
    await uow.suscripciones.bloquear_facturacion()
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
    if tarifa_id is not None and plan.id != tarifa_id:
        raise Conflicto(
            "TARIFA_NO_VIGENTE",
            f"La tarifa elegida no es la vigente en la fecha de inicio: aplica «{plan.nombre}» "
            f"(desde el {plan.vigente_desde:%d/%m/%Y})",
        )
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
            "tarifa": str(plan.id),
        },
    )
    await revisar(uow, suscripcion.id, hoy, reloj.ahora())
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
    """Sin acceso para el conjunto; los datos se conservan y no se emiten más facturas. El
    conjunto queda inactivo en la misma transacción: las tareas periódicas (facturación de
    cuotas, intereses, facturación electrónica, informes, documentos y correos) lo saltan y
    las métricas dejan de contarlo. El SUPER_ADMIN puede reactivarla después (``reactivar``)."""
    suscripcion = await _suscripcion(uow, suscripcion_id, bloquear=True)
    _abierta(suscripcion)
    await uow.suscripciones.cancelar(suscripcion.id, motivo.strip(), reloj.ahora())
    await uow.conjuntos.cambiar_activo(suscripcion.conjunto_id, False)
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


@dataclass(frozen=True, slots=True)
class Reactivacion:
    suscripcion: Suscripcion
    # Aviso para la administración, que se envía después de confirmar la transacción.
    aviso: "AvisoAdministracion"


def _deudas(facturas: Sequence[FacturaSuscripcion]) -> str:
    return ", ".join(
        f"N.º {f.numero} (saldo {f.saldo:,} pesos)".replace(",", ".") for f in facturas
    )


async def reactivar(
    uow: UnidadDeTrabajo,
    reloj: Reloj,
    super_admin: Usuario,
    suscripcion_id: UUID,
    motivo: str,
    hoy: date,
) -> Reactivacion:
    """Vuelve a abrir una suscripción cancelada que no debe nada.

    Con alguna factura vencida con saldo responde ``409 FACTURAS_PENDIENTES`` (primero se
    registra el pago o se anula la factura con motivo). El cobro empieza de nuevo hoy (o al
    terminar el periodo que ya tiene factura y cubre hoy): el tiempo cancelado no se cobra y no
    hay prorrateo. Si el cobro aún no había empezado (prueba pendiente o inicio futuro), conserva
    sus fechas y vuelve a PRUEBA si la prueba sigue en curso. El
    conjunto vuelve a estar activo en la misma transacción (las tareas periódicas lo retoman);
    los correos que se descartaron mientras estuvo inactivo no se reenvían.

    Orden de candados de la revisión 0028: el consecutivo, luego la suscripción."""
    await uow.suscripciones.bloquear_facturacion()
    suscripcion = await _suscripcion(uow, suscripcion_id, bloquear=True)
    if (
        suscripcion.estado != EstadoSuscripcion.CANCELADA
        or suscripcion.cancelada_en is None
        or suscripcion.motivo_cancelacion is None
    ):
        raise Conflicto("SUSCRIPCION_NO_CANCELADA", "Solo se reactiva una suscripción cancelada")
    await uow.suscripciones.vencer_facturas(suscripcion.id, hoy)
    deudas = await uow.suscripciones.vencidas_con_saldo(suscripcion.id)
    if deudas:
        raise Conflicto(
            "FACTURAS_PENDIENTES",
            f"La suscripción tiene facturas vencidas con saldo: {_deudas(deudas)}. Registra el "
            "pago o anula la factura con motivo antes de reactivarla.",
        )
    # Si el cobro aún no había empezado (prueba pendiente o inicio futuro), se conservan las
    # fechas originales; si ya empezó, el cobro se reanuda sin cobrar el tiempo cancelado.
    sin_empezar = suscripcion.inicio_cobro > hoy
    reanudada = (
        suscripcion.inicio_cobro
        if sin_empezar
        else reanudacion_del_cobro(
            hoy, await uow.suscripciones.facturas(suscripcion_id=suscripcion.id)
        )
    )
    estado = (
        EstadoSuscripcion.PRUEBA
        if sin_empezar and suscripcion.fin_prueba is not None and hoy <= suscripcion.fin_prueba
        else EstadoSuscripcion.ACTIVA
    )
    conjunto = await uow.conjuntos.por_id(suscripcion.conjunto_id)
    ahora = reloj.ahora()
    await uow.suscripciones.reactivar(
        NuevaReactivacion(
            suscripcion_id=suscripcion.id,
            cancelada_en=suscripcion.cancelada_en,
            motivo_cancelacion=suscripcion.motivo_cancelacion,
            motivo=motivo.strip(),
            reanudada_desde=suscripcion.reanudada_desde if sin_empezar else reanudada,
            inicio_cobro=reanudada,
            estado=estado,
            reactivada_por_id=super_admin.id,
            reactivada_en=ahora,
        )
    )
    await uow.conjuntos.cambiar_activo(suscripcion.conjunto_id, True)
    await _auditar(
        uow,
        "REACTIVAR_SUSCRIPCION",
        "suscripcion",
        suscripcion.id,
        super_admin.id,
        suscripcion.conjunto_id,
        {
            "motivo": motivo.strip(),
            "antes": {
                "estado": suscripcion.estado.value,
                "canceladaEn": suscripcion.cancelada_en.isoformat(),
                "motivoCancelacion": suscripcion.motivo_cancelacion,
                "inicioCobro": suscripcion.inicio_cobro.isoformat(),
                "conjuntoActivo": conjunto.activo if conjunto else None,
            },
            "despues": {
                "estado": estado.value,
                "inicioCobro": reanudada.isoformat(),
                "conjuntoActivo": True,
            },
        },
    )
    # Emite la factura del nuevo primer periodo si ya empezó.
    await revisar(uow, suscripcion.id, hoy, ahora)
    return Reactivacion(
        await _suscripcion(uow, suscripcion.id),
        AvisoAdministracion(
            conjunto_id=suscripcion.conjunto_id,
            etiqueta=f"suscripcion-{suscripcion.id}",
            titulo="Suscripción de tuCasa reactivada",
            cuerpo=(
                "La suscripción a tuCasa del conjunto se reactivó: la administración vuelve a "
                f"operar con normalidad. El cobro se reanuda desde el {reanudada:%d/%m/%Y}."
            ),
        ),
    )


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
    recalculan su fin desde el inicio de la suscripción; no pueden dejar el inicio del cobro
    antes de hoy (facturaría periodos pasados)."""
    await uow.suscripciones.bloquear_facturacion()
    suscripcion = await _suscripcion(uow, suscripcion_id, bloquear=True)
    _abierta(suscripcion)
    problema = problema_condicion(datos.tipo, datos.valor)
    if problema is not None:
        raise DatosInvalidos("CONDICION_INVALIDA", problema)
    if datos.vigente_desde < hoy:
        raise DatosInvalidos("VIGENCIA_PASADA", "La condición no puede empezar antes de hoy")
    if datos.vigente_hasta is not None and datos.vigente_hasta < datos.vigente_desde:
        raise DatosInvalidos("VIGENCIA_INVALIDA", "La condición termina antes de empezar")
    nuevo_fin: date | None = None
    if datos.tipo == TipoCondicion.DIAS_PRUEBA:
        if suscripcion.estado != EstadoSuscripcion.PRUEBA:
            raise Conflicto(
                "PRUEBA_TERMINADA", "Los días de prueba solo se negocian mientras dura la prueba"
            )
        nuevo_fin = fin_de_prueba(suscripcion.fecha_inicio, int(datos.valor))
        inicio_cobro = nuevo_fin + timedelta(days=1) if nuevo_fin else suscripcion.fecha_inicio
        if inicio_cobro < hoy:
            raise DatosInvalidos(
                "PRUEBA_RETROACTIVA",
                "Con esos días la prueba habría terminado antes de ayer y se facturarían "
                "periodos pasados; negocia al menos los días que ya transcurrieron",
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
        await uow.suscripciones.fijar_fin_prueba(suscripcion.id, nuevo_fin)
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
    await revisar(uow, suscripcion.id, hoy, reloj.ahora())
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
    tuCasa. Admite abonos; al quedar al día, la suscripción vuelve a ACTIVA. Una referencia
    ya registrada con el mismo método responde ``409 PAGO_DUPLICADO`` (reintentos o doble
    clic no duplican el pago)."""
    previa = await _factura(uow, factura_id)
    # Candado del consecutivo, luego la suscripción y luego la factura: el mismo orden que la
    # tarea diaria, para no interbloquearse con ella.
    await uow.suscripciones.bloquear_facturacion()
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
    if await uow.suscripciones.referencia_usada(datos.metodo, datos.referencia.strip()):
        raise Conflicto(
            "PAGO_DUPLICADO", "Ya hay un pago registrado con ese método y esa referencia"
        )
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
    resultado = await revisar(uow, factura.suscripcion_id, hoy, reloj.ahora())
    if resultado.aviso is not None:
        await avisar_cambios(uow, notificaciones, (resultado.aviso,))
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
    """Corrige una factura sin pagos: se anula y el mismo periodo se factura de nuevo con los
    datos vigentes (la anulada queda como evidencia), aunque no sea la última.

    Si al anular la suscripción queda al día no se avisa «Registramos el pago»: no hubo pago.
    Los demás cambios de estado sí se avisan."""
    previa = await _factura(uow, factura_id)
    await uow.suscripciones.bloquear_facturacion()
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
    resultado = await revisar(uow, factura.suscripcion_id, hoy, reloj.ahora())
    aviso = resultado.aviso
    if aviso is not None and aviso.estado != EstadoSuscripcion.ACTIVA:
        await avisar_cambios(uow, notificaciones, (aviso,))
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


@dataclass(frozen=True, slots=True)
class AvisoEstado:
    """Cambio de estado de una suscripción que se avisa a la administración del conjunto."""

    suscripcion_id: UUID
    conjunto_id: UUID
    estado: EstadoSuscripcion


@dataclass(frozen=True, slots=True)
class AvisoAdministracion:
    """Aviso con texto propio para los ADMIN de un conjunto (reactivación, prueba sin
    suscripción por vencer o vencida)."""

    conjunto_id: UUID
    etiqueta: str
    titulo: str
    cuerpo: str


type AvisoSuscripcion = AvisoEstado | AvisoAdministracion


@dataclass(frozen=True, slots=True)
class ResultadoRevision:
    emitidas: int
    aviso: AvisoEstado | None


@dataclass(frozen=True, slots=True)
class ResultadoFacturacion:
    emitidas: int
    # Avisos que se envían después de confirmar la transacción de la tarea.
    avisos: tuple[AvisoSuscripcion, ...]


@dataclass(frozen=True, slots=True)
class _Periodo:
    desde: date
    hasta: date
    periodicidad: Periodicidad


def _periodos_sin_factura(
    suscripcion: Suscripcion, facturas: Sequence[FacturaSuscripcion], hoy: date
) -> Iterator[_Periodo]:
    """Periodos que ya empezaron y no tienen factura vigente, desde el inicio del cobro.

    Recorre la cadena de periodos: el que tiene factura vigente se salta; el que solo tiene
    una anulada se factura de nuevo con exactamente las mismas fechas y periodicidad (aunque
    no sea el último); los demás se arman con la periodicidad actual, sin pisar el siguiente
    periodo ya facturado."""
    vigentes = sorted(
        (f for f in facturas if f.estado != EstadoFacturaSuscripcion.ANULADA),
        key=lambda f: f.periodo_desde,
    )
    anuladas = {
        f.periodo_desde: f
        for f in sorted(facturas, key=lambda f: f.emitida_en)
        if f.estado == EstadoFacturaSuscripcion.ANULADA
    }
    inicio = suscripcion.inicio_cobro
    while inicio <= hoy:
        cubre = next((f for f in vigentes if f.periodo_desde <= inicio <= f.periodo_hasta), None)
        if cubre is not None:
            inicio = cubre.periodo_hasta + timedelta(days=1)
            continue
        anulada = anuladas.get(inicio)
        if anulada is not None:
            periodo = _Periodo(inicio, anulada.periodo_hasta, anulada.periodicidad)
        else:
            hasta = fin_de_periodo(inicio, suscripcion.periodicidad, suscripcion.inicio_cobro)
            siguiente = next((f for f in vigentes if f.periodo_desde > inicio), None)
            if siguiente is not None and siguiente.periodo_desde <= hasta:
                hasta = siguiente.periodo_desde - timedelta(days=1)
            periodo = _Periodo(inicio, hasta, suscripcion.periodicidad)
        yield periodo
        inicio = periodo.hasta + timedelta(days=1)


async def _emitir_pendientes(
    uow: UnidadDeTrabajo,
    suscripcion: Suscripcion,
    emisor: DatosFacturacion,
    planes: Sequence[PlanTarifario],
    condiciones: Sequence[CondicionNegociada],
    hoy: date,
    ahora: datetime,
) -> int:
    """Emite las facturas de los periodos que ya empezaron y no tienen factura vigente,
    incluidos los huecos que deja una anulación."""
    facturas = await uow.suscripciones.facturas(suscripcion_id=suscripcion.id)
    emitidas = 0
    for periodo in _periodos_sin_factura(suscripcion, facturas, hoy):
        if emitidas >= _MAX_PERIODOS_POR_REVISION:
            break
        plan = plan_vigente(planes, periodo.desde)
        if plan is None:
            _log.warning("Sin tarifa base vigente para facturar la suscripción %s", suscripcion.id)
            break
        liquidacion = liquidar(
            await uow.suscripciones.viviendas_activas(suscripcion.conjunto_id),
            plan,
            vigentes_en(condiciones, periodo.desde),
            periodo.periodicidad,
        )
        factura = await uow.suscripciones.crear_factura(
            NuevaFacturaSuscripcion(
                suscripcion_id=suscripcion.id,
                conjunto_id=suscripcion.conjunto_id,
                periodo_desde=periodo.desde,
                periodo_hasta=periodo.hasta,
                periodicidad=periodo.periodicidad,
                liquidacion=liquidacion,
                fecha_emision=hoy,
                fecha_vencimiento=hoy + timedelta(days=plan.dias_pago),
                emitida_en=ahora,
                emisor=emisor,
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
    return emitidas


def _contenido(aviso: AvisoSuscripcion) -> tuple[str, str, str] | None:
    """Etiqueta, título y cuerpo del aviso (``None`` si el estado no se avisa)."""
    if isinstance(aviso, AvisoAdministracion):
        return aviso.etiqueta, aviso.titulo, aviso.cuerpo
    texto = _AVISO_ESTADO.get(aviso.estado)
    if texto is None:
        return None
    return f"suscripcion-{aviso.suscripcion_id}", texto[0], texto[1]


async def avisar_cambios(
    uow: UnidadDeTrabajo,
    notificaciones: ServicioNotificaciones,
    avisos: Sequence[AvisoSuscripcion],
) -> int:
    """Avisa a los ADMIN de cada conjunto el nuevo estado de su suscripción (o el aviso con
    texto propio). Cada aviso va en su propio punto de guardado: si uno falla, se registra y
    los demás salen."""
    enviados = 0
    for aviso in avisos:
        contenido = _contenido(aviso)
        if contenido is None:
            continue
        etiqueta, titulo, cuerpo = contenido
        try:
            async with uow.punto_de_guardado():
                administradores = [
                    m.usuario for m in await uow.membresias.buscar(aviso.conjunto_id, rol=Rol.ADMIN)
                ]
                await notificaciones.notificar(
                    uow,
                    aviso.conjunto_id,
                    administradores,
                    AvisoInmediato(
                        tipo="SUSCRIPCION",
                        titulo=titulo,
                        cuerpo=cuerpo,
                        ruta="/suscripcion",
                        etiqueta=etiqueta,
                    ),
                )
            enviados += 1
        except Exception:
            _log.exception(
                "No se pudo avisar a la administración del conjunto %s", aviso.conjunto_id
            )
    return enviados


async def revisar(
    uow: UnidadDeTrabajo, suscripcion_id: UUID, hoy: date, ahora: datetime
) -> ResultadoRevision:
    """Termina la prueba si ya pasó, emite las facturas pendientes, vence las que pasaron su
    fecha y ajusta el estado. Devuelve cuántas facturas emitió y, si el estado cambió, el aviso
    para la administración (lo envía quien llama, cuando corresponde).

    Quien llama debe haber tomado antes ``bloquear_facturacion`` si puede haber otra
    transacción emitiendo (orden de candados: consecutivo, suscripción, facturas)."""
    suscripcion = await _suscripcion(uow, suscripcion_id, bloquear=True)
    if suscripcion.estado == EstadoSuscripcion.CANCELADA:
        return ResultadoRevision(0, None)
    if suscripcion.estado == EstadoSuscripcion.PRUEBA:
        if suscripcion.fin_prueba is not None and hoy <= suscripcion.fin_prueba:
            return ResultadoRevision(0, None)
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
    emisor = await uow.suscripciones.datos_facturacion()
    if emisor is None:
        _log.warning("Sin datos de facturación de la plataforma: no se emiten facturas")
    else:
        emitidas = await _emitir_pendientes(
            uow, suscripcion, emisor, planes_tarifa, condiciones, hoy, ahora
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
    if nuevo == suscripcion.estado:
        return ResultadoRevision(emitidas, None)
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
    return ResultadoRevision(emitidas, AvisoEstado(suscripcion.id, suscripcion.conjunto_id, nuevo))


async def facturar_suscripciones(
    uow: UnidadDeTrabajo, hoy: date, ahora: datetime
) -> ResultadoFacturacion:
    """Tarea diaria sobre todas las suscripciones no canceladas y los conjuntos sin suscripción.

    Toma primero el candado del consecutivo (el mismo orden que el registro de pagos y las
    anulaciones). Cada suscripción, y cada conjunto sin suscripción, va en su propio punto de
    guardado: si uno falla, se registra y los demás conservan lo hecho. No envía avisos: los
    devuelve para enviarlos después de confirmar la transacción."""
    await uow.suscripciones.bloquear_facturacion()
    emitidas = 0
    avisos: list[AvisoSuscripcion] = []
    for suscripcion_id in await uow.suscripciones.cobrables():
        try:
            async with uow.punto_de_guardado():
                resultado = await revisar(uow, suscripcion_id, hoy, ahora)
        except Exception:
            _log.exception("No se pudo revisar la suscripción %s", suscripcion_id)
            continue
        emitidas += resultado.emitidas
        if resultado.aviso is not None:
            avisos.append(resultado.aviso)
    avisos.extend(await _avisos_gracia(uow, hoy, ahora))
    return ResultadoFacturacion(emitidas, tuple(avisos))


async def _avisos_gracia(
    uow: UnidadDeTrabajo, hoy: date, ahora: datetime
) -> list[AvisoAdministracion]:
    """Conjuntos sin suscripción cuya prueba está por vencer o venció: cada aviso sale una sola
    vez por cada fecha de vencimiento (si el parámetro cambia la fecha, se avisa de nuevo)."""
    planes_tarifa = await uow.suscripciones.planes()
    params = await uow.suscripciones.parametros()
    avisos: list[AvisoAdministracion] = []
    for conjunto in await uow.suscripciones.sin_suscripcion():
        gracia = gracia_sin_suscripcion(conjunto.creado_el, planes_tarifa, params)
        if gracia.vencida(hoy):
            motivo, titulo, cuerpo = (
                "VENCIDA",
                "Terminó la prueba de tuCasa",
                "El conjunto aún no tiene suscripción a tuCasa: la administración queda en solo "
                "lectura hasta que se registre. Portería y residentes siguen funcionando.",
            )
        elif gracia.por_vencer(hoy, params.dias_aviso_fin_gracia):
            motivo, titulo, cuerpo = (
                "POR_VENCER",
                "La prueba de tuCasa está por terminar",
                f"La prueba de tuCasa termina el {gracia.hasta:%d/%m/%Y}. Si para entonces el "
                "conjunto no tiene suscripción, la administración quedará en solo lectura.",
            )
        else:
            continue
        try:
            async with uow.punto_de_guardado():
                nuevo = await uow.suscripciones.registrar_aviso_gracia(
                    conjunto.id, motivo, gracia.hasta, ahora
                )
        except Exception:
            _log.exception("No se pudo registrar el aviso de prueba del conjunto %s", conjunto.id)
            continue
        if nuevo:
            avisos.append(
                AvisoAdministracion(
                    conjunto_id=conjunto.id,
                    etiqueta=f"suscripcion-gracia-{conjunto.id}",
                    titulo=titulo,
                    cuerpo=cuerpo,
                )
            )
    return avisos


# -- métricas y vista del conjunto ---------------------------------------------------------------


async def metricas(uow: UnidadDeTrabajo, hoy: date) -> MetricasPlataforma:
    """Métricas de la plataforma; cada conjunto sin suscripción trae el último día de su
    prueba."""
    desde = hoy.replace(day=1)
    datos = await uow.suscripciones.metricas(desde, hoy)
    if not datos.sin_suscripcion:
        return datos
    planes_tarifa = await uow.suscripciones.planes()
    params = await uow.suscripciones.parametros()
    return replace(
        datos,
        sin_suscripcion=tuple(
            replace(
                c, gracia_hasta=gracia_sin_suscripcion(c.creado_el, planes_tarifa, params).hasta
            )
            for c in datos.sin_suscripcion
        ),
    )


@dataclass(frozen=True, slots=True)
class SuscripcionDelConjunto:
    suscripcion: Suscripcion | None
    facturas: tuple[FacturaSuscripcion, ...]
    # Sin suscripción: la prueba contada desde la creación del conjunto y si ya hay que avisar.
    gracia: GraciaSinSuscripcion | None = None
    gracia_por_vencer: bool = False
    gracia_vencida: bool = False


async def del_conjunto(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, hoy: date
) -> SuscripcionDelConjunto:
    """Estado y facturas de la suscripción, para la administración y los órganos de control.
    Sin suscripción, la prueba del conjunto y si está por vencer o venció."""
    if not contexto.tiene_rol(*ROLES_LECTURA):
        raise AccesoDenegado("ROL_INSUFICIENTE", "No tienes permiso para ver la suscripción")
    suscripcion = await uow.suscripciones.por_conjunto(contexto.conjunto_id)
    if suscripcion is not None:
        facturas = await uow.suscripciones.facturas(conjunto_id=contexto.conjunto_id)
        return SuscripcionDelConjunto(suscripcion, tuple(facturas))
    gracia = await gracia_del_conjunto(uow, contexto.conjunto_id)
    if gracia is None:
        return SuscripcionDelConjunto(None, ())
    params = await uow.suscripciones.parametros()
    return SuscripcionDelConjunto(
        None,
        (),
        gracia=gracia,
        gracia_por_vencer=gracia.por_vencer(hoy, params.dias_aviso_fin_gracia),
        gracia_vencida=gracia.vencida(hoy),
    )
