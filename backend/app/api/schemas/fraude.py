"""Esquemas de la revisión de fraude con IA: habilitación y revisiones (SUPER_ADMIN) y la
bandeja de señales (consejo, auditor y revisor fiscal)."""

from datetime import date, datetime
from decimal import Decimal
from typing import Annotated
from uuid import UUID

from pydantic import Field, StringConstraints

from app.api.schemas.base import Esquema
from app.api.schemas.transparencia import EvidenciaEsquema
from app.application.fraude import EstadoHabilitacion
from app.domain.enums import (
    AccionVigilancia,
    EstadoRevisionIA,
    EstadoSenal,
    FrecuenciaRevision,
    OrigenSenal,
    SeveridadHallazgo,
    SeveridadSenal,
    TipoSenal,
)
from app.domain.fraude import (
    ConsumoMensual,
    EntradaBitacora,
    ParametrosRevision,
    RevisionIA,
    SenalRiesgo,
)

Motivo = Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=500)]


class ParametrosRevisionEsquema(Esquema):
    """Los rangos válidos los valida el dominio (y la base de datos)."""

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

    def a_dominio(self) -> ParametrosRevision:
        return ParametrosRevision(
            dias_historial=self.dias_historial,
            factor_desviacion=self.factor_desviacion,
            pct_bajo_umbral=self.pct_bajo_umbral,
            dias_proveedor_nuevo=self.dias_proveedor_nuevo,
            min_repeticiones=self.min_repeticiones,
            pct_concentracion=self.pct_concentracion,
            dias_sin_movimiento=self.dias_sin_movimiento,
            max_documentos_ia=self.max_documentos_ia,
            pct_sobrecosto=self.pct_sobrecosto,
            min_cotizaciones=self.min_cotizaciones,
        )

    @classmethod
    def desde(cls, p: ParametrosRevision) -> "ParametrosRevisionEsquema":
        return cls(
            dias_historial=p.dias_historial,
            factor_desviacion=p.factor_desviacion,
            pct_bajo_umbral=p.pct_bajo_umbral,
            dias_proveedor_nuevo=p.dias_proveedor_nuevo,
            min_repeticiones=p.min_repeticiones,
            pct_concentracion=p.pct_concentracion,
            dias_sin_movimiento=p.dias_sin_movimiento,
            max_documentos_ia=p.max_documentos_ia,
            pct_sobrecosto=p.pct_sobrecosto,
            min_cotizaciones=p.min_cotizaciones,
        )


class EstadoIASalida(Esquema):
    """Si la plataforma tiene configurado el modelo (sin él no se puede habilitar)."""

    configurada: bool
    modelo: str | None


class HabilitacionIAEntrada(Esquema):
    motivo: Motivo
    limite_mensual_usd: Decimal = Field(gt=0, max_digits=10, decimal_places=2)
    frecuencia: FrecuenciaRevision
    # Sin parámetros se conservan los actuales o, la primera vez, los iniciales.
    parametros: ParametrosRevisionEsquema | None = None


class HabilitacionIASalida(Esquema):
    conjunto_id: UUID
    conjunto_nombre: str
    habilitada: bool
    habilitada_en: datetime
    motivo: str
    limite_mensual_usd: Decimal
    frecuencia: FrecuenciaRevision
    parametros: ParametrosRevisionEsquema
    version_reglas: str
    deshabilitada_en: datetime | None
    motivo_deshabilitacion: str | None
    costo_mes_usd: Decimal

    @classmethod
    def desde(cls, e: EstadoHabilitacion) -> "HabilitacionIASalida":
        h = e.habilitacion
        return cls(
            conjunto_id=h.conjunto_id,
            conjunto_nombre=h.conjunto_nombre,
            habilitada=h.habilitada,
            habilitada_en=h.habilitada_en,
            motivo=h.motivo,
            limite_mensual_usd=h.limite_mensual_usd,
            frecuencia=h.frecuencia,
            parametros=ParametrosRevisionEsquema.desde(h.parametros),
            version_reglas=h.parametros.version(),
            deshabilitada_en=h.deshabilitada_en,
            motivo_deshabilitacion=h.motivo_deshabilitacion,
            costo_mes_usd=e.costo_mes_usd,
        )


class DeshabilitacionIAEntrada(Esquema):
    motivo: Motivo


