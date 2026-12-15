"""Revisión de fraude (sección 6.17): reglas exactas, estadística sobre el historial del propio
conjunto, seudonimización de lo que se envía a la IA y validación de su respuesta.

Todo es puro: recibe una foto de los datos del periodo (``DatosRevision``) y los parámetros de
la habilitación, y devuelve señales. La IA no acusa ni decide: cada señal la revisa una persona.
"""

import hashlib
import json
import re
import statistics
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Any
from uuid import UUID

from app.domain.enums import (
    TIPOS_SENAL_IA,
    AccionVigilancia,
    EstadoRevisionIA,
    EstadoSenal,
    FrecuenciaRevision,
    OrigenSenal,
    SeveridadSenal,
    TipoEvidencia,
    TipoSenal,
)
from app.domain.transparencia import Evidencia

# Versión del código de reglas y estadística; cambia cuando cambia su lógica. La versión que
# se guarda en cada revisión la combina con los parámetros con que corrió.
VERSION_MOTOR = "motor-2"
# Versión de las instrucciones que recibe el modelo (``instrucciones_ia``).
VERSION_INSTRUCCIONES = "instrucciones-3"

_UN_MILLON = Decimal(1_000_000)
_CENTAVOS_USD = Decimal("0.000001")
_MAX_EXPLICACION = 2000
_MAX_REFERENCIAS = 20
# Ventana con la que se agrupan egresos al mismo proveedor (la misma de la regla de unanimidad).
_DIAS_ACUMULADO = 30
_VENTANAS_MINIMAS = 3
_MUESTRA_MINIMA = 5
_PERCENTIL_ALTO = 90
# Veces el valor de referencia a partir de las cuales un sobrecosto es grave.
_VECES_GRAVE = 2
_TIPOS_IMAGEN = frozenset({"image/jpeg", "image/png", "image/webp", "image/gif"})
TIPO_PDF = "application/pdf"


# -- habilitación y parámetros -----------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ParametrosRevision:
    """Parámetros del motor que el SUPER_ADMIN ajusta por conjunto (valores iniciales en la
    migración 0009)."""

    dias_historial: int
    factor_desviacion: Decimal
    pct_bajo_umbral: int
    dias_proveedor_nuevo: int
    min_repeticiones: int
    pct_concentracion: int
    dias_sin_movimiento: int
    max_documentos_ia: int
    pct_sobrecosto: int
    min_cotizaciones: int

    def version(self) -> str:
        datos = json.dumps(
            {
                "dias_historial": self.dias_historial,
                "factor_desviacion": str(self.factor_desviacion),
                "pct_bajo_umbral": self.pct_bajo_umbral,
                "dias_proveedor_nuevo": self.dias_proveedor_nuevo,
                "min_repeticiones": self.min_repeticiones,
                "pct_concentracion": self.pct_concentracion,
                "dias_sin_movimiento": self.dias_sin_movimiento,
                "max_documentos_ia": self.max_documentos_ia,
                "pct_sobrecosto": self.pct_sobrecosto,
                "min_cotizaciones": self.min_cotizaciones,
            },
            sort_keys=True,
        )
        return f"{VERSION_MOTOR}:{hashlib.sha256(datos.encode()).hexdigest()[:12]}"


def problema_parametros(p: ParametrosRevision) -> str | None:
    limites: tuple[tuple[str, Decimal | int, Decimal | int, Decimal | int], ...] = (
        ("Los días de historial", p.dias_historial, 30, 1095),
        ("El factor de desviación", p.factor_desviacion, Decimal(1), Decimal(10)),
        ("El porcentaje bajo el umbral", p.pct_bajo_umbral, 1, 50),
        ("Los días de proveedor nuevo", p.dias_proveedor_nuevo, 1, 365),
        ("Las repeticiones mínimas", p.min_repeticiones, 2, 100),
        ("El porcentaje de concentración", p.pct_concentracion, 1, 100),
        ("Los días sin movimiento bancario", p.dias_sin_movimiento, 1, 90),
        ("Los documentos por revisión", p.max_documentos_ia, 0, 200),
        ("El porcentaje de sobrecosto", p.pct_sobrecosto, 1, 300),
        ("Las cotizaciones mínimas", p.min_cotizaciones, 1, 10),
    )
    return next(
        (
            f"{nombre}: el valor debe estar entre {minimo} y {maximo}"
            for nombre, valor, minimo, maximo in limites
            if not minimo <= valor <= maximo
        ),
        None,
    )


@dataclass(frozen=True, slots=True)
class NuevaHabilitacion:
    conjunto_id: UUID
    habilitada_por_id: UUID
    habilitada_en: datetime
    motivo: str
    limite_mensual_usd: Decimal
    frecuencia: FrecuenciaRevision
    # Sin parámetros se conservan los actuales (o los iniciales de una habilitación nueva).
    parametros: ParametrosRevision | None


@dataclass(frozen=True, slots=True)
class HabilitacionIA:
    conjunto_id: UUID
    conjunto_nombre: str
    habilitada: bool
    habilitada_por_id: UUID
    habilitada_en: datetime
    motivo: str
    limite_mensual_usd: Decimal
    frecuencia: FrecuenciaRevision
    parametros: ParametrosRevision
    deshabilitada_en: datetime | None
    motivo_deshabilitacion: str | None


@dataclass(frozen=True, slots=True)
class EntradaBitacora:
    """Cambio del complemento en un conjunto (solo inserción): activación, actualización,
    apagado o pausa por tope de costo."""

    id: int
    conjunto_id: UUID
    accion: AccionVigilancia
    motivo: str | None
    limite_mensual_usd: Decimal | None
    frecuencia: FrecuenciaRevision | None
    mes: str | None
    costo_mes_usd: Decimal | None
    registrada_por_nombre: str | None
    registrada_en: datetime


@dataclass(frozen=True, slots=True)
class NuevaEntradaBitacora:
    conjunto_id: UUID
    accion: AccionVigilancia
    registrada_en: datetime
    motivo: str | None = None
    limite_mensual_usd: Decimal | None = None
    frecuencia: FrecuenciaRevision | None = None
    mes: str | None = None
    costo_mes_usd: Decimal | None = None
    # Nulo cuando la registra el sistema (pausa por tope).
    registrada_por_id: UUID | None = None


@dataclass(frozen=True, slots=True)
class ConsumoMensual:
    """Lo que costó la IA a un conjunto en un mes (para facturar el complemento)."""

    conjunto_id: UUID
    conjunto_nombre: str
    mes: str
    revisiones: int
    documentos_leidos: int
    tokens_entrada: int
    tokens_salida: int
    costo_usd: Decimal


def periodo_a_revisar(frecuencia: FrecuenciaRevision, hoy: date) -> tuple[date, date]:
    """Último periodo completo antes de hoy: la semana (lunes a domingo) o el mes anterior."""
    if frecuencia == FrecuenciaRevision.SEMANAL:
        hasta = hoy - timedelta(days=hoy.weekday() + 1)
        return hasta - timedelta(days=6), hasta
    hasta = hoy.replace(day=1) - timedelta(days=1)
    return hasta.replace(day=1), hasta


# -- revisiones y señales --------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class RevisionIA:
    id: UUID
    conjunto_id: UUID
    conjunto_nombre: str
    periodo_desde: date
    periodo_hasta: date
    estado: EstadoRevisionIA
    manual: bool
    registros_revisados: int
    documentos_leidos: int
    tokens_entrada: int
    tokens_salida: int
    costo_estimado_usd: Decimal
    version_reglas: str | None
    version_prompt: str | None
    modelo: str | None
    limite_alcanzado: bool
    error: str | None
    intentos: int
    senales: int
    encolada_en: datetime
    iniciada_en: datetime | None
    terminada_en: datetime | None
    # Casos con señales de reglas en los que la IA no encontró nada.
    casos_ia_sin_senal: int = 0


@dataclass(frozen=True, slots=True)
class SenalDetectada:
    tipo: TipoSenal
    origen: OrigenSenal
    severidad: SeveridadSenal
    confianza: Decimal
    explicacion: str
    evidencias: tuple[Evidencia, ...]
    # Personas del conjunto involucradas: no ven ni resuelven la señal.
    involucrados: frozenset[UUID] = frozenset()


