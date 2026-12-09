"""Entidades de la Fase 7: egresos con aprobación del consejo, propietarios auditores,
hallazgos, accesos a datos sensibles, alertas de control, contabilidad e informes."""

import hashlib
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from typing import Protocol
from uuid import UUID

from app.domain.entidades import ContextoConjunto
from app.domain.enums import (
    ROLES_DE_CONTROL,
    DecisionVoto,
    EstadoCompromisoSorteo,
    EstadoEgreso,
    EstadoFactura,
    EstadoHallazgo,
    EstadoNotaCredito,
    EstadoTurnoAuditoria,
    FormatoContable,
    MedioPagoEgreso,
    MedioPagoFactura,
    ModoFacturacion,
    OrigenFactura,
    OrigenMapeo,
    ReglaAprobacion,
    Rol,
    SeveridadHallazgo,
    TipoAlertaControl,
    TipoComprobante,
    TipoEvidencia,
    TipoInforme,
)
from app.domain.sorteos import unir

# -- egresos ---------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ConfiguracionEgresos:
    conjunto_id: UUID
    umbral_unanimidad: int
    dias_recordatorio: int
    permite_urgentes: bool
    tope_urgente: int
    # Días antes del vencimiento de un documento radicado en que se avisa (0 = no avisar).
    dias_aviso_vencimiento: int = 3
    # Licitaciones: propuestas mínimas y valor desde el que, con menos, se justifica ante el
    # consejo.
    licitacion_min_propuestas: int = 3
    umbral_licitacion: int = 5_000_000


@dataclass(frozen=True, slots=True)
class DatosCategoriaEgreso:
    nombre: str
    activa: bool
    # Presupuesto anual por año.
    presupuestos: Mapping[int, int] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class CategoriaEgreso:
    id: UUID
    conjunto_id: UUID
    datos: DatosCategoriaEgreso


@dataclass(frozen=True, slots=True)
class DatosEgreso:
    fecha: date
    categoria_id: UUID
    proveedor_id: UUID
    contrato_id: UUID | None
    descripcion: str
    valor: int
    medio_pago: MedioPagoEgreso


@dataclass(frozen=True, slots=True)
class NuevoEgreso:
    conjunto_id: UUID
    datos: DatosEgreso
    soporte_archivo_id: UUID
    registrado_por_id: UUID
    registrado_en: datetime


@dataclass(frozen=True, slots=True)
class Egreso:
    id: UUID
    conjunto_id: UUID
    anio: int
    numero: int
    datos: DatosEgreso
    categoria_nombre: str
    proveedor_nombre: str
    proveedor_nit: str
    soporte_archivo_id: UUID
    soporte_hash: str
    comprobante_archivo_id: UUID | None
    movimiento_bancario_id: UUID | None
    urgente: bool
    motivo_urgencia: str | None
    regla_aprobacion: ReglaAprobacion | None
    aprobadores_requeridos: tuple[UUID, ...]
    valor_acumulado: int | None
    estado: EstadoEgreso
    enviado_en: datetime | None
    recordado_en: datetime | None
    resuelto_en: datetime | None
    fecha_pago: date | None
    pagado_en: datetime | None
    pagado_por_id: UUID | None
    # Lo que el conjunto retuvo al pagar (retención en la fuente, ICA...): el banco debita el
    # valor menos las retenciones.
    retenciones: int
    motivo_anulacion: str | None
    anulado_en: datetime | None
    registrado_por_id: UUID
    registrado_por_nombre: str
    registrado_en: datetime


@dataclass(frozen=True, slots=True)
class EnvioEgreso:
    """Lo que se fija al enviar un egreso a aprobación (o a ratificación si es urgente)."""

    estado: EstadoEgreso
    regla: ReglaAprobacion
    aprobadores: tuple[UUID, ...]
    valor_acumulado: int
    urgente: bool
    motivo_urgencia: str | None
    cuando: datetime


@dataclass(frozen=True, slots=True)
class PagoEgreso:
    fecha_pago: date
    comprobante_archivo_id: UUID
    movimiento_bancario_id: UUID | None
    retenciones: int
    pagado_por_id: UUID
    cuando: datetime