class EntradaBitacoraSalida(Esquema):
    """Activaciones, cambios, apagados y pausas por tope. La fecha es `registradaEn`."""

    id: int
    accion: AccionVigilancia
    motivo: str | None
    limite_mensual_usd: Decimal | None
    frecuencia: FrecuenciaRevision | None
    mes: str | None
    costo_mes_usd: Decimal | None
    registrada_por_nombre: str | None
    registrada_en: datetime

    @classmethod
    def desde(cls, e: EntradaBitacora) -> "EntradaBitacoraSalida":
        return cls(
            id=e.id,
            accion=e.accion,
            motivo=e.motivo,
            limite_mensual_usd=e.limite_mensual_usd,
            frecuencia=e.frecuencia,
            mes=e.mes,
            costo_mes_usd=e.costo_mes_usd,
            registrada_por_nombre=e.registrada_por_nombre,
            registrada_en=e.registrada_en,
        )


class ConsumoMensualSalida(Esquema):
    conjunto_id: UUID
    conjunto_nombre: str
    mes: str
    revisiones: int
    documentos_leidos: int
    tokens_entrada: int
    tokens_salida: int
    costo_usd: Decimal

    @classmethod
    def desde(cls, c: ConsumoMensual) -> "ConsumoMensualSalida":
        return cls(
            conjunto_id=c.conjunto_id,
            conjunto_nombre=c.conjunto_nombre,
            mes=c.mes,
            revisiones=c.revisiones,
            documentos_leidos=c.documentos_leidos,
            tokens_entrada=c.tokens_entrada,
            tokens_salida=c.tokens_salida,
            costo_usd=c.costo_usd,
        )


class DisponibilidadSenalesSalida(Esquema):
    """Solo existe con la vigilancia encendida (si no, 404)."""

    puede_revisar: bool


class RevisionManualEntrada(Esquema):
    desde: date
    hasta: date


class RevisionIASalida(Esquema):
    """Estado y costo de la revisión. No incluye el contenido de las señales."""

    id: UUID
    conjunto_id: UUID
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
    # Casos con señales de reglas o estadística en los que la IA no encontró nada.
    casos_ia_sin_senal: int

    @classmethod
    def desde(cls, r: RevisionIA) -> "RevisionIASalida":
        return cls(
            id=r.id,
            conjunto_id=r.conjunto_id,
            periodo_desde=r.periodo_desde,
            periodo_hasta=r.periodo_hasta,
            estado=r.estado,
            manual=r.manual,
            registros_revisados=r.registros_revisados,
            documentos_leidos=r.documentos_leidos,
            tokens_entrada=r.tokens_entrada,
            tokens_salida=r.tokens_salida,
            costo_estimado_usd=r.costo_estimado_usd,
            version_reglas=r.version_reglas,
            version_prompt=r.version_prompt,
            modelo=r.modelo,
            limite_alcanzado=r.limite_alcanzado,
            error=r.error,
            intentos=r.intentos,
            senales=r.senales,
            encolada_en=r.encolada_en,
            iniciada_en=r.iniciada_en,
            terminada_en=r.terminada_en,
            casos_ia_sin_senal=r.casos_ia_sin_senal,
        )


class SenalSalida(Esquema):
    id: UUID
    numero: int
    tipo: TipoSenal
    origen: OrigenSenal
    severidad: SeveridadSenal
    confianza: Decimal
    explicacion: str
    evidencias: list[EvidenciaEsquema]
    estado: EstadoSenal
    periodo_desde: date
    periodo_hasta: date
    creada_en: datetime
    revisada_por_nombre: str | None
    revisada_en: datetime | None
    motivo_descarte: str | None
    hallazgo_id: UUID | None

    @classmethod
    def desde(cls, s: SenalRiesgo) -> "SenalSalida":
        return cls(
            id=s.id,
            numero=s.numero,
            tipo=s.tipo,
            origen=s.origen,
            severidad=s.severidad,
            confianza=s.confianza,
            explicacion=s.explicacion,
            evidencias=[EvidenciaEsquema(tipo=e.tipo, id=e.id) for e in s.evidencias],
            estado=s.estado,
            periodo_desde=s.periodo_desde,
            periodo_hasta=s.periodo_hasta,
            creada_en=s.creada_en,
            revisada_por_nombre=s.revisada_por_nombre,
            revisada_en=s.revisada_en,
            motivo_descarte=s.motivo_descarte,
            hallazgo_id=s.hallazgo_id,
        )


class DescarteSenalEntrada(Esquema):
    motivo: Motivo


class ConversionSenalEntrada(Esquema):
    titulo: str = Field(min_length=1, max_length=150)
    descripcion: str = Field(min_length=1, max_length=20_000)
    severidad: SeveridadHallazgo
