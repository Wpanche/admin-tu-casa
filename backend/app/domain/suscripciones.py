"""Suscripción de cada conjunto a tuCasa (README, secciones 5.8 y 6.9).

Reglas puras: tramos de la tarifa base, condiciones negociadas vigentes, cálculo de la factura
con su detalle, periodos de cobro y estado de la suscripción según sus facturas.
"""

import calendar
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from itertools import pairwise
from urllib.parse import urlsplit
from uuid import UUID

from app.core.errores import DatosInvalidos
from app.domain.enums import (
    EstadoFacturaSuscripcion,
    EstadoSuscripcion,
    MetodoPagoSuscripcion,
    Periodicidad,
    TipoCondicion,
)

CIEN = Decimal(100)
MESES_DEL_ANIO = 12

# Condiciones que son un porcentaje (entre 0 y 100) y las que son días o pesos.
CONDICIONES_PORCENTAJE = frozenset({TipoCondicion.DESCUENTO_PCT, TipoCondicion.DESCUENTO_ANUAL_PCT})
CONDICIONES_DIAS = frozenset({TipoCondicion.DIAS_PRUEBA, TipoCondicion.DIAS_GRACIA})
CONDICIONES_PRECIO = frozenset(
    {TipoCondicion.PRECIO_POR_VIVIENDA, TipoCondicion.PRECIO_FIJO_MENSUAL}
)
MAX_DIAS_CONDICION = 365


@dataclass(frozen=True, slots=True)
class Tramo:
    viviendas_desde: int
    viviendas_hasta: int | None
    valor_por_vivienda: int


@dataclass(frozen=True, slots=True)
class NuevoPlanTarifario:
    nombre: str
    vigente_desde: date
    valor_minimo_mensual: int
    descuento_pago_anual_pct: Decimal
    dias_prueba: int
    dias_gracia: int
    dias_pago: int
    tramos: tuple[Tramo, ...]
    creado_por_id: UUID


@dataclass(frozen=True, slots=True)
class PlanTarifario:
    """Una versión de la tarifa base general."""

    id: UUID
    nombre: str
    vigente_desde: date
    valor_minimo_mensual: int
    descuento_pago_anual_pct: Decimal
    dias_prueba: int
    dias_gracia: int
    dias_pago: int
    tramos: tuple[Tramo, ...]
    creado_en: datetime


def _problemas_tramos(ordenados: Sequence[Tramo]) -> Iterator[str]:
    if ordenados[0].viviendas_desde != 1:
        yield "El primer tramo debe empezar en 1 vivienda"
    for actual, siguiente in pairwise(ordenados):
        if actual.viviendas_hasta is None:
            yield "Solo el último tramo puede quedar sin límite superior"
        elif siguiente.viviendas_desde != actual.viviendas_hasta + 1:
            yield (
                f"Los tramos deben ser contiguos: después de {actual.viviendas_hasta} "
                f"viviendas sigue el tramo desde {actual.viviendas_hasta + 1}"
            )
    if ordenados[-1].viviendas_hasta is not None:
        yield "El último tramo debe quedar sin límite superior"


def problema_tramos(tramos: Sequence[Tramo]) -> str | None:
    """Los tramos empiezan en 1 vivienda, son contiguos y el último queda abierto."""
    if not tramos:
        return "La tarifa necesita al menos un tramo"
    return next(_problemas_tramos(sorted(tramos, key=lambda t: t.viviendas_desde)), None)


@dataclass(frozen=True, slots=True)
class PorcionTramo:
    """Viviendas de un conjunto que caen en un tramo, cobradas al valor de ese tramo."""

    desde: int
    hasta: int
    viviendas: int
    valor_por_vivienda: int

    @property
    def valor(self) -> int:
        return self.viviendas * self.valor_por_vivienda


def repartir_en_tramos(tramos: Sequence[Tramo], viviendas: int) -> tuple[PorcionTramo, ...]:
    """Cobro escalonado: las viviendas llenan los tramos en orden y cada una paga el valor del
    tramo en el que cae (las primeras al valor del primer tramo, las siguientes al del segundo,
    etc.). Así, agregar una vivienda nunca baja el total, como sí pasa cuando todas se cobran
    al valor del último tramo alcanzado."""
    porciones: list[PorcionTramo] = []
    for tramo in sorted(tramos, key=lambda t: t.viviendas_desde):
        if viviendas < tramo.viviendas_desde:
            break
        hasta = (
            viviendas if tramo.viviendas_hasta is None else min(viviendas, tramo.viviendas_hasta)
        )
        porciones.append(
            PorcionTramo(
                tramo.viviendas_desde,
                hasta,
                hasta - tramo.viviendas_desde + 1,
                tramo.valor_por_vivienda,
            )
        )
    return tuple(porciones)


