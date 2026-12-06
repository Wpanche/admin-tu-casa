"""Entidades de portería y control de acceso: estructuras inmutables sin dependencia de la base."""

from dataclasses import dataclass
from datetime import date, datetime, time
from uuid import UUID

from app.domain.entidades import Archivo
from app.domain.enums import (
    CategoriaMinuta,
    EstadoCorrespondencia,
    EstadoLlamada,
    EstadoTrasteo,
    EstadoVisita,
    MetodoValidacion,
    OrigenVisita,
    TipoAcceso,
    TipoCorrespondencia,
    TipoTrasteo,
)

# Tipos de aviso de portería con datos de visitantes o de quien recibe la correspondencia. Sus
# correos de respaldo se purgan con la retención de datos de visitantes (Ley 1581).
AVISO_VISITA_EN_PORTERIA = "VISITA_EN_PORTERIA"
AVISO_CORRESPONDENCIA = "CORRESPONDENCIA"
AVISO_CORRESPONDENCIA_ENTREGADA = "CORRESPONDENCIA_ENTREGADA"
AVISO_CORRESPONDENCIA_PENDIENTE = "CORRESPONDENCIA_PENDIENTE"
TIPOS_CORREO_PORTERIA = frozenset(
    {
        AVISO_VISITA_EN_PORTERIA,
        AVISO_CORRESPONDENCIA,
        AVISO_CORRESPONDENCIA_ENTREGADA,
        AVISO_CORRESPONDENCIA_PENDIENTE,
    }
)


@dataclass(frozen=True, slots=True)
class ConfiguracionPorteria:
    conjunto_id: UUID
    minutos_espera_aprobacion: int
    meses_retencion_visitantes: int
    trasteo_requiere_aprobacion: bool
    # Días ISO permitidos para trasteos (1 = lunes … 7 = domingo).
    trasteo_dias: tuple[int, ...]
    trasteo_hora_inicio: time | None
    trasteo_hora_fin: time | None
    # El guarda puede exonerar cobros de parqueadero (si no, solo el ADMIN).
    guarda_puede_exonerar: bool
    # Días en portería tras los que se recuerda al residente lo que no ha recogido (0 = nunca).
    dias_recordatorio_correspondencia: int
    # Duración máxima (en horas) de la franja de una visita registrada por el residente.
    horas_max_duracion_visita: int
    # Antelación máxima (en días) con que puede empezar una visita registrada por el residente.
    dias_max_antelacion_visita: int


@dataclass(frozen=True, slots=True)
class AutorizacionVisita:
    id: UUID
    conjunto_id: UUID
    unidad_id: UUID
    unidad_etiqueta: str
    creado_por_id: UUID
    creado_por_nombre: str
    nombre_visitante: str | None
    documento_visitante: str | None
    telefono_visitante: str | None
    placa_vehiculo: str | None
    codigo_qr: UUID
    codigo_corto: str
    fecha_inicio: datetime
    fecha_fin: datetime
    origen: OrigenVisita
    estado: EstadoVisita
    respondida_por_id: UUID | None
    respondida_en: datetime | None
    creada_en: datetime

    def vigente(self, ahora: datetime) -> bool:
        return (
            self.estado == EstadoVisita.PENDIENTE and self.fecha_inicio <= ahora <= self.fecha_fin
        )


@dataclass(frozen=True, slots=True)
class NuevaAutorizacion:
    conjunto_id: UUID
    unidad_id: UUID
    creado_por_id: UUID
    nombre_visitante: str
    documento_visitante: str
    telefono_visitante: str | None
    placa_vehiculo: str | None
    fecha_inicio: datetime
    fecha_fin: datetime
    origen: OrigenVisita
    estado: EstadoVisita