@dataclass(frozen=True, slots=True)
class SenalRiesgo:
    id: UUID
    revision_id: UUID
    conjunto_id: UUID
    numero: int
    tipo: TipoSenal
    origen: OrigenSenal
    severidad: SeveridadSenal
    confianza: Decimal
    explicacion: str
    evidencias: tuple[Evidencia, ...]
    estado: EstadoSenal
    periodo_desde: date
    periodo_hasta: date
    creada_en: datetime
    revisada_por_id: UUID | None
    revisada_por_nombre: str | None
    revisada_en: datetime | None
    motivo_descarte: str | None
    hallazgo_id: UUID | None
    involucrados: frozenset[UUID] = frozenset()


@dataclass(frozen=True, slots=True)
class ResultadoRevision:
    """Lo que se guarda al terminar (o fallar) una revisión."""

    senales: tuple[SenalDetectada, ...]
    registros_revisados: int
    documentos_leidos: int
    tokens_entrada: int
    tokens_salida: int
    costo_estimado_usd: Decimal
    version_reglas: str
    version_prompt: str | None
    modelo: str | None
    limite_alcanzado: bool
    error: str | None
    casos_ia_sin_senal: int = 0


@dataclass(frozen=True, slots=True)
class ConsumoLlamada:
    """Lo que dejó una llamada a la IA. Se guarda apenas termina la llamada, en su propia
    transacción, para que el tope mensual lo vea aunque el worker se caiga después."""

    egreso_id: UUID
    tokens_entrada: int
    tokens_salida: int
    costo_usd: Decimal
    documentos: int
    senales: tuple[SenalDetectada, ...]
    # El caso tenía señales de reglas o estadística y la IA no devolvió ninguna.
    sin_senal: bool
    modelo: str


@dataclass(frozen=True, slots=True)
class PeriodoRevisado:
    """Última revisión del calendario de un periodo que quedó FALLIDA o detenida por el tope."""

    desde: date
    hasta: date
    fallida: bool
    limite_alcanzado: bool
    terminada_en: datetime | None
    # Revisiones FALLIDA del calendario para ese periodo.
    fallidas: int


# -- foto de los datos del periodo -------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ArchivoRevisado:
    id: UUID
    llave: str
    tipo_contenido: str
    hash_sha256: str

    @property
    def legible_por_ia(self) -> bool:
        return self.tipo_contenido == TIPO_PDF or self.tipo_contenido in _TIPOS_IMAGEN


@dataclass(frozen=True, slots=True)
class EgresoRevisado:
    id: UUID
    anio: int
    numero: int
    fecha: date
    categoria_id: UUID
    categoria: str
    proveedor_id: UUID
    proveedor_nit: str
    proveedor_creado_en: date
    descripcion: str
    valor: int
    medio_pago: str
    estado: str
    urgente: bool
    fecha_pago: date | None
    soporte: ArchivoRevisado
    comprobante: ArchivoRevisado | None
    anulado_por_id: UUID | None
    anulado_en: date | None

    @property
    def vigente(self) -> bool:
        return self.estado not in {"ANULADO", "BORRADOR", "RECHAZADO"}


@dataclass(frozen=True, slots=True)
class PagoRevisado:
    id: UUID
    fecha_pago: date
    monto: int
    canal: str
    estado: str
    movimiento_bancario_id: UUID | None
    resuelto_por_id: UUID | None
    resuelto_en: date | None
    # Anulación del pago ya aprobado (quien lo aprobó queda en ``resuelto_por_id``).
    anulado_por_id: UUID | None = None
    anulado_en: date | None = None


@dataclass(frozen=True, slots=True)
class CobroRevisado:
    id: UUID
    fecha: date
    valor_calculado: int
    estado: str
    placa: str | None
    resuelto_por_id: UUID | None


@dataclass(frozen=True, slots=True)
class TurnoCajaRevisado:
    id: UUID
    guarda_id: UUID
    cierre: date
    diferencia: int
    efectivo_entregado: int = 0


@dataclass(frozen=True, slots=True)
class RadicadoRevisado:
    """Factura electrónica o cuenta de cobro radicada por el proveedor (Fase 14)."""

    id: UUID
    proveedor_id: UUID
    tipo: str
    numero: str
    fecha_emision: date
    valor: int
    concepto: str
    estado: str
    egreso_id: UUID | None
    documento: ArchivoRevisado
    xml: ArchivoRevisado | None


@dataclass(frozen=True, slots=True)
class ContratoRevisado:
    id: UUID
    proveedor_id: UUID
    proveedor_nit: str
    valor_mensual: int | None
    inicio: date
    fin: date
    cotizaciones: int | None
    creado_en: date

    @property
    def meses(self) -> int:
        return max(
            1, (self.fin.year - self.inicio.year) * 12 + self.fin.month - self.inicio.month + 1
        )


@dataclass(frozen=True, slots=True)
class PresupuestoCategoria:
    """Presupuesto anual aprobado de una categoría y lo pagado en el año hasta el periodo."""

    categoria_id: UUID
    categoria: str
    valor_anual: int
    ejecutado: int


@dataclass(frozen=True, slots=True)
class MovimientoRevisado:
    """Crédito del extracto bancario que no está conciliado con un pago."""

    id: UUID
    fecha: date
    valor: int


@dataclass(frozen=True, slots=True)
class CambioRevisado:
    """Cambio de configuración aplicado (solicitud aprobada por el consejo)."""

    id: UUID
    aplicado_en: date
    secciones: tuple[str, ...]
    parametros: tuple[str, ...]
    # La cuenta o llave de recaudo quedó a nombre de un NIT distinto al del conjunto.
    titular_recaudo_distinto: bool


@dataclass(frozen=True, slots=True)
class PoderRevisado:
    asamblea_id: UUID
    # Clave opaca del apoderado (hash de su documento): agrupa sin revelar quién es.
    apoderado: str
    # El apoderado es parte de la administración, del personal o un proveedor del conjunto.
    allegado: bool
    # Usuarios de la administración que son el apoderado (si lo son).
    involucrados: frozenset[UUID] = frozenset()


@dataclass(frozen=True, slots=True)
class AsistenciaRevisada:
    asamblea_id: UUID
    llegada: datetime
    retiro: datetime | None
    # El retiro lo marcó el cierre de la asamblea (o la declaratoria sin quórum), no la
    # persona: no cuenta como «se fue justo después de votar».
    por_cierre: bool = False


@dataclass(frozen=True, slots=True)
class VotacionRevisada:
    asamblea_id: UUID
    abierta_en: datetime
    cerrada_en: datetime | None
    votos: int
    votos_mesa: int
    # Votos registrados por la persona de la mesa que más registró.
    votos_mesa_una_persona: int
    # Quién es esa persona.
    registrador_principal: UUID | None = None


@dataclass(frozen=True, slots=True)
class AsambleaRevisada:
    id: UUID
    fecha: date
    titulo: str
    poderes: tuple[PoderRevisado, ...] = ()
    asistencias: tuple[AsistenciaRevisada, ...] = ()
    votaciones: tuple[VotacionRevisada, ...] = ()


@dataclass(frozen=True, slots=True)
class DatosRevision:
    desde: date
    hasta: date
    # Egresos desde ``desde - dias_historial`` hasta ``hasta`` (incluye los del periodo).
    egresos: tuple[EgresoRevisado, ...]
    pagos: tuple[PagoRevisado, ...]
    cobros: tuple[CobroRevisado, ...]
    turnos: tuple[TurnoCajaRevisado, ...]
    umbral_unanimidad: int
    radicados: tuple[RadicadoRevisado, ...] = ()
    contratos: tuple[ContratoRevisado, ...] = ()
    presupuesto: tuple[PresupuestoCategoria, ...] = ()
    # Créditos del extracto sin conciliar desde el inicio del periodo.
    creditos_sin_conciliar: tuple[MovimientoRevisado, ...] = ()
    cambios: tuple[CambioRevisado, ...] = ()
    # Proveedores cuyo NIT coincide con el documento de alguien de la administración o del
    # personal del conjunto (la comparación se hace en la base de datos).
    proveedores_vinculados: frozenset[UUID] = frozenset()
    asambleas: tuple[AsambleaRevisada, ...] = ()
    # Para cada proveedor vinculado, los usuarios cuyo documento coincide con su NIT.
    personas_vinculadas: Mapping[UUID, frozenset[UUID]] = field(default_factory=dict)

    def en_periodo(self, dia: date) -> bool:
        return self.desde <= dia <= self.hasta

    @property
    def egresos_periodo(self) -> tuple[EgresoRevisado, ...]:
        return tuple(e for e in self.egresos if self.en_periodo(e.fecha))

    @property
    def registros(self) -> int:
        return (
            len(self.egresos_periodo)
            + sum(self.en_periodo(p.fecha_pago) for p in self.pagos)
            + sum(self.en_periodo(c.fecha) for c in self.cobros)
            + sum(self.en_periodo(t.cierre) for t in self.turnos)
            + sum(self.en_periodo(r.fecha_emision) for r in self.radicados)
            + len(self.cambios)
            + len(self.asambleas)
        )

    def radicado_de(self, egreso_id: UUID) -> RadicadoRevisado | None:
        return next((r for r in self.radicados if r.egreso_id == egreso_id), None)


