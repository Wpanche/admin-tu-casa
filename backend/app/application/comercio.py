"""Comercio vecinal (README, 6.26).

- **Plataforma (SUPER_ADMIN):** categorías, ubicación de los conjuntos, tiendas verificadas,
  planes de publicidad y pautas. El pago de la pauta lo recibe tuCasa, no el conjunto: nada de
  esto toca la cartera, el recaudo ni la contabilidad de ningún conjunto.
- **Residentes:** «Tiendas cerca» (filtradas por cercanía y pago) y una tarjeta de publicidad
  que pueden ocultar. Solo conteos agregados de impresiones y clics; nunca quién vio o tocó.
- **Emprendimientos:** sin costo. La sección se enciende con aprobación del consejo; apagada,
  no existe para el conjunto. El ADMIN aprueba, rechaza o pausa cada publicación.
- **Reportes:** al llegar al umbral del conjunto, la publicación se pausa en ese conjunto
  hasta que se atiende (el ADMIN los de emprendimientos, el SUPER_ADMIN los de tiendas).
- **Salida del autor:** cuando termina su residencia, sus emprendimientos activos en el conjunto
  se retiran. Los rechazados y retirados pierden sus canales de contacto y sus fotos pasados
  ``DIAS_RETENCION_EMPRENDIMIENTO_CERRADO`` días.
"""

import logging
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from uuid import UUID

from app.application.archivos import JPEG, PNG, guardar_archivo, url_de
from app.application.notificaciones import ServicioNotificaciones
from app.core.errores import AccesoDenegado, Conflicto, DatosInvalidos, NoEncontrado
from app.domain.comercio import (
    DIAS_RETENCION_EMPRENDIMIENTO_CERRADO,
    MAX_FOTOS_EMPRENDIMIENTO,
    Categoria,
    Contacto,
    Coordenadas,
    DatosEmprendimiento,
    DatosPlan,
    DatosTienda,
    Emprendimiento,
    EstadisticaMensual,
    NuevaPauta,
    NuevoEmprendimiento,
    NuevoReporte,
    Pauta,
    PlanPublicidad,
    Reporte,
    Tienda,
    TiendaCercana,
    TiendaEnConjunto,
    UbicacionConjunto,
)
from app.domain.entidades import ContextoConjunto, EventoAuditoria, Usuario
from app.domain.enums import (
    EstadoEmprendimiento,
    EstadoPauta,
    EstadoReporte,
    EstadoTienda,
    OrigenEmprendimiento,
    Periodicidad,
    Rol,
    TipoPublicacion,
)
from app.domain.puertos import (
    AlmacenArchivos,
    AvisoInmediato,
    LimpiadorImagenes,
    UnidadDeTrabajo,
)
from app.domain.suscripciones import sumar_meses

_log = logging.getLogger(__name__)
# Tiendas de la tarjeta del inicio del residente.
_TIENDAS_TARJETA = 3
_MESES_ESTADISTICAS = (1, 24)
_FOTOS = (JPEG, PNG)
_CIEN = Decimal(100)

ROLES_EMPRENDIMIENTOS = (Rol.RESIDENT, Rol.ADMIN, Rol.CONSEJO)


# -- utilidades ---------------------------------------------------------------------------


def _exigir_admin(contexto: ContextoConjunto) -> None:
    if not contexto.tiene_rol(Rol.ADMIN):
        raise AccesoDenegado("ROL_INSUFICIENTE", "Acción reservada a la administración")


def _exigir_residente(contexto: ContextoConjunto) -> None:
    if not contexto.tiene_rol(Rol.RESIDENT):
        raise AccesoDenegado("ROL_INSUFICIENTE", "Solo los residentes ven las tiendas cercanas")


def _exigir_contacto(contacto: Contacto) -> None:
    if not (contacto.whatsapp or contacto.telefono or contacto.sitio_web):
        raise DatosInvalidos("CONTACTO_REQUERIDO", "Indica al menos un canal de contacto")


async def _exigir_categoria_activa(uow: UnidadDeTrabajo, categoria_id: UUID) -> None:
    categoria = await uow.comercio.categoria(categoria_id)
    if categoria is None or not categoria.activa:
        raise DatosInvalidos("CATEGORIA_INVALIDA", "La categoría no existe o no está activa")


async def _auditar(
    uow: UnidadDeTrabajo,
    accion: str,
    entidad: str,
    entidad_id: UUID,
    usuario_id: UUID,
    conjunto_id: UUID | None = None,
    datos: dict[str, object] | None = None,
) -> None:
    await uow.auditoria.registrar(
        EventoAuditoria(
            accion=accion,
            entidad=entidad,
            entidad_id=str(entidad_id),
            usuario_id=usuario_id,
            conjunto_id=conjunto_id,
            datos=datos or {},
        )
    )


# -- categorías (SUPER_ADMIN) -------------------------------------------------------------


async def categorias(uow: UnidadDeTrabajo, solo_activas: bool) -> Sequence[Categoria]:
    return await uow.comercio.categorias(solo_activas)


async def crear_categoria(
    uow: UnidadDeTrabajo, super_admin: Usuario, nombre: str, ahora: datetime
) -> Categoria:
    categoria = await uow.comercio.crear_categoria(" ".join(nombre.split()), ahora)
    await _auditar(
        uow, "CATEGORIA_COMERCIO_CREADA", "categoria_comercio", categoria.id, super_admin.id
    )
    return categoria


