"""Cartera: facturación mensual, intereses de mora, imputación de pagos, saldo a favor,
fondo de imprevistos, tasas de referencia e indicadores (README, secciones 6.1 a 6.4)."""

import logging
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal
from uuid import UUID

from app.application.avisos import Avisos
from app.application.configuracion.coeficientes import CIEN, suma_coeficientes
from app.core.errores import AccesoDenegado, Conflicto, DatosInvalidos, NoEncontrado
from app.domain.cartera import (
    TRAMOS_EDAD,
    AbonoCapital,
    AplicacionPago,
    CertificadoCartera,
    CuentaCobro,
    InteresMes,
    ItemCuenta,
    LineaFacturable,
    MovimientoFondo,
    NuevaCuentaCobro,
    NuevaTasaReferencia,
    NuevoMovimientoFondo,
    PagoCuota,
    SaldoCuenta,
    TasaReferencia,
    base_interes,
    dias_del_mes,
    estado_cartera,
    estado_de_cuenta,
    fecha_en_periodo,
    fin_de_mes,
    imputar,
    inicio_periodo,
    interes_del_mes,
    lineas_por_concepto,
    mes_siguiente,
    periodo_de,
    tasa_aplicable,
    tope_mensual_ph,
    tramo_de,
)
from app.domain.entidades import ContextoConjunto, EventoAuditoria, Unidad
from app.domain.enums import (
    GRUPO_SUPER_ADMIN,
    CategoriaDocumento,
    EstadoPagoCuota,
    EtapaConjunto,
    Rol,
    TipoDocumentoGenerado,
    TipoMovimientoFondo,
    TipoResidente,
)
from app.domain.puertos import (
    EventoTiempoReal,
    FiltroCuentas,
    FiltroPagos,
    FuenteTasaReferencia,
    MorosoUnidad,
    ProveedorIdentidad,
    Reloj,
    UnidadDeTrabajo,
)

_log = logging.getLogger("tucasa.cartera")

EVENTO_CARTERA = "CARTERA"
ROLES_LECTURA = (Rol.ADMIN, Rol.CONSEJO, Rol.AUDITOR, Rol.REVISOR_FISCAL)
# Movimientos manuales del fondo: la misma antigüedad máxima que un pago registrado a mano
# (``pagos_cuota``).
DIAS_ATRAS_MAXIMO_FONDO = 365


# -- permisos ---------------------------------------------------------------------------------


def exigir_admin(contexto: ContextoConjunto) -> None:
    if not contexto.tiene_rol(Rol.ADMIN):
        raise AccesoDenegado("ROL_INSUFICIENTE", "No tienes permiso para esta acción")


def exigir_lectura(contexto: ContextoConjunto) -> None:
    if not contexto.tiene_rol(*ROLES_LECTURA):
        raise AccesoDenegado("ROL_INSUFICIENTE", "No tienes permiso para esta acción")


def unidades_con_finanzas(contexto: ContextoConjunto) -> frozenset[UUID]:
    """Unidades cuya cartera puede ver el usuario como residente: propietarios y arrendatarios
    (solidarios en el pago, Art. 29) y familiares a quienes el titular se lo permite."""
    return frozenset(
        m.unidad_id
        for m in contexto.membresias
        if m.rol == Rol.RESIDENT
        and m.unidad_id is not None
        and (m.tipo_residente != TipoResidente.FAMILIAR or m.ve_finanzas)
    )


def exigir_acceso_cartera(contexto: ContextoConjunto) -> None:
    """Las consultas de cartera son para la administración, los órganos de control y los
    residentes. Otro rol (el guarda) recibe 403 en vez de una lista vacía: así tampoco queda un
    acceso sensible registrado que no corresponde."""
    if not contexto.tiene_rol(*ROLES_LECTURA, Rol.RESIDENT):
        raise AccesoDenegado("ROL_INSUFICIENTE", "No tienes permiso para esta acción")


def exigir_finanzas_de(contexto: ContextoConjunto, unidad_id: UUID) -> None:
    if contexto.tiene_rol(*ROLES_LECTURA):
        return
    if unidad_id not in unidades_con_finanzas(contexto):
        raise NoEncontrado("UNIDAD_NO_ENCONTRADA", "La unidad no existe")


async def publicar_cambio(uow: UnidadDeTrabajo, conjunto_id: UUID, unidad_ids: set[UUID]) -> None:
    """Avisa a las pantallas de cartera (administración, consejo y residentes de la unidad)."""
    await uow.eventos.publicar(
        EventoTiempoReal(
            conjunto_id=conjunto_id,
            tipo=EVENTO_CARTERA,
            roles=frozenset(ROLES_LECTURA),
            unidad_ids=frozenset(unidad_ids),
        )
    )


# -- tasas ------------------------------------------------------------------------------------


async def registrar_tasa_referencia(
    uow: UnidadDeTrabajo,
    avisos: Avisos,
    nueva: NuevaTasaReferencia,
) -> TasaReferencia:
    """Registra la tasa certificada del periodo y avisa a los conjuntos cuya tasa de mora
    queda por encima del nuevo tope (se liquidará con el tope)."""
    if nueva.vigente_hasta < nueva.vigente_desde:
        raise DatosInvalidos("VIGENCIA_INVALIDA", "La vigencia termina antes de empezar")
    if nueva.tasa_usura_ea < nueva.interes_bancario_corriente_ea:
        raise DatosInvalidos(
            "TASAS_INCOHERENTES", "La tasa de usura no puede ser menor que el bancario corriente"
        )
    if await uow.tasas_referencia.traslapa(nueva.vigente_desde, nueva.vigente_hasta):
        raise Conflicto("VIGENCIA_TRASLAPADA", "Ya hay una tasa registrada para esas fechas")
    tope = tope_mensual_ph(nueva.interes_bancario_corriente_ea, nueva.tasa_usura_ea)
    tasa = await uow.tasas_referencia.crear(nueva, tope)
    await uow.auditoria.registrar(
        EventoAuditoria(
            accion="REGISTRAR_TASA_REFERENCIA",
            entidad="tasa_referencia",
            entidad_id=str(tasa.id),
            usuario_id=nueva.registrada_por_id,
            datos={
                "vigenteDesde": tasa.vigente_desde.isoformat(),
                "interesBancarioCorrienteEa": str(tasa.interes_bancario_corriente_ea),
                "tasaUsuraEa": str(tasa.tasa_usura_ea),
                "topeMensualPh": str(tope),
                "fuente": tasa.fuente,
            },
        )
    )
    for conjunto in await uow.conjuntos.activos():
        vigente = await uow.configuracion_cartera.tasa_mora_en(conjunto.id, tasa.vigente_desde)
        if vigente is not None and vigente.tasa_mensual > tope:
            await avisos.tasa_mora_sobre_tope(uow, conjunto, vigente.tasa_mensual, tasa)
    return tasa