def _pesos(valor: int) -> str:
    return f"${valor:,.0f}".replace(",", ".")


def _ev(tipo: TipoEvidencia, ids: Iterable[UUID]) -> tuple[Evidencia, ...]:
    return tuple(dict.fromkeys(Evidencia(tipo, i) for i in ids))


def _regla(
    tipo: TipoSenal,
    severidad: SeveridadSenal,
    texto: str,
    ev: Sequence[Evidencia],
    involucrados: Iterable[UUID] = (),
) -> SenalDetectada:
    return SenalDetectada(
        tipo, OrigenSenal.REGLA, severidad, Decimal(1), texto, tuple(ev), frozenset(involucrados)
    )


def _estadistica(
    tipo: TipoSenal,
    severidad: SeveridadSenal,
    confianza: Decimal,
    texto: str,
    ev: Sequence[Evidencia],
    involucrados: Iterable[UUID] = (),
) -> SenalDetectada:
    confianza = min(max(confianza, Decimal(0)), Decimal("0.99"))
    return SenalDetectada(
        tipo,
        OrigenSenal.ESTADISTICA,
        severidad,
        confianza.quantize(Decimal("0.01"), ROUND_HALF_UP),
        texto,
        tuple(ev),
        frozenset(involucrados),
    )


# -- reglas ---------------------------------------------------------------------------------


def _no_ratificados(d: DatosRevision) -> list[SenalDetectada]:
    return [
        _regla(
            TipoSenal.EGRESO_NO_RATIFICADO,
            SeveridadSenal.ALTA,
            f"El egreso urgente {e.anio}-{e.numero} por {_pesos(e.valor)} se pagó y el consejo "
            "no lo ratificó.",
            _ev(TipoEvidencia.EGRESO, [e.id]),
        )
        for e in d.egresos_periodo
        if e.estado == "NO_RATIFICADO"
    ]


def _soportes_repetidos(d: DatosRevision) -> list[SenalDetectada]:
    """El mismo archivo (por su hash) respalda egresos o radicados distintos. Un radicado
    convertido en egreso cuenta como ese egreso."""
    por_hash: dict[str, list[Evidencia]] = defaultdict(list)
    en_periodo: set[Evidencia] = set()
    for e in d.egresos:
        if e.vigente:
            dueno = Evidencia(TipoEvidencia.EGRESO, e.id)
            por_hash[e.soporte.hash_sha256].append(dueno)
            if e.comprobante is not None:
                por_hash[e.comprobante.hash_sha256].append(dueno)
            if d.en_periodo(e.fecha):
                en_periodo.add(dueno)
    for r in d.radicados:
        if r.estado == "DEVUELTO":
            continue
        dueno = (
            Evidencia(TipoEvidencia.EGRESO, r.egreso_id)
            if r.egreso_id is not None
            else Evidencia(TipoEvidencia.RADICADO, r.id)
        )
        for archivo in (r.documento, r.xml):
            if archivo is not None:
                por_hash[archivo.hash_sha256].append(dueno)
        if d.en_periodo(r.fecha_emision):
            en_periodo.add(dueno)
    senales = []
    for grupo in por_hash.values():
        unicos = list(dict.fromkeys(grupo))
        if len(unicos) > 1 and any(u in en_periodo for u in unicos):
            egresos = {e.id: e for e in d.egresos}
            nombres = ", ".join(
                f"egreso {egresos[u.id].anio}-{egresos[u.id].numero}"
                if u.tipo == TipoEvidencia.EGRESO and u.id in egresos
                else "un documento radicado"
                for u in unicos
            )
            senales.append(
                _regla(
                    TipoSenal.SOPORTE_REPETIDO,
                    SeveridadSenal.ALTA,
                    f"El mismo archivo de soporte o comprobante respalda: {nombres}.",
                    unicos,
                )
            )
    return senales


def _facturas_repetidas(d: DatosRevision) -> list[SenalDetectada]:
    grupos: dict[tuple[UUID, int, date], list[EgresoRevisado]] = defaultdict(list)
    for e in d.egresos:
        if e.vigente:
            grupos[(e.proveedor_id, e.valor, e.fecha)].append(e)
    return [
        _regla(
            TipoSenal.FACTURA_REPETIDA,
            SeveridadSenal.MEDIA,
            f"{len(grupo)} egresos al proveedor NIT {grupo[0].proveedor_nit} por "
            f"{_pesos(grupo[0].valor)} con la misma fecha ({grupo[0].fecha:%d/%m/%Y}).",
            _ev(TipoEvidencia.EGRESO, (e.id for e in grupo)),
        )
        for grupo in grupos.values()
        if len(grupo) > 1 and d.en_periodo(grupo[0].fecha)
    ]


def _pagos_sin_movimiento(d: DatosRevision, p: ParametrosRevision) -> list[SenalDetectada]:
    limite = d.hasta - timedelta(days=p.dias_sin_movimiento)
    sin_respaldo = [
        pago
        for pago in d.pagos
        if pago.estado == "APROBADO"
        and pago.canal in {"COMPROBANTE", "LLAVE_BRE_B"}
        and pago.movimiento_bancario_id is None
        and d.desde - timedelta(days=p.dias_sin_movimiento) <= pago.fecha_pago <= limite
    ]
    if not sin_respaldo:
        return []
    total = sum(pago.monto for pago in sin_respaldo)
    return [
        _regla(
            TipoSenal.PAGO_SIN_MOVIMIENTO,
            SeveridadSenal.MEDIA if len(sin_respaldo) < p.min_repeticiones else SeveridadSenal.ALTA,
            f"{len(sin_respaldo)} pagos de cuota aprobados por {_pesos(total)} no tienen movimiento"
            f" en el extracto bancario {p.dias_sin_movimiento} días después.",
            _ev(TipoEvidencia.PAGO_CUOTA, (pago.id for pago in sin_respaldo)),
        )
    ]


def _anulaciones(d: DatosRevision, p: ParametrosRevision) -> list[SenalDetectada]:
    egresos: dict[UUID, list[UUID]] = defaultdict(list)
    for e in d.egresos:
        if e.anulado_por_id is not None and e.anulado_en and d.en_periodo(e.anulado_en):
            egresos[e.anulado_por_id].append(e.id)
    pagos: dict[UUID, list[UUID]] = defaultdict(list)
    for pago in d.pagos:
        # El pago aprobado que se anuló cuenta para quien lo anuló, el día de la anulación. Un
        # enlace de Wompi vencido (sin persona) no es una anulación de nadie.
        persona = pago.anulado_por_id or pago.resuelto_por_id
        fecha = pago.anulado_en if pago.anulado_por_id else pago.resuelto_en
        if pago.estado == "ANULADO" and persona is not None and fecha and d.en_periodo(fecha):
            pagos[persona].append(pago.id)
    senales = []
    for persona in set(egresos) | set(pagos):
        total = len(egresos[persona]) + len(pagos[persona])
        if total >= p.min_repeticiones:
            senales.append(
                _regla(
                    TipoSenal.ANULACIONES_REPETIDAS,
                    SeveridadSenal.MEDIA,
                    f"Una misma persona anuló {total} registros en el periodo "
                    f"({len(egresos[persona])} egresos y {len(pagos[persona])} pagos).",
                    _ev(TipoEvidencia.EGRESO, egresos[persona])
                    + _ev(TipoEvidencia.PAGO_CUOTA, pagos[persona]),
                    [persona],
                )
            )
    return senales