async def actualizar_categoria(
    uow: UnidadDeTrabajo, super_admin: Usuario, categoria_id: UUID, nombre: str, activa: bool
) -> Categoria:
    if not await uow.comercio.actualizar_categoria(categoria_id, " ".join(nombre.split()), activa):
        raise NoEncontrado("CATEGORIA_NO_ENCONTRADA", "La categoría no existe")
    await _auditar(
        uow,
        "CATEGORIA_COMERCIO_ACTUALIZADA",
        "categoria_comercio",
        categoria_id,
        super_admin.id,
        datos={"activa": activa},
    )
    categoria = await uow.comercio.categoria(categoria_id)
    if categoria is None:
        raise NoEncontrado("CATEGORIA_NO_ENCONTRADA", "La categoría no existe")
    return categoria


# -- ubicación de los conjuntos (SUPER_ADMIN) ---------------------------------------------


async def ubicaciones(uow: UnidadDeTrabajo) -> Sequence[UbicacionConjunto]:
    return await uow.comercio.ubicaciones()


async def ubicar_conjunto(
    uow: UnidadDeTrabajo,
    super_admin: Usuario,
    conjunto_id: UUID,
    coordenadas: Coordenadas,
    ahora: datetime,
) -> None:
    if await uow.conjuntos.por_id(conjunto_id) is None:
        raise NoEncontrado("CONJUNTO_NO_ENCONTRADO", "El conjunto no existe")
    await uow.comercio.guardar_ubicacion(conjunto_id, coordenadas, super_admin.id, ahora)
    await _auditar(
        uow,
        "UBICACION_CONJUNTO_REGISTRADA",
        "conjunto",
        conjunto_id,
        super_admin.id,
        conjunto_id,
        {"latitud": str(coordenadas.latitud), "longitud": str(coordenadas.longitud)},
    )


# -- tiendas (SUPER_ADMIN) ----------------------------------------------------------------


async def tiendas(uow: UnidadDeTrabajo) -> Sequence[Tienda]:
    return await uow.comercio.tiendas()


async def tienda(uow: UnidadDeTrabajo, tienda_id: UUID, bloquear: bool = False) -> Tienda:
    encontrada = await uow.comercio.tienda(tienda_id, bloquear)
    if encontrada is None:
        raise NoEncontrado("TIENDA_NO_ENCONTRADA", "La tienda no existe")
    return encontrada


async def crear_tienda(
    uow: UnidadDeTrabajo, super_admin: Usuario, datos: DatosTienda, ahora: datetime
) -> Tienda:
    _exigir_contacto(datos.contacto)
    await _exigir_categoria_activa(uow, datos.categoria_id)
    tienda_id = await uow.comercio.crear_tienda(datos, super_admin.id, ahora)
    await _auditar(
        uow,
        "TIENDA_REGISTRADA",
        "tienda",
        tienda_id,
        super_admin.id,
        datos={"nombre": datos.nombre_comercial, "documento": datos.documento},
    )
    return await tienda(uow, tienda_id)


async def actualizar_tienda(
    uow: UnidadDeTrabajo,
    super_admin: Usuario,
    tienda_id: UUID,
    datos: DatosTienda,
    ahora: datetime,
) -> Tienda:
    actual = await tienda(uow, tienda_id, bloquear=True)
    _exigir_contacto(datos.contacto)
    if datos.categoria_id != actual.datos.categoria_id:
        await _exigir_categoria_activa(uow, datos.categoria_id)
    await uow.comercio.actualizar_tienda(tienda_id, datos, ahora)
    await _auditar(uow, "TIENDA_ACTUALIZADA", "tienda", tienda_id, super_admin.id)
    return await tienda(uow, tienda_id)


async def verificar_tienda(
    uow: UnidadDeTrabajo, super_admin: Usuario, tienda_id: UUID, ahora: datetime
) -> Tienda:
    """Verifica una tienda nueva o reactiva una suspendida."""
    actual = await tienda(uow, tienda_id, bloquear=True)
    if actual.estado == EstadoTienda.VERIFICADA:
        raise Conflicto("TIENDA_YA_VERIFICADA", "La tienda ya está verificada")
    await uow.comercio.cambiar_estado_tienda(
        tienda_id, EstadoTienda.VERIFICADA, super_admin.id, None, ahora
    )
    await _auditar(uow, "TIENDA_VERIFICADA", "tienda", tienda_id, super_admin.id)
    return await tienda(uow, tienda_id)


async def suspender_tienda(
    uow: UnidadDeTrabajo, super_admin: Usuario, tienda_id: UUID, motivo: str, ahora: datetime
) -> Tienda:
    actual = await tienda(uow, tienda_id, bloquear=True)
    if actual.estado != EstadoTienda.VERIFICADA:
        raise Conflicto("TIENDA_NO_VERIFICADA", "Solo se suspende una tienda verificada")
    await uow.comercio.cambiar_estado_tienda(
        tienda_id, EstadoTienda.SUSPENDIDA, super_admin.id, motivo, ahora
    )
    await _auditar(
        uow, "TIENDA_SUSPENDIDA", "tienda", tienda_id, super_admin.id, datos={"motivo": motivo}
    )
    return await tienda(uow, tienda_id)


# -- planes y pautas (SUPER_ADMIN) --------------------------------------------------------


async def _plan(uow: UnidadDeTrabajo, plan_id: UUID) -> PlanPublicidad:
    plan = await uow.comercio.plan(plan_id)
    if plan is None:
        raise NoEncontrado("PLAN_NO_ENCONTRADO", "El plan no existe")
    return plan