async def cargar_tasa_referencia(
    uow: UnidadDeTrabajo,
    fuente: FuenteTasaReferencia | None,
    identidad: ProveedorIdentidad,
    avisos: Avisos,
    hoy: date,
) -> int:
    """Tarea diaria: si no hay tasa de referencia para hoy, la lee de la fuente oficial; si no
    lo logra, avisa a los SUPER_ADMIN (una vez al día) para que la registren a mano."""
    if await uow.tasas_referencia.vigente_en(hoy) is not None:
        return 0
    certificada = None
    if fuente is not None:
        try:
            certificada = await fuente.certificada_para(hoy)
        except Exception:
            _log.exception("No se pudo consultar la fuente de la tasa de referencia")
    if certificada is not None and certificada.vigente_desde <= hoy <= certificada.vigente_hasta:
        try:
            await registrar_tasa_referencia(
                uow,
                avisos,
                NuevaTasaReferencia(
                    vigente_desde=certificada.vigente_desde,
                    vigente_hasta=certificada.vigente_hasta,
                    interes_bancario_corriente_ea=certificada.interes_bancario_corriente_ea,
                    tasa_usura_ea=certificada.tasa_usura_ea,
                    fuente=certificada.fuente,
                    registrada_por_id=None,
                ),
            )
            return 1
        except (Conflicto, DatosInvalidos) as error:
            # Datos inconsistentes de la fuente: se avisa para que la registren a mano.
            _log.warning("Tasa de referencia de la fuente rechazada: %s", error.mensaje)
    await avisos.falta_tasa_referencia(
        uow, await identidad.correos_del_grupo(GRUPO_SUPER_ADMIN), hoy
    )
    return 0


# -- facturación ------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ResumenFacturacion:
    periodo: str
    creadas: int
    existentes: int
    total_facturado: int
    suma_coeficientes: str


async def _validar_coeficientes(
    uow: UnidadDeTrabajo,
    conjunto_id: UUID,
    unidades: Sequence[Unidad],
    periodo: str,
    usuario_id: UUID | None,
    forzar: bool,
) -> Decimal:
    """La suma de coeficientes de las unidades activas debe ser 100; forzarla queda auditado."""
    suma = suma_coeficientes(unidades)
    if suma == CIEN:
        return suma
    if not forzar:
        raise Conflicto(
            "COEFICIENTES_DESCUADRADOS",
            f"La suma de coeficientes es {suma} y debe ser 100.0000; corrígela o fuerza la "
            "facturación (queda registrado en la auditoría)",
        )
    await uow.auditoria.registrar(
        EventoAuditoria(
            accion="FORZAR_FACTURACION",
            entidad="conjunto",
            entidad_id=str(conjunto_id),
            usuario_id=usuario_id,
            conjunto_id=conjunto_id,
            datos={"periodo": periodo, "sumaCoeficientes": str(suma)},
        )
    )
    return suma


async def _cargos_por_unidad(
    uow: UnidadDeTrabajo, conjunto_id: UUID
) -> dict[UUID, list[LineaFacturable]]:
    cargos: dict[UUID, list[LineaFacturable]] = {}
    for cargo in await uow.cuentas_cobro.cargos_parqueadero_pendientes(conjunto_id):
        cargos.setdefault(cargo.unidad_id, []).append(
            LineaFacturable(None, cargo.cobro_id, cargo.descripcion, cargo.valor)
        )
    for multa in await uow.convivencia.multas_pendientes(conjunto_id):
        cargos.setdefault(multa.unidad_id, []).append(
            LineaFacturable(None, None, multa.descripcion, multa.valor, multa.proceso_id)
        )
    return cargos


async def _registrar_cuenta(
    uow: UnidadDeTrabajo,
    nueva: NuevaCuentaCobro,
    fondo_id: UUID | None,
    hoy: date,
) -> CuentaCobro | None:
    """Crea la cuenta, marca los cargos incluidos, registra el aporte al fondo, aplica el
    saldo a favor y encola el PDF con su envío por correo."""
    cuenta = await uow.cuentas_cobro.crear(nueva)
    if cuenta is None:
        return None
    for linea in nueva.lineas:
        if linea.cobro_parqueadero_id is not None:
            await uow.cuentas_cobro.incluir_cargo(linea.cobro_parqueadero_id, cuenta.id)
        if linea.proceso_sancion_id is not None:
            await uow.convivencia.incluir_multa(
                nueva.conjunto_id, linea.proceso_sancion_id, cuenta.id
            )
    aporte = sum(r.valor for r in nueva.lineas if fondo_id and r.concepto_id == fondo_id)
    if aporte > 0:
        await uow.fondo.crear(
            NuevoMovimientoFondo(
                conjunto_id=nueva.conjunto_id,
                tipo=TipoMovimientoFondo.APORTE,
                valor=aporte,
                fecha=nueva.fecha_emision,
                descripcion=(
                    f"Aporte de la cuenta {cuenta.anio}-{cuenta.numero:05d} ({nueva.periodo})"
                ),
                cuenta_cobro_id=cuenta.id,
                soporte_archivo_id=None,
                acta_documento_id=None,
                registrado_por_id=nueva.generada_por_id,
                registrado_en=nueva.creada_en,
            )
        )
    await aplicar_saldo_a_favor(uow, nueva.conjunto_id, nueva.unidad_id, hoy, nueva.creada_en)
    await uow.documentos_generados.encolar_trabajo(
        nueva.conjunto_id, TipoDocumentoGenerado.CUENTA_COBRO, cuenta.id, True, nueva.creada_en
    )
    await recalcular_estado_cartera(uow, nueva.conjunto_id, nueva.unidad_id, hoy)
    return cuenta


def exigir_periodo_facturable(periodo: str, hoy: date) -> None:
    """Solo se factura el mes en curso o el inmediatamente anterior (por si la cuenta del mes no
    se emitió a tiempo). Facturar un periodo más antiguo crea cuentas, aportes al fondo y correos
    a todos los residentes que no se pueden deshacer."""
    mes_actual = hoy.replace(day=1)
    mes_anterior = (mes_actual - timedelta(days=1)).replace(day=1)
    if inicio_periodo(periodo) > mes_actual:
        raise DatosInvalidos("PERIODO_FUTURO", "No se puede facturar un periodo futuro")
    if inicio_periodo(periodo) < mes_anterior:
        raise DatosInvalidos(
            "PERIODO_NO_PERMITIDO",
            f"Solo se puede facturar el mes actual ({periodo_de(mes_actual)}) o el anterior "
            f"({periodo_de(mes_anterior)})",
        )


