"""Cartera: entidades y reglas puras (sin base de datos) de facturación, mora e imputación.

- Reparto por coeficiente con el método del mayor residuo (README, sección 6.1).
- Intereses de mora sobre el capital vencido, con la tasa del conjunto limitada al tope legal
  de cada mes (sección 6.3).
- Imputación de pagos: cuenta más antigua primero; dentro de cada cuenta, intereses y luego
  capital (sección 6.4, Art. 1653 del Código Civil).
"""

import calendar
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import ROUND_DOWN, ROUND_HALF_UP, Decimal
from uuid import UUID

from app.domain.enums import (
    CanalPagoCuota,
    EstadoCartera,
    EstadoCertificado,
    EstadoCuentaCobro,
    EstadoPagoCuota,
    FormatoExtracto,
    MetodoPagoCuota,
    ModoWompi,
    NaturalezaMovimiento,
    TipoCertificado,
    TipoConcepto,
    TipoDocumentoGenerado,
    TipoMovimientoFondo,
)
from app.domain.parqueaderos import Pago

CIEN = Decimal(100)
_CUATRO = Decimal("0.0001")
_MESES = 12

# -- periodos ------------------------------------------------------------------------------


def periodo_de(fecha: date) -> str:
    return f"{fecha.year:04d}-{fecha.month:02d}"


def inicio_periodo(periodo: str) -> date:
    anio, mes = periodo.split("-")
    return date(int(anio), int(mes), 1)


def fin_de_mes(fecha: date) -> date:
    return date(fecha.year, fecha.month, calendar.monthrange(fecha.year, fecha.month)[1])


def dias_del_mes(fecha: date) -> int:
    return calendar.monthrange(fecha.year, fecha.month)[1]


def mes_siguiente(fecha: date) -> date:
    return fin_de_mes(fecha) + timedelta(days=1)


def fecha_en_periodo(periodo: str, dia: int) -> date:
    inicio = inicio_periodo(periodo)
    return inicio.replace(day=min(dia, dias_del_mes(inicio)))


# -- configuración --------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ConfiguracionCartera:
    conjunto_id: UUID
    dia_emision: int
    dia_limite_pago: int
    facturacion_automatica: bool
    porcentaje_fondo_imprevistos: Decimal
    vigencia_certificado_dias: int
    intereses_liquidados_hasta: date | None


@dataclass(frozen=True, slots=True)
class DatosConcepto:
    nombre: str
    tipo: TipoConcepto
    calculo_por_coeficiente: bool
    # Presupuesto mensual (por coeficiente) o valor fijo por unidad. Nulo en el fondo.
    valor_base: int | None
    activo: bool


@dataclass(frozen=True, slots=True)
class ConceptoCobro:
    id: UUID
    conjunto_id: UUID
    datos: DatosConcepto

    @property
    def nombre(self) -> str:
        return self.datos.nombre

    @property
    def es_fondo(self) -> bool:
        return self.datos.tipo == TipoConcepto.FONDO_IMPREVISTOS


@dataclass(frozen=True, slots=True)
class TasaMora:
    id: UUID
    conjunto_id: UUID
    tasa_mensual: Decimal
    vigente_desde: date
    registrada_en: datetime


@dataclass(frozen=True, slots=True)
class NuevaTasaReferencia:
    vigente_desde: date
    vigente_hasta: date
    interes_bancario_corriente_ea: Decimal
    tasa_usura_ea: Decimal
    fuente: str
    registrada_por_id: UUID | None


@dataclass(frozen=True, slots=True)
class TasaReferencia:
    id: UUID
    vigente_desde: date
    vigente_hasta: date
    interes_bancario_corriente_ea: Decimal
    tasa_usura_ea: Decimal
    tope_mensual_ph: Decimal
    fuente: str
    registrada_por_id: UUID | None
    registrada_en: datetime


def efectiva_anual_a_mensual(tasa_ea: Decimal) -> Decimal:
    """Convierte una tasa efectiva anual (en %) a la mensual equivalente (en %), truncada a
    cuatro decimales para no superar nunca el tope."""
    factor = (Decimal(1) + tasa_ea / CIEN) ** (Decimal(1) / Decimal(_MESES))
    return ((factor - 1) * CIEN).quantize(_CUATRO, rounding=ROUND_DOWN)