async def planes(uow: UnidadDeTrabajo) -> Sequence[PlanPublicidad]:
    return await uow.comercio.planes()


async def crear_plan(
    uow: UnidadDeTrabajo, super_admin: Usuario, datos: DatosPlan, ahora: datetime
) -> PlanPublicidad:
    plan_id = await uow.comercio.crear_plan(
        replace(datos, nombre=" ".join(datos.nombre.split())), super_admin.id, ahora
    )
    await _auditar(
        uow,
        "PLAN_PUBLICIDAD_CREADO",
        "plan_publicidad",
        plan_id,
        super_admin.id,
        datos={"radio_km": str(datos.radio_km), "valor_mensual": datos.valor_mensual},
    )
    return await _plan(uow, plan_id)


async def retirar_plan(
    uow: UnidadDeTrabajo, super_admin: Usuario, plan_id: UUID, hoy: date
) -> PlanPublicidad:
    """El plan deja de ofrecerse desde hoy; las pautas ya creadas siguen igual."""
    plan = await _plan(uow, plan_id)
    if plan.vigente_hasta is not None and plan.vigente_hasta < hoy:
        raise Conflicto("PLAN_RETIRADO", "El plan ya está retirado")
    await uow.comercio.retirar_plan(plan_id, max(hoy, plan.datos.vigente_desde))
    await _auditar(uow, "PLAN_PUBLICIDAD_RETIRADO", "plan_publicidad", plan_id, super_admin.id)
    return await _plan(uow, plan_id)


def valor_pauta(plan: DatosPlan, periodicidad: Periodicidad) -> int:
    """Mensual: el valor del plan. Anual: 12 meses con el descuento anual, al peso."""
    if periodicidad == Periodicidad.MENSUAL:
        return plan.valor_mensual
    anual = Decimal(plan.valor_mensual * 12) * (_CIEN - plan.descuento_anual_pct) / _CIEN
    return int(anual.quantize(Decimal(1), rounding=ROUND_HALF_UP))


async def pautas(uow: UnidadDeTrabajo, tienda_id: UUID) -> Sequence[Pauta]:
    await tienda(uow, tienda_id)
    return await uow.comercio.pautas(tienda_id)


async def _pauta(uow: UnidadDeTrabajo, pauta_id: UUID) -> Pauta:
    pauta = await uow.comercio.pauta(pauta_id, bloquear=True)
    if pauta is None:
        raise NoEncontrado("PAUTA_NO_ENCONTRADA", "La pauta no existe")
    return pauta


async def crear_pauta(
    uow: UnidadDeTrabajo,
    super_admin: Usuario,
    tienda_id: UUID,
    plan_id: UUID,
    periodicidad: Periodicidad,
    desde: date,
    hoy: date,
    ahora: datetime,
) -> Pauta:
    actual = await tienda(uow, tienda_id, bloquear=True)
    if actual.estado != EstadoTienda.VERIFICADA:
        raise Conflicto("TIENDA_NO_VERIFICADA", "Solo una tienda verificada puede pautar")
    plan = await _plan(uow, plan_id)
    if not plan.vigente(hoy):
        raise Conflicto("PLAN_NO_VIGENTE", "El plan no está vigente")
    if desde < hoy:
        raise DatosInvalidos("FECHA_PASADA", "La pauta no puede empezar en el pasado")
    meses = 1 if periodicidad == Periodicidad.MENSUAL else 12
    pauta_id = await uow.comercio.crear_pauta(
        NuevaPauta(
            tienda_id=tienda_id,
            plan_id=plan_id,
            periodicidad=periodicidad,
            desde=desde,
            hasta=sumar_meses(desde, meses),
            radio_km=plan.datos.radio_km,
            valor=valor_pauta(plan.datos, periodicidad),
            creada_por_id=super_admin.id,
            creada_en=ahora,
        )
    )
    await _auditar(
        uow,
        "PAUTA_CREADA",
        "pauta_tienda",
        pauta_id,
        super_admin.id,
        datos={"tienda_id": str(tienda_id), "plan_id": str(plan_id)},
    )
    return await _pauta(uow, pauta_id)


async def registrar_pago_pauta(
    uow: UnidadDeTrabajo, super_admin: Usuario, pauta_id: UUID, referencia: str, ahora: datetime
) -> Pauta:
    """Pago recibido por la plataforma (transferencia u otro medio, fuera del sistema)."""
    pauta = await _pauta(uow, pauta_id)
    if pauta.estado != EstadoPauta.PENDIENTE_PAGO:
        raise Conflicto("PAUTA_NO_PENDIENTE", "La pauta no está pendiente de pago")
    await uow.comercio.registrar_pago(pauta_id, referencia.strip(), super_admin.id, ahora)
    await _auditar(
        uow,
        "PAUTA_PAGADA",
        "pauta_tienda",
        pauta_id,
        super_admin.id,
        datos={"valor": pauta.valor, "referencia": referencia.strip()},
    )
    return await _pauta(uow, pauta_id)


async def anular_pauta(
    uow: UnidadDeTrabajo, super_admin: Usuario, pauta_id: UUID, motivo: str, ahora: datetime
) -> Pauta:
    pauta = await _pauta(uow, pauta_id)
    if pauta.estado == EstadoPauta.ANULADA:
        raise Conflicto("PAUTA_ANULADA", "La pauta ya está anulada")
    await uow.comercio.anular_pauta(pauta_id, motivo.strip(), ahora)
    await _auditar(
        uow, "PAUTA_ANULADA", "pauta_tienda", pauta_id, super_admin.id, datos={"motivo": motivo}
    )
    return await _pauta(uow, pauta_id)