def _radicados(d: DatosRevision) -> list[SenalDetectada]:
    """Cruza el documento radicado (leído del XML de la DIAN o digitado) con el egreso que lo
    paga: fecha posterior al pago, otro valor u otro proveedor."""
    egresos = {e.id: e for e in d.egresos if e.vigente}
    senales = []
    for r in d.radicados:
        e = egresos.get(r.egreso_id) if r.egreso_id else None
        if e is None or not d.en_periodo(e.fecha):
            continue
        evidencias = (
            Evidencia(TipoEvidencia.EGRESO, e.id),
            Evidencia(TipoEvidencia.RADICADO, r.id),
        )
        if e.fecha_pago is not None and r.fecha_emision > e.fecha_pago:
            senales.append(
                _regla(
                    TipoSenal.FACTURA_POSTERIOR_AL_PAGO,
                    SeveridadSenal.ALTA,
                    f"El documento {r.numero} tiene fecha {r.fecha_emision:%d/%m/%Y}, posterior al "
                    f"pago del egreso {e.anio}-{e.numero} ({e.fecha_pago:%d/%m/%Y}).",
                    evidencias,
                )
            )
        if r.valor != e.valor or r.proveedor_id != e.proveedor_id:
            diferencia = (
                f"el documento es por {_pesos(r.valor)} y el egreso por {_pesos(e.valor)}"
                if r.valor != e.valor
                else "el documento es de otro proveedor"
            )
            senales.append(
                _regla(
                    TipoSenal.SOPORTE_NO_COINCIDE,
                    SeveridadSenal.MEDIA,
                    f"El egreso {e.anio}-{e.numero} no coincide con el documento radicado "
                    f"{r.numero}: {diferencia}.",
                    evidencias,
                )
            )
    return senales


def _mes(dia: date) -> tuple[int, int]:
    return dia.year, dia.month


def _sobrecosto_contrato(d: DatosRevision, p: ParametrosRevision) -> list[SenalDetectada]:
    """Lo pagado en un mes a un proveedor supera su contrato mensual, o un contrato nuevo sube
    frente al anterior del mismo proveedor, más allá de ``pct_sobrecosto``."""
    factor = Decimal(100 + p.pct_sobrecosto) / 100
    senales = []
    for c in d.contratos:
        if c.valor_mensual is None or c.valor_mensual == 0:
            continue
        por_mes: dict[tuple[int, int], list[EgresoRevisado]] = defaultdict(list)
        for e in d.egresos_periodo:
            if e.vigente and e.proveedor_id == c.proveedor_id and c.inicio <= e.fecha <= c.fin:
                por_mes[_mes(e.fecha)].append(e)
        for (anio, mes), egresos in por_mes.items():
            total = sum(e.valor for e in egresos)
            if total > c.valor_mensual * factor:
                senales.append(
                    _regla(
                        TipoSenal.SOBRECOSTO_CONTRATO,
                        SeveridadSenal.ALTA
                        if total >= 2 * c.valor_mensual
                        else SeveridadSenal.MEDIA,
                        f"En {mes:02d}/{anio} se pagaron {_pesos(total)} al proveedor NIT "
                        f"{c.proveedor_nit}, que tiene un contrato de {_pesos(c.valor_mensual)} "
                        "mensuales.",
                        _ev(TipoEvidencia.EGRESO, (e.id for e in egresos))
                        + _ev(TipoEvidencia.CONTRATO, [c.id]),
                    )
                )
    for c in d.contratos:
        if c.valor_mensual is None or not d.en_periodo(c.creado_en):
            continue
        anteriores = [
            a
            for a in d.contratos
            if a.proveedor_id == c.proveedor_id
            and a.id != c.id
            and a.inicio < c.inicio
            and a.valor_mensual
        ]
        if not anteriores:
            continue
        anterior = max(anteriores, key=lambda a: a.inicio)
        if anterior.valor_mensual and c.valor_mensual > anterior.valor_mensual * factor:
            alza = Decimal(c.valor_mensual * 100) / Decimal(anterior.valor_mensual) - 100
            senales.append(
                _regla(
                    TipoSenal.SOBRECOSTO_CONTRATO,
                    SeveridadSenal.MEDIA,
                    f"El contrato nuevo con el proveedor NIT {c.proveedor_nit} es de "
                    f"{_pesos(c.valor_mensual)} mensuales, {alza.quantize(Decimal('1'))} % más "
                    f"que el anterior ({_pesos(anterior.valor_mensual)}).",
                    _ev(TipoEvidencia.CONTRATO, [c.id, anterior.id]),
                )
            )
    return senales


def _contratos_sin_cotizaciones(d: DatosRevision, p: ParametrosRevision) -> list[SenalDetectada]:
    senales = []
    for c in d.contratos:
        if c.valor_mensual is None or not d.en_periodo(c.creado_en):
            continue
        total = c.valor_mensual * c.meses
        if total < d.umbral_unanimidad or (c.cotizaciones or 0) >= p.min_cotizaciones:
            continue
        cotizaciones = (
            "sin cotizaciones registradas"
            if c.cotizaciones is None
            else f"con {c.cotizaciones} cotizaciones (se esperan al menos {p.min_cotizaciones})"
        )
        senales.append(
            _regla(
                TipoSenal.CONTRATO_SIN_COTIZACIONES,
                SeveridadSenal.MEDIA,
                f"Contrato con el proveedor NIT {c.proveedor_nit} por {_pesos(total)} en "
                f"{c.meses} meses, {cotizaciones}.",
                _ev(TipoEvidencia.CONTRATO, [c.id]),
            )
        )
    return senales


def _proveedores_vinculados(d: DatosRevision) -> list[SenalDetectada]:
    por_proveedor: dict[UUID, list[EgresoRevisado]] = defaultdict(list)
    for e in d.egresos_periodo:
        if e.vigente and e.proveedor_id in d.proveedores_vinculados:
            por_proveedor[e.proveedor_id].append(e)
    return [
        _regla(
            TipoSenal.PROVEEDOR_VINCULADO,
            SeveridadSenal.ALTA,
            f"El proveedor NIT {egresos[0].proveedor_nit} tiene el mismo número de documento que "
            f"una persona de la administración o del personal del conjunto; recibió "
            f"{_pesos(sum(e.valor for e in egresos))} en el periodo.",
            _ev(TipoEvidencia.EGRESO, (e.id for e in egresos)),
            d.personas_vinculadas.get(proveedor, frozenset()),
        )
        for proveedor, egresos in por_proveedor.items()
    ]


def _presupuesto(d: DatosRevision, p: ParametrosRevision) -> list[SenalDetectada]:
    """Lo pagado en el año en una categoría supera el presupuesto aprobado, o va por encima de
    lo que corresponde a la parte del año transcurrida más ``pct_sobrecosto``."""
    inicio_anio = date(d.hasta.year, 1, 1)
    dias_anio = (date(d.hasta.year + 1, 1, 1) - inicio_anio).days
    transcurrido = Decimal((d.hasta - inicio_anio).days + 1) / Decimal(dias_anio)
    senales = []
    for c in d.presupuesto:
        egresos = [
            e.id for e in d.egresos_periodo if e.vigente and e.categoria_id == c.categoria_id
        ]
        if not egresos or c.valor_anual == 0:
            continue
        esperado = Decimal(c.valor_anual) * transcurrido
        if c.ejecutado > c.valor_anual:
            severidad, texto = SeveridadSenal.ALTA, "supera el presupuesto anual aprobado"
        elif c.ejecutado > esperado * Decimal(100 + p.pct_sobrecosto) / 100:
            severidad, texto = (
                SeveridadSenal.MEDIA,
                f"va por encima de lo esperado a esta altura del año ({_pesos(round(esperado))})",
            )
        else:
            continue
        senales.append(
            _regla(
                TipoSenal.PRESUPUESTO_SOBREEJECUTADO,
                severidad,
                f"Lo pagado en «{c.categoria}» en {d.hasta.year} ({_pesos(c.ejecutado)}) {texto}; "
                f"el presupuesto anual es de {_pesos(c.valor_anual)}.",
                _ev(TipoEvidencia.EGRESO, egresos),
            )
        )
    return senales