def problema_condicion(tipo: TipoCondicion, valor: Decimal) -> str | None:
    """Porcentajes entre 0 y 100 (sin incluirlo); días y pesos enteros; precios mayores a 0."""
    problema: str | None = None
    if valor < 0:
        problema = "El valor no puede ser negativo"
    elif tipo in CONDICIONES_PORCENTAJE:
        if valor >= CIEN:
            problema = "El porcentaje debe ser menor que 100"
    elif valor != valor.to_integral_value():
        problema = "El valor debe ser un número entero"
    elif tipo in CONDICIONES_DIAS and valor > MAX_DIAS_CONDICION:
        problema = f"Los días no pueden superar {MAX_DIAS_CONDICION}"
    elif tipo in CONDICIONES_PRECIO and valor == 0:
        problema = "El precio debe ser mayor que cero"
    return problema


@dataclass(frozen=True, slots=True)
class NuevaSuscripcion:
    conjunto_id: UUID
    periodicidad: Periodicidad
    fecha_inicio: date
    fin_prueba: date | None
    creada_por_id: UUID
    creada_en: datetime


@dataclass(frozen=True, slots=True)
class Suscripcion:
    id: UUID
    conjunto_id: UUID
    conjunto_nombre: str
    estado: EstadoSuscripcion
    periodicidad: Periodicidad
    fecha_inicio: date
    fin_prueba: date | None
    creada_en: datetime
    cancelada_en: datetime | None
    motivo_cancelacion: str | None
    # Primer día que se cobra después de la última reactivación (``None`` si nunca se reactivó).
    reanudada_desde: date | None = None

    @property
    def inicio_cobro(self) -> date:
        """Primer día que se cobra: el de la última reactivación; si no hubo, el siguiente al
        fin de la prueba, o el de inicio. Los periodos se anclan a este día."""
        if self.reanudada_desde is not None:
            return self.reanudada_desde
        return self.fin_prueba + timedelta(days=1) if self.fin_prueba else self.fecha_inicio


def fin_de_prueba(fecha_inicio: date, dias_prueba: int) -> date | None:
    """Último día de la prueba (sin prueba, el cobro empieza el día de inicio)."""
    return fecha_inicio + timedelta(days=dias_prueba - 1) if dias_prueba > 0 else None


def reanudacion_del_cobro(hoy: date, facturas: Sequence["FacturaSuscripcion"]) -> date:
    """Primer día que se cobra al reactivar: hoy, o el día siguiente al periodo que ya tiene
    una factura vigente que cubre hoy (ese periodo ya se cobró). El tiempo que estuvo cancelada
    no se cobra y no hay prorrateo."""
    cubre = next(
        (
            f
            for f in facturas
            if f.estado != EstadoFacturaSuscripcion.ANULADA
            and f.periodo_desde <= hoy <= f.periodo_hasta
        ),
        None,
    )
    return cubre.periodo_hasta + timedelta(days=1) if cubre else hoy


# -- conjuntos sin suscripción -----------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ParametrosSuscripcion:
    """Parámetros de la plataforma para los conjuntos que aún no tienen suscripción."""

    # Días de acceso completo cuando no había tarifa base vigente al crear el conjunto.
    dias_gracia_sin_suscripcion: int
    # Días antes del vencimiento en que se avisa a la administración.
    dias_aviso_fin_gracia: int


@dataclass(frozen=True, slots=True)
class GraciaSinSuscripcion:
    """Prueba de un conjunto sin suscripción, contada desde su creación."""

    creado_el: date
    dias: int
    # ``True`` si los días salen de la tarifa vigente al crear el conjunto; ``False`` si salen
    # del parámetro de la plataforma.
    de_tarifa: bool

    @property
    def hasta(self) -> date:
        """Último día con acceso completo (con 0 días, el anterior a la creación)."""
        return self.creado_el + timedelta(days=self.dias - 1)

    def vencida(self, hoy: date) -> bool:
        return hoy > self.hasta

    def por_vencer(self, hoy: date, dias_aviso: int) -> bool:
        return not self.vencida(hoy) and (self.hasta - hoy).days < dias_aviso


