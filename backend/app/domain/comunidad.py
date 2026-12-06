"""Entidades de la Fase 6: zonas comunes y reservas, comunicados, PQRS, convivencia,
proveedores, contratos, pólizas y mantenimientos."""

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from uuid import UUID

from app.domain.enums import (
    CategoriaComunicado,
    EstadoPqrs,
    EstadoReserva,
    EstadoSancion,
    OrganoDecisor,
    OrigenSancion,
    RondaSancion,
    TipoActuacion,
    TipoPoliza,
    TipoPqrs,
)

# -- zonas comunes y reservas --------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class DatosZona:
    nombre: str
    descripcion: str | None
    capacidad: int
    valor_alquiler: int
    requiere_aprobacion: bool
    bloquear_si_en_mora: bool
    horario_apertura: time
    horario_cierre: time
    max_horas: int
    anticipacion_dias: int
    activa: bool = True
    # Una zona esencial nunca se restringe: ni por mora ni por sanción (Art. 59 num. 3).
    esencial: bool = False


@dataclass(frozen=True, slots=True)
class ZonaComun:
    id: UUID
    conjunto_id: UUID
    datos: DatosZona

    @property
    def nombre(self) -> str:
        return self.datos.nombre

    @property
    def nace_pendiente(self) -> bool:
        """La reserva espera a la administración si requiere aprobación o se paga."""
        return self.datos.requiere_aprobacion or self.datos.valor_alquiler > 0


@dataclass(frozen=True, slots=True)
class NuevaReserva:
    conjunto_id: UUID
    zona_id: UUID
    unidad_id: UUID
    solicitante_id: UUID
    fecha: date
    hora_inicio: time
    hora_fin: time
    asistentes: int
    observaciones: str | None
    valor: int
    estado: EstadoReserva


@dataclass(frozen=True, slots=True)
class Reserva:
    id: UUID
    conjunto_id: UUID
    zona_id: UUID
    zona_nombre: str
    unidad_id: UUID
    unidad_etiqueta: str
    solicitante_id: UUID
    solicitante_nombre: str
    fecha: date
    hora_inicio: time
    hora_fin: time
    asistentes: int
    observaciones: str | None
    valor: int
    estado: EstadoReserva
    motivo: str | None
    creada_en: datetime
    # Recaudo del alquiler (confirmación del pago) y su devolución al cancelar: fechas fijas
    # que usa la exportación contable, sin depender del estado actual de la reserva.
    pagada_en: datetime | None = None
    reembolsada_en: datetime | None = None
    reembolso_valor: int | None = None

    @property
    def pagada(self) -> bool:
        return self.pagada_en is not None


@dataclass(frozen=True, slots=True)
class ConfiguracionZonas:
    """Reglas generales de las reservas del conjunto (sección ZONAS_COMUNES)."""

    conjunto_id: UUID
    # Horas que una reserva puede esperar el pago o la aprobación antes de vencerse.
    horas_vencimiento_pendiente: int
    # Reservas activas (pendientes o confirmadas, aún por usar) por unidad en una misma zona.
    max_reservas_activas: int


# -- comunicados ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class DatosComunicado:
    titulo: str
    contenido: str
    categoria: CategoriaComunicado
    fijado: bool


@dataclass(frozen=True, slots=True)
class Comunicado:
    id: UUID
    conjunto_id: UUID
    autor_nombre: str
    datos: DatosComunicado
    adjunto_archivo_id: UUID | None
    adjunto_nombre: str | None
    publicado_en: datetime
    editado_en: datetime | None


# -- PQRS ----------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class NuevaPqrs:
    conjunto_id: UUID
    unidad_id: UUID
    creado_por_id: UUID
    tipo: TipoPqrs
    asunto: str
    descripcion: str
    evidencia_archivo_id: UUID | None
    creado_en: datetime


@dataclass(frozen=True, slots=True)
class Pqrs:
    id: UUID
    conjunto_id: UUID
    unidad_id: UUID
    unidad_etiqueta: str
    creado_por_id: UUID
    creado_por_nombre: str
    anio: int
    numero: int
    tipo: TipoPqrs
    asunto: str
    descripcion: str
    evidencia_archivo_id: UUID | None
    estado: EstadoPqrs
    creado_en: datetime
    actualizado_en: datetime
    resuelto_en: datetime | None
    cerrado_en: datetime | None

    @property
    def radicado(self) -> str:
        return f"PQRS-{self.anio}-{self.numero:04d}"