@dataclass(frozen=True, slots=True)
class VistaPreviaFacturacion:
    periodo: str
    unidades_por_facturar: int
    existentes: int


async def vista_previa_facturacion(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, periodo: str, hoy: date
) -> VistaPreviaFacturacion:
    """Cuántas unidades recibirían cuenta de cobro (y correo) si se factura el periodo: la
    administración lo confirma antes de facturar."""
    exigir_admin(contexto)
    exigir_periodo_facturable(periodo, hoy)
    conjunto_id = contexto.conjunto_id
    activas = {u.id for u in await uow.unidades.listar(conjunto_id) if u.activa}
    existentes = set(await uow.cuentas_cobro.periodos_existentes(conjunto_id, periodo))
    return VistaPreviaFacturacion(
        periodo=periodo,
        unidades_por_facturar=len(activas - existentes),
        existentes=len(existentes & activas),
    )


async def generar_facturacion(
    uow: UnidadDeTrabajo,
    reloj: Reloj,
    hoy: date,
    conjunto_id: UUID,
    periodo: str,
    usuario_id: UUID | None,
    forzar: bool = False,
) -> ResumenFacturacion:
    """Crea una cuenta de cobro por unidad activa con un ítem por concepto activo, más los
    cargos de parqueadero pendientes. Es idempotente: las unidades que ya tienen la cuenta del
    periodo se omiten (restricción única ``(unidad_id, periodo)``)."""
    conjunto = await uow.conjuntos.bloquear(conjunto_id)
    if conjunto is None:
        raise NoEncontrado("CONJUNTO_NO_ENCONTRADO", "El conjunto no existe")
    if conjunto.etapa != EtapaConjunto.EN_OPERACION:
        raise Conflicto(
            "CONJUNTO_EN_CONFIGURACION",
            "La facturación empieza cuando el conjunto entra en operación",
        )
    exigir_periodo_facturable(periodo, hoy)
    configuracion = await uow.configuracion_cartera.obtener(conjunto_id)
    unidades = [u for u in await uow.unidades.listar(conjunto_id) if u.activa]
    if not unidades:
        raise Conflicto("SIN_UNIDADES", "El conjunto no tiene unidades activas")
    suma = await _validar_coeficientes(uow, conjunto_id, unidades, periodo, usuario_id, forzar)
    conceptos = await uow.configuracion_cartera.conceptos(conjunto_id, solo_activos=True)
    lineas = lineas_por_concepto(
        conceptos,
        {u.id: u.coeficiente for u in unidades},
        configuracion.porcentaje_fondo_imprevistos,
    )
    fondo_id = next((c.id for c in conceptos if c.es_fondo), None)
    cargos = await _cargos_por_unidad(uow, conjunto_id)
    existentes = await uow.cuentas_cobro.periodos_existentes(conjunto_id, periodo)
    # Se emite hoy; vence el día límite del periodo (o hoy, si ese día ya pasó).
    vencimiento = max(fecha_en_periodo(periodo, configuracion.dia_limite_pago), hoy)
    ahora = reloj.ahora()
    creadas: list[CuentaCobro] = []
    for unidad in unidades:
        renglones = tuple(lineas.get(unidad.id, [])) + tuple(cargos.get(unidad.id, []))
        if unidad.id in existentes or not renglones:
            continue
        cuenta = await _registrar_cuenta(
            uow,
            NuevaCuentaCobro(
                conjunto_id=conjunto_id,
                unidad_id=unidad.id,
                periodo=periodo,
                fecha_emision=hoy,
                fecha_vencimiento=vencimiento,
                lineas=renglones,
                generada_por_id=usuario_id,
                creada_en=ahora,
            ),
            fondo_id,
            hoy,
        )
        if cuenta is not None:
            creadas.append(cuenta)
    total = sum(c.valor_capital for c in creadas)
    await uow.auditoria.registrar(
        EventoAuditoria(
            accion="GENERAR_FACTURACION",
            entidad="conjunto",
            entidad_id=str(conjunto_id),
            usuario_id=usuario_id,
            conjunto_id=conjunto_id,
            datos={"periodo": periodo, "cuentas": len(creadas), "total": total},
        )
    )
    if creadas:
        await publicar_cambio(uow, conjunto_id, {c.unidad_id for c in creadas})
    return ResumenFacturacion(
        periodo=periodo,
        creadas=len(creadas),
        existentes=len(existentes),
        total_facturado=total,
        suma_coeficientes=str(suma),
    )