def tope_mensual_ph(interes_bancario_corriente_ea: Decimal, tasa_usura_ea: Decimal) -> Decimal:
    """Art. 30 Ley 675: hasta 1,5 veces el interés bancario corriente, sin superar la usura."""
    anual = min(interes_bancario_corriente_ea * Decimal("1.5"), tasa_usura_ea)
    return efectiva_anual_a_mensual(anual)


def tasa_aplicable(tasa_conjunto: Decimal | None, tope: Decimal | None) -> Decimal:
    """Sin tasa de referencia vigente no se liquidan intereses; si el tope baja, manda el tope."""
    if tasa_conjunto is None or tope is None:
        return Decimal(0)
    return min(tasa_conjunto, tope)


# -- reparto por coeficiente ------------------------------------------------------------------


def distribuir_mayor_residuo(total: int, coeficientes: Mapping[UUID, Decimal]) -> dict[UUID, int]:
    """Reparte ``total`` pesos entre las unidades según su coeficiente.

    Cada unidad recibe la parte entera de su cuota y los pesos que faltan se asignan, de uno
    en uno, a las de mayor residuo (a igual residuo, mayor coeficiente y luego el id, para que
    el resultado sea determinista). La suma es exactamente ``total``.
    """
    if total < 0:
        raise ValueError("El total no puede ser negativo")
    if not coeficientes:
        return {}
    suma = sum(coeficientes.values(), Decimal(0))
    if suma <= 0:
        raise ValueError("La suma de coeficientes debe ser positiva")
    partes: dict[UUID, int] = {}
    residuos: list[tuple[Decimal, Decimal, str, UUID]] = []
    for unidad_id, coeficiente in coeficientes.items():
        exacto = Decimal(total) * coeficiente / suma
        entero = int(exacto.to_integral_value(rounding=ROUND_DOWN))
        partes[unidad_id] = entero
        residuos.append((exacto - entero, coeficiente, str(unidad_id), unidad_id))
    faltan = total - sum(partes.values())
    residuos.sort(key=lambda r: (r[0], r[1], r[2]), reverse=True)
    for _, _, _, unidad_id in residuos[:faltan]:
        partes[unidad_id] += 1
    return partes


def valor_fondo(presupuesto_ordinario: int, porcentaje: Decimal) -> int:
    """Aporte mensual al fondo de imprevistos (pesos enteros, redondeo comercial)."""
    return int(
        (Decimal(presupuesto_ordinario) * porcentaje / CIEN).quantize(Decimal(1), ROUND_HALF_UP)
    )


@dataclass(frozen=True, slots=True)
class LineaFacturable:
    """Un renglón de la cuenta de cobro de una unidad."""

    concepto_id: UUID | None
    cobro_parqueadero_id: UUID | None
    descripcion: str
    valor: int
    # Multa de convivencia en firme que se cobra en esta cuenta.
    proceso_sancion_id: UUID | None = None


def lineas_por_concepto(
    conceptos: Sequence[ConceptoCobro],
    coeficientes: Mapping[UUID, Decimal],
    porcentaje_fondo: Decimal,
) -> dict[UUID, list[LineaFacturable]]:
    """Líneas de cada unidad por concepto activo, incluido el aporte al fondo de imprevistos."""
    lineas: dict[UUID, list[LineaFacturable]] = {u: [] for u in coeficientes}
    presupuesto_ordinario = sum(
        c.datos.valor_base or 0
        for c in conceptos
        if c.datos.activo
        and c.datos.tipo == TipoConcepto.ORDINARIA
        and c.datos.calculo_por_coeficiente
    )
    for concepto in conceptos:
        if not concepto.datos.activo:
            continue
        if concepto.es_fondo:
            reparto = distribuir_mayor_residuo(
                valor_fondo(presupuesto_ordinario, porcentaje_fondo), coeficientes
            )
        elif concepto.datos.calculo_por_coeficiente:
            reparto = distribuir_mayor_residuo(concepto.datos.valor_base or 0, coeficientes)
        else:
            reparto = {u: concepto.datos.valor_base or 0 for u in coeficientes}
        for unidad_id, valor in reparto.items():
            if valor > 0:
                lineas[unidad_id].append(LineaFacturable(concepto.id, None, concepto.nombre, valor))
    return lineas