def gracia_sin_suscripcion(
    creado_el: date, planes: Sequence["PlanTarifario"], parametros: ParametrosSuscripcion
) -> GraciaSinSuscripcion:
    """Un conjunto sin suscripción está en prueba desde su creación con los días de prueba de la
    tarifa vigente ese día; si no había tarifa, con los días de gracia de la plataforma."""
    plan = plan_vigente(planes, creado_el)
    if plan is not None:
        return GraciaSinSuscripcion(creado_el, plan.dias_prueba, de_tarifa=True)
    return GraciaSinSuscripcion(creado_el, parametros.dias_gracia_sin_suscripcion, de_tarifa=False)


@dataclass(frozen=True, slots=True)
class NuevaCondicion:
    suscripcion_id: UUID
    tipo: TipoCondicion
    valor: Decimal
    vigente_desde: date
    vigente_hasta: date | None
    motivo: str
    aprobada_por_id: UUID
    registrada_en: datetime


@dataclass(frozen=True, slots=True)
class CondicionNegociada:
    id: UUID
    suscripcion_id: UUID
    tipo: TipoCondicion
    valor: Decimal
    vigente_desde: date
    vigente_hasta: date | None
    motivo: str
    aprobada_por_nombre: str
    registrada_en: datetime

    def vigente_en(self, fecha: date) -> bool:
        return self.vigente_desde <= fecha and (
            self.vigente_hasta is None or fecha <= self.vigente_hasta
        )


def vigentes_en(
    condiciones: Sequence[CondicionNegociada], fecha: date
) -> dict[TipoCondicion, Decimal]:
    """Valor de cada tipo de condición vigente en la fecha (no se cruzan entre sí)."""
    return {c.tipo: c.valor for c in condiciones if c.vigente_en(fecha)}


def plan_vigente(planes: Sequence[PlanTarifario], fecha: date) -> PlanTarifario | None:
    """Versión de la tarifa base vigente en la fecha: la última que empezó antes o ese día."""
    anteriores = [p for p in planes if p.vigente_desde <= fecha]
    return max(anteriores, key=lambda p: p.vigente_desde) if anteriores else None


def dias_de(
    tipo: TipoCondicion, plan: PlanTarifario, condiciones: Mapping[TipoCondicion, Decimal]
) -> int:
    """Días de prueba o de gracia: los negociados o, si no hay, los de la tarifa base."""
    if tipo in condiciones:
        return int(condiciones[tipo])
    return plan.dias_prueba if tipo == TipoCondicion.DIAS_PRUEBA else plan.dias_gracia


# -- cálculo de la factura ----------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class PasoCalculo:
    """Un renglón del detalle de la factura. ``negociado`` indica si viene de una condición."""

    concepto: str
    valor: int
    negociado: bool


@dataclass(frozen=True, slots=True)
class Liquidacion:
    cantidad_viviendas: int
    valor_base: int
    valor_total: int
    pasos: tuple[PasoCalculo, ...]


def _pesos(valor: Decimal) -> int:
    return int(valor.quantize(Decimal(1), rounding=ROUND_HALF_UP))


def _en_pesos(valor: int) -> str:
    return f"${valor:,}".replace(",", ".")


def _porcentaje(valor: Decimal) -> str:
    return f"{valor.normalize():f}".replace(".", ",")