@dataclass(frozen=True, slots=True)
class VotoEgreso:
    egreso_id: UUID
    consejero_id: UUID
    consejero_nombre: str
    decision: DecisionVoto
    comentario: str | None
    fecha: datetime


def regla_para(valor_acumulado: int, umbral_unanimidad: int) -> ReglaAprobacion:
    """Hasta el umbral decide la mayoría; por encima, todos los consejeros."""
    return (
        ReglaAprobacion.UNANIMIDAD
        if valor_acumulado > umbral_unanimidad
        else ReglaAprobacion.MAYORIA
    )


@dataclass(frozen=True, slots=True)
class Escrutinio:
    """Resultado de los votos de una ronda: ``None`` mientras no esté decidida."""

    aprobado: bool | None
    a_favor: int
    en_contra: int
    habilitados: int


class ConDecision(Protocol):
    @property
    def decision(self) -> DecisionVoto: ...


def escrutar(
    regla: ReglaAprobacion, votos: Sequence[ConDecision], habilitados: set[UUID]
) -> Escrutinio:
    """Decide la ronda con los consejeros habilitados (convocados que siguen en el consejo
    más los que ya votaron). Con unanimidad, un solo rechazo rechaza."""
    a_favor = sum(1 for v in votos if v.decision == DecisionVoto.APROBAR)
    en_contra = len(votos) - a_favor
    total = len(habilitados)
    pendientes = total - len(votos)
    if total == 0:
        return Escrutinio(None, a_favor, en_contra, total)
    if regla == ReglaAprobacion.UNANIMIDAD:
        if en_contra:
            return Escrutinio(False, a_favor, en_contra, total)
        return Escrutinio(True if pendientes == 0 else None, a_favor, en_contra, total)
    mayoria = total // 2 + 1
    if a_favor >= mayoria:
        return Escrutinio(True, a_favor, en_contra, total)
    if a_favor + pendientes < mayoria:
        return Escrutinio(False, a_favor, en_contra, total)
    return Escrutinio(None, a_favor, en_contra, total)


# -- propietarios auditores ------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ConfiguracionAuditoria:
    conjunto_id: UUID
    auditores_por_mes: int
    dias_aceptar: int
    dias_cierre: int
    dias_respuesta_hallazgo: int
    excluir_en_mora: bool
    umbral_exoneracion: int | None
    dias_respaldo_pagos: int
    dias_ligar_debitos: int
    # Horas entre la publicación del compromiso del sorteo y su ejecución.
    horas_compromiso_sorteo: int


@dataclass(frozen=True, slots=True)
class Inscripcion:
    id: UUID
    conjunto_id: UUID
    usuario_id: UUID
    usuario_nombre: str
    unidad_id: UUID
    unidad_etiqueta: str
    inscrita_en: datetime
    activa: bool
    retirada_en: datetime | None


@dataclass(frozen=True, slots=True)
class Candidato:
    usuario_id: UUID
    unidad_id: UUID
    # Turnos cumplidos (aceptados) y último periodo auditado, para la rotación.
    turnos: int
    ultimo_periodo: str | None
    # Documento de identidad, para descartar a quien es proveedor del conjunto.
    documento: str | None = None


@dataclass(frozen=True, slots=True)
class CandidatoOrdenado:
    candidato: Candidato
    desempate: str


def desempate(semilla: str, usuario_id: UUID) -> str:
    """SHA-256 de ``semilla:usuario_id``: cualquiera lo recalcula para verificar el sorteo."""
    return hashlib.sha256(f"{semilla}:{usuario_id}".encode()).hexdigest()


def ordenar_candidatos(
    candidatos: Sequence[Candidato], semilla: str, periodo_anterior: str
) -> list[CandidatoOrdenado]:
    """Orden del sorteo: primero quien menos turnos ha tenido, luego quien lleva más tiempo sin
    auditar (nunca va primero) y entre empatados el desempate derivado de la semilla. Nadie
    audita dos meses seguidos, salvo que sea el único candidato."""
    elegibles = [c for c in candidatos if c.ultimo_periodo != periodo_anterior] or list(candidatos)
    ordenados = [CandidatoOrdenado(c, desempate(semilla, c.usuario_id)) for c in elegibles]
    ordenados.sort(
        key=lambda o: (o.candidato.turnos, o.candidato.ultimo_periodo or "", o.desempate)
    )
    return ordenados