async def refacturar_cuenta(
    uow: UnidadDeTrabajo,
    reloj: Reloj,
    hoy: date,
    contexto: ContextoConjunto,
    cuenta_id: UUID,
) -> CuentaCobro:
    """Vuelve a facturar la unidad y el periodo de una cuenta anulada: una cuenta nueva, con
    número nuevo (el de la anulada no se reutiliza), como si se hubiera facturado bien desde el
    principio. Copia los conceptos y valores de la cuenta anulada (que ya reflejan la cuota y el
    coeficiente de la unidad en ese periodo, aunque hoy hayan cambiado) y suma los cargos
    pendientes de la unidad (las multas y el parqueadero que liberó la anulación). Un concepto
    que hoy está inactivo se copia igual: era parte del cobro del periodo. Solo para el mes en
    curso o el anterior, como la facturación del conjunto."""
    exigir_admin(contexto)
    conjunto_id = contexto.conjunto_id
    conjunto = await uow.conjuntos.bloquear(conjunto_id)
    if conjunto is None:
        raise NoEncontrado("CONJUNTO_NO_ENCONTRADO", "El conjunto no existe")
    if conjunto.etapa != EtapaConjunto.EN_OPERACION:
        raise Conflicto(
            "CONJUNTO_EN_CONFIGURACION",
            "La facturación empieza cuando el conjunto entra en operación",
        )
    anulada = await uow.cuentas_cobro.por_id(conjunto_id, cuenta_id)
    if anulada is None:
        raise NoEncontrado("CUENTA_NO_ENCONTRADA", "La cuenta de cobro no existe")
    if not anulada.anulada:
        raise Conflicto("CUENTA_NO_ANULADA", "Solo se vuelve a facturar una cuenta anulada")
    exigir_periodo_facturable(anulada.periodo, hoy)
    vigente = await uow.cuentas_cobro.vigente_del_periodo(
        conjunto_id, anulada.unidad_id, anulada.periodo
    )
    if vigente is not None:
        raise Conflicto(
            "CUENTA_YA_REFACTURADA",
            f"La unidad ya tiene la cuenta {vigente.anio}-{vigente.numero:06d} del periodo "
            f"{anulada.periodo}",
        )
    unidad = await uow.unidades.por_id(conjunto_id, anulada.unidad_id)
    if unidad is None or not unidad.activa:
        raise Conflicto("UNIDAD_INACTIVA", "La unidad no está activa: no se le puede facturar")
    configuracion = await uow.configuracion_cartera.obtener(conjunto_id)
    conceptos = {c.id: c for c in await uow.configuracion_cartera.conceptos(conjunto_id)}
    # Solo los renglones de conceptos: las multas y el parqueadero de la anulada quedaron
    # liberados y vuelven a entrar como cargos pendientes (con su valor vigente).
    originales = tuple(
        LineaFacturable(i.concepto_cobro_id, None, i.descripcion, i.valor)
        for i in await uow.cuentas_cobro.items(anulada.id)
        if i.concepto_cobro_id is not None
    )
    inactivos = sorted(
        {
            linea.descripcion
            for linea in originales
            if linea.concepto_id not in conceptos or not conceptos[linea.concepto_id].datos.activo
        }
    )
    cargos = await _cargos_por_unidad(uow, conjunto_id)
    renglones = originales + tuple(cargos.get(anulada.unidad_id, []))
    if not renglones:
        raise Conflicto(
            "SIN_CONCEPTOS", "La cuenta anulada no tiene conceptos ni cargos que volver a facturar"
        )
    fondo_id = next((c.id for c in conceptos.values() if c.es_fondo), None)
    ahora = reloj.ahora()
    cuenta = await _registrar_cuenta(
        uow,
        NuevaCuentaCobro(
            conjunto_id=conjunto_id,
            unidad_id=anulada.unidad_id,
            periodo=anulada.periodo,
            fecha_emision=hoy,
            fecha_vencimiento=max(
                fecha_en_periodo(anulada.periodo, configuracion.dia_limite_pago), hoy
            ),
            lineas=renglones,
            generada_por_id=contexto.usuario.id,
            creada_en=ahora,
            refactura_de_id=anulada.id,
        ),
        fondo_id,
        hoy,
    )
    if cuenta is None:
        raise Conflicto("CUENTA_YA_REFACTURADA", "La unidad ya tiene la cuenta del periodo")
    await uow.auditoria.registrar(
        EventoAuditoria(
            accion="REFACTURAR_CUENTA_COBRO",
            entidad="cuenta_cobro",
            entidad_id=str(cuenta.id),
            usuario_id=contexto.usuario.id,
            conjunto_id=conjunto_id,
            datos={
                "cuentaAnuladaId": str(anulada.id),
                "cuentaAnulada": f"{anulada.anio}-{anulada.numero:06d}",
                "cuenta": f"{cuenta.anio}-{cuenta.numero:06d}",
                "unidadId": str(cuenta.unidad_id),
                "periodo": cuenta.periodo,
                "valorCapital": cuenta.valor_capital,
                "valoresDe": "CUENTA_ANULADA",
                "conceptosInactivosCopiados": inactivos,
            },
        )
    )
    await publicar_cambio(uow, conjunto_id, {cuenta.unidad_id})
    return await uow.cuentas_cobro.por_id(conjunto_id, cuenta.id) or cuenta


async def facturacion_automatica(uow: UnidadDeTrabajo, reloj: Reloj, hoy: date) -> int:
    """Tarea programada: factura el mes en los conjuntos que lo tienen activado, a partir del
    día de emisión. Si los coeficientes no suman 100 no fuerza nada: el admin lo resuelve."""
    creadas = 0
    periodo = periodo_de(hoy)
    for conjunto in await uow.conjuntos.activos():
        if not conjunto.activo or conjunto.etapa != EtapaConjunto.EN_OPERACION:
            continue
        configuracion = await uow.configuracion_cartera.obtener(conjunto.id)
        if not configuracion.facturacion_automatica or hoy.day < configuracion.dia_emision:
            continue
        try:
            resumen = await generar_facturacion(uow, reloj, hoy, conjunto.id, periodo, None)
        except (Conflicto, DatosInvalidos) as error:
            _log.warning("Facturación automática omitida en %s: %s", conjunto.id, error.mensaje)
            continue
        creadas += resumen.creadas
    return creadas


# -- intereses de mora ------------------------------------------------------------------------


class _Tasas:
    """Tasas del conjunto y de referencia por mes, consultadas una sola vez por mes."""

    def __init__(self, uow: UnidadDeTrabajo, conjunto_id: UUID) -> None:
        self._uow = uow
        self._conjunto_id = conjunto_id
        self._cache: dict[date, tuple[Decimal | None, TasaReferencia | None]] = {}

    async def del_mes(self, inicio: date) -> tuple[Decimal | None, TasaReferencia | None]:
        if inicio not in self._cache:
            mora = await self._uow.configuracion_cartera.tasa_mora_en(self._conjunto_id, inicio)
            referencia = await self._uow.tasas_referencia.vigente_en(inicio)
            self._cache[inicio] = (mora.tasa_mensual if mora else None, referencia)
        return self._cache[inicio]


async def _intereses_calculados(
    uow: UnidadDeTrabajo,
    cuenta: CuentaCobro,
    hasta: date,
    tasas: _Tasas,
    abonos_extra: Sequence[AbonoCapital] = (),
    reabrir_desde: date | None = None,
) -> list[InteresMes]:
    """Intereses de los meses abiertos de la cuenta hasta ``hasta`` (sin guardarlos). Los meses
    cerrados se reutilizan, salvo los que van desde el mes de ``reabrir_desde``."""
    reabierto = reabrir_desde.replace(day=1) if reabrir_desde else None
    guardados = {i.periodo: i for i in await uow.cuentas_cobro.intereses(cuenta.id)}
    abonos = [AbonoCapital(f, m) for f, m in await uow.cuentas_cobro.abonos_capital(cuenta.id)]
    abonos.extend(abonos_extra)
    resultado: list[InteresMes] = []
    mes = (cuenta.fecha_vencimiento + timedelta(days=1)).replace(day=1)
    while mes <= hasta:
        periodo = periodo_de(mes)
        guardado = guardados.get(periodo)
        if guardado is not None and guardado.cerrado and (reabierto is None or mes < reabierto):
            resultado.append(guardado)
        else:
            base = base_interes(
                cuenta.valor_capital,
                cuenta.fecha_vencimiento,
                abonos,
                mes,
                min(fin_de_mes(mes), hasta),
            )
            tasa_conjunto, referencia = await tasas.del_mes(mes)
            tope = referencia.tope_mensual_ph if referencia else None
            aplicada = tasa_aplicable(tasa_conjunto, tope)
            resultado.append(
                InteresMes(
                    cuenta_cobro_id=cuenta.id,
                    periodo=periodo,
                    dias_mora=base.dias_mora,
                    capital_dias=base.capital_dias,
                    tasa_conjunto=tasa_conjunto,
                    tasa_referencia_id=referencia.id if referencia else None,
                    tope_mensual=tope,
                    tasa_aplicada=aplicada,
                    valor=interes_del_mes(base, aplicada, dias_del_mes(mes)),
                    cerrado=fin_de_mes(mes) < hasta,
                )
            )
        mes = mes_siguiente(mes)
    return resultado