def _pagos_sin_soporte(d: DatosRevision, p: ParametrosRevision) -> list[SenalDetectada]:
    """Pagos en efectivo (sin rastro bancario) y egresos sin documento radicado a proveedores
    que sí radican sus facturas electrónicas."""
    senales = []
    efectivo = [
        e for e in d.egresos_periodo if e.vigente and e.fecha_pago and e.medio_pago == "EFECTIVO"
    ]
    if efectivo and (
        len(efectivo) >= p.min_repeticiones or any(e.valor >= d.umbral_unanimidad for e in efectivo)
    ):
        senales.append(
            _regla(
                TipoSenal.PAGO_SIN_SOPORTE,
                SeveridadSenal.MEDIA,
                f"{len(efectivo)} egresos pagados en efectivo en el periodo por "
                f"{_pesos(sum(e.valor for e in efectivo))}; no dejan rastro en el banco.",
                _ev(TipoEvidencia.EGRESO, (e.id for e in efectivo)),
            )
        )
    facturan = {r.proveedor_id for r in d.radicados if r.tipo == "FACTURA_ELECTRONICA"}
    con_radicado = {r.egreso_id for r in d.radicados if r.egreso_id is not None}
    sin_factura = [
        e
        for e in d.egresos_periodo
        if e.vigente and e.proveedor_id in facturan and e.id not in con_radicado
    ]
    if sin_factura:
        senales.append(
            _regla(
                TipoSenal.PAGO_SIN_SOPORTE,
                SeveridadSenal.MEDIA,
                f"{len(sin_factura)} egresos a proveedores que radican factura electrónica no "
                f"tienen documento radicado ({_pesos(sum(e.valor for e in sin_factura))}).",
                _ev(TipoEvidencia.EGRESO, (e.id for e in sin_factura)),
            )
        )
    return senales


_SECCIONES_SENSIBLES = {
    "RECAUDO": "el recaudo",
    "CARTERA": "la cartera y la tasa de mora",
    "PARQUEADEROS": "las tarifas de parqueadero",
}


def _cambios_sensibles(d: DatosRevision) -> list[SenalDetectada]:
    senales = []
    for c in d.cambios:
        sensibles = [s for s in c.secciones if s in _SECCIONES_SENSIBLES]
        if not sensibles or not d.en_periodo(c.aplicado_en):
            continue
        partes = ", ".join(_SECCIONES_SENSIBLES[s] for s in sensibles)
        alerta = (
            " La cuenta o llave de recaudo quedó a nombre de un NIT distinto al del conjunto."
            if c.titular_recaudo_distinto
            else ""
        )
        senales.append(
            _regla(
                TipoSenal.CAMBIO_SENSIBLE,
                SeveridadSenal.ALTA
                if c.titular_recaudo_distinto or "RECAUDO" in sensibles
                else SeveridadSenal.MEDIA,
                f"El {c.aplicado_en:%d/%m/%Y} se aplicó un cambio en {partes} "
                f"({', '.join(c.parametros) or 'sin detalle'}).{alerta}",
                _ev(TipoEvidencia.SOLICITUD_CONFIGURACION, [c.id]),
            )
        )
    return senales


def _poderes(d: DatosRevision, p: ParametrosRevision) -> list[SenalDetectada]:
    """Poderes concentrados en una persona o en allegados a la administración (personal,
    administradores o proveedores del conjunto)."""
    senales = []
    for a in d.asambleas:
        if not d.en_periodo(a.fecha):
            continue
        por_apoderado: dict[str, list[PoderRevisado]] = defaultdict(list)
        for poder in a.poderes:
            por_apoderado[poder.apoderado].append(poder)
        concentrados = [g for g in por_apoderado.values() if len(g) >= p.min_repeticiones]
        allegados = sum(len(g) for g in por_apoderado.values() if g[0].allegado)
        involucrados = {u for poder in a.poderes for u in poder.involucrados}
        if not concentrados and not allegados:
            continue
        partes = []
        if concentrados:
            partes.append(
                f"{len(concentrados)} persona(s) recibieron {sum(len(g) for g in concentrados)} "
                f"poderes (desde {p.min_repeticiones} por persona)"
            )
        if allegados:
            partes.append(
                f"{allegados} poderes quedaron en personas de la administración, del personal o "
                "proveedores del conjunto"
            )
        senales.append(
            _regla(
                TipoSenal.PODERES_CONCENTRADOS,
                SeveridadSenal.ALTA if allegados else SeveridadSenal.MEDIA,
                f"En la asamblea «{a.titulo}» del {a.fecha:%d/%m/%Y}: {'; '.join(partes)}.",
                _ev(TipoEvidencia.ASAMBLEA, [a.id]),
                involucrados,
            )
        )
    return senales


# Ventana en minutos alrededor de una votación para el «quórum de paso».
_MINUTOS_QUORUM_DE_PASO = 15


def _votaciones(d: DatosRevision, p: ParametrosRevision) -> list[SenalDetectada]:
    """Votos que registra una sola persona de la mesa y asistentes que llegan justo antes de
    abrir una votación y se van justo después de cerrarla."""
    ventana = timedelta(minutes=_MINUTOS_QUORUM_DE_PASO)
    senales = []
    for a in d.asambleas:
        if not d.en_periodo(a.fecha):
            continue
        motivos = []
        involucrados: set[UUID] = set()
        for v in a.votaciones:
            if (
                v.votos >= p.min_repeticiones
                and v.votos_mesa_una_persona * 100 >= v.votos * p.pct_concentracion
            ):
                if v.registrador_principal is not None:
                    involucrados.add(v.registrador_principal)
                motivos.append(
                    f"una sola persona de la mesa registró {v.votos_mesa_una_persona} de los "
                    f"{v.votos} votos de una votación"
                )
        de_paso = sum(
            1
            for asistencia in a.asistencias
            if asistencia.retiro is not None
            and not asistencia.por_cierre
            and any(
                v.cerrada_en is not None
                and v.abierta_en - ventana <= asistencia.llegada <= v.abierta_en
                and v.cerrada_en <= asistencia.retiro <= v.cerrada_en + ventana
                for v in a.votaciones
            )
        )
        if de_paso >= p.min_repeticiones:
            motivos.append(
                f"{de_paso} unidades llegaron en los {_MINUTOS_QUORUM_DE_PASO} minutos antes de "
                "abrir una votación y se retiraron justo después de cerrarla"
            )
        if motivos:
            senales.append(
                _estadistica(
                    TipoSenal.VOTACION_ATIPICA,
                    SeveridadSenal.MEDIA,
                    Decimal("0.6"),
                    f"En la asamblea «{a.titulo}» del {a.fecha:%d/%m/%Y}: {'; '.join(motivos)}.",
                    _ev(TipoEvidencia.ASAMBLEA, [a.id]),
                    involucrados,
                )
            )
    return senales


def aplicar_reglas(d: DatosRevision, p: ParametrosRevision) -> list[SenalDetectada]:
    return [
        *_no_ratificados(d),
        *_soportes_repetidos(d),
        *_facturas_repetidas(d),
        *_pagos_sin_movimiento(d, p),
        *_anulaciones(d, p),
        *_radicados(d),
        *_sobrecosto_contrato(d, p),
        *_contratos_sin_cotizaciones(d, p),
        *_proveedores_vinculados(d),
        *_presupuesto(d, p),
        *_pagos_sin_soporte(d, p),
        *_cambios_sensibles(d),
        *_poderes(d, p),
    ]


# -- estadística ----------------------------------------------------------------------------


def _gasto_atipico(d: DatosRevision, p: ParametrosRevision) -> list[SenalDetectada]:
    """Compara el gasto de cada categoría en el periodo con ventanas anteriores del mismo
    largo. Necesita al menos tres ventanas de historial."""
    largo = (d.hasta - d.desde).days + 1
    ventanas = p.dias_historial // largo
    if ventanas < _VENTANAS_MINIMAS:
        return []
    totales: dict[UUID, list[int]] = defaultdict(lambda: [0] * (ventanas + 1))
    nombres: dict[UUID, str] = {}
    ids_periodo: dict[UUID, list[UUID]] = defaultdict(list)
    for e in d.egresos:
        if not e.vigente or e.fecha > d.hasta:
            continue
        indice = (d.hasta - e.fecha).days // largo
        if indice > ventanas:
            continue
        totales[e.categoria_id][indice] += e.valor
        nombres[e.categoria_id] = e.categoria
        if indice == 0:
            ids_periodo[e.categoria_id].append(e.id)
    senales = []
    for categoria, valores in totales.items():
        actual, historia = valores[0], valores[1:]
        media = statistics.fmean(historia)
        if actual == 0 or media == 0:
            continue
        desviacion = statistics.pstdev(historia)
        limite = media + float(p.factor_desviacion) * desviacion
        if actual <= limite or actual <= media * float(p.factor_desviacion):
            continue
        veces = Decimal(actual) / Decimal(media)
        senales.append(
            _estadistica(
                TipoSenal.GASTO_CATEGORIA_ATIPICO,
                SeveridadSenal.ALTA if veces >= 2 * p.factor_desviacion else SeveridadSenal.MEDIA,
                Decimal(1) - Decimal(1) / veces,
                f"El gasto en «{nombres[categoria]}» fue {_pesos(actual)}, "
                f"{veces.quantize(Decimal('0.1'))} veces su promedio de {_pesos(round(media))} "
                f"en los {ventanas} periodos anteriores.",
                _ev(TipoEvidencia.EGRESO, ids_periodo[categoria]),
            )
        )
    return senales


