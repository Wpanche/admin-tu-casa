"""Entidades del dominio: estructuras inmutables sin dependencia de la base de datos."""

from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from app.domain.enums import (
    CategoriaDocumento,
    EstadoSolicitud,
    EstadoVehiculo,
    EtapaConjunto,
    OrigenResidencia,
    Rol,
    SeccionConfiguracion,
    TipoResidente,
    TipoSolicitud,
    TipoUnidad,
    TipoVehiculo,
    Voto,
)


@dataclass(frozen=True, slots=True)
class Identidad:
    """Identidad verificada a partir de un access token."""

    sub: str
    grupos: frozenset[str]


@dataclass(frozen=True, slots=True)
class Usuario:
    id: UUID
    cognito_sub: str
    email: str
    nombre_completo: str
    telefono: str | None
    documento_identidad: str | None
    activo: bool


@dataclass(frozen=True, slots=True)
class NuevoUsuario:
    cognito_sub: str
    email: str
    nombre_completo: str


@dataclass(frozen=True, slots=True)
class PoliticaDatos:
    id: UUID
    version: str
    texto: str
    vigente_desde: datetime
    publicada_en: datetime


@dataclass(frozen=True, slots=True)
class NuevaPoliticaDatos:
    version: str
    texto: str
    vigente_desde: datetime
    publicada_por_id: UUID


@dataclass(frozen=True, slots=True)
class Conjunto:
    id: UUID
    nombre: str
    nit: str
    direccion: str
    ciudad: str
    telefono: str | None
    email_administracion: str | None
    etapa: EtapaConjunto
    activo: bool


@dataclass(frozen=True, slots=True)
class NuevoConjunto:
    nombre: str
    nit: str
    direccion: str
    ciudad: str
    telefono: str | None
    email_administracion: str | None
    creado_por_id: UUID


@dataclass(frozen=True, slots=True)
class Unidad:
    id: UUID
    conjunto_id: UUID
    torre_bloque: str
    numero: str
    tipo: TipoUnidad
    coeficiente: Decimal
    activa: bool


@dataclass(frozen=True, slots=True)
class Membresia:
    id: UUID
    usuario_id: UUID
    conjunto_id: UUID
    unidad_id: UUID | None
    rol: Rol
    tipo_residente: TipoResidente | None
    reside_en_unidad: bool
    fecha_inicio: date
    fecha_fin: date | None
    activo: bool
    hogar_de_id: UUID | None = None
    acta_documento_id: UUID | None = None
    ve_finanzas: bool = False
    # Del familiar: tipo e inicio de la membresía del titular de su hogar. El familiar ve el
    # historial de la unidad desde donde lo ve su titular (``ContextoConjunto.historial_desde``).
    titular_tipo: TipoResidente | None = None
    titular_inicio: date | None = None

    @property
    def historial_desde(self) -> date | None:
        """Desde qué fecha ve esta membresía el historial de su unidad (``None``: completo)."""
        if self.tipo_residente == TipoResidente.PROPIETARIO:
            return None
        if self.tipo_residente == TipoResidente.FAMILIAR and self.titular_tipo is not None:
            if self.titular_tipo == TipoResidente.PROPIETARIO:
                return None
            if self.titular_inicio is not None:
                return self.titular_inicio
        return self.fecha_inicio


@dataclass(frozen=True, slots=True)
class PeriodoResidencia:
    """Un periodo del historial de residencia de una membresía en su unidad."""

    id: UUID
    membresia_id: UUID
    usuario_id: UUID
    nombre_completo: str
    tipo_residente: TipoResidente
    reside: bool
    desde: date
    hasta: date | None
    origen: OrigenResidencia
    motivo: str | None
    arriendo_id: UUID | None
    # Abierto, por un arriendo que ya terminó: la administración debe confirmar si el
    # propietario vuelve a vivir en la unidad.
    por_confirmar: bool


@dataclass(frozen=True, slots=True)
class NuevaMembresia:
    usuario_id: UUID
    conjunto_id: UUID
    rol: Rol
    invitado_por_id: UUID | None
    unidad_id: UUID | None = None
    tipo_residente: TipoResidente | None = None
    reside_en_unidad: bool = False
    hogar_de_id: UUID | None = None
    fecha_inicio: date | None = None
    fecha_fin: date | None = None
    acta_documento_id: UUID | None = None


@dataclass(frozen=True, slots=True)
class MembresiaDetallada:
    """Membresía con los datos necesarios para mostrarla al usuario."""

    membresia: Membresia
    conjunto_nombre: str
    unidad_etiqueta: str | None