def liquidar(
    viviendas: int,
    plan: PlanTarifario,
    condiciones: Mapping[TipoCondicion, Decimal],
    periodicidad: Periodicidad,
) -> Liquidacion:
    """Cálculo de la factura en el orden de la sección 6.9:

    1. viviendas activas; 2. valor base (precio fijo negociado, viviendas × valor por vivienda
    negociado o, con la tarifa base, cobro escalonado por tramos); 3. mínimo mensual;
    4. descuento negociado; 5. pago anual (valor mensual × 12 × (1 − descuento anual));
    6. cada paso queda en el detalle.
    """
    pasos: list[PasoCalculo] = []
    fijo = condiciones.get(TipoCondicion.PRECIO_FIJO_MENSUAL)
    if fijo is not None:
        base = _pesos(fijo)
        pasos.append(PasoCalculo("Precio fijo mensual negociado", base, True))
    elif (negociado := condiciones.get(TipoCondicion.PRECIO_POR_VIVIENDA)) is not None:
        por_vivienda = _pesos(negociado)
        base = viviendas * por_vivienda
        pasos.append(
            PasoCalculo(
                f"{viviendas} viviendas × {_en_pesos(por_vivienda)} por vivienda negociado",
                base,
                True,
            )
        )
    else:
        porciones = repartir_en_tramos(plan.tramos, viviendas)
        base = sum(p.valor for p in porciones)
        if len(porciones) <= 1:
            # Un solo tramo (o ninguna vivienda): un renglón, como el cobro por vivienda.
            valor = (
                porciones[0].valor_por_vivienda
                if porciones
                else min(plan.tramos, key=lambda t: t.viviendas_desde).valor_por_vivienda
            )
            pasos.append(
                PasoCalculo(f"{viviendas} viviendas × {_en_pesos(valor)} por vivienda", base, False)
            )
        else:
            pasos.extend(
                PasoCalculo(
                    f"Viviendas {p.desde} a {p.hasta}: {p.viviendas} × "
                    f"{_en_pesos(p.valor_por_vivienda)}",
                    p.valor,
                    False,
                )
                for p in porciones
            )
    minimo_negociado = condiciones.get(TipoCondicion.MINIMO_MENSUAL)
    minimo = _pesos(minimo_negociado) if minimo_negociado is not None else plan.valor_minimo_mensual
    mensual = base
    if mensual < minimo:
        mensual = minimo
        pasos.append(
            PasoCalculo(
                "Ajuste al valor mínimo mensual", minimo - base, minimo_negociado is not None
            )
        )
    descuento = condiciones.get(TipoCondicion.DESCUENTO_PCT)
    if descuento is not None and descuento > 0:
        rebaja = _pesos(Decimal(mensual) * descuento / CIEN)
        mensual -= rebaja
        pasos.append(
            PasoCalculo(f"Descuento negociado del {_porcentaje(descuento)} %", -rebaja, True)
        )
    total = mensual
    if periodicidad == Periodicidad.ANUAL:
        anual = mensual * MESES_DEL_ANIO
        pasos.append(PasoCalculo("Valor mensual × 12 meses", anual - mensual, False))
        anual_negociado = condiciones.get(TipoCondicion.DESCUENTO_ANUAL_PCT)
        pct = anual_negociado if anual_negociado is not None else plan.descuento_pago_anual_pct
        rebaja_anual = _pesos(Decimal(anual) * pct / CIEN)
        total = anual - rebaja_anual
        if rebaja_anual:
            pasos.append(
                PasoCalculo(
                    f"Descuento por pago anual del {_porcentaje(pct)} %",
                    -rebaja_anual,
                    anual_negociado is not None,
                )
            )
    return Liquidacion(
        cantidad_viviendas=viviendas, valor_base=base, valor_total=total, pasos=tuple(pasos)
    )


# -- periodos -----------------------------------------------------------------------------


def sumar_meses(fecha: date, meses: int) -> date:
    """Misma fecha ``meses`` después; si el mes es más corto, su último día."""
    indice = fecha.month - 1 + meses
    anio, mes = fecha.year + indice // MESES_DEL_ANIO, indice % MESES_DEL_ANIO + 1
    return date(anio, mes, min(fecha.day, calendar.monthrange(anio, mes)[1]))


def fin_de_periodo(inicio: date, periodicidad: Periodicidad, ancla: date) -> date:
    """Último día del periodo que empieza en ``inicio``. Los periodos se cuentan desde el
    ``ancla`` (inicio del cobro) para no correrse cuando un mes es más corto."""
    meses_transcurridos = (inicio.year - ancla.year) * MESES_DEL_ANIO + inicio.month - ancla.month
    duracion = MESES_DEL_ANIO if periodicidad == Periodicidad.ANUAL else 1
    return sumar_meses(ancla, meses_transcurridos + duracion) - timedelta(days=1)


# -- facturas y pagos -----------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class DatosFacturacion:
    """Datos de tuCasa como emisor de la factura de suscripción."""

    razon_social: str
    nit: str
    direccion: str
    ciudad: str
    telefono: str | None
    email: str
    instrucciones_pago: str


@dataclass(frozen=True, slots=True)
class NuevaFacturaSuscripcion:
    suscripcion_id: UUID
    conjunto_id: UUID
    periodo_desde: date
    periodo_hasta: date
    periodicidad: Periodicidad
    liquidacion: Liquidacion
    fecha_emision: date
    fecha_vencimiento: date
    emitida_en: datetime
    # Foto de los datos de tuCasa como emisor al momento de emitir.
    emisor: DatosFacturacion


