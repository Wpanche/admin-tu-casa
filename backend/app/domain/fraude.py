"""Revisión de fraude (sección 6.17): reglas exactas, estadística sobre el historial del propio
conjunto, seudonimización de lo que se envía a la IA y validación de su respuesta.

Todo es puro: recibe una foto de los datos del periodo (``DatosRevision``) y los parámetros de
la habilitación, y devuelve señales. La IA no acusa ni decide: cada señal la revisa una persona.
"""

import hashlib
import json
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
VERSION_MOTOR = "motor-1"
# Versión de las instrucciones que recibe el modelo (``instrucciones_ia``).
VERSION_INSTRUCCIONES = "instrucciones-1"

_UN_MILLON = Decimal(1_000_000)
_CENTAVOS_USD = Decimal("0.000001")
_MAX_EXPLICACION = 2000
_MAX_REFERENCIAS = 20
# Ventana con la que se agrupan egresos al mismo proveedor (la misma de la regla de unanimidad).
_DIAS_ACUMULADO = 30
_VENTANAS_MINIMAS = 3
_MUESTRA_MINIMA = 5
_PERCENTIL_ALTO = 90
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


@dataclass(frozen=True, slots=True)
class SenalDetectada:
    tipo: TipoSenal
    origen: OrigenSenal
    severidad: SeveridadSenal
    confianza: Decimal
    explicacion: str
    evidencias: tuple[Evidencia, ...]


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
        )


def _pesos(valor: int) -> str:
    return f"${valor:,.0f}".replace(",", ".")


def _ev(tipo: TipoEvidencia, ids: Iterable[UUID]) -> tuple[Evidencia, ...]:
    return tuple(dict.fromkeys(Evidencia(tipo, i) for i in ids))


def _regla(
    tipo: TipoSenal, severidad: SeveridadSenal, texto: str, ev: Sequence[Evidencia]
) -> SenalDetectada:
    return SenalDetectada(tipo, OrigenSenal.REGLA, severidad, Decimal(1), texto, tuple(ev))