def lista_auditores(periodo: str, candidatos: Sequence[Candidato]) -> str:
    """Lista canónica del sorteo de auditores: el periodo y, por usuario, su unidad, los turnos
    cumplidos y el último periodo auditado (todo lo que decide el orden)."""
    return unir(
        [f"periodo:{periodo}"]
        + [
            f"candidato:{c.usuario_id}|{c.unidad_id}|{c.turnos}|{c.ultimo_periodo or '-'}"
            for c in sorted(candidatos, key=lambda c: str(c.usuario_id))
        ]
    )


@dataclass(frozen=True, slots=True)
class NuevoCompromisoAuditoria:
    conjunto_id: UUID
    periodo: str
    publicado_en: datetime
    ejecutable_desde: datetime
    hash: str
    semilla: str
    candidatos: tuple[Candidato, ...]
    lista_canonica: str


@dataclass(frozen=True, slots=True)
class CompromisoSorteoAuditoria:
    id: UUID
    conjunto_id: UUID
    periodo: str
    publicado_en: datetime
    ejecutable_desde: datetime
    hash: str
    semilla: str
    candidatos: tuple[Candidato, ...]
    lista_canonica: str
    estado: EstadoCompromisoSorteo
    ejecutado_en: datetime | None
    anulado_en: datetime | None
    anulado_por_id: UUID | None
    motivo_anulacion: str | None

    @property
    def semilla_revelada(self) -> str | None:
        return None if self.estado == EstadoCompromisoSorteo.PUBLICADO else self.semilla


@dataclass(frozen=True, slots=True)
class NuevoTurno:
    conjunto_id: UUID
    periodo: str
    auditor_id: UUID
    unidad_id: UUID
    semilla: str
    candidatos: Sequence[Mapping[str, object]]
    sorteado_en: datetime
    acepta_antes_de: datetime
    inicio: date
    fin: date
    fin_cierre: date
    compromiso_id: UUID | None = None


@dataclass(frozen=True, slots=True)
class TurnoAuditoria:
    id: UUID
    conjunto_id: UUID
    periodo: str
    auditor_id: UUID
    auditor_nombre: str
    unidad_id: UUID
    semilla: str
    candidatos: Sequence[Mapping[str, object]]
    estado: EstadoTurnoAuditoria
    sorteado_en: datetime
    acepta_antes_de: datetime
    inicio: date
    fin: date
    fin_cierre: date
    aceptado_en: datetime | None
    declinado_en: datetime | None
    membresia_id: UUID | None
    informe_cierre: str | None
    cerrado_en: datetime | None
    compromiso_id: UUID | None = None


@dataclass(frozen=True, slots=True)
class Evidencia:
    tipo: TipoEvidencia
    id: UUID


@dataclass(frozen=True, slots=True)
class NuevoHallazgo:
    conjunto_id: UUID
    autor_id: UUID
    rol_autor: Rol
    turno_id: UUID | None
    titulo: str
    descripcion: str
    evidencias: tuple[Evidencia, ...]
    severidad: SeveridadHallazgo
    fecha_limite_respuesta: date
    creado_en: datetime


@dataclass(frozen=True, slots=True)
class Hallazgo:
    id: UUID
    conjunto_id: UUID
    numero: int
    autor_id: UUID
    autor_nombre: str
    rol_autor: Rol
    turno_id: UUID | None
    titulo: str
    descripcion: str
    evidencias: tuple[Evidencia, ...]
    severidad: SeveridadHallazgo
    estado: EstadoHallazgo
    fecha_limite_respuesta: date
    respondido_en: datetime | None
    publicado: bool
    publicado_en: datetime | None
    cerrado_en: datetime | None
    creado_en: datetime

    def vencido(self, hoy: date) -> bool:
        """La administración no respondió a tiempo."""
        limite = self.fecha_limite_respuesta
        return (self.respondido_en is None and hoy > limite) or (
            self.respondido_en is not None and self.respondido_en.date() > limite
        )