@dataclass(frozen=True, slots=True)
class MensajePqrs:
    id: UUID
    pqrs_id: UUID
    autor_id: UUID
    autor_nombre: str
    mensaje: str
    adjunto_archivo_id: UUID | None
    de_administracion: bool
    es_respuesta_oficial: bool
    creado_en: datetime


@dataclass(frozen=True, slots=True)
class ResumenPqrs:
    """Estadísticas sin datos personales (para auditoría y el tablero)."""

    abiertas: int
    en_proceso: int
    resueltas: int
    cerradas: int
    horas_promedio_respuesta: float | None


# -- convivencia ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ConfiguracionConvivencia:
    conjunto_id: UUID
    dias_descargos: int
    dias_recurso: int


@dataclass(frozen=True, slots=True)
class DatosConducta:
    nombre: str
    articulo: str
    organo_decisor: OrganoDecisor
    valor_multa: int
    activa: bool = True
    # Días de restricción del uso de zonas comunes no esenciales (0 = sin restricción).
    dias_restriccion: int = 0


@dataclass(frozen=True, slots=True)
class Conducta:
    id: UUID
    conjunto_id: UUID
    datos: DatosConducta


@dataclass(frozen=True, slots=True)
class NuevoProceso:
    conjunto_id: UUID
    unidad_id: UUID
    conducta: Conducta
    hechos: str
    origen: OrigenSancion
    pqrs_id: UUID | None
    abierto_por_id: UUID
    abierto_en: datetime


@dataclass(frozen=True, slots=True)
class ProcesoSancion:
    id: UUID
    conjunto_id: UUID
    anio: int
    numero: int
    unidad_id: UUID
    unidad_etiqueta: str
    conducta_id: UUID
    conducta: str
    articulo: str
    organo_decisor: OrganoDecisor
    hechos: str
    origen: OrigenSancion
    pqrs_id: UUID | None
    estado: EstadoSancion
    plazo_descargos: date | None
    plazo_recurso: date | None
    ronda: RondaSancion | None
    consejeros_requeridos: tuple[UUID, ...]
    valor_multa: int | None
    en_firme_en: datetime | None
    cuenta_cobro_id: UUID | None
    abierto_en: datetime
    actualizado_en: datetime
    dias_restriccion: int | None = None
    restriccion_desde: date | None = None
    restriccion_hasta: date | None = None
    # Copia de la multa y de los días de restricción de la conducta al abrir el proceso: la
    # decisión usa estos valores aunque la conducta se edite después.
    multa_conducta: int = 0
    dias_restriccion_conducta: int = 0

    @property
    def radicado(self) -> str:
        return f"CONV-{self.anio}-{self.numero:04d}"

    def restringe(self, dia: date) -> bool:
        """Si la sanción impide a la unidad reservar zonas no esenciales ese día."""
        return (
            self.restriccion_desde is not None
            and self.restriccion_hasta is not None
            and self.restriccion_desde <= dia <= self.restriccion_hasta
        )


@dataclass(frozen=True, slots=True)
class CambioProceso:
    """Campos del proceso que cambian con una actuación (los nulos se escriben nulos)."""

    estado: EstadoSancion
    plazo_descargos: date | None
    plazo_recurso: date | None
    ronda: RondaSancion | None
    consejeros_requeridos: tuple[UUID, ...]
    valor_multa: int | None
    en_firme_en: datetime | None
    dias_restriccion: int | None = None
    restriccion_desde: date | None = None
    restriccion_hasta: date | None = None


def periodo_restriccion(en_firme: date, dias: int | None) -> tuple[date, date] | None:
    """Días (inclusive) en que la unidad no puede reservar zonas no esenciales."""
    if not dias:
        return None
    return en_firme, en_firme + timedelta(days=dias - 1)


@dataclass(frozen=True, slots=True)
class NuevaActuacion:
    conjunto_id: UUID
    proceso_id: UUID
    tipo: TipoActuacion
    autor_id: UUID | None
    texto: str
    adjunto_archivo_id: UUID | None
    acta_documento_id: UUID | None
    fecha: datetime