async def estadisticas(
    uow: UnidadDeTrabajo, tienda_id: UUID, hoy: date, meses: int
) -> Sequence[EstadisticaMensual]:
    minimo, maximo = _MESES_ESTADISTICAS
    if not minimo <= meses <= maximo:
        raise DatosInvalidos("MESES_INVALIDOS", f"Consulta entre {minimo} y {maximo} meses")
    await tienda(uow, tienda_id)
    desde = sumar_meses(hoy.replace(day=1), -(meses - 1))
    return await uow.comercio.estadisticas(tienda_id, desde)


# -- reportes de tiendas (SUPER_ADMIN) ----------------------------------------------------


async def reportes_tiendas(uow: UnidadDeTrabajo, solo_abiertos: bool) -> Sequence[Reporte]:
    estados = frozenset({EstadoReporte.ABIERTO}) if solo_abiertos else None
    return await uow.comercio.reportes(TipoPublicacion.TIENDA, None, estados)


async def _atender(
    uow: UnidadDeTrabajo,
    usuario_id: UUID,
    reporte: Reporte,
    estado: EstadoReporte,
    respuesta: str,
    ahora: datetime,
) -> Reporte:
    if estado == EstadoReporte.ABIERTO:
        raise DatosInvalidos("ESTADO_INVALIDO", "Indica si el reporte se atendió o se descarta")
    if reporte.estado != EstadoReporte.ABIERTO:
        raise Conflicto("REPORTE_CERRADO", "El reporte ya fue atendido")
    await uow.comercio.atender_reporte(reporte.id, estado, usuario_id, respuesta.strip(), ahora)
    await _auditar(
        uow,
        "REPORTE_PUBLICACION_ATENDIDO",
        "reporte_publicacion",
        reporte.id,
        usuario_id,
        reporte.conjunto_id,
        {"estado": estado},
    )
    atendido = await uow.comercio.reporte(reporte.id)
    if atendido is None:
        raise NoEncontrado("REPORTE_NO_ENCONTRADO", "El reporte no existe")
    return atendido


async def atender_reporte_tienda(
    uow: UnidadDeTrabajo,
    super_admin: Usuario,
    reporte_id: UUID,
    estado: EstadoReporte,
    respuesta: str,
    ahora: datetime,
) -> Reporte:
    reporte = await uow.comercio.reporte(reporte_id, bloquear=True)
    if reporte is None or reporte.tipo != TipoPublicacion.TIENDA:
        raise NoEncontrado("REPORTE_NO_ENCONTRADO", "El reporte no existe")
    return await _atender(uow, super_admin.id, reporte, estado, respuesta, ahora)


# -- tiendas cerca (residentes) -----------------------------------------------------------


async def tiendas_cerca(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, categoria_id: UUID | None, hoy: date
) -> Sequence[TiendaCercana]:
    _exigir_residente(contexto)
    configuracion = await uow.comercio.configuracion(contexto.conjunto_id)
    if not configuracion.tiendas_habilitadas:
        return []
    cercanas = await uow.comercio.cercanas(
        contexto.conjunto_id, hoy, configuracion.reportes_para_pausar, categoria_id
    )
    await uow.comercio.sumar_impresiones([t.pauta_id for t in cercanas], contexto.conjunto_id, hoy)
    return cercanas


async def tarjeta(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, hoy: date
) -> Sequence[TiendaCercana]:
    """Tarjeta «Publicidad» del inicio: vacía si el usuario la ocultó, no es residente o el
    conjunto apagó la publicidad de tiendas."""
    if not contexto.tiene_rol(Rol.RESIDENT) or await uow.comercio.oculta_tarjeta(
        contexto.usuario.id
    ):
        return []
    configuracion = await uow.comercio.configuracion(contexto.conjunto_id)
    if not configuracion.tiendas_habilitadas:
        return []
    elegidas = await uow.comercio.rotacion(
        contexto.conjunto_id, hoy, configuracion.reportes_para_pausar, _TIENDAS_TARJETA
    )
    await uow.comercio.sumar_impresiones([t.pauta_id for t in elegidas], contexto.conjunto_id, hoy)
    return elegidas


async def registrar_contacto(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, tienda_id: UUID, hoy: date
) -> None:
    """Suma un clic de contacto a la pauta vigente; no guarda quién lo hizo."""
    _exigir_residente(contexto)
    configuracion = await uow.comercio.configuracion(contexto.conjunto_id)
    visibles = (
        await uow.comercio.cercanas(contexto.conjunto_id, hoy, configuracion.reportes_para_pausar)
        if configuracion.tiendas_habilitadas
        else []
    )
    elegida = next((t for t in visibles if t.id == tienda_id), None)
    if elegida is None:
        raise NoEncontrado("TIENDA_NO_ENCONTRADA", "La tienda no existe")
    await uow.comercio.sumar_clic(elegida.pauta_id, contexto.conjunto_id, hoy)


async def ocultar_tarjeta(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, oculta: bool, ahora: datetime
) -> bool:
    await uow.comercio.guardar_preferencia(contexto.usuario.id, oculta, ahora)
    return oculta