# -- cuentas de cobro -------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ItemCuenta:
    id: UUID
    concepto_cobro_id: UUID | None
    cobro_parqueadero_id: UUID | None
    descripcion: str
    valor: int
    proceso_sancion_id: UUID | None = None


@dataclass(frozen=True, slots=True)
class NuevaCuentaCobro:
    conjunto_id: UUID
    unidad_id: UUID
    periodo: str
    fecha_emision: date
    fecha_vencimiento: date
    lineas: tuple[LineaFacturable, ...]
    generada_por_id: UUID | None
    creada_en: datetime
    # Cuenta anulada que esta reemplaza (refacturación de la unidad y el periodo).
    refactura_de_id: UUID | None = None

    @property
    def valor_capital(self) -> int:
        return sum(linea.valor for linea in self.lineas)


@dataclass(frozen=True, slots=True)
class CuentaCobro:
    id: UUID
    conjunto_id: UUID
    unidad_id: UUID
    unidad_etiqueta: str
    periodo: str
    anio: int
    numero: int
    fecha_emision: date
    fecha_vencimiento: date
    valor_capital: int
    valor_interes_mora: int
    capital_pagado: int
    interes_pagado: int
    estado: EstadoCuentaCobro
    creada_en: datetime
    anulada_en: datetime | None = None
    anulada_por_nombre: str | None = None
    motivo_anulacion: str | None = None
    refactura_de_id: UUID | None = None

    @property
    def anulada(self) -> bool:
        return self.estado == EstadoCuentaCobro.ANULADA

    @property
    def saldo_capital(self) -> int:
        # La cuenta anulada no se cobra: su saldo es cero.
        return 0 if self.anulada else self.valor_capital - self.capital_pagado

    @property
    def saldo_interes(self) -> int:
        return 0 if self.anulada else self.valor_interes_mora - self.interes_pagado

    @property
    def saldo_pendiente(self) -> int:
        return self.saldo_capital + self.saldo_interes

    @property
    def valor_total(self) -> int:
        return self.valor_capital + self.valor_interes_mora


def estado_de_cuenta(
    saldo_pendiente: int, total_pagado: int, fecha_vencimiento: date, hoy: date
) -> EstadoCuentaCobro:
    """Transiciones: PENDIENTE → PAGO_PARCIAL → PAGADA; con saldo y vencida, VENCIDA."""
    if saldo_pendiente <= 0:
        return EstadoCuentaCobro.PAGADA
    if fecha_vencimiento < hoy:
        return EstadoCuentaCobro.VENCIDA
    if total_pagado > 0:
        return EstadoCuentaCobro.PAGO_PARCIAL
    return EstadoCuentaCobro.PENDIENTE


def estado_cartera(cuentas: Sequence[CuentaCobro], hoy: date) -> EstadoCartera:
    """EN_MORA si alguna cuenta vencida tiene saldo pendiente."""
    en_mora = any(c.fecha_vencimiento < hoy and c.saldo_pendiente > 0 for c in cuentas)
    return EstadoCartera.EN_MORA if en_mora else EstadoCartera.AL_DIA


# -- intereses de mora ------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class AbonoCapital:
    """Abono a capital que deja de causar intereses desde ``fecha``."""

    fecha: date
    monto: int


@dataclass(frozen=True, slots=True)
class BaseInteres:
    dias_mora: int
    # Suma, día por día, del capital vencido pendiente (pesos × días).
    capital_dias: int