async def recalcular_intereses(
    uow: UnidadDeTrabajo,
    cuenta: CuentaCobro,
    hasta: date,
    hoy: date,
    ahora: datetime,
    tasas: _Tasas | None = None,
    reabrir_desde: date | None = None,
) -> CuentaCobro:
    """Liquida los intereses de la cuenta hasta ``hasta``. Nunca deja el interés causado por
    debajo de lo ya pagado: si un recálculo lo bajara, se conserva el anterior.

    ``reabrir_desde`` es la fecha de un pago que se imputa: los meses desde esa fecha se
    recalculan aunque estén cerrados, porque el pago cambia su capital en mora."""
    if hasta <= cuenta.fecha_vencimiento:
        if reabrir_desde is None or cuenta.valor_interes_mora == 0:
            return cuenta
        # Pagó a tiempo: lo causado hasta el día anterior al pago es cero.
        meses: list[InteresMes] = []
    else:
        meses = await _intereses_calculados(
            uow,
            cuenta,
            hasta,
            tasas or _Tasas(uow, cuenta.conjunto_id),
            reabrir_desde=reabrir_desde,
        )
    total = sum(m.valor for m in meses)
    if total < cuenta.interes_pagado:
        return cuenta
    reabrir = reabrir_desde is not None
    for mes in meses:
        if mes.valor > 0 or mes.dias_mora > 0 or reabrir:
            await uow.cuentas_cobro.guardar_interes(mes, ahora, reabrir)
    saldo = cuenta.valor_capital - cuenta.capital_pagado + total - cuenta.interes_pagado
    estado = estado_de_cuenta(
        saldo, cuenta.capital_pagado + cuenta.interes_pagado, cuenta.fecha_vencimiento, hoy
    )
    await uow.cuentas_cobro.actualizar_saldos(
        cuenta.conjunto_id, cuenta.id, total, cuenta.capital_pagado, cuenta.interes_pagado, estado
    )
    actualizada = await uow.cuentas_cobro.por_id(cuenta.conjunto_id, cuenta.id)
    return actualizada or cuenta


async def intereses_por_mes(uow: UnidadDeTrabajo, cuenta_id: UUID) -> dict[str, int]:
    """Interés liquidado de cada mes de la cuenta, para comparar antes y después de reabrir."""
    return {i.periodo: i.valor for i in await uow.cuentas_cobro.intereses(cuenta_id)}


async def registrar_ajustes_interes(
    uow: UnidadDeTrabajo,
    cuenta_id: UUID,
    antes: dict[str, int],
    hoy: date,
    ahora: datetime,
    pago_id: UUID | None,
) -> None:
    """Registra como ajuste reconocido ``hoy`` la diferencia del interés de cada mes anterior
    al actual que cambió desde ``antes`` (un recálculo con ``reabrir_desde``). La contabilidad
    arma el interés de ese mes sin los ajustes posteriores y los suma en el mes de ``hoy``: el
    libro de un mes cerrado (quizá ya exportado) no cambia, y la cuenta queda con el interés
    corregido."""
    despues = await intereses_por_mes(uow, cuenta_id)
    actual = periodo_de(hoy)
    for periodo in sorted(set(antes) | set(despues)):
        diferencia = despues.get(periodo, 0) - antes.get(periodo, 0)
        if periodo < actual and diferencia:
            await uow.cuentas_cobro.registrar_ajuste_interes(
                cuenta_id, periodo, hoy, diferencia, pago_id, ahora
            )


async def liquidar_intereses(
    uow: UnidadDeTrabajo, reloj: Reloj, hoy: date, forzar: bool = False
) -> int:
    """Tarea diaria: liquida los intereses de mora y actualiza estados de cuentas y unidades.
    Corre una vez al día por conjunto; ``forzar`` la repite (comando de operación)."""
    ahora = reloj.ahora()
    cuentas_actualizadas = 0
    for conjunto in await uow.conjuntos.activos():
        configuracion = await uow.configuracion_cartera.obtener(conjunto.id)
        if (
            not forzar
            and configuracion.intereses_liquidados_hasta is not None
            and (configuracion.intereses_liquidados_hasta >= hoy)
        ):
            continue
        tasas = _Tasas(uow, conjunto.id)
        unidades: set[UUID] = set()
        for leida in await uow.cuentas_cobro.vencidas_con_saldo(conjunto.id, hoy):
            # Se bloquea y relee: un pago aprobado entretanto no se pierde.
            cuenta = await uow.cuentas_cobro.por_id(conjunto.id, leida.id, bloquear=True)
            if cuenta is None:
                continue
            await recalcular_intereses(uow, cuenta, hoy, hoy, ahora, tasas)
            unidades.add(cuenta.unidad_id)
            cuentas_actualizadas += 1
        for leida in await uow.cuentas_cobro.por_vencer_estado(conjunto.id, hoy):
            cuenta = await uow.cuentas_cobro.por_id(conjunto.id, leida.id, bloquear=True)
            if cuenta is None:
                continue
            estado = estado_de_cuenta(
                cuenta.saldo_pendiente,
                cuenta.capital_pagado + cuenta.interes_pagado,
                cuenta.fecha_vencimiento,
                hoy,
            )
            await uow.cuentas_cobro.actualizar_saldos(
                conjunto.id,
                cuenta.id,
                cuenta.valor_interes_mora,
                cuenta.capital_pagado,
                cuenta.interes_pagado,
                estado,
            )
            unidades.add(cuenta.unidad_id)
        for unidad_id in set(await uow.cuentas_cobro.unidades_con_saldo(conjunto.id)) | unidades:
            await recalcular_estado_cartera(uow, conjunto.id, unidad_id, hoy)
        await uow.configuracion_cartera.marcar_intereses(conjunto.id, hoy)
        if unidades:
            await publicar_cambio(uow, conjunto.id, unidades)
    return cuentas_actualizadas


async def recalcular_estado_cartera(
    uow: UnidadDeTrabajo, conjunto_id: UUID, unidad_id: UUID, hoy: date
) -> None:
    cuentas = await uow.cuentas_cobro.con_saldo_de_unidad(conjunto_id, unidad_id)
    await uow.cuentas_cobro.cambiar_estado_cartera(
        conjunto_id, unidad_id, estado_cartera(cuentas, hoy)
    )


# -- imputación ---------------------------------------------------------------------------------