@dataclass(frozen=True, slots=True)
class MiembroConjunto:
    """Usuario de un conjunto visto por su administración."""

    membresia: Membresia
    usuario: Usuario
    unidad_etiqueta: str | None


@dataclass(frozen=True, slots=True)
class ContextoConjunto:
    """Quién hace la petición y con qué roles dentro del conjunto activo."""

    usuario: Usuario
    conjunto_id: UUID
    roles: frozenset[Rol]
    unidad_ids: frozenset[UUID]
    membresias: tuple[Membresia, ...] = ()

    def tiene_rol(self, *roles: Rol) -> bool:
        return not self.roles.isdisjoint(roles)

    @property
    def es_propietario(self) -> bool:
        """Propietario de alguna unidad (no arrendatario ni familiar)."""
        return any(
            m.rol == Rol.RESIDENT and m.tipo_residente == TipoResidente.PROPIETARIO
            for m in self.membresias
        )

    def residencias(self, unidad_id: UUID) -> tuple[Membresia, ...]:
        """Membresías de residente del usuario en una unidad."""
        return tuple(
            m for m in self.membresias if m.rol == Rol.RESIDENT and m.unidad_id == unidad_id
        )

    def habita(self, unidad_id: UUID) -> bool:
        """Si el usuario vive en la unidad (el propietario no residente no la habita)."""
        return any(m.reside_en_unidad for m in self.residencias(unidad_id))

    @property
    def unidades_habitadas(self) -> frozenset[UUID]:
        """Unidades en las que el usuario vive."""
        return frozenset(u for u in self.unidad_ids if self.habita(u))

    def historial_desde(self, unidad_id: UUID) -> date | None:
        """Desde qué fecha ve el historial de la unidad (PQRS, procesos, reservas).

        El propietario lo ve completo (``None``); el arrendatario, desde el inicio de su
        membresía en la unidad: no ve lo que radicó o reservó el ocupante anterior. El familiar
        hereda la fecha del titular de su hogar (completo si es el propietario).
        """
        residencias = self.residencias(unidad_id)
        if not residencias:
            return date.max
        desdes = [m.historial_desde for m in residencias]
        if any(d is None for d in desdes):
            return None
        return min(d for d in desdes if d is not None)

    @property
    def historial_por_unidad(self) -> dict[UUID, date | None]:
        """``historial_desde`` de cada unidad del usuario."""
        return self.historial_de(self.unidad_ids)

    def historial_de(self, unidad_ids: frozenset[UUID]) -> dict[UUID, date | None]:
        """``historial_desde`` de las unidades dadas (por ejemplo, solo las que habita)."""
        return {u: self.historial_desde(u) for u in unidad_ids}

    def fin_de_residencia(self, unidad_id: UUID) -> date | None:
        """Último día del usuario en la unidad (``None``: sin fecha de fin).

        Con varias membresías en la unidad cuenta la que termina más tarde; los familiares
        heredan la fecha de fin del titular de su hogar al ser invitados."""
        residencias = self.residencias(unidad_id)
        if not residencias or any(m.fecha_fin is None for m in residencias):
            return None
        return max(m.fecha_fin for m in residencias if m.fecha_fin is not None)

    def es_arriendo(self, unidad_id: UUID) -> bool:
        """Si el usuario está en la unidad por un arriendo (arrendatario o su familiar)."""
        return any(
            m.tipo_residente == TipoResidente.ARRENDATARIO
            or (
                m.tipo_residente == TipoResidente.FAMILIAR
                and m.titular_tipo == TipoResidente.ARRENDATARIO
            )
            for m in self.residencias(unidad_id)
        )

    def ve_historial(self, unidad_id: UUID, creado_en: datetime) -> bool:
        """Si el registro de la unidad creado en ``creado_en`` (hora local del conjunto) es
        visible para el usuario como residente."""
        desde = self.historial_desde(unidad_id)
        return desde is None or creado_en.date() >= desde


@dataclass(frozen=True, slots=True)
class EventoAuditoria:
    accion: str
    entidad: str
    entidad_id: str | None
    usuario_id: UUID | None
    conjunto_id: UUID | None = None
    datos: dict[str, object] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class NuevaUnidad:
    conjunto_id: UUID
    torre_bloque: str
    numero: str
    tipo: TipoUnidad
    coeficiente: Decimal


@dataclass(frozen=True, slots=True)
class Torre:
    nombre: str
    unidades: int


@dataclass(frozen=True, slots=True)
class Archivo:
    id: UUID
    conjunto_id: UUID
    llave: str
    nombre: str
    tipo_contenido: str
    tamano_bytes: int
    hash_sha256: str
    subido_en: datetime