def base_interes(
    valor_capital: int,
    fecha_vencimiento: date,
    abonos: Sequence[AbonoCapital],
    desde: date,
    hasta: date,
) -> BaseInteres:
    """Capital vencido acumulado entre ``desde`` y ``hasta`` (inclusive).

    Un día causa intereses si es posterior al vencimiento. El capital de cada día descuenta
    los abonos con fecha igual o anterior a ese día.
    """
    inicio = max(desde, fecha_vencimiento + timedelta(days=1))
    if inicio > hasta:
        return BaseInteres(0, 0)
    ordenados = sorted(abonos, key=lambda a: a.fecha)
    dias = 0
    acumulado = 0
    dia = inicio
    indice = 0
    pagado = sum(a.monto for a in ordenados if a.fecha < inicio)
    while indice < len(ordenados) and ordenados[indice].fecha < inicio:
        indice += 1
    while dia <= hasta:
        while indice < len(ordenados) and ordenados[indice].fecha <= dia:
            pagado += ordenados[indice].monto
            indice += 1
        capital = max(valor_capital - pagado, 0)
        if capital > 0:
            dias += 1
            acumulado += capital
        dia += timedelta(days=1)
    return BaseInteres(dias, acumulado)


def interes_del_mes(base: BaseInteres, tasa_mensual: Decimal, dias_mes: int) -> int:
    """Interés simple diario: capital × tasa mensual / días del mes, redondeado al peso."""
    valor = Decimal(base.capital_dias) * tasa_mensual / CIEN / Decimal(dias_mes)
    return int(valor.quantize(Decimal(1), rounding=ROUND_HALF_UP))


@dataclass(frozen=True, slots=True)
class InteresMes:
    """Interés de mora de una cuenta en un mes de causación."""

    cuenta_cobro_id: UUID
    periodo: str
    dias_mora: int
    capital_dias: int
    tasa_conjunto: Decimal | None
    tasa_referencia_id: UUID | None
    tope_mensual: Decimal | None
    tasa_aplicada: Decimal
    valor: int
    cerrado: bool


# -- pagos e imputación -----------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class SaldoCuenta:
    cuenta_cobro_id: UUID
    periodo: str
    fecha_vencimiento: date
    saldo_interes: int
    saldo_capital: int


@dataclass(frozen=True, slots=True)
class Imputacion:
    cuenta_cobro_id: UUID
    monto_interes: int
    monto_capital: int


@dataclass(frozen=True, slots=True)
class ResultadoImputacion:
    aplicaciones: tuple[Imputacion, ...]
    sobrante: int


def imputar(
    monto: int, cuentas: Sequence[SaldoCuenta], primero: UUID | None = None
) -> ResultadoImputacion:
    """De la cuenta más antigua a la más reciente; en cada una, intereses y luego capital.

    ``primero`` es la cuenta que eligió quien paga, cuando la regla le permite elegir (el
    arrendatario): se imputa antes que las demás. Lo que no alcanza a imputarse queda como
    saldo a favor (``sobrante``).
    """
    if monto <= 0:
        raise ValueError("El monto debe ser positivo")
    restante = monto
    aplicaciones: list[Imputacion] = []
    orden = sorted(
        cuentas, key=lambda c: (c.cuenta_cobro_id != primero, c.fecha_vencimiento, c.periodo)
    )
    for cuenta in orden:
        if restante == 0:
            break
        interes = min(restante, max(cuenta.saldo_interes, 0))
        restante -= interes
        capital = min(restante, max(cuenta.saldo_capital, 0))
        restante -= capital
        if interes or capital:
            aplicaciones.append(Imputacion(cuenta.cuenta_cobro_id, interes, capital))
    return ResultadoImputacion(tuple(aplicaciones), restante)


@dataclass(frozen=True, slots=True)
class NuevoPagoCuota:
    conjunto_id: UUID
    unidad_id: UUID
    cuenta_cobro_id: UUID | None
    registrado_por_id: UUID | None
    monto: int
    canal: CanalPagoCuota
    metodo: MetodoPagoCuota
    referencia: str | None
    comprobante_archivo_id: UUID | None
    estado: EstadoPagoCuota
    fecha_pago: date
    creado_en: datetime
    referencia_pasarela: str | None = None
    wompi_modo: ModoWompi | None = None
    proveedor_externo: str | None = None
    id_externo: str | None = None
    movimiento_bancario_id: UUID | None = None
    # Pago de un arrendatario o de su familiar: primer periodo al que se puede imputar (el
    # primero que ve). ``None``: cualquier cuenta, de la más antigua a la más reciente.
    imputar_desde_periodo: str | None = None