async def tiendas_en_conjunto(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, hoy: date
) -> Sequence[TiendaEnConjunto]:
    """Para que la administración y el consejo propongan bloqueos en la configuración."""
    if not contexto.tiene_rol(Rol.ADMIN, Rol.CONSEJO):
        raise AccesoDenegado("ROL_INSUFICIENTE", "No tienes permiso para esta acción")
    return await uow.comercio.tiendas_en_conjunto(contexto.conjunto_id, hoy)


# -- disponibilidad (menú) ----------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Disponibilidad:
    emprendimientos: bool
    tiendas: bool
    oculta_tarjeta: bool


async def disponibilidad(uow: UnidadDeTrabajo, contexto: ContextoConjunto) -> Disponibilidad:
    configuracion = await uow.comercio.configuracion(contexto.conjunto_id)
    residente = contexto.tiene_rol(Rol.RESIDENT)
    return Disponibilidad(
        emprendimientos=configuracion.emprendimientos_habilitados
        and contexto.tiene_rol(*ROLES_EMPRENDIMIENTOS),
        tiendas=residente
        and configuracion.tiendas_habilitadas
        and await uow.comercio.coordenadas(contexto.conjunto_id) is not None,
        oculta_tarjeta=residente and await uow.comercio.oculta_tarjeta(contexto.usuario.id),
    )


# -- emprendimientos ----------------------------------------------------------------------


async def _exigir_emprendimientos(uow: UnidadDeTrabajo, contexto: ContextoConjunto) -> None:
    """Apagada la sección, los emprendimientos no existen para el conjunto."""
    configuracion = await uow.comercio.configuracion(contexto.conjunto_id)
    if not configuracion.emprendimientos_habilitados or not contexto.tiene_rol(
        *ROLES_EMPRENDIMIENTOS
    ):
        raise NoEncontrado("COMERCIO_NO_DISPONIBLE", "No encontrado")


async def _emprendimiento(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, emprendimiento_id: UUID, bloquear: bool
) -> Emprendimiento:
    encontrado = await uow.comercio.emprendimiento(
        contexto.conjunto_id, emprendimiento_id, bloquear
    )
    visible = encontrado is not None and (
        encontrado.estado == EstadoEmprendimiento.PUBLICADO
        or encontrado.usuario_id == contexto.usuario.id
        or contexto.tiene_rol(Rol.ADMIN)
    )
    if encontrado is None or not visible:
        raise NoEncontrado("EMPRENDIMIENTO_NO_ENCONTRADO", "El emprendimiento no existe")
    return encontrado


def sin_unidad_oculta(emprendimiento: Emprendimiento, contexto: ContextoConjunto) -> Emprendimiento:
    """La unidad solo se muestra si el emprendedor lo autorizó (o a él y a la administración)."""
    if (
        emprendimiento.datos.mostrar_unidad
        or emprendimiento.usuario_id == contexto.usuario.id
        or contexto.tiene_rol(Rol.ADMIN)
    ):
        return emprendimiento
    return replace(
        emprendimiento,
        unidad_etiqueta=None,
        datos=replace(emprendimiento.datos, unidad_id=None),
    )


async def emprendimientos(
    uow: UnidadDeTrabajo,
    contexto: ContextoConjunto,
    estado: EstadoEmprendimiento | None,
) -> Sequence[Emprendimiento]:
    """Publicados para todos; la administración puede ver cualquier estado."""
    await _exigir_emprendimientos(uow, contexto)
    if contexto.tiene_rol(Rol.ADMIN):
        estados = frozenset({estado}) if estado else None
    else:
        estados = frozenset({EstadoEmprendimiento.PUBLICADO})
    lista = await uow.comercio.emprendimientos(contexto.conjunto_id, estados)
    return [sin_unidad_oculta(e, contexto) for e in lista]


async def mis_emprendimientos(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto
) -> Sequence[Emprendimiento]:
    await _exigir_emprendimientos(uow, contexto)
    return await uow.comercio.emprendimientos(
        contexto.conjunto_id, None, usuario_id=contexto.usuario.id
    )


async def emprendimiento(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, emprendimiento_id: UUID
) -> Emprendimiento:
    await _exigir_emprendimientos(uow, contexto)
    return sin_unidad_oculta(
        await _emprendimiento(uow, contexto, emprendimiento_id, bloquear=False), contexto
    )


async def _administradores(uow: UnidadDeTrabajo, conjunto_id: UUID) -> list[Usuario]:
    vistos: dict[UUID, Usuario] = {}
    for miembro in await uow.membresias.buscar(conjunto_id, rol=Rol.ADMIN):
        vistos.setdefault(miembro.usuario.id, miembro.usuario)
    return list(vistos.values())


