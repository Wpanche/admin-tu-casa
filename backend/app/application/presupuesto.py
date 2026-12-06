"""Presupuesto anual y ejecución presupuestal (Fase 13).

Borrador: los gastos son el presupuesto de cada categoría de egreso para el año (se editan en
la sección EGRESOS de la configuración) y los otros ingresos se registran aquí. De ahí sale la
cuota ordinaria mensual del conjunto y, por coeficiente, la de cada unidad.

Aprobación: la administración registra la fecha de la asamblea y su acta (PDF). Se guarda una
versión inmutable con las cifras de ese momento; una reforma es una versión nueva con su acta.
Aprobar no cambia la cuota que se factura: ese cambio pasa por la configuración de CARTERA (y
por el consejo, si el conjunto está en operación). La pantalla muestra la diferencia.

Ejecución: lo pagado por categoría en el año frente al presupuesto a la fecha y anual, lo
aprobado sin pagar y lo que está en votación. Se mide contra la última versión aprobada; sin
versión aprobada, los órganos de control la ven contra el borrador y los propietarios no la
ven. Pagar un egreso que deja su categoría por encima del presupuesto aprobado genera una
alerta de control.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from app.application import alertas
from app.application.archivos import PDF, guardar_archivo, url_de
from app.application.configuracion.coeficientes import suma_coeficientes
from app.application.notificaciones import ServicioNotificaciones
from app.core.errores import AccesoDenegado, Conflicto, DatosInvalidos, NoEncontrado
from app.domain.cartera import distribuir_mayor_residuo, valor_fondo
from app.domain.entidades import ContextoConjunto, EventoAuditoria
from app.domain.enums import Rol, TipoAlertaControl, TipoConcepto
from app.domain.presupuesto import (
    IngresoPresupuesto,
    LineaEjecucion,
    NuevoPresupuestoAprobado,
    PresupuestoAprobado,
    Proyecto,
    RubroGasto,
    ejecutar,
    mes_de_corte,
)
from app.domain.puertos import AlmacenArchivos, AvisoInmediato, UnidadDeTrabajo
from app.domain.transparencia import NuevaAlerta, ve_informes

ROLES_GESTION = (Rol.ADMIN, Rol.CONSEJO, Rol.AUDITOR, Rol.REVISOR_FISCAL)
_ANIO_MINIMO = 2000
_MAX_INGRESOS = 50
_MAX_NOMBRE = 100
_MAX_OBSERVACIONES = 2000
_MAX_VALOR = 10**13


@dataclass(frozen=True, slots=True)
class VistaPresupuesto:
    anio: int
    # Solo para la administración y los órganos de control.
    borrador: Proyecto | None
    versiones: Sequence[PresupuestoAprobado]
    # Cuota ordinaria mensual que se factura hoy (conceptos ordinarios por coeficiente).
    cuota_vigente: int | None

    @property
    def aprobado(self) -> PresupuestoAprobado | None:
        return self.versiones[0] if self.versiones else None

    @property
    def borrador_difiere(self) -> bool:
        """Si el borrador cambió desde la última versión aprobada (hay algo por aprobar)."""
        aprobado = self.aprobado
        return self.borrador is not None and (
            aprobado is None or aprobado.proyecto != self.borrador
        )


@dataclass(frozen=True, slots=True)
class CuotaUnidad:
    unidad_id: UUID
    unidad_etiqueta: str
    coeficiente: Decimal
    ordinaria: int
    fondo: int
    vigente: int

    @property
    def total(self) -> int:
        return self.ordinaria + self.fondo

    @property
    def diferencia(self) -> int:
        return self.total - self.vigente


@dataclass(frozen=True, slots=True)
class SimulacionCuotas:
    anio: int
    proyecto: Proyecto
    suma_coeficientes: Decimal
    cuotas: Sequence[CuotaUnidad]


@dataclass(frozen=True, slots=True)
class IngresoMes:
    mes: int
    presupuestado: int
    facturado: int
    recaudado: int


@dataclass(frozen=True, slots=True)
class EjecucionPresupuestal:
    anio: int
    # Versión aprobada contra la que se mide; None si es el borrador.
    version: int | None
    corte: int
    proyecto: Proyecto
    lineas: Sequence[LineaEjecucion]
    ingresos: Sequence[IngresoMes]


# -- utilidades ------------------------------------------------------------------------------


def _validar_anio(anio: int, hoy: date) -> None:
    if not _ANIO_MINIMO <= anio <= hoy.year + 1:
        raise DatosInvalidos(
            "ANIO_INVALIDO", f"El año debe estar entre {_ANIO_MINIMO} y {hoy.year + 1}"
        )


def _exigir_gestion(contexto: ContextoConjunto) -> None:
    if not contexto.tiene_rol(*ROLES_GESTION):
        raise AccesoDenegado("ROL_INSUFICIENTE", "No tienes permiso para ver el presupuesto")


def _exigir_admin(contexto: ContextoConjunto) -> None:
    if not contexto.tiene_rol(Rol.ADMIN):
        raise AccesoDenegado("ROL_INSUFICIENTE", "Solo la administración gestiona el presupuesto")


def _pesos(valor: int) -> str:
    return f"${valor:,.0f}".replace(",", ".")


async def borrador(uow: UnidadDeTrabajo, conjunto_id: UUID, anio: int) -> Proyecto:
    categorias = await uow.egresos.categorias(conjunto_id)
    gastos = tuple(
        RubroGasto(c.id, c.datos.nombre, c.datos.presupuestos[anio])
        for c in sorted(categorias, key=lambda c: c.datos.nombre.lower())
        if c.datos.activa and c.datos.presupuestos.get(anio, 0) > 0
    )
    cartera = await uow.configuracion_cartera.obtener(conjunto_id)
    return Proyecto(
        gastos=gastos,
        ingresos=tuple(await uow.presupuestos.ingresos(conjunto_id, anio)),
        porcentaje_fondo=cartera.porcentaje_fondo_imprevistos,
    )


async def _cuota_vigente(uow: UnidadDeTrabajo, conjunto_id: UUID) -> int:
    return sum(
        c.datos.valor_base or 0
        for c in await uow.configuracion_cartera.conceptos(conjunto_id, solo_activos=True)
        if c.datos.tipo == TipoConcepto.ORDINARIA and c.datos.calculo_por_coeficiente
    )


# -- consulta y borrador ---------------------------------------------------------------------


async def consultar(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, anio: int, hoy: date
) -> VistaPresupuesto:
    _validar_anio(anio, hoy)
    gestion = contexto.tiene_rol(*ROLES_GESTION)
    if not gestion and not ve_informes(contexto):
        raise AccesoDenegado("ROL_INSUFICIENTE", "El presupuesto es para los propietarios")
    return VistaPresupuesto(
        anio=anio,
        borrador=await borrador(uow, contexto.conjunto_id, anio) if gestion else None,
        versiones=await uow.presupuestos.versiones(contexto.conjunto_id, anio),
        cuota_vigente=await _cuota_vigente(uow, contexto.conjunto_id) if gestion else None,
    )


async def guardar_ingresos(
    uow: UnidadDeTrabajo,
    contexto: ContextoConjunto,
    anio: int,
    ingresos: Sequence[tuple[str, int]],
    hoy: date,
) -> VistaPresupuesto:
    _exigir_admin(contexto)
    _validar_anio(anio, hoy)
    if len(ingresos) > _MAX_INGRESOS:
        raise DatosInvalidos("DEMASIADOS_INGRESOS", f"Registra máximo {_MAX_INGRESOS} ingresos")
    limpios: list[IngresoPresupuesto] = []
    nombres: set[str] = set()
    for nombre, valor in ingresos:
        nombre_limpio = " ".join(nombre.split())
        if not nombre_limpio or len(nombre_limpio) > _MAX_NOMBRE:
            raise DatosInvalidos(
                "NOMBRE_INVALIDO", f"Cada ingreso necesita un nombre de hasta {_MAX_NOMBRE} letras"
            )
        if nombre_limpio.lower() in nombres:
            raise DatosInvalidos("INGRESO_REPETIDO", f"El ingreso «{nombre_limpio}» está repetido")
        if not 0 < valor <= _MAX_VALOR:
            raise DatosInvalidos(
                "VALOR_INVALIDO", f"El valor de «{nombre_limpio}» debe ser mayor a 0"
            )
        nombres.add(nombre_limpio.lower())
        limpios.append(IngresoPresupuesto(nombre_limpio, valor))
    await uow.presupuestos.reemplazar_ingresos(contexto.conjunto_id, anio, limpios)
    return await consultar(uow, contexto, anio, hoy)


# -- aprobación ------------------------------------------------------------------------------


async def aprobar(
    uow: UnidadDeTrabajo,
    almacen: AlmacenArchivos,
    notificaciones: ServicioNotificaciones,
    contexto: ContextoConjunto,
    anio: int,
    fecha_asamblea: date,
    observaciones: str | None,
    acta: tuple[str, bytes],
    max_bytes: int,
    hoy: date,
    ahora: datetime,
) -> VistaPresupuesto:
    """Registra la versión que aprobó la asamblea, con su acta."""
    _exigir_admin(contexto)
    _validar_anio(anio, hoy)
    if fecha_asamblea > hoy:
        raise DatosInvalidos("FECHA_ASAMBLEA_FUTURA", "La asamblea ya debe haberse celebrado")
    if fecha_asamblea.year not in (anio - 1, anio):
        raise DatosInvalidos(
            "FECHA_ASAMBLEA_INVALIDA",
            f"El presupuesto {anio} se aprueba en una asamblea de {anio - 1} o de {anio}",
        )
    nota = " ".join((observaciones or "").split()) or None
    if nota is not None and len(nota) > _MAX_OBSERVACIONES:
        raise DatosInvalidos(
            "OBSERVACIONES_LARGAS", f"Las observaciones admiten {_MAX_OBSERVACIONES} letras"
        )
    proyecto = await borrador(uow, contexto.conjunto_id, anio)
    if not proyecto.gastos:
        raise Conflicto(
            "PRESUPUESTO_SIN_GASTOS",
            f"Asigna el presupuesto {anio} a las categorías de egreso antes de aprobarlo",
        )
    if proyecto.total_ingresos >= proyecto.total_gastos:
        raise Conflicto(
            "INGRESOS_CUBREN_GASTOS",
            "Los otros ingresos cubren todos los gastos: revisa las cifras del presupuesto",
        )
    versiones = await uow.presupuestos.versiones(contexto.conjunto_id, anio)
    if versiones and versiones[0].proyecto == proyecto:
        raise Conflicto(
            "SIN_CAMBIOS",
            f"La versión {versiones[0].version} aprobada ya tiene estas cifras",
        )
    nombre, contenido = acta
    archivo = await guardar_archivo(
        uow,
        almacen,
        contexto.conjunto_id,
        contexto.usuario.id,
        "presupuestos",
        nombre,
        contenido,
        (PDF,),
        max_bytes,
    )
    aprobado = await uow.presupuestos.aprobar(
        NuevoPresupuestoAprobado(
            conjunto_id=contexto.conjunto_id,
            anio=anio,
            fecha_asamblea=fecha_asamblea,
            acta_archivo_id=archivo.id,
            proyecto=proyecto,
            observaciones=nota,
            aprobado_por_id=contexto.usuario.id,
            aprobado_en=ahora,
        )
    )
    await uow.auditoria.registrar(
        EventoAuditoria(
            accion="PRESUPUESTO_APROBADO",
            entidad="presupuesto",
            entidad_id=str(aprobado.id),
            usuario_id=contexto.usuario.id,
            conjunto_id=contexto.conjunto_id,
            datos={
                "anio": anio,
                "version": aprobado.version,
                "gastos": proyecto.total_gastos,
                "cuotaMensual": proyecto.cuota_mensual,
            },
        )
    )
    await notificaciones.notificar(
        uow,
        contexto.conjunto_id,
        await alertas.vigilantes(uow, contexto.conjunto_id, hoy),
        AvisoInmediato(
            tipo="PRESUPUESTO_APROBADO",
            titulo=f"Presupuesto {anio} registrado"
            + (f" (reforma, versión {aprobado.version})" if aprobado.version > 1 else ""),
            cuerpo=f"Gastos por {_pesos(proyecto.total_gastos)}; cuota ordinaria mensual de "
            f"{_pesos(proyecto.cuota_mensual)}. Asamblea del {fecha_asamblea:%d/%m/%Y}.",
            ruta=f"/presupuesto?anio={anio}",
            etiqueta=f"presupuesto-{anio}",
        ),
    )
    return await consultar(uow, contexto, anio, hoy)


async def url_acta(
    uow: UnidadDeTrabajo,
    almacen: AlmacenArchivos,
    contexto: ContextoConjunto,
    anio: int,
    version: int,
    hoy: date,
) -> str:
    vista = await consultar(uow, contexto, anio, hoy)
    for aprobado in vista.versiones:
        if aprobado.version == version:
            return await url_de(almacen, aprobado.acta)
    raise NoEncontrado("VERSION_NO_ENCONTRADA", "Esa versión del presupuesto no existe")


# -- cuotas por unidad -----------------------------------------------------------------------


async def simular_cuotas(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, anio: int, hoy: date
) -> SimulacionCuotas:
    """Cuota de cada unidad con el borrador, frente a la que se factura hoy."""
    _exigir_gestion(contexto)
    _validar_anio(anio, hoy)
    proyecto = await borrador(uow, contexto.conjunto_id, anio)
    unidades = [u for u in await uow.unidades.listar(contexto.conjunto_id) if u.activa]
    coeficientes = {u.id: u.coeficiente for u in unidades}
    vigente_total = await _cuota_vigente(uow, contexto.conjunto_id)
    ordinaria = distribuir_mayor_residuo(proyecto.cuota_mensual, coeficientes)
    fondo = distribuir_mayor_residuo(proyecto.fondo_mensual, coeficientes)
    vigente = _sumar(
        distribuir_mayor_residuo(vigente_total, coeficientes),
        distribuir_mayor_residuo(
            valor_fondo(vigente_total, proyecto.porcentaje_fondo), coeficientes
        ),
    )
    cuotas = [
        CuotaUnidad(
            unidad_id=u.id,
            unidad_etiqueta=f"{u.torre_bloque} {u.numero}".strip(),
            coeficiente=u.coeficiente,
            ordinaria=ordinaria.get(u.id, 0),
            fondo=fondo.get(u.id, 0),
            vigente=vigente.get(u.id, 0),
        )
        for u in unidades
    ]
    return SimulacionCuotas(
        anio=anio,
        proyecto=proyecto,
        suma_coeficientes=suma_coeficientes(unidades),
        cuotas=cuotas,
    )


def _sumar(a: Mapping[UUID, int], b: Mapping[UUID, int]) -> dict[UUID, int]:
    return {k: a.get(k, 0) + b.get(k, 0) for k in a.keys() | b.keys()}


# -- ejecución -------------------------------------------------------------------------------


async def ejecucion(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, anio: int, hoy: date
) -> EjecucionPresupuestal:
    vista = await consultar(uow, contexto, anio, hoy)
    aprobado = vista.aprobado
    if aprobado is not None:
        proyecto, version, cuota = aprobado.proyecto, aprobado.version, aprobado.cuota_mensual
    elif vista.borrador is not None:
        proyecto, version, cuota = vista.borrador, None, vista.borrador.cuota_mensual
    else:
        raise NoEncontrado(
            "PRESUPUESTO_NO_APROBADO", f"La asamblea aún no ha aprobado el presupuesto {anio}"
        )
    corte = mes_de_corte(anio, hoy)
    hasta = min(hoy, date(anio, 12, 31))
    movimientos = await uow.presupuestos.movimientos(contexto.conjunto_id, anio, hasta, hoy.year)
    presupuestado = cuota + valor_fondo(cuota, proyecto.porcentaje_fondo)
    ingresos = []
    for mes in range(1, corte + 1):
        recaudo = await uow.cuentas_cobro.recaudo_periodo(contexto.conjunto_id, f"{anio}-{mes:02d}")
        ingresos.append(IngresoMes(mes, presupuestado, recaudo.facturado, recaudo.recaudado))
    return EjecucionPresupuestal(
        anio=anio,
        version=version,
        corte=corte,
        proyecto=proyecto,
        lineas=ejecutar(proyecto.gastos, movimientos, corte),
        ingresos=ingresos,
    )


async def alertar_si_excede(
    uow: UnidadDeTrabajo,
    notificaciones: ServicioNotificaciones,
    conjunto_id: UUID,
    egreso_id: UUID,
    categoria_id: UUID,
    fecha_pago: date,
    ahora: datetime,
) -> None:
    """Tras pagar un egreso: alerta si lo pagado en su categoría supera el presupuesto
    aprobado del año. Sin presupuesto aprobado no hay contra qué medir."""
    anio = fecha_pago.year
    versiones = await uow.presupuestos.versiones(conjunto_id, anio)
    if not versiones:
        return
    rubro = next((g for g in versiones[0].proyecto.gastos if g.categoria_id == categoria_id), None)
    # Con la categoría bloqueada, un segundo pago simultáneo espera y ve este ya sumado.
    await uow.presupuestos.bloquear_categoria(conjunto_id, categoria_id)
    movimientos = await uow.presupuestos.movimientos(
        conjunto_id, anio, date(anio, 12, 31), fecha_pago.year
    )
    datos = movimientos.get(categoria_id)
    pagado = sum(datos.pagado_por_mes.values()) if datos else 0
    limite = rubro.valor if rubro else 0
    if pagado <= limite:
        return
    nombre = rubro.nombre if rubro else (datos.nombre if datos else "")
    detalle = (
        f"supera su presupuesto de {_pesos(limite)}" if rubro else "no tiene presupuesto aprobado"
    )
    await alertas.emitir(
        uow,
        notificaciones,
        NuevaAlerta(
            conjunto_id=conjunto_id,
            tipo=TipoAlertaControl.PRESUPUESTO_EXCEDIDO,
            entidad_id=egreso_id,
            descripcion=(f"Lo pagado en {nombre} durante {anio} ({_pesos(pagado)}) {detalle}."),
            valor=pagado - limite,
            fecha=fecha_pago,
            creada_en=ahora,
        ),
    )