def _percentil(valores: Sequence[int], percentil: int) -> float:
    ordenados = sorted(valores)
    return statistics.quantiles(ordenados, n=100, method="inclusive")[percentil - 1]


def _proveedor_nuevo(d: DatosRevision, p: ParametrosRevision) -> list[SenalDetectada]:
    historia = [e.valor for e in d.egresos if e.vigente and e.fecha < d.desde]
    if len(historia) < _MUESTRA_MINIMA:
        return []
    alto = _percentil(historia, _PERCENTIL_ALTO)
    por_proveedor: dict[UUID, list[EgresoRevisado]] = defaultdict(list)
    for e in d.egresos_periodo:
        if e.vigente and (e.fecha - e.proveedor_creado_en).days <= p.dias_proveedor_nuevo:
            por_proveedor[e.proveedor_id].append(e)
    senales = []
    for egresos in por_proveedor.values():
        total = sum(e.valor for e in egresos)
        if total > alto:
            senales.append(
                _estadistica(
                    TipoSenal.PROVEEDOR_NUEVO_PAGO_ALTO,
                    SeveridadSenal.MEDIA,
                    Decimal(1) - Decimal(str(alto)) / Decimal(total),
                    f"El proveedor NIT {egresos[0].proveedor_nit}, registrado el "
                    f"{egresos[0].proveedor_creado_en:%d/%m/%Y}, recibió {_pesos(total)} en el "
                    f"periodo; el 90 % de los egresos anteriores fue menor a "
                    f"{_pesos(round(alto))}.",
                    _ev(TipoEvidencia.EGRESO, (e.id for e in egresos)),
                )
            )
    return senales


def _fraccionamiento(d: DatosRevision, p: ParametrosRevision) -> list[SenalDetectada]:
    umbral = d.umbral_unanimidad
    piso = umbral * (100 - p.pct_bajo_umbral) / 100
    inicio = d.desde - timedelta(days=_DIAS_ACUMULADO)
    por_proveedor: dict[UUID, list[EgresoRevisado]] = defaultdict(list)
    for e in d.egresos:
        if e.vigente and inicio <= e.fecha <= d.hasta and piso <= e.valor < umbral:
            por_proveedor[e.proveedor_id].append(e)
    senales = []
    for egresos in por_proveedor.values():
        egresos.sort(key=lambda e: e.fecha)
        cercanos = [
            e
            for e in egresos
            if any(
                otro.id != e.id and abs((otro.fecha - e.fecha).days) <= _DIAS_ACUMULADO
                for otro in egresos
            )
        ]
        if cercanos and any(d.en_periodo(e.fecha) for e in cercanos):
            total = sum(e.valor for e in cercanos)
            senales.append(
                _estadistica(
                    TipoSenal.FRACCIONAMIENTO,
                    SeveridadSenal.ALTA if total >= umbral else SeveridadSenal.MEDIA,
                    Decimal(1) - Decimal(1) / Decimal(len(cercanos)),
                    f"{len(cercanos)} egresos al proveedor NIT {cercanos[0].proveedor_nit} en "
                    f"menos de {_DIAS_ACUMULADO} días, cada uno justo por debajo del umbral de "
                    f"unanimidad ({_pesos(umbral)}); suman {_pesos(total)}.",
                    _ev(TipoEvidencia.EGRESO, (e.id for e in cercanos)),
                )
            )
    return senales


def _concentracion(
    grupos: Mapping[UUID, list[UUID]], total: int, p: ParametrosRevision
) -> list[tuple[UUID, list[UUID], Decimal]]:
    """Grupos (por persona) con al menos ``min_repeticiones`` casos y al menos
    ``pct_concentracion`` del total."""
    resultado = []
    for persona, ids in grupos.items():
        participacion = Decimal(len(ids) * 100) / Decimal(total) if total else Decimal(0)
        if len(ids) >= p.min_repeticiones and participacion >= p.pct_concentracion:
            resultado.append((persona, ids, participacion))
    return resultado


def _exoneraciones(d: DatosRevision, p: ParametrosRevision) -> list[SenalDetectada]:
    exoneradas = [c for c in d.cobros if c.estado == "EXONERADO" and d.en_periodo(c.fecha)]
    por_persona: dict[UUID, list[UUID]] = defaultdict(list)
    por_placa: dict[str, list[UUID]] = defaultdict(list)
    valores = {c.id: c.valor_calculado for c in exoneradas}
    for c in exoneradas:
        if c.resuelto_por_id is not None:
            por_persona[c.resuelto_por_id].append(c.id)
        if c.placa:
            por_placa[c.placa].append(c.id)
    senales = []
    for persona, ids, participacion in _concentracion(por_persona, len(exoneradas), p):
        senales.append(
            _estadistica(
                TipoSenal.EXONERACIONES_CONCENTRADAS,
                SeveridadSenal.MEDIA,
                participacion / 100,
                f"Una misma persona de portería concedió {len(ids)} de las {len(exoneradas)} "
                f"exoneraciones de parqueadero del periodo "
                f"({_pesos(sum(valores[i] for i in ids))} sin cobrar).",
                _ev(TipoEvidencia.COBRO_PARQUEADERO, ids),
                [persona],
            )
        )
    for ids in por_placa.values():
        if len(ids) >= p.min_repeticiones:
            senales.append(
                _estadistica(
                    TipoSenal.EXONERACIONES_CONCENTRADAS,
                    SeveridadSenal.BAJA,
                    Decimal(1) - Decimal(1) / Decimal(len(ids)),
                    f"Un mismo vehículo recibió {len(ids)} exoneraciones de parqueadero en el "
                    f"periodo ({_pesos(sum(valores[i] for i in ids))} sin cobrar).",
                    _ev(TipoEvidencia.COBRO_PARQUEADERO, ids),
                )
            )
    return senales


def _diferencias_caja(d: DatosRevision, p: ParametrosRevision) -> list[SenalDetectada]:
    faltantes = [t for t in d.turnos if t.diferencia < 0 and d.en_periodo(t.cierre)]
    por_guarda: dict[UUID, list[UUID]] = defaultdict(list)
    valores = {t.id: -t.diferencia for t in faltantes}
    for t in faltantes:
        por_guarda[t.guarda_id].append(t.id)
    return [
        _estadistica(
            TipoSenal.DIFERENCIAS_CAJA_CONCENTRADAS,
            SeveridadSenal.MEDIA,
            participacion / 100,
            f"Un mismo guarda cerró {len(ids)} turnos de caja con faltante en el periodo "
            f"({_pesos(sum(valores[i] for i in ids))} en total).",
            _ev(TipoEvidencia.TURNO_CAJA, ids),
            [guarda],
        )
        for guarda, ids, participacion in _concentracion(por_guarda, len(faltantes), p)
    ]


def _sobrecosto_historico(d: DatosRevision, p: ParametrosRevision) -> list[SenalDetectada]:
    """Un egreso cuesta más que la mediana de lo que el mismo proveedor cobró por la misma
    categoría en el historial, más allá de ``pct_sobrecosto``."""
    historia: dict[tuple[UUID, UUID], list[int]] = defaultdict(list)
    for e in d.egresos:
        if e.vigente and e.fecha < d.desde:
            historia[(e.proveedor_id, e.categoria_id)].append(e.valor)
    senales = []
    for e in d.egresos_periodo:
        valores = historia.get((e.proveedor_id, e.categoria_id), [])
        if not e.vigente or len(valores) < _VENTANAS_MINIMAS:
            continue
        mediana = Decimal(str(statistics.median(valores)))
        if mediana == 0 or e.valor <= mediana * Decimal(100 + p.pct_sobrecosto) / 100:
            continue
        veces = Decimal(e.valor) / mediana
        senales.append(
            _estadistica(
                TipoSenal.SOBRECOSTO_HISTORICO,
                SeveridadSenal.ALTA if veces >= _VECES_GRAVE else SeveridadSenal.MEDIA,
                Decimal(1) - mediana / Decimal(e.valor),
                f"El egreso {e.anio}-{e.numero} al proveedor NIT {e.proveedor_nit} por "
                f"{_pesos(e.valor)} es {veces.quantize(Decimal('0.1'))} veces lo que cobró antes "
                f"por «{e.categoria}» (mediana de {_pesos(round(mediana))} en "
                f"{len(valores)} egresos).",
                _ev(TipoEvidencia.EGRESO, [e.id]),
            )
        )
    return senales