async def publicar_emprendimiento(
    uow: UnidadDeTrabajo,
    almacen: AlmacenArchivos,
    notificaciones: ServicioNotificaciones,
    imagenes: LimpiadorImagenes,
    contexto: ContextoConjunto,
    datos: DatosEmprendimiento,
    fotos: Sequence[tuple[str, bytes]],
    acepta_datos: bool,
    declara_cumplimiento: bool,
    max_bytes: int,
    ahora: datetime,
) -> Emprendimiento:
    await _exigir_emprendimientos(uow, contexto)
    if not contexto.tiene_rol(Rol.RESIDENT):
        raise AccesoDenegado("ROL_INSUFICIENTE", "Solo los residentes publican emprendimientos")
    if not acepta_datos or not declara_cumplimiento:
        raise DatosInvalidos(
            "ACEPTACION_REQUERIDA",
            "Acepta el tratamiento de los datos de contacto y declara que cumples las normas",
        )
    _exigir_contacto(datos.contacto)
    await _exigir_categoria_activa(uow, datos.categoria_id)
    if datos.origen == OrigenEmprendimiento.CONJUNTO:
        # Un emprendimiento del conjunto es de quien vive en la unidad; el propietario que no
        # reside puede postular uno del vecindario.
        if datos.unidad_id is None or not contexto.habita(datos.unidad_id):
            raise DatosInvalidos("UNIDAD_INVALIDA", "Elige una de las unidades donde vives")
    elif datos.unidad_id is not None or datos.mostrar_unidad:
        raise DatosInvalidos(
            "UNIDAD_INVALIDA", "Un emprendimiento del vecindario no se liga a una unidad"
        )
    exigir_maximo_fotos(len(fotos))
    foto_ids: list[UUID] = []
    for nombre, contenido in fotos:
        archivo = await guardar_archivo(
            uow,
            almacen,
            contexto.conjunto_id,
            contexto.usuario.id,
            "emprendimientos",
            nombre,
            contenido,
            _FOTOS,
            max_bytes,
            imagenes,
        )
        foto_ids.append(archivo.id)
    emprendimiento_id = await uow.comercio.crear_emprendimiento(
        NuevoEmprendimiento(
            conjunto_id=contexto.conjunto_id,
            usuario_id=contexto.usuario.id,
            datos=datos,
            foto_ids=tuple(foto_ids),
            creado_en=ahora,
        )
    )
    await _auditar(
        uow,
        "EMPRENDIMIENTO_ENVIADO",
        "emprendimiento",
        emprendimiento_id,
        contexto.usuario.id,
        contexto.conjunto_id,
        {"origen": datos.origen, "nombre": datos.nombre},
    )
    await notificaciones.notificar(
        uow,
        contexto.conjunto_id,
        await _administradores(uow, contexto.conjunto_id),
        AvisoInmediato(
            tipo="EMPRENDIMIENTO_PENDIENTE",
            titulo="Emprendimiento por revisar",
            cuerpo=datos.nombre,
            ruta="/comercio/emprendimientos",
            etiqueta=f"emprendimiento-{emprendimiento_id}",
        ),
    )
    return await _emprendimiento(uow, contexto, emprendimiento_id, bloquear=False)


def exigir_maximo_fotos(cantidad: int) -> None:
    if cantidad > MAX_FOTOS_EMPRENDIMIENTO:
        raise DatosInvalidos("DEMASIADAS_FOTOS", f"Máximo {MAX_FOTOS_EMPRENDIMIENTO} fotos")


async def _avisar_autor(
    uow: UnidadDeTrabajo,
    notificaciones: ServicioNotificaciones,
    emprendimiento: Emprendimiento,
    titulo: str,
    cuerpo: str,
) -> None:
    autor = await uow.usuarios.por_id(emprendimiento.usuario_id)
    if autor is None:
        return
    await notificaciones.notificar(
        uow,
        emprendimiento.conjunto_id,
        [autor],
        AvisoInmediato(
            tipo="EMPRENDIMIENTO_REVISADO",
            titulo=titulo,
            cuerpo=cuerpo,
            ruta="/comercio/emprendimientos",
            etiqueta=f"emprendimiento-{emprendimiento.id}",
        ),
    )


async def aprobar_emprendimiento(
    uow: UnidadDeTrabajo,
    notificaciones: ServicioNotificaciones,
    contexto: ContextoConjunto,
    emprendimiento_id: UUID,
    ahora: datetime,
) -> Emprendimiento:
    """Publica uno pendiente o vuelve a publicar uno pausado; cierra sus reportes abiertos."""
    await _exigir_emprendimientos(uow, contexto)
    _exigir_admin(contexto)
    actual = await _emprendimiento(uow, contexto, emprendimiento_id, bloquear=True)
    if actual.estado not in {EstadoEmprendimiento.PENDIENTE, EstadoEmprendimiento.PAUSADO}:
        raise Conflicto("EMPRENDIMIENTO_NO_REVISABLE", "El emprendimiento no está por revisar")
    await uow.comercio.cambiar_estado_emprendimiento(
        contexto.conjunto_id,
        emprendimiento_id,
        EstadoEmprendimiento.PUBLICADO,
        contexto.usuario.id,
        None,
        ahora,
    )
    await uow.comercio.atender_reportes_de(
        contexto.conjunto_id,
        TipoPublicacion.EMPRENDIMIENTO,
        emprendimiento_id,
        contexto.usuario.id,
        "La administración revisó la publicación y la mantuvo",
        ahora,
    )
    await _auditar(
        uow,
        "EMPRENDIMIENTO_PUBLICADO",
        "emprendimiento",
        emprendimiento_id,
        contexto.usuario.id,
        contexto.conjunto_id,
    )
    await _avisar_autor(
        uow, notificaciones, actual, "Tu emprendimiento está publicado", actual.datos.nombre
    )
    return await _emprendimiento(uow, contexto, emprendimiento_id, bloquear=False)