def _estadistica(
    tipo: TipoSenal,
    severidad: SeveridadSenal,
    confianza: Decimal,
    texto: str,
    ev: Sequence[Evidencia],
) -> SenalDetectada:
    confianza = min(max(confianza, Decimal(0)), Decimal("0.99"))
    return SenalDetectada(
        tipo,
        OrigenSenal.ESTADISTICA,
        severidad,
        confianza.quantize(Decimal("0.01"), ROUND_HALF_UP),
        texto,
        tuple(ev),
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
    por_hash: dict[str, list[EgresoRevisado]] = defaultdict(list)
    for e in d.egresos:
        if e.vigente:
            por_hash[e.soporte.hash_sha256].append(e)
            if e.comprobante is not None:
                por_hash[e.comprobante.hash_sha256].append(e)
    senales = []
    for grupo in por_hash.values():
        unicos = list(dict.fromkeys(grupo))
        if len(unicos) > 1 and any(d.en_periodo(e.fecha) for e in unicos):
            numeros = ", ".join(f"{e.anio}-{e.numero}" for e in unicos)
            senales.append(
                _regla(
                    TipoSenal.SOPORTE_REPETIDO,
                    SeveridadSenal.ALTA,
                    f"El mismo archivo de soporte o comprobante respalda los egresos {numeros}.",
                    _ev(TipoEvidencia.EGRESO, (e.id for e in unicos)),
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
        if (
            pago.estado == "ANULADO"
            and pago.resuelto_por_id is not None
            and pago.resuelto_en
            and d.en_periodo(pago.resuelto_en)
        ):
            pagos[pago.resuelto_por_id].append(pago.id)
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
    grupos: Mapping[Any, list[UUID]], total: int, p: ParametrosRevision
) -> list[tuple[list[UUID], Decimal]]:
    """Grupos con al menos ``min_repeticiones`` casos y al menos ``pct_concentracion`` del
    total."""
    resultado = []
    for ids in grupos.values():
        participacion = Decimal(len(ids) * 100) / Decimal(total) if total else Decimal(0)
        if len(ids) >= p.min_repeticiones and participacion >= p.pct_concentracion:
            resultado.append((ids, participacion))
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
    for ids, participacion in _concentracion(por_persona, len(exoneradas), p):
        senales.append(
            _estadistica(
                TipoSenal.EXONERACIONES_CONCENTRADAS,
                SeveridadSenal.MEDIA,
                participacion / 100,
                f"Una misma persona de portería concedió {len(ids)} de las {len(exoneradas)} "
                f"exoneraciones de parqueadero del periodo "
                f"({_pesos(sum(valores[i] for i in ids))} sin cobrar).",
                _ev(TipoEvidencia.COBRO_PARQUEADERO, ids),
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
        )
        for ids, participacion in _concentracion(por_guarda, len(faltantes), p)
    ]


def aplicar_estadistica(d: DatosRevision, p: ParametrosRevision) -> list[SenalDetectada]:
    return [
        *_gasto_atipico(d, p),
        *_proveedor_nuevo(d, p),
        *_fraccionamiento(d, p),
        *_exoneraciones(d, p),
        *_diferencias_caja(d, p),
    ]


def analizar(d: DatosRevision, p: ParametrosRevision) -> list[SenalDetectada]:
    """Reglas y estadística (sin IA)."""
    return [*aplicar_reglas(d, p), *aplicar_estadistica(d, p)]


# -- casos para la IA y seudonimización ----------------------------------------------------------


def casos_para_ia(
    d: DatosRevision, previas: Sequence[SenalDetectada], p: ParametrosRevision
) -> list[EgresoRevisado]:
    """Egresos vigentes del periodo con soporte legible, primero los que ya tienen señales y
    luego los de mayor valor, hasta ``max_documentos_ia``."""
    senalados = {e.id for s in previas for e in s.evidencias if e.tipo == TipoEvidencia.EGRESO}
    candidatos = [e for e in d.egresos_periodo if e.vigente and e.soporte.legible_por_ia]
    candidatos.sort(key=lambda e: (e.id not in senalados, -e.valor, e.fecha))
    return candidatos[: p.max_documentos_ia]


@dataclass(slots=True)
class Seudonimos:
    """Identificadores internos de los registros que ve el modelo (``E1``, ``E2``...). Así el
    modelo no recibe identificadores reales ni datos de las personas, y una referencia que no
    está aquí se descarta."""

    _por_ref: dict[str, UUID] = field(default_factory=dict)
    _por_id: dict[UUID, str] = field(default_factory=dict)

    def de(self, egreso_id: UUID) -> str:
        ref = self._por_id.get(egreso_id)
        if ref is None:
            ref = f"E{len(self._por_ref) + 1}"
            self._por_ref[ref] = egreso_id
            self._por_id[egreso_id] = ref
        return ref

    def real(self, ref: str) -> UUID | None:
        return self._por_ref.get(ref)


def _egreso_seudonimizado(e: EgresoRevisado, s: Seudonimos) -> dict[str, object]:
    return {
        "ref": s.de(e.id),
        "fecha": e.fecha.isoformat(),
        "categoria": e.categoria,
        "proveedor_nit": e.proveedor_nit,
        "descripcion": e.descripcion,
        "valor_pesos": e.valor,
        "medio_pago": e.medio_pago,
        "estado": e.estado,
        "urgente": e.urgente,
        "fecha_pago": e.fecha_pago.isoformat() if e.fecha_pago else None,
    }


def contexto_para_ia(
    caso: EgresoRevisado,
    d: DatosRevision,
    previas: Sequence[SenalDetectada],
    s: Seudonimos,
    max_relacionados: int,
) -> str:
    """Registro del caso, egresos relacionados del mismo proveedor y señales previas que lo
    mencionan, sin nombres ni identificadores de personas."""
    relacionados = sorted(
        (
            e
            for e in d.egresos
            if e.proveedor_id == caso.proveedor_id and e.id != caso.id and e.vigente
        ),
        key=lambda e: abs((e.fecha - caso.fecha).days),
    )[:max_relacionados]
    senales = [
        {"tipo": senal.tipo.value, "explicacion": senal.explicacion}
        for senal in previas
        if Evidencia(TipoEvidencia.EGRESO, caso.id) in senal.evidencias
    ]
    contenido = {
        "egreso": _egreso_seudonimizado(caso, s),
        "documentos_adjuntos": ["soporte"]
        + (["comprobante_de_pago"] if caso.comprobante and caso.comprobante.legible_por_ia else []),
        "otros_egresos_mismo_proveedor": [_egreso_seudonimizado(e, s) for e in relacionados],
        "senales_previas": senales,
    }
    return json.dumps(contenido, ensure_ascii=False)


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