@dataclass(frozen=True, slots=True)
class NuevoArchivo:
    conjunto_id: UUID
    llave: str
    nombre: str
    tipo_contenido: str
    tamano_bytes: int
    hash_sha256: str
    # Nulo si lo generó el sistema (por ejemplo, un PDF de una tarea programada).
    subido_por_id: UUID | None


@dataclass(frozen=True, slots=True)
class Documento:
    id: UUID
    conjunto_id: UUID
    titulo: str
    categoria: CategoriaDocumento
    archivo: Archivo
    visible_para_residentes: bool
    creado_en: datetime


@dataclass(frozen=True, slots=True)
class Vehiculo:
    id: UUID
    conjunto_id: UUID
    unidad_id: UUID
    placa: str
    tipo: TipoVehiculo
    marca_color: str | None
    estado: EstadoVehiculo = EstadoVehiculo.PENDIENTE
    motivo_rechazo: str | None = None
    revisado_en: datetime | None = None
    # La unidad lo inscribe al sorteo de parqueaderos (README, 6.33).
    solicita_parqueadero: bool = False


@dataclass(frozen=True, slots=True)
class RequisitoVehiculo:
    """Documento que la administración pide para un tipo de vehículo."""

    id: UUID
    conjunto_id: UUID
    tipo_vehiculo: TipoVehiculo
    nombre: str
    descripcion: str | None
    pide_vencimiento: bool


@dataclass(frozen=True, slots=True)
class DocumentoVehiculo:
    id: UUID
    vehiculo_id: UUID
    requisito_id: UUID
    archivo: Archivo
    vence_en: date | None
    subido_en: datetime


@dataclass(frozen=True, slots=True)
class DatosMascota:
    nombre: str
    especie: str
    raza: str | None
    potencialmente_peligrosa: bool
    vacunas_vigentes_hasta: date | None
    poliza_vence: date | None


@dataclass(frozen=True, slots=True)
class Mascota:
    id: UUID
    conjunto_id: UUID
    unidad_id: UUID
    datos: DatosMascota
    carne_vacunas: Archivo | None
    poliza: Archivo | None
    # Hora local del conjunto: con ella se decide si el residente la ve
    # (``ContextoConjunto.ve_historial``).
    creada_en: datetime | None = None


@dataclass(frozen=True, slots=True)
class Cambio:
    """Antes y después de un parámetro de configuración (valores serializables a JSON)."""

    seccion: SeccionConfiguracion
    parametro: str
    etiqueta: str
    anterior: object
    nuevo: object


@dataclass(frozen=True, slots=True)
class Aprobador:
    usuario_id: UUID
    membresia_id: UUID
    nombre: str
    voto: Voto | None
    comentario: str | None
    votado_en: datetime | None


@dataclass(frozen=True, slots=True)
class SolicitudCambio:
    id: UUID
    conjunto_id: UUID
    tipo: TipoSolicitud
    propuesta_por_id: UUID
    motivo: str
    cambios: tuple[Cambio, ...]
    estado: EstadoSolicitud
    creada_en: datetime
    expira_en: datetime | None
    resuelta_en: datetime | None
    aplicada_en: datetime | None
    aprobadores: tuple[Aprobador, ...] = ()
    propuesta_por_nombre: str = ""
    # Por qué se resolvió sin votos de rechazo (por ejemplo, porque ya no se podía aplicar).
    motivo_resolucion: str | None = None

    @property
    def parametros(self) -> frozenset[str]:
        return frozenset(c.parametro for c in self.cambios)


@dataclass(frozen=True, slots=True)
class NuevaSolicitud:
    conjunto_id: UUID
    tipo: TipoSolicitud
    propuesta_por_id: UUID
    motivo: str
    cambios: tuple[Cambio, ...]
    estado: EstadoSolicitud
    expira_en: datetime | None
    aplicada_en: datetime | None


@dataclass(frozen=True, slots=True)
class CorreoSaliente:
    id: UUID
    destinatario: str
    asunto: str
    cuerpo: str
    intentos: int
    # Llave del PDF adjunto en el almacenamiento y nombre con que se envía.
    adjunto_llave: str | None = None
    adjunto_nombre: str | None = None


@dataclass(frozen=True, slots=True)
class NuevoCorreo:
    conjunto_id: UUID | None
    tipo: str
    destinatario: str
    asunto: str
    cuerpo: str
    documento_id: UUID | None = None
    adjunto_llave: str | None = None
    adjunto_nombre: str | None = None