async def rechazar_emprendimiento(
    uow: UnidadDeTrabajo,
    notificaciones: ServicioNotificaciones,
    contexto: ContextoConjunto,
    emprendimiento_id: UUID,
    motivo: str,
    ahora: datetime,
) -> Emprendimiento:
    await _exigir_emprendimientos(uow, contexto)
    _exigir_admin(contexto)
    actual = await _emprendimiento(uow, contexto, emprendimiento_id, bloquear=True)
    if actual.estado != EstadoEmprendimiento.PENDIENTE:
        raise Conflicto("EMPRENDIMIENTO_NO_REVISABLE", "El emprendimiento no está por revisar")
    await uow.comercio.cambiar_estado_emprendimiento(
        contexto.conjunto_id,
        emprendimiento_id,
        EstadoEmprendimiento.RECHAZADO,
        contexto.usuario.id,
        motivo.strip(),
        ahora,
    )
    await _auditar(
        uow,
        "EMPRENDIMIENTO_RECHAZADO",
        "emprendimiento",
        emprendimiento_id,
        contexto.usuario.id,
        contexto.conjunto_id,
        {"motivo": motivo},
    )
    await _avisar_autor(
        uow, notificaciones, actual, "Tu emprendimiento no fue aprobado", motivo.strip()
    )
    return await _emprendimiento(uow, contexto, emprendimiento_id, bloquear=False)


async def pausar_emprendimiento(
    uow: UnidadDeTrabajo,
    notificaciones: ServicioNotificaciones,
    contexto: ContextoConjunto,
    emprendimiento_id: UUID,
    motivo: str,
    ahora: datetime,
) -> Emprendimiento:
    await _exigir_emprendimientos(uow, contexto)
    _exigir_admin(contexto)
    actual = await _emprendimiento(uow, contexto, emprendimiento_id, bloquear=True)
    if actual.estado != EstadoEmprendimiento.PUBLICADO:
        raise Conflicto("EMPRENDIMIENTO_NO_PUBLICADO", "El emprendimiento no está publicado")
    await uow.comercio.cambiar_estado_emprendimiento(
        contexto.conjunto_id,
        emprendimiento_id,
        EstadoEmprendimiento.PAUSADO,
        contexto.usuario.id,
        motivo.strip(),
        ahora,
    )
    await _auditar(
        uow,
        "EMPRENDIMIENTO_PAUSADO",
        "emprendimiento",
        emprendimiento_id,
        contexto.usuario.id,
        contexto.conjunto_id,
        {"motivo": motivo},
    )
    await _avisar_autor(uow, notificaciones, actual, "Tu emprendimiento está pausado", motivo)
    return await _emprendimiento(uow, contexto, emprendimiento_id, bloquear=False)


async def retirar_emprendimiento(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, emprendimiento_id: UUID, ahora: datetime
) -> Emprendimiento:
    """El autor o la administración lo retiran; no vuelve a publicarse."""
    await _exigir_emprendimientos(uow, contexto)
    actual = await _emprendimiento(uow, contexto, emprendimiento_id, bloquear=True)
    if actual.usuario_id != contexto.usuario.id and not contexto.tiene_rol(Rol.ADMIN):
        raise AccesoDenegado("ROL_INSUFICIENTE", "Solo el autor o la administración lo retiran")
    if actual.estado in {EstadoEmprendimiento.RETIRADO, EstadoEmprendimiento.RECHAZADO}:
        raise Conflicto("EMPRENDIMIENTO_CERRADO", "El emprendimiento ya no está activo")
    await uow.comercio.cambiar_estado_emprendimiento(
        contexto.conjunto_id,
        emprendimiento_id,
        EstadoEmprendimiento.RETIRADO,
        None,
        actual.motivo,
        ahora,
    )
    await _auditar(
        uow,
        "EMPRENDIMIENTO_RETIRADO",
        "emprendimiento",
        emprendimiento_id,
        contexto.usuario.id,
        contexto.conjunto_id,
    )
    return await _emprendimiento(uow, contexto, emprendimiento_id, bloquear=False)


async def foto_emprendimiento(
    uow: UnidadDeTrabajo,
    almacen: AlmacenArchivos,
    contexto: ContextoConjunto,
    emprendimiento_id: UUID,
    foto_id: UUID,
) -> str:
    await _exigir_emprendimientos(uow, contexto)
    encontrado = await _emprendimiento(uow, contexto, emprendimiento_id, bloquear=False)
    if foto_id not in encontrado.foto_ids:
        raise NoEncontrado("ARCHIVO_NO_ENCONTRADO", "El archivo no existe")
    return await url_de(almacen, await uow.archivos.por_id(contexto.conjunto_id, foto_id))


# -- salida del autor y retención ---------------------------------------------------------


async def retirar_de_autor_sin_residencia(
    uow: UnidadDeTrabajo,
    actor_id: UUID | None,
    conjunto_id: UUID,
    usuario_id: UUID,
    hoy: date,
    ahora: datetime,
) -> int:
    """Al terminar la residencia del autor, sus emprendimientos activos en el conjunto dejan de
    publicarse: los del conjunto si ya no vive en su unidad, los del vecindario si ya no reside
    en el conjunto. Se retiran (no vuelven a publicarse) y queda en la auditoría."""
    retirados = await uow.comercio.retirar_sin_residencia(conjunto_id, usuario_id, hoy, ahora)
    for emprendimiento_id in retirados:
        await uow.auditoria.registrar(
            EventoAuditoria(
                accion="EMPRENDIMIENTO_RETIRADO_POR_SALIDA",
                entidad="emprendimiento",
                entidad_id=str(emprendimiento_id),
                usuario_id=actor_id,
                conjunto_id=conjunto_id,
                datos={"autorId": str(usuario_id)},
            )
        )
    return len(retirados)