async def imputar_pago(
    uow: UnidadDeTrabajo, pago: PagoCuota, monto: int, fecha: date, hoy: date, ahora: datetime
) -> int:
    """Imputa ``monto`` del pago a las cuentas con saldo de la unidad, en una sola transacción.

    1. Liquida los intereses hasta el día anterior al pago (lo causado antes de pagar).
    2. Imputa: cuenta más antigua primero; en cada una, intereses y luego capital.
    3. Vuelve a liquidar hasta hoy con el abono, que deja de causar intereses desde ``fecha``.

    Un pago con fecha de un mes anterior (aprobado o conciliado tarde) cambia el interés de
    meses ya cerrados: la cuenta queda con el interés corregido y la diferencia de esos meses
    se registra como ajuste reconocido ``hoy`` (``registrar_ajustes_interes``).

    El pago de un arrendatario (o de su familiar) solo va a las cuentas que él ve, desde el
    inicio de su arriendo (``imputar_desde_periodo``), y primero a la que eligió: nunca paga
    deudas del propietario que no le muestran. Lo mismo vale para su saldo a favor.

    Devuelve lo que no se pudo imputar (saldo a favor).
    """
    conjunto_id = pago.conjunto_id
    tasas = _Tasas(uow, conjunto_id)
    cuentas = await uow.cuentas_cobro.con_saldo_de_unidad(
        conjunto_id, pago.unidad_id, bloquear=True
    )
    desde = pago.imputar_desde_periodo
    primero = None
    if desde is not None:
        cuentas = [c for c in cuentas if c.periodo >= desde]
        primero = pago.cuenta_cobro_id
    # Solo un pago de un mes anterior reabre meses que la contabilidad ya pudo cerrar.
    reabre_meses_anteriores = periodo_de(fecha) < periodo_de(hoy)
    antes = (
        {c.id: await intereses_por_mes(uow, c.id) for c in cuentas}
        if reabre_meses_anteriores
        else {}
    )
    previas: list[CuentaCobro] = []
    for cuenta in cuentas:
        previas.append(
            await recalcular_intereses(
                uow, cuenta, fecha - timedelta(days=1), hoy, ahora, tasas, reabrir_desde=fecha
            )
        )
    resultado = imputar(
        monto,
        [
            SaldoCuenta(c.id, c.periodo, c.fecha_vencimiento, c.saldo_interes, c.saldo_capital)
            for c in previas
            if c.saldo_pendiente > 0
        ],
        primero,
    )
    await uow.pagos_cuota.aplicar(pago.id, resultado.aplicaciones, fecha, ahora)
    por_cuenta = {c.id: c for c in previas}
    for aplicacion in resultado.aplicaciones:
        cuenta = por_cuenta[aplicacion.cuenta_cobro_id]
        capital = cuenta.capital_pagado + aplicacion.monto_capital
        interes = cuenta.interes_pagado + aplicacion.monto_interes
        saldo = cuenta.valor_capital - capital + cuenta.valor_interes_mora - interes
        await uow.cuentas_cobro.actualizar_saldos(
            conjunto_id,
            cuenta.id,
            cuenta.valor_interes_mora,
            capital,
            interes,
            estado_de_cuenta(saldo, capital + interes, cuenta.fecha_vencimiento, hoy),
        )
    for previa in previas:
        actualizada = await uow.cuentas_cobro.por_id(conjunto_id, previa.id)
        if actualizada is not None:
            await recalcular_intereses(
                uow, actualizada, hoy, hoy, ahora, tasas, reabrir_desde=fecha
            )
    for cuenta_id, intereses_antes in antes.items():
        await registrar_ajustes_interes(uow, cuenta_id, intereses_antes, hoy, ahora, pago.id)
    return resultado.sobrante


async def aplicar_saldo_a_favor(
    uow: UnidadDeTrabajo, conjunto_id: UUID, unidad_id: UUID, hoy: date, ahora: datetime
) -> int:
    """Imputa el saldo a favor de la unidad (lo no imputado de pagos aprobados, del más
    antiguo al más reciente) a sus cuentas con saldo. Devuelve lo imputado."""
    imputado = 0
    for pago in await uow.pagos_cuota.con_saldo_a_favor(conjunto_id, unidad_id, bloquear=True):
        cuentas = await uow.cuentas_cobro.con_saldo_de_unidad(conjunto_id, unidad_id)
        if not any(c.saldo_pendiente > 0 for c in cuentas):
            break
        sobrante = await imputar_pago(uow, pago, pago.sin_imputar, hoy, hoy, ahora)
        imputado += pago.sin_imputar - sobrante
    return imputado


async def saldo_a_favor(
    uow: UnidadDeTrabajo,
    conjunto_id: UUID,
    unidad_id: UUID,
    contexto: ContextoConjunto | None = None,
) -> int:
    """Saldo a favor de la unidad. Con ``contexto``, solo el de los pagos que ese usuario ve (el
    arrendatario no ve los pagos del propietario anteriores a su arriendo)."""
    pagos = await uow.pagos_cuota.con_saldo_a_favor(conjunto_id, unidad_id)
    if contexto is not None:
        desde = await periodo_visible_desde(uow, contexto, unidad_id)
        pagos = [p for p in pagos if pago_visible_desde(p, desde, contexto.usuario.id)]
    return sum(p.sin_imputar for p in pagos)


def pago_visible_desde(pago: PagoCuota, desde: str | None, usuario_id: UUID) -> bool:
    """Si quien ve la cartera desde el periodo ``desde`` ve el pago: lo registró él, o es del
    periodo de su cuenta (o de su fecha, si no eligió cuenta) en adelante. Es la misma regla de
    la copia de datos personales (habeas data)."""
    if desde is None or pago.registrado_por_id == usuario_id:
        return True
    return (pago.cuenta_periodo or periodo_de(pago.fecha_pago)) >= desde


async def exigir_pago_visible(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, pago: PagoCuota
) -> None:
    if not contexto.tiene_rol(*ROLES_LECTURA) and pago.unidad_id not in unidades_con_finanzas(
        contexto
    ):
        raise NoEncontrado("PAGO_NO_ENCONTRADO", "El pago no existe")
    desde = await periodo_visible_desde(uow, contexto, pago.unidad_id)
    if not pago_visible_desde(pago, desde, contexto.usuario.id):
        raise NoEncontrado("PAGO_NO_ENCONTRADO", "El pago no existe")


def certificado_visible(
    certificado: CertificadoCartera, desde: date | None, usuario_id: UUID
) -> bool:
    """Si quien ve la cartera desde ``desde`` ve el certificado: lo pidió él o se pidió desde
    esa fecha en adelante."""
    return (
        desde is None
        or certificado.solicitado_por_id == usuario_id
        or certificado.solicitado_en.date() >= desde
    )