@dataclass(frozen=True, slots=True)
class PagoCuota:
    id: UUID
    conjunto_id: UUID
    unidad_id: UUID
    unidad_etiqueta: str
    cuenta_cobro_id: UUID | None
    registrado_por_id: UUID | None
    registrado_por_nombre: str | None
    monto: int
    canal: CanalPagoCuota
    metodo: MetodoPagoCuota
    referencia: str | None
    comprobante_archivo_id: UUID | None
    estado: EstadoPagoCuota
    movimiento_bancario_id: UUID | None
    observacion_admin: str | None
    fecha_pago: date
    referencia_pasarela: str | None
    wompi_modo: ModoWompi | None
    id_externo: str | None
    resuelto_en: datetime | None
    anio_recibo: int | None
    numero_recibo: int | None
    creado_en: datetime
    # Lo que el pago aprobado no ha imputado: saldo a favor de la unidad.
    sin_imputar: int = 0
    imputar_desde_periodo: str | None = None
    # Periodo de la cuenta que eligió quien pagó (para decidir quién ve el pago).
    cuenta_periodo: str | None = None
    # Anulación del pago ya aprobado (el enlace de Wompi vencido también queda ANULADO, pero
    # sin estos datos y sin recibo).
    anulado_en: datetime | None = None
    anulado_por_id: UUID | None = None
    anulado_por_nombre: str | None = None
    motivo_anulacion: str | None = None
    devolucion_fecha: date | None = None
    soporte_anulacion_archivo_id: UUID | None = None

    @property
    def anulado_tras_aprobar(self) -> bool:
        return self.anulado_en is not None


@dataclass(frozen=True, slots=True)
class AplicacionPago:
    id: UUID
    pago_id: UUID
    cuenta_cobro_id: UUID
    periodo: str
    monto_interes: int
    monto_capital: int
    fecha: date
    # Revertida al anular el pago o la cuenta: deja de contar en los saldos.
    revertida_en: datetime | None = None
    revertida_por: str | None = None

    @property
    def monto(self) -> int:
        return self.monto_interes + self.monto_capital


# -- fondo de imprevistos ---------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class MovimientoFondo:
    id: UUID
    conjunto_id: UUID
    tipo: TipoMovimientoFondo
    valor: int
    fecha: date
    descripcion: str
    cuenta_cobro_id: UUID | None
    soporte_archivo_id: UUID | None
    acta_documento_id: UUID | None
    registrado_por_id: UUID | None
    registrado_en: datetime


@dataclass(frozen=True, slots=True)
class NuevoMovimientoFondo:
    conjunto_id: UUID
    tipo: TipoMovimientoFondo
    valor: int
    fecha: date
    descripcion: str
    cuenta_cobro_id: UUID | None
    soporte_archivo_id: UUID | None
    acta_documento_id: UUID | None
    registrado_por_id: UUID | None
    registrado_en: datetime


# -- extractos bancarios ----------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class LineaExtracto:
    """Movimiento leído de un extracto o archivo de recaudo. El valor siempre es positivo; la
    naturaleza dice si entró (crédito) o salió (débito) dinero de la cuenta."""

    fecha: date
    valor: int
    descripcion: str
    referencia: str | None
    referencia_unidad: str | None
    naturaleza: NaturalezaMovimiento = NaturalezaMovimiento.CREDITO


@dataclass(frozen=True, slots=True)
class NuevoMovimientoBancario:
    conjunto_id: UUID
    importacion_id: UUID
    linea: LineaExtracto
    banco: str
    formato: FormatoExtracto
    huella: str


@dataclass(frozen=True, slots=True)
class MovimientoBancario:
    id: UUID
    conjunto_id: UUID
    importacion_id: UUID
    fecha: date
    valor: int
    descripcion: str
    referencia: str | None
    banco: str
    formato: FormatoExtracto
    referencia_unidad: str | None
    conciliado: bool
    pago_id: UUID | None = None
    naturaleza: NaturalezaMovimiento = NaturalezaMovimiento.CREDITO
    # Pago de parqueadero por llave Bre-B conciliado con este movimiento.
    pago_parqueadero_id: UUID | None = None