async def _anonimizar_conjunto(
    uow: UnidadDeTrabajo,
    almacen: AlmacenArchivos,
    conjunto_id: UUID,
    antes_de: datetime,
    ahora: datetime,
) -> int:
    fotos_por_emprendimiento = await uow.comercio.anonimizar_cerrados(conjunto_id, antes_de, ahora)
    fotos = [f for grupo in fotos_por_emprendimiento for f in grupo]
    for llave in await uow.archivos.eliminar(conjunto_id, fotos):
        # Si el almacén falla se revierte el conjunto completo y se reintenta en la próxima
        # ronda (borrar un objeto que ya no existe no es un error).
        await almacen.eliminar(llave)
    return len(fotos_por_emprendimiento)


async def anonimizar_emprendimientos(
    uow: UnidadDeTrabajo, almacen: AlmacenArchivos, ahora: datetime
) -> int:
    """Tarea periódica: borra los canales de contacto y las fotos de los emprendimientos
    rechazados o retirados hace más de ``DIAS_RETENCION_EMPRENDIMIENTO_CERRADO`` días. Cada
    conjunto va en su propio punto de guardado: si uno falla, los demás conservan lo hecho."""
    antes_de = ahora - timedelta(days=DIAS_RETENCION_EMPRENDIMIENTO_CERRADO)
    total = 0
    for conjunto_id in await uow.comercio.conjuntos_con_cerrados(antes_de):
        try:
            async with uow.punto_de_guardado():
                total += await _anonimizar_conjunto(uow, almacen, conjunto_id, antes_de, ahora)
        except Exception:
            _log.exception(
                "No se pudieron anonimizar los emprendimientos del conjunto %s", conjunto_id
            )
    return total


# -- reportes (usuarios del conjunto y ADMIN) ---------------------------------------------


async def reportar(
    uow: UnidadDeTrabajo,
    contexto: ContextoConjunto,
    tipo: TipoPublicacion,
    publicacion_id: UUID,
    motivo: str,
    hoy: date,
    ahora: datetime,
) -> None:
    """Registra el reporte; al llegar al umbral, el emprendimiento se pausa (una tienda deja
    de verse en el conjunto) hasta que se atiende."""
    configuracion = await uow.comercio.configuracion(contexto.conjunto_id)
    if tipo == TipoPublicacion.TIENDA:
        _exigir_residente(contexto)
        visibles = await uow.comercio.cercanas(
            contexto.conjunto_id, hoy, configuracion.reportes_para_pausar
        )
        if all(t.id != publicacion_id for t in visibles):
            raise NoEncontrado("TIENDA_NO_ENCONTRADA", "La tienda no existe")
    else:
        await _exigir_emprendimientos(uow, contexto)
        encontrado = await _emprendimiento(uow, contexto, publicacion_id, bloquear=True)
        if encontrado.estado != EstadoEmprendimiento.PUBLICADO:
            raise NoEncontrado("EMPRENDIMIENTO_NO_ENCONTRADO", "El emprendimiento no existe")
    creado = await uow.comercio.crear_reporte(
        NuevoReporte(
            conjunto_id=contexto.conjunto_id,
            tipo=tipo,
            publicacion_id=publicacion_id,
            usuario_id=contexto.usuario.id,
            motivo=motivo.strip(),
            creado_en=ahora,
        )
    )
    if not creado:
        raise Conflicto("REPORTE_DUPLICADO", "Ya reportaste esta publicación")
    abiertos = await uow.comercio.reportes_abiertos(contexto.conjunto_id, tipo, publicacion_id)
    if tipo == TipoPublicacion.EMPRENDIMIENTO and abiertos >= configuracion.reportes_para_pausar:
        await uow.comercio.cambiar_estado_emprendimiento(
            contexto.conjunto_id,
            publicacion_id,
            EstadoEmprendimiento.PAUSADO,
            None,
            "Pausado por reportes de la comunidad mientras la administración lo revisa",
            ahora,
        )
        await _auditar(
            uow,
            "EMPRENDIMIENTO_PAUSADO_POR_REPORTES",
            "emprendimiento",
            publicacion_id,
            contexto.usuario.id,
            contexto.conjunto_id,
            {"reportes": abiertos},
        )


async def reportes_emprendimientos(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, solo_abiertos: bool
) -> Sequence[Reporte]:
    await _exigir_emprendimientos(uow, contexto)
    _exigir_admin(contexto)
    estados = frozenset({EstadoReporte.ABIERTO}) if solo_abiertos else None
    return await uow.comercio.reportes(
        TipoPublicacion.EMPRENDIMIENTO, contexto.conjunto_id, estados
    )


async def atender_reporte_emprendimiento(
    uow: UnidadDeTrabajo,
    contexto: ContextoConjunto,
    reporte_id: UUID,
    estado: EstadoReporte,
    respuesta: str,
    ahora: datetime,
) -> Reporte:
    await _exigir_emprendimientos(uow, contexto)
    _exigir_admin(contexto)
    reporte = await uow.comercio.reporte(reporte_id, bloquear=True)
    if (
        reporte is None
        or reporte.tipo != TipoPublicacion.EMPRENDIMIENTO
        or reporte.conjunto_id != contexto.conjunto_id
    ):
        raise NoEncontrado("REPORTE_NO_ENCONTRADO", "El reporte no existe")
    return await _atender(uow, contexto.usuario.id, reporte, estado, respuesta, ahora)