async def exigir_certificado_visible(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, certificado: CertificadoCartera
) -> None:
    exigir_finanzas_de(contexto, certificado.unidad_id)
    desde = await inicio_visible(uow, contexto, certificado.unidad_id)
    if not certificado_visible(certificado, desde, contexto.usuario.id):
        raise NoEncontrado("CERTIFICADO_NO_ENCONTRADO", "El certificado no existe")


async def inicio_visible(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, unidad_id: UUID
) -> date | None:
    """Desde qué fecha ve el usuario la cartera de la unidad (``None``: toda la historia).

    Un arrendatario (y el familiar de su hogar) no ve deudas, pagos ni certificados anteriores
    al inicio de su arriendo (README, sección 9); el propietario y los roles de control ven toda
    la historia.
    """
    if contexto.tiene_rol(*ROLES_LECTURA):
        return None
    inicios: list[date] = []
    for membresia in contexto.residencias(unidad_id):
        titular = membresia
        if membresia.tipo_residente == TipoResidente.FAMILIAR and membresia.hogar_de_id:
            encontrado = await uow.membresias.por_id(contexto.conjunto_id, membresia.hogar_de_id)
            if encontrado is not None:
                titular = encontrado
        if titular.tipo_residente == TipoResidente.PROPIETARIO:
            return None
        if titular.tipo_residente == TipoResidente.ARRENDATARIO:
            inicios.append(titular.fecha_inicio)
    return min(inicios) if inicios else None


async def periodo_visible_desde(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, unidad_id: UUID
) -> str | None:
    """Primer periodo de cartera de la unidad que ve el usuario (``None``: todos)."""
    inicio = await inicio_visible(uow, contexto, unidad_id)
    return periodo_de(inicio) if inicio is not None else None


async def exigir_cuenta_visible(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, cuenta: CuentaCobro
) -> None:
    exigir_finanzas_de(contexto, cuenta.unidad_id)
    desde = await periodo_visible_desde(uow, contexto, cuenta.unidad_id)
    if desde is not None and cuenta.periodo < desde:
        raise NoEncontrado("CUENTA_NO_ENCONTRADA", "La cuenta de cobro no existe")


# -- estado de cuenta de la unidad ---------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class EstadoCuentaUnidad:
    unidad_id: UUID
    unidad_etiqueta: str
    referencia_pago: str
    saldo_pendiente: int
    saldo_vencido: int
    saldo_a_favor: int
    cuentas: list[CuentaCobro]
    # Calendario de la cuota: día del mes en que se emite la cuenta y día límite para pagarla.
    dia_emision: int
    dia_limite_pago: int


async def estado_de_cuenta_unidad(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, unidad_id: UUID, hoy: date
) -> EstadoCuentaUnidad:
    exigir_finanzas_de(contexto, unidad_id)
    conjunto_id = contexto.conjunto_id
    unidad = await uow.unidades.por_id(conjunto_id, unidad_id)
    if unidad is None:
        raise NoEncontrado("UNIDAD_NO_ENCONTRADA", "La unidad no existe")
    cuentas = list(await uow.cuentas_cobro.de_unidad(conjunto_id, unidad_id))
    desde = await periodo_visible_desde(uow, contexto, unidad_id)
    if desde is not None:
        cuentas = [c for c in cuentas if c.periodo >= desde]
    configuracion = await uow.configuracion_cartera.obtener(conjunto_id)
    return EstadoCuentaUnidad(
        unidad_id=unidad_id,
        unidad_etiqueta=f"{unidad.torre_bloque} {unidad.numero}".strip(),
        referencia_pago=await uow.cuentas_cobro.referencia_de(conjunto_id, unidad_id),
        saldo_pendiente=sum(c.saldo_pendiente for c in cuentas),
        saldo_vencido=sum(c.saldo_pendiente for c in cuentas if c.fecha_vencimiento < hoy),
        saldo_a_favor=await saldo_a_favor(uow, conjunto_id, unidad_id, contexto),
        cuentas=sorted(cuentas, key=lambda c: c.periodo, reverse=True),
        dia_emision=configuracion.dia_emision,
        dia_limite_pago=configuracion.dia_limite_pago,
    )


# -- fondo de imprevistos -----------------------------------------------------------------------


def _validar_fecha_fondo(fecha: date, hoy: date) -> None:
    if fecha > hoy:
        raise DatosInvalidos("FECHA_FUTURA", "La fecha del movimiento no puede ser futura")
    if fecha < hoy - timedelta(days=DIAS_ATRAS_MAXIMO_FONDO):
        raise DatosInvalidos(
            "FECHA_MUY_ANTIGUA", "La fecha del movimiento no puede ser de hace más de un año"
        )


async def _validar_ajuste_a_la_baja(
    uow: UnidadDeTrabajo, conjunto_id: UUID, valor: int, soporte_archivo_id: UUID | None
) -> None:
    if soporte_archivo_id is None:
        raise DatosInvalidos(
            "SOPORTE_REQUERIDO", "Un ajuste a la baja exige el soporte que lo justifica"
        )
    if await uow.archivos.por_id(conjunto_id, soporte_archivo_id) is None:
        raise DatosInvalidos("SOPORTE_INVALIDO", "El soporte no existe")
    # Bloquea el conjunto: dos salidas simultáneas no pueden ver el mismo saldo.
    await uow.conjuntos.bloquear(conjunto_id)
    if valor > await uow.fondo.saldo(conjunto_id):
        raise Conflicto("FONDO_INSUFICIENTE", "El ajuste dejaría el fondo en negativo")