@dataclass(frozen=True, slots=True)
class Actuacion:
    id: UUID
    proceso_id: UUID
    tipo: TipoActuacion
    autor_nombre: str | None
    texto: str
    adjunto_archivo_id: UUID | None
    acta_documento_id: UUID | None
    fecha: datetime


@dataclass(frozen=True, slots=True)
class VotoSancion:
    proceso_id: UUID
    ronda: RondaSancion
    consejero_id: UUID
    consejero_nombre: str
    a_favor: bool
    comentario: str | None
    votado_en: datetime


@dataclass(frozen=True, slots=True)
class MultaPendiente:
    """Multa en firme que aún no entra a una cuenta de cobro."""

    proceso_id: UUID
    unidad_id: UUID
    descripcion: str
    valor: int


# -- proveedores, contratos, pólizas y mantenimientos --------------------------------------


@dataclass(frozen=True, slots=True)
class DatosProveedor:
    nombre: str
    nit: str
    contacto: str | None
    activo: bool = True


@dataclass(frozen=True, slots=True)
class Proveedor:
    id: UUID
    conjunto_id: UUID
    datos: DatosProveedor


@dataclass(frozen=True, slots=True)
class DatosContrato:
    proveedor_id: UUID
    objeto: str
    valor_mensual: int | None
    inicio: date
    fin: date
    renovacion_automatica: bool
    dias_alerta: int
    # Cotizaciones que respaldan la contratación (nulo: no se registraron).
    cotizaciones: int | None = None


@dataclass(frozen=True, slots=True)
class Contrato:
    id: UUID
    conjunto_id: UUID
    proveedor_nombre: str
    datos: DatosContrato
    documento_archivo_id: UUID
    terminado_en: datetime | None


@dataclass(frozen=True, slots=True)
class DatosPoliza:
    tipo: TipoPoliza
    aseguradora: str
    numero: str
    valor_asegurado: int
    inicio: date
    vence: date
    # Póliza anterior que esta renueva (deja de contar como vigente y de alertar).
    reemplaza_a_id: UUID | None = None


@dataclass(frozen=True, slots=True)
class Poliza:
    id: UUID
    conjunto_id: UUID
    datos: DatosPoliza
    documento_archivo_id: UUID
    ultima_alerta_dias: int | None
    # Póliza que la renovó, si alguna. La regla es la misma en el tablero y en las alertas.
    reemplazada_por_id: UUID | None = None

    @property
    def renovada(self) -> bool:
        return self.reemplazada_por_id is not None


@dataclass(frozen=True, slots=True)
class DatosActivo:
    nombre: str
    tipo: str
    ubicacion: str | None
    requiere_certificacion: bool
    activo: bool = True


@dataclass(frozen=True, slots=True)
class ActivoMantenimiento:
    id: UUID
    conjunto_id: UUID
    datos: DatosActivo


@dataclass(frozen=True, slots=True)
class DatosPlan:
    activo_id: UUID
    actividad: str
    frecuencia_dias: int
    proveedor_id: UUID | None
    proxima_fecha: date
    dias_alerta: int
    activo: bool = True


@dataclass(frozen=True, slots=True)
class PlanMantenimiento:
    id: UUID
    conjunto_id: UUID
    activo_nombre: str
    proveedor_nombre: str | None
    datos: DatosPlan
    alerta_admin_para: date | None
    alerta_consejo_para: date | None


@dataclass(frozen=True, slots=True)
class NuevaEjecucion:
    conjunto_id: UUID
    plan_id: UUID
    fecha: date
    proveedor_id: UUID | None
    observaciones: str | None
    soporte_archivo_id: UUID | None
    certificado_archivo_id: UUID | None
    certificado_vence: date | None
    registrado_por_id: UUID
    registrado_en: datetime


@dataclass(frozen=True, slots=True)
class Ejecucion:
    id: UUID
    plan_id: UUID
    fecha: date
    proveedor_nombre: str | None
    observaciones: str | None
    soporte_archivo_id: UUID | None
    certificado_archivo_id: UUID | None
    certificado_vence: date | None
    registrado_por_nombre: str
    registrado_en: datetime