@dataclass(frozen=True, slots=True)
class FacturaSuscripcion:
    id: UUID
    numero: int
    suscripcion_id: UUID
    conjunto_id: UUID
    conjunto_nombre: str
    periodo_desde: date
    periodo_hasta: date
    periodicidad: Periodicidad
    cantidad_viviendas: int
    valor_base: int
    pasos: tuple[PasoCalculo, ...]
    valor_total: int
    valor_pagado: int
    fecha_emision: date
    fecha_vencimiento: date
    estado: EstadoFacturaSuscripcion
    emitida_en: datetime
    anulada_en: datetime | None
    motivo_anulacion: str | None
    # Foto del emisor al emitir (``None`` solo en facturas anteriores sin foto).
    emisor: DatosFacturacion | None = None

    @property
    def saldo(self) -> int:
        return self.valor_total - self.valor_pagado


@dataclass(frozen=True, slots=True)
class NuevoPagoSuscripcion:
    factura_id: UUID
    monto: int
    metodo: MetodoPagoSuscripcion
    referencia: str
    fecha_pago: date
    registrado_por_id: UUID
    registrado_en: datetime


@dataclass(frozen=True, slots=True)
class PagoSuscripcion:
    id: UUID
    factura_id: UUID
    monto: int
    metodo: MetodoPagoSuscripcion
    referencia: str
    fecha_pago: date
    registrado_por_nombre: str
    registrado_en: datetime


def estado_segun_facturas(
    actual: EstadoSuscripcion,
    vencidas: Sequence[FacturaSuscripcion],
    hoy: date,
    dias_gracia: int,
) -> EstadoSuscripcion:
    """Estado que corresponde por las facturas vencidas con saldo: sin ninguna, ACTIVA; con
    alguna, EN_MORA; si la más antigua pasó los días de gracia, SUSPENDIDA. La prueba y la
    cancelación no cambian por las facturas."""
    if actual in {EstadoSuscripcion.PRUEBA, EstadoSuscripcion.CANCELADA}:
        return actual
    if not vencidas:
        return EstadoSuscripcion.ACTIVA
    mas_antigua = min(f.fecha_vencimiento for f in vencidas)
    if hoy > mas_antigua + timedelta(days=dias_gracia):
        return EstadoSuscripcion.SUSPENDIDA
    return EstadoSuscripcion.EN_MORA


def valor_mensual(factura: FacturaSuscripcion) -> Decimal:
    """Ingreso mensual equivalente de una factura (la anual se reparte en 12 meses)."""
    total = Decimal(factura.valor_total)
    return total / MESES_DEL_ANIO if factura.periodicidad == Periodicidad.ANUAL else total


# -- página de venta de tuCasa -----------------------------------------------------------------

MAX_URL_DEMO = 500
# Por debajo de esta cantidad de conjuntos la página de venta no muestra cifras, aunque el
# SUPER_ADMIN lo haya habilitado: unas pocas unidades no son prueba social.
MIN_CONJUNTOS_CIFRAS_PUBLICAS = 3


@dataclass(frozen=True, slots=True)
class PresenciaComercial:
    """Datos comerciales que la página de venta muestra junto al contacto de tuCasa."""

    # Solo dígitos con indicativo, como el WhatsApp de la página del conjunto.
    whatsapp: str | None = None
    # Enlace https para agendar una demostración.
    url_demo: str | None = None
    # Si la página de venta muestra cuántos conjuntos y viviendas atiende tuCasa.
    mostrar_cifras_publicas: bool = False


@dataclass(frozen=True, slots=True)
class ResumenPlataforma:
    conjuntos_activos: int
    viviendas_gestionadas: int


def limpiar_url_demo(url: str | None) -> str | None:
    """Enlace https sin espacios; vacío lo quita."""
    texto = (url or "").strip()
    if not texto:
        return None
    partes = urlsplit(texto)
    if (
        len(texto) > MAX_URL_DEMO
        or partes.scheme.lower() != "https"
        or not partes.hostname
        or "." not in partes.hostname
        or any(c.isspace() for c in texto)
    ):
        raise DatosInvalidos(
            "URL_DEMO_INVALIDA",
            "Escribe el enlace completo de la demostración, empezando por https://",
        )
    return "https://" + texto[len("https://") :]