async def registrar_movimiento_fondo(
    uow: UnidadDeTrabajo,
    reloj: Reloj,
    contexto: ContextoConjunto,
    tipo: TipoMovimientoFondo,
    valor: int,
    fecha: date,
    descripcion: str,
    acta_documento_id: UUID | None,
    soporte_archivo_id: UUID | None,
    hoy: date,
) -> MovimientoFondo:
    """Usos, rendimientos y ajustes manuales. El aporte lo registra la facturación.

    Usar el fondo exige el acta que lo autoriza (repositorio documental) y un soporte del egreso.
    El ajuste es el único movimiento con signo: positivo suma y negativo resta (una corrección
    contable). El ajuste a la baja exige soporte y no puede dejar el fondo en negativo.
    """
    exigir_admin(contexto)
    conjunto_id = contexto.conjunto_id
    if tipo == TipoMovimientoFondo.APORTE:
        raise DatosInvalidos("APORTE_AUTOMATICO", "Los aportes los registra la facturación")
    if valor == 0 or (valor < 0 and tipo != TipoMovimientoFondo.AJUSTE):
        raise DatosInvalidos("VALOR_INVALIDO", "El valor debe ser positivo")
    _validar_fecha_fondo(fecha, hoy)
    if not descripcion.strip():
        raise DatosInvalidos("DESCRIPCION_REQUERIDA", "Describe el movimiento")
    con_signo = valor
    if con_signo < 0:
        await _validar_ajuste_a_la_baja(uow, conjunto_id, -con_signo, soporte_archivo_id)
    if tipo == TipoMovimientoFondo.USO:
        if acta_documento_id is None or soporte_archivo_id is None:
            raise DatosInvalidos(
                "ACTA_REQUERIDA",
                "Usar el fondo exige el acta que lo autoriza y el soporte del egreso",
            )
        documento = await uow.documentos.por_id(conjunto_id, acta_documento_id)
        if documento is None or documento.categoria != CategoriaDocumento.ACTA_ASAMBLEA:
            raise DatosInvalidos("ACTA_INVALIDA", "El acta debe estar en el repositorio documental")
        if await uow.archivos.por_id(conjunto_id, soporte_archivo_id) is None:
            raise DatosInvalidos("SOPORTE_INVALIDO", "El soporte no existe")
        # Bloquea el conjunto: dos usos simultáneos no pueden ver el mismo saldo.
        await uow.conjuntos.bloquear(conjunto_id)
        if valor > await uow.fondo.saldo(conjunto_id):
            raise Conflicto("FONDO_INSUFICIENTE", "El fondo no tiene saldo suficiente")
        con_signo = -valor
    movimiento = await uow.fondo.crear(
        NuevoMovimientoFondo(
            conjunto_id=conjunto_id,
            tipo=tipo,
            valor=con_signo,
            fecha=fecha,
            descripcion=descripcion.strip(),
            cuenta_cobro_id=None,
            soporte_archivo_id=soporte_archivo_id,
            acta_documento_id=acta_documento_id,
            registrado_por_id=contexto.usuario.id,
            registrado_en=reloj.ahora(),
        )
    )
    await uow.auditoria.registrar(
        EventoAuditoria(
            accion="MOVIMIENTO_FONDO",
            entidad="movimiento_fondo",
            entidad_id=str(movimiento.id),
            usuario_id=contexto.usuario.id,
            conjunto_id=conjunto_id,
            datos={"tipo": str(tipo), "valor": con_signo, "descripcion": movimiento.descripcion},
        )
    )
    return movimiento


# -- indicadores ------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Indicadores:
    periodo: str
    facturado: int
    recaudado: int
    porcentaje_recaudo: Decimal
    cuentas: int
    cuentas_pagadas: int
    cartera_vencida: int
    unidades_en_mora: int
    cartera_por_edad: dict[str, int]
    saldo_fondo: int
    pagos_en_revision: int
    morosos: list[MorosoUnidad]


async def indicadores(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, periodo: str, hoy: date
) -> Indicadores:
    exigir_lectura(contexto)
    return await calcular_indicadores(uow, contexto.conjunto_id, periodo, hoy)


async def calcular_indicadores(
    uow: UnidadDeTrabajo, conjunto_id: UUID, periodo: str, hoy: date
) -> Indicadores:
    recaudo = await uow.cuentas_cobro.recaudo_periodo(conjunto_id, periodo)
    morosos = list(await uow.cuentas_cobro.morosos(conjunto_id, hoy))
    edades = {nombre: 0 for nombre, _, _ in TRAMOS_EDAD}
    for cuenta in await uow.cuentas_cobro.vencidas_con_saldo(conjunto_id, hoy):
        tramo = tramo_de((hoy - cuenta.fecha_vencimiento).days)
        if tramo is not None:
            edades[tramo] += cuenta.saldo_pendiente
    porcentaje = (
        (Decimal(recaudo.recaudado) * 100 / Decimal(recaudo.facturado)).quantize(Decimal("0.01"))
        if recaudo.facturado
        else Decimal(0)
    )
    en_revision = await uow.pagos_cuota.listar(
        conjunto_id, FiltroPagos(estado=EstadoPagoCuota.EN_REVISION)
    )
    return Indicadores(
        periodo=periodo,
        facturado=recaudo.facturado,
        recaudado=recaudo.recaudado,
        porcentaje_recaudo=porcentaje,
        cuentas=recaudo.cuentas,
        cuentas_pagadas=recaudo.pagadas,
        cartera_vencida=sum(m.saldo_vencido for m in morosos),
        unidades_en_mora=len(morosos),
        cartera_por_edad=edades,
        saldo_fondo=await uow.fondo.saldo(conjunto_id),
        pagos_en_revision=len(en_revision),
        morosos=morosos,
    )


# -- consultas ----------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class DetalleCuenta:
    cuenta: CuentaCobro
    items: list[ItemCuenta]
    intereses: list[InteresMes]
    aplicaciones: list[AplicacionPago]


async def listar_cuentas(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, filtro: FiltroCuentas
) -> list[CuentaCobro]:
    exigir_acceso_cartera(contexto)
    if filtro.unidad_id is not None:
        exigir_finanzas_de(contexto, filtro.unidad_id)
    elif not contexto.tiene_rol(*ROLES_LECTURA):
        filtro = FiltroCuentas(
            periodo=filtro.periodo,
            unidad_ids=unidades_con_finanzas(contexto),
            estado=filtro.estado,
            solo_con_saldo=filtro.solo_con_saldo,
        )
    cuentas = await uow.cuentas_cobro.listar(contexto.conjunto_id, filtro)
    desde = {
        u: await periodo_visible_desde(uow, contexto, u) for u in {c.unidad_id for c in cuentas}
    }
    return [c for c in cuentas if (d := desde[c.unidad_id]) is None or c.periodo >= d]


async def detalle_cuenta(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, cuenta_id: UUID
) -> DetalleCuenta:
    cuenta = await uow.cuentas_cobro.por_id(contexto.conjunto_id, cuenta_id)
    if cuenta is None:
        raise NoEncontrado("CUENTA_NO_ENCONTRADA", "La cuenta de cobro no existe")
    await exigir_cuenta_visible(uow, contexto, cuenta)
    return DetalleCuenta(
        cuenta=cuenta,
        items=list(await uow.cuentas_cobro.items(cuenta.id)),
        intereses=list(await uow.cuentas_cobro.intereses(cuenta.id)),
        aplicaciones=list(await uow.pagos_cuota.aplicaciones_de_cuenta(cuenta.id)),
    )


async def movimientos_fondo(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto
) -> tuple[int, list[MovimientoFondo]]:
    exigir_lectura(contexto)
    conjunto_id = contexto.conjunto_id
    return await uow.fondo.saldo(conjunto_id), list(await uow.fondo.listar(conjunto_id))


async def tasas_referencia(uow: UnidadDeTrabajo, limite: int = 36) -> list[TasaReferencia]:
    return list(await uow.tasas_referencia.listar(limite))