@dataclass(frozen=True, slots=True)
class RespuestaHallazgo:
    id: UUID
    hallazgo_id: UUID
    autor_id: UUID
    autor_nombre: str
    rol_autor: Rol
    mensaje: str
    adjunto_archivo_id: UUID | None
    fecha: datetime


@dataclass(frozen=True, slots=True)
class AccesoSensible:
    id: int
    usuario_id: UUID
    usuario_nombre: str
    rol: Rol
    recurso: str
    entidad_id: UUID
    fecha: datetime


@dataclass(frozen=True, slots=True)
class HechoControl:
    """Hecho que amerita una alerta, con una referencia corta para describirlo (unidad,
    placa, guarda, parámetros o descripción bancaria)."""

    tipo: TipoAlertaControl
    entidad_id: UUID
    valor: int | None
    fecha: date
    referencia: str


@dataclass(frozen=True, slots=True)
class NuevaAlerta:
    conjunto_id: UUID
    tipo: TipoAlertaControl
    entidad_id: UUID
    descripcion: str
    valor: int | None
    fecha: date
    creada_en: datetime


@dataclass(frozen=True, slots=True)
class AlertaControl:
    id: UUID
    conjunto_id: UUID
    tipo: TipoAlertaControl
    entidad_id: UUID
    descripcion: str
    valor: int | None
    fecha: date
    creada_en: datetime


# -- contabilidad ----------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ConfiguracionContable:
    conjunto_id: UUID
    formato_exportacion: FormatoContable
    facturacion_electronica: bool
    concepto_tributario_documento_id: UUID | None
    porcentaje_iva: Decimal | None
    gravar_parqueadero: bool
    gravar_zonas_comunes: bool
    facturacion_desde: datetime | None
    comprobante_causacion: str | None
    comprobante_recaudo: str | None
    comprobante_egreso: str | None
    empresa_software: str | None
    # Proveedor tecnológico (Factus): ambiente, secreto con las credenciales y rangos.
    factus_modo: ModoFacturacion | None = None
    factus_secreto_ref: str | None = None
    factus_secreto_pista: str | None = None
    factus_rango_factura: int | None = None
    factus_rango_nota_credito: int | None = None

    def comprobante(self, tipo: TipoComprobante) -> str | None:
        match tipo:
            case TipoComprobante.CAUSACION:
                return self.comprobante_causacion
            case TipoComprobante.RECAUDO:
                return self.comprobante_recaudo
            case _:
                return self.comprobante_egreso


@dataclass(frozen=True, slots=True)
class MapeoContable:
    origen: OrigenMapeo
    clave: str
    cuenta_puc: str
    centro_costo: str | None


@dataclass(frozen=True, slots=True)
class ExportacionContable:
    id: UUID
    conjunto_id: UUID
    periodo: str
    formato: FormatoContable
    archivo_id: UUID
    hash_sha256: str
    registros: int
    generada_por_nombre: str
    generada_en: datetime


@dataclass(frozen=True, slots=True)
class NuevaExportacion:
    conjunto_id: UUID
    periodo: str
    formato: FormatoContable
    archivo_id: UUID
    hash_sha256: str
    registros: int
    generada_por_id: UUID
    generada_en: datetime


@dataclass(frozen=True, slots=True)
class IngresoGravado:
    """Ingreso cobrado con IVA incluido que debe facturarse electrónicamente."""

    origen: OrigenFactura
    origen_id: UUID
    total: int
    adquiriente: Mapping[str, str | None]
    descripcion: str = "Ingreso gravado"
    medio_pago: MedioPagoFactura = MedioPagoFactura.NO_DEFINIDO


@dataclass(frozen=True, slots=True)
class NuevaFactura:
    conjunto_id: UUID
    origen: OrigenFactura
    origen_id: UUID
    adquiriente: Mapping[str, str | None]
    base: int
    iva: int
    porcentaje_iva: Decimal
    creada_en: datetime
    descripcion: str = "Ingreso gravado"
    medio_pago: MedioPagoFactura = MedioPagoFactura.NO_DEFINIDO


@dataclass(frozen=True, slots=True)
class NuevaNotaCredito:
    id: UUID
    conjunto_id: UUID
    factura_id: UUID
    codigo_correccion: str
    motivo: str
    referencia: str
    solicitada_por_id: UUID | None
    creada_en: datetime