@dataclass(frozen=True, slots=True)
class ImportacionExtracto:
    id: UUID
    conjunto_id: UUID
    formato: FormatoExtracto
    banco: str
    archivo_id: UUID
    lineas: int
    nuevas: int
    conciliadas: int
    importado_en: datetime


def coincide(pago: PagoCuota, movimiento: MovimientoBancario, tolerancia_dias: int) -> bool:
    """Coincidencia exacta de valor, fecha cercana y referencia (de unidad o del pago)."""
    if movimiento.naturaleza != NaturalezaMovimiento.CREDITO or pago.monto != movimiento.valor:
        return False
    if abs((movimiento.fecha - pago.fecha_pago).days) > tolerancia_dias:
        return False
    texto = " ".join(
        t
        for t in (movimiento.descripcion, movimiento.referencia, movimiento.referencia_unidad)
        if t
    ).upper()
    referencias = [r.upper() for r in (pago.referencia,) if r]
    return any(r in texto for r in referencias)


def coincide_llave(
    pago: Pago, fecha_pago: date, movimiento: MovimientoBancario, tolerancia_dias: int
) -> bool:
    """Pago de parqueadero por llave Bre-B frente a una línea del extracto.

    Mismo valor, crédito pendiente, fecha cercana y la referencia que el guarda registró
    presente en la descripción o la referencia del movimiento (sin distinguir mayúsculas ni
    espacios).
    """
    if (
        movimiento.naturaleza != NaturalezaMovimiento.CREDITO
        or movimiento.conciliado
        or pago.monto != movimiento.valor
        or abs((movimiento.fecha - fecha_pago).days) > tolerancia_dias
    ):
        return False
    referencia = "".join((pago.referencia_transferencia or "").split()).upper()
    texto = "".join(
        " ".join(t for t in (movimiento.descripcion, movimiento.referencia) if t).split()
    ).upper()
    return bool(referencia) and referencia in texto


# -- certificados -----------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class CertificadoCartera:
    id: UUID
    conjunto_id: UUID
    unidad_id: UUID
    unidad_etiqueta: str
    tipo: TipoCertificado
    estado: EstadoCertificado
    solicitado_por_id: UUID
    solicitado_por_nombre: str
    solicitado_en: datetime
    fecha_corte: date | None
    datos: dict[str, object] | None
    firmado_por_id: UUID | None
    firmado_por_nombre: str | None
    emitido_en: datetime | None
    codigo_verificacion: str | None
    vigente_hasta: date | None
    motivo_rechazo: str | None
    anulado_en: datetime | None
    motivo_anulacion: str | None

    def vigente(self, hoy: date) -> bool:
        return (
            self.estado == EstadoCertificado.EMITIDO
            and self.vigente_hasta is not None
            and hoy <= self.vigente_hasta
        )


# -- documentos generados ---------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class DocumentoGenerado:
    id: UUID
    conjunto_id: UUID
    tipo: TipoDocumentoGenerado
    entidad_id: UUID
    version: int
    archivo_id: UUID
    archivo_llave: str
    hash_sha256: str
    generado_en: datetime


@dataclass(frozen=True, slots=True)
class TrabajoDocumento:
    id: UUID
    conjunto_id: UUID
    tipo: TipoDocumentoGenerado
    entidad_id: UUID
    enviar_correo: bool
    # Intentos fallidos de generación (relevo en línea o worker).
    intentos: int = 0


@dataclass(frozen=True, slots=True)
class EnvioDocumento:
    """Evidencia del envío de un documento por correo."""

    id: UUID
    destinatario: str
    estado: str
    intentos: int
    enviado_en: datetime | None
    entregado_en: datetime | None
    detalle: str | None
    creado_en: datetime


# -- indicadores ------------------------------------------------------------------------------

# Tramos de antigüedad de la cartera vencida (días desde el vencimiento).
TRAMOS_EDAD: tuple[tuple[str, int, int | None], ...] = (
    ("1-30", 1, 30),
    ("31-60", 31, 60),
    ("61-90", 61, 90),
    ("91+", 91, None),
)


def tramo_de(dias_vencida: int) -> str | None:
    for nombre, desde, hasta in TRAMOS_EDAD:
        if dias_vencida >= desde and (hasta is None or dias_vencida <= hasta):
            return nombre
    return None