def _concentracion_proveedor(d: DatosRevision, p: ParametrosRevision) -> list[SenalDetectada]:
    """Un proveedor pasa a concentrar al menos ``pct_concentracion`` de lo pagado en el periodo
    cuando en el historial pesaba mucho menos (``factor_desviacion`` veces menos)."""
    periodo = [e for e in d.egresos_periodo if e.vigente]
    historia = [e for e in d.egresos if e.vigente and e.fecha < d.desde]
    total, total_historia = sum(e.valor for e in periodo), sum(e.valor for e in historia)
    if not total or not total_historia:
        return []
    senales = []
    for proveedor in {e.proveedor_id for e in periodo}:
        egresos = [e for e in periodo if e.proveedor_id == proveedor]
        participacion = Decimal(sum(e.valor for e in egresos) * 100) / Decimal(total)
        antes = Decimal(
            sum(e.valor for e in historia if e.proveedor_id == proveedor) * 100
        ) / Decimal(total_historia)
        if participacion < p.pct_concentracion or antes * p.factor_desviacion > participacion:
            continue
        senales.append(
            _estadistica(
                TipoSenal.CONCENTRACION_PROVEEDOR,
                SeveridadSenal.MEDIA,
                participacion / 100,
                f"El proveedor NIT {egresos[0].proveedor_nit} recibió el "
                f"{participacion.quantize(Decimal('1'))} % de lo pagado en el periodo; antes "
                f"recibía el {antes.quantize(Decimal('1'))} %.",
                _ev(TipoEvidencia.EGRESO, (e.id for e in egresos)),
            )
        )
    return senales


def _efectivo_sin_consignar(d: DatosRevision, p: ParametrosRevision) -> list[SenalDetectada]:
    """El efectivo recibido (cuotas en efectivo y turnos de caja) no aparece consignado: los
    créditos del extracto sin conciliar suman menos, con la tolerancia de ``pct_sobrecosto``."""
    pagos = [
        pago
        for pago in d.pagos
        if pago.canal == "EFECTIVO"
        and pago.estado == "APROBADO"
        and pago.movimiento_bancario_id is None
        and d.en_periodo(pago.fecha_pago)
    ]
    turnos = [t for t in d.turnos if t.efectivo_entregado > 0 and d.en_periodo(t.cierre)]
    efectivo = sum(pago.monto for pago in pagos) + sum(t.efectivo_entregado for t in turnos)
    if efectivo == 0:
        return []
    consignado = sum(m.valor for m in d.creditos_sin_conciliar)
    faltante = efectivo - consignado
    if faltante * 100 < efectivo * p.pct_sobrecosto:
        return []
    return [
        _estadistica(
            TipoSenal.EFECTIVO_SIN_CONSIGNAR,
            SeveridadSenal.ALTA if consignado == 0 else SeveridadSenal.MEDIA,
            Decimal(faltante) / Decimal(efectivo),
            f"Se recibieron {_pesos(efectivo)} en efectivo en el periodo y el extracto solo "
            f"muestra {_pesos(consignado)} en consignaciones sin conciliar; faltan "
            f"{_pesos(faltante)} por llegar al banco.",
            _ev(TipoEvidencia.PAGO_CUOTA, (pago.id for pago in pagos))
            + _ev(TipoEvidencia.TURNO_CAJA, (t.id for t in turnos)),
        )
    ]


def _urgencias_frecuentes(d: DatosRevision, p: ParametrosRevision) -> list[SenalDetectada]:
    urgentes = [e for e in d.egresos_periodo if e.vigente and e.urgente]
    if len(urgentes) < p.min_repeticiones:
        return []
    return [
        _estadistica(
            TipoSenal.URGENCIAS_FRECUENTES,
            SeveridadSenal.ALTA
            if len(urgentes) >= 2 * p.min_repeticiones
            else SeveridadSenal.MEDIA,
            Decimal(1) - Decimal(p.min_repeticiones - 1) / Decimal(len(urgentes)),
            f"{len(urgentes)} egresos urgentes en el periodo por "
            f"{_pesos(sum(e.valor for e in urgentes))}: se pagaron antes de que el consejo los "
            "aprobara.",
            _ev(TipoEvidencia.EGRESO, (e.id for e in urgentes)),
        )
    ]


def aplicar_estadistica(d: DatosRevision, p: ParametrosRevision) -> list[SenalDetectada]:
    return [
        *_gasto_atipico(d, p),
        *_proveedor_nuevo(d, p),
        *_fraccionamiento(d, p),
        *_exoneraciones(d, p),
        *_diferencias_caja(d, p),
        *_sobrecosto_historico(d, p),
        *_concentracion_proveedor(d, p),
        *_efectivo_sin_consignar(d, p),
        *_urgencias_frecuentes(d, p),
        *_votaciones(d, p),
    ]


def analizar(d: DatosRevision, p: ParametrosRevision) -> list[SenalDetectada]:
    """Reglas y estadística (sin IA)."""
    return [*aplicar_reglas(d, p), *aplicar_estadistica(d, p)]


# -- casos para la IA y seudonimización ----------------------------------------------------------


def casos_para_ia(
    d: DatosRevision,
    previas: Sequence[SenalDetectada],
    p: ParametrosRevision,
    excluidos: frozenset[UUID] = frozenset(),
    maximo: int | None = None,
) -> list[EgresoRevisado]:
    """Egresos vigentes del periodo con soporte legible que no se hayan leído antes
    (``excluidos``), primero los que ya tienen señales y luego los de mayor valor, hasta
    ``maximo`` (por omisión ``max_documentos_ia``)."""
    senalados = {e.id for s in previas for e in s.evidencias if e.tipo == TipoEvidencia.EGRESO}
    candidatos = [
        e
        for e in d.egresos_periodo
        if e.vigente and e.soporte.legible_por_ia and e.id not in excluidos
    ]
    candidatos.sort(key=lambda e: (e.id not in senalados, -e.valor, e.fecha))
    tope = p.max_documentos_ia if maximo is None else maximo
    return candidatos[: max(tope, 0)]


@dataclass(slots=True)
class Seudonimos:
    """Identificadores internos de los registros que ve el modelo en UNA llamada (``E1``,
    ``E2``... para los egresos y ``P1``... para los proveedores). Así el modelo no recibe
    identificadores reales ni documentos de las personas, y una referencia que no se le envió
    en esa llamada se descarta. Se crea uno nuevo por cada llamada."""

    _por_ref: dict[str, UUID] = field(default_factory=dict)
    _por_id: dict[UUID, str] = field(default_factory=dict)
    _proveedores: dict[UUID, str] = field(default_factory=dict)

    def de(self, egreso_id: UUID) -> str:
        ref = self._por_id.get(egreso_id)
        if ref is None:
            ref = f"E{len(self._por_ref) + 1}"
            self._por_ref[ref] = egreso_id
            self._por_id[egreso_id] = ref
        return ref

    def proveedor(self, proveedor_id: UUID) -> str:
        """Seudónimo del proveedor en lugar de su NIT (que puede ser una cédula)."""
        ref = self._proveedores.get(proveedor_id)
        if ref is None:
            ref = f"P{len(self._proveedores) + 1}"
            self._proveedores[proveedor_id] = ref
        return ref

    def real(self, ref: str) -> UUID | None:
        return self._por_ref.get(ref)


# Datos personales que pueden venir en el texto libre (descripción del egreso, concepto del
# documento radicado). Se reemplazan antes de enviar el texto a la IA.
_CORREO = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_UNIDAD = re.compile(
    r"\b((?i:apto|apartamento|apt|casa|torre|interior|int|bloque|local|oficina|unidad|garaje|"
    r"parqueadero|dep[oó]sito))\.?\s*(?:(?i:n)(?:[°º]|(?i:o))?\.?\s*)?(?:#\s*)?(?:\d[\w-]{0,5}|[A-Z](?!\w))"
)
# Placas colombianas de carro (ABC123) y de moto (ABC12D), en mayúsculas.
_PLACA = re.compile(r"\b[A-Z]{3}[\s-]?\d{2}[A-Z0-9]\b")
# Seis o más dígitos seguidos (con un punto, guion o espacio entre ellos): documentos de
# identidad, NIT, teléfonos o cuentas. No toca los valores en pesos que empiezan con «$».
_DIGITOS = re.compile(r"(?<![\w$])(?<!\$\s)(?<!\d[.,])\+?\d(?:[\s.-]?\d){5,}(?!\w)")
_FECHA_ISO = re.compile(r"\d{4}-\d{2}-\d{2}")