@dataclass(frozen=True, slots=True)
class CierreEnvio:
    """Resultado de un intento de envío al proveedor que se guarda en la factura o nota."""

    estado: EstadoFactura | EstadoNotaCredito
    intentos: int
    ahora: datetime
    respuesta: Mapping[str, object] | None = None
    numero: str | None = None
    cufe: str | None = None
    url_publica: str | None = None
    qr_url: str | None = None
    validada_en: datetime | None = None
    proximo_intento: datetime | None = None
    ultimo_error: str | None = None


@dataclass(frozen=True, slots=True)
class NotaCredito:
    """Nota crédito que anula una factura aceptada ante la DIAN."""

    id: UUID
    factura_id: UUID
    codigo_correccion: str
    motivo: str
    referencia: str
    estado: EstadoNotaCredito
    numero: str | None
    cufe: str | None
    url_publica: str | None
    intentos: int
    ultimo_error: str | None
    detalle_rechazo: str | None
    solicitada_por_nombre: str | None
    creada_en: datetime
    validada_en: datetime | None


@dataclass(frozen=True, slots=True)
class FacturaElectronica:
    id: UUID
    conjunto_id: UUID
    origen: OrigenFactura
    origen_id: UUID
    adquiriente: Mapping[str, str | None]
    base: int
    iva: int
    total: int
    porcentaje_iva: Decimal
    cufe: str | None
    estado: EstadoFactura
    creada_en: datetime
    # Motivo que el proveedor tecnológico o la DIAN dieron al rechazarla (visible al ADMIN).
    detalle_rechazo: str | None = None
    descripcion: str = "Ingreso gravado"
    medio_pago: MedioPagoFactura = MedioPagoFactura.NO_DEFINIDO
    referencia: str | None = None
    reenvios: int = 0
    modo: ModoFacturacion | None = None
    numero: str | None = None
    url_publica: str | None = None
    qr_url: str | None = None
    validada_en: datetime | None = None
    intentos: int = 0
    proximo_intento: datetime | None = None
    ultimo_error: str | None = None
    anulada_en: datetime | None = None
    nota_credito: NotaCredito | None = None
    # Instante en que el worker la tomó para enviarla; vuelve a None al cerrar el envío.
    tomada_en: datetime | None = None


def detalle_de_respuesta(respuesta: Mapping[str, object] | None) -> str | None:
    """Texto legible de la respuesta del proveedor: su mensaje y la lista de errores."""
    if not respuesta:
        return None
    partes: list[str] = []
    mensaje = respuesta.get("mensaje")
    if isinstance(mensaje, str) and mensaje.strip():
        partes.append(mensaje.strip())
    errores = respuesta.get("errores")
    if isinstance(errores, list):
        partes.extend(str(e).strip() for e in errores if str(e).strip())
    return "; ".join(partes) or None


# -- informes --------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class InformeTransparencia:
    id: UUID
    conjunto_id: UUID
    tipo: TipoInforme
    periodo: str
    datos: Mapping[str, object]
    publicado_en: datetime
    enviado_a_propietarios: bool


@dataclass(frozen=True, slots=True)
class EjecucionCategoria:
    """Lo pagado en una categoría de egreso frente a su presupuesto anual."""

    categoria: str
    pagado: int
    egresos: int
    presupuesto_anual: int | None


@dataclass(frozen=True, slots=True)
class HallazgoPublicado:
    numero: int
    titulo: str
    severidad: SeveridadHallazgo
    estado: EstadoHallazgo


@dataclass(frozen=True, slots=True)
class ResumenControl:
    """Cifras agregadas de control de un rango (sin datos personales)."""

    alertas: Mapping[str, int]
    hallazgos: Mapping[str, int]
    publicados: Sequence[HallazgoPublicado]
    turnos: Mapping[str, int]
    egresos_aprobacion: Mapping[str, int]


def ve_informes(contexto: ContextoConjunto) -> bool:
    """Los informes de transparencia son para los propietarios y los órganos de control; los
    arrendatarios y los familiares no los ven."""
    return contexto.tiene_rol(*ROLES_DE_CONTROL) or contexto.es_propietario