@dataclass(frozen=True, slots=True)
class RegistroAcceso:
    id: UUID
    conjunto_id: UUID
    unidad_id: UUID
    unidad_etiqueta: str
    guarda_id: UUID
    guarda_nombre: str
    autorizacion_id: UUID | None
    tipo: TipoAcceso
    nombre_persona: str | None
    documento: str | None
    placa: str | None
    metodo_validacion: MetodoValidacion
    documento_verificado: bool
    observaciones: str | None
    hora_entrada: datetime
    hora_salida: datetime | None


@dataclass(frozen=True, slots=True)
class NuevoRegistroAcceso:
    conjunto_id: UUID
    unidad_id: UUID
    guarda_id: UUID
    autorizacion_id: UUID | None
    tipo: TipoAcceso
    nombre_persona: str
    documento: str | None
    placa: str | None
    metodo_validacion: MetodoValidacion
    documento_verificado: bool
    observaciones: str | None
    hora_entrada: datetime


@dataclass(frozen=True, slots=True)
class FiltroAccesos:
    desde: datetime | None = None
    hasta: datetime | None = None
    unidad_id: UUID | None = None
    solo_abiertos: bool = False


@dataclass(frozen=True, slots=True)
class Correspondencia:
    id: UUID
    conjunto_id: UUID
    unidad_id: UUID
    unidad_etiqueta: str
    guarda_nombre: str
    tipo: TipoCorrespondencia
    remitente: str | None
    foto: Archivo | None
    estado: EstadoCorrespondencia
    fecha_recepcion: datetime
    fecha_entrega: datetime | None
    recibido_por_nombre: str | None


@dataclass(frozen=True, slots=True)
class CorrespondenciaPorRecordar:
    """Lo que una unidad tiene en portería hace más días de los configurados."""

    conjunto_id: UUID
    unidad_id: UUID
    unidad_etiqueta: str
    ids: tuple[UUID, ...]
    # Recibida hace más tiempo de lo pendiente.
    desde: datetime


@dataclass(frozen=True, slots=True)
class EntradaMinuta:
    id: UUID
    conjunto_id: UUID
    guarda_id: UUID
    guarda_nombre: str
    categoria: CategoriaMinuta
    descripcion: str
    foto: Archivo | None
    creado_en: datetime


@dataclass(frozen=True, slots=True)
class FiltroMinuta:
    desde: datetime | None = None
    hasta: datetime | None = None
    categoria: CategoriaMinuta | None = None


@dataclass(frozen=True, slots=True)
class PersonaTrasteo:
    nombre: str
    documento: str


@dataclass(frozen=True, slots=True)
class DatosTrasteo:
    tipo: TipoTrasteo
    fecha: date
    hora_inicio: time
    hora_fin: time
    # ``None`` una vez anonimizado el trasteo.
    placa_vehiculo: str | None
    empresa: str | None
    personal: tuple[PersonaTrasteo, ...]


@dataclass(frozen=True, slots=True)
class Trasteo:
    id: UUID
    conjunto_id: UUID
    unidad_id: UUID
    unidad_etiqueta: str
    solicitado_por_id: UUID
    solicitado_por_nombre: str
    datos: DatosTrasteo
    estado: EstadoTrasteo
    aprobado_por_id: UUID | None
    motivo_rechazo: str | None
    iniciado_en: datetime | None
    terminado_en: datetime | None
    observaciones_porteria: str | None
    novedades_danos: str | None
    foto_novedad: Archivo | None
    creado_en: datetime


@dataclass(frozen=True, slots=True)
class LlamadaPorteria:
    id: UUID
    conjunto_id: UUID
    unidad_id: UUID
    unidad_etiqueta: str
    guarda_id: UUID
    guarda_nombre: str
    autorizacion_id: UUID | None
    sala_id: str
    sala_datos: dict[str, object]
    contestada_por_id: UUID | None
    inicio: datetime
    contestada_en: datetime | None
    fin: datetime | None
    estado: EstadoLlamada


@dataclass(frozen=True, slots=True)
class SuscripcionPush:
    id: UUID
    usuario_id: UUID
    endpoint: str
    p256dh: str
    auth: str