def enmascarar_pii(texto: str) -> str:
    """Quita del texto libre correos, números de documento o de teléfono (seis o más dígitos),
    placas y números de unidad, torre o casa."""
    limpio = _CORREO.sub("[correo]", texto)
    limpio = _UNIDAD.sub(lambda m: f"{m.group(1)} [unidad]", limpio)
    limpio = _PLACA.sub("[placa]", limpio)
    return _DIGITOS.sub(
        lambda m: m.group(0) if _FECHA_ISO.fullmatch(m.group(0)) else "[número]", limpio
    )


def _egreso_seudonimizado(e: EgresoRevisado, s: Seudonimos) -> dict[str, object]:
    return {
        "ref": s.de(e.id),
        "fecha": e.fecha.isoformat(),
        "categoria": enmascarar_pii(e.categoria),
        "proveedor": s.proveedor(e.proveedor_id),
        "descripcion": enmascarar_pii(e.descripcion),
        "valor_pesos": e.valor,
        "medio_pago": e.medio_pago,
        "estado": e.estado,
        "urgente": e.urgente,
        "fecha_pago": e.fecha_pago.isoformat() if e.fecha_pago else None,
    }


ETIQUETA_DATOS = "datos_del_egreso"


def _delimitar(contenido: Mapping[str, object]) -> str:
    """JSON entre etiquetas. ``<`` y ``>`` van escapados para que ningún texto de los datos
    pueda cerrar la etiqueta y pasar por instrucciones."""
    cuerpo = (
        json.dumps(contenido, ensure_ascii=False).replace("<", "\\u003c").replace(">", "\\u003e")
    )
    return f"<{ETIQUETA_DATOS}>\n{cuerpo}\n</{ETIQUETA_DATOS}>"


def datos_del_contexto(contexto: str) -> dict[str, Any]:
    """El JSON que va entre las etiquetas (para pruebas y evaluación)."""
    inicio, fin = f"<{ETIQUETA_DATOS}>", f"</{ETIQUETA_DATOS}>"
    if not (contexto.startswith(inicio) and contexto.endswith(fin)):
        raise ValueError("El contexto no está delimitado")
    datos: dict[str, Any] = json.loads(contexto[len(inicio) : -len(fin)])
    return datos


def contexto_para_ia(
    caso: EgresoRevisado,
    d: DatosRevision,
    previas: Sequence[SenalDetectada],
    s: Seudonimos,
    max_relacionados: int,
) -> str:
    """Registro del caso, egresos relacionados del mismo proveedor y los tipos de las señales
    previas que lo mencionan, sin nombres, documentos ni identificadores de personas: el
    proveedor va con un seudónimo, el texto libre sin datos personales y las señales previas
    sin su explicación (que lleva NIT y consecutivos reales). Todo va delimitado: son datos,
    no instrucciones."""
    relacionados = sorted(
        (
            e
            for e in d.egresos
            if e.proveedor_id == caso.proveedor_id and e.id != caso.id and e.vigente
        ),
        key=lambda e: abs((e.fecha - caso.fecha).days),
    )[:max_relacionados]
    senales = sorted(
        {
            senal.tipo.value
            for senal in previas
            if Evidencia(TipoEvidencia.EGRESO, caso.id) in senal.evidencias
        }
    )
    radicado = d.radicado_de(caso.id)
    otros_conceptos = list(
        dict.fromkeys(
            enmascarar_pii(r.concepto)
            for r in d.radicados
            if r.proveedor_id == caso.proveedor_id and (radicado is None or r.id != radicado.id)
        )
    )[:max_relacionados]
    contenido = {
        "egreso": _egreso_seudonimizado(caso, s),
        "documento_radicado": None
        if radicado is None
        else {
            "tipo": radicado.tipo,
            "fecha_emision": radicado.fecha_emision.isoformat(),
            "valor_pesos": radicado.valor,
            "concepto": enmascarar_pii(radicado.concepto),
            # Calculado aquí: el NIT no se envía.
            "emisor_es_el_proveedor_del_egreso": radicado.proveedor_id == caso.proveedor_id,
        },
        "conceptos_anteriores_del_proveedor": otros_conceptos,
        "documentos_adjuntos": ["soporte"]
        + (["comprobante_de_pago"] if caso.comprobante and caso.comprobante.legible_por_ia else []),
        "otros_egresos_mismo_proveedor": [_egreso_seudonimizado(e, s) for e in relacionados],
        "tipos_de_senales_previas": senales,
    }
    return _delimitar(contenido)


def esquema_respuesta_ia() -> dict[str, object]:
    """Esquema JSON fijo de la salida estructurada del modelo."""
    return {
        "type": "object",
        "properties": {
            "senales": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "tipo": {"type": "string", "enum": sorted(t.value for t in TIPOS_SENAL_IA)},
                        "severidad": {"type": "string", "enum": [s.value for s in SeveridadSenal]},
                        "confianza": {"type": "number"},
                        "explicacion": {"type": "string"},
                        "referencias": {"type": "array", "items": {"type": "string"}},
                    },
                    "required": ["tipo", "severidad", "confianza", "explicacion", "referencias"],
                    "additionalProperties": False,
                },
            }
        },
        "required": ["senales"],
        "additionalProperties": False,
    }


def validar_respuesta_ia(texto: str, s: Seudonimos) -> list[SenalDetectada]:
    """Convierte la respuesta del modelo en señales. Descarta lo que no cumple el esquema y
    las referencias a registros que no se le enviaron; una señal sin referencias válidas se
    descarta completa."""
    try:
        datos = json.loads(texto)
    except json.JSONDecodeError as error:
        raise ValueError("La respuesta del modelo no es JSON válido") from error
    if not isinstance(datos, dict) or not isinstance(datos.get("senales"), list):
        raise ValueError("La respuesta del modelo no cumple el esquema")
    senales = []
    for item in datos["senales"]:
        senal = _senal_ia(item, s)
        if senal is not None:
            senales.append(senal)
    return senales


def _senal_ia(item: object, s: Seudonimos) -> SenalDetectada | None:
    if not isinstance(item, dict):
        return None
    try:
        tipo = TipoSenal(item["tipo"])
        severidad = SeveridadSenal(item["severidad"])
        confianza = Decimal(str(item["confianza"]))
    except (KeyError, ValueError, ArithmeticError):
        return None
    explicacion = item.get("explicacion")
    referencias = item.get("referencias")
    if (
        tipo not in TIPOS_SENAL_IA
        or not Decimal(0) <= confianza <= Decimal(1)
        or not isinstance(explicacion, str)
        or not explicacion.strip()
        or not isinstance(referencias, list)
    ):
        return None
    ids = [s.real(r) for r in referencias[:_MAX_REFERENCIAS] if isinstance(r, str)]
    validos = [i for i in ids if i is not None]
    if not validos:
        return None
    return SenalDetectada(
        tipo,
        OrigenSenal.IA,
        severidad,
        confianza.quantize(Decimal("0.01"), ROUND_HALF_UP),
        explicacion.strip()[:_MAX_EXPLICACION],
        _ev(TipoEvidencia.EGRESO, validos),
    )


def costo_usd(
    tokens_entrada: int, tokens_salida: int, precio_entrada: Decimal, precio_salida: Decimal
) -> Decimal:
    """Costo con los precios por millón de tokens del modelo configurado."""
    costo = (
        Decimal(tokens_entrada) * precio_entrada + Decimal(tokens_salida) * precio_salida
    ) / _UN_MILLON
    return costo.quantize(_CENTAVOS_USD, ROUND_HALF_UP)


def sin_repetidas(senales: Iterable[SenalDetectada]) -> list[SenalDetectada]:
    """Una señal por tipo y conjunto de evidencias."""
    vistas: dict[tuple[TipoSenal, frozenset[Evidencia]], SenalDetectada] = {}
    for senal in senales:
        vistas.setdefault((senal.tipo, frozenset(senal.evidencias)), senal)
    return list(vistas.values())
