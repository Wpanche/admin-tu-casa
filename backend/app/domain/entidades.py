"""Entidades del dominio: estructuras inmutables sin dependencia de la base de datos."""

from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from app.domain.enums import EtapaConjunto, Rol, TipoResidente, TipoUnidad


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


@dataclass(frozen=True, slots=True)
class NuevaMembresia:
    usuario_id: UUID
    conjunto_id: UUID
    rol: Rol
    invitado_por_id: UUID | None
    unidad_id: UUID | None = None
    tipo_residente: TipoResidente | None = None
    reside_en_unidad: bool = False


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

    def tiene_rol(self, *roles: Rol) -> bool:
        return not self.roles.isdisjoint(roles)


@dataclass(frozen=True, slots=True)
class EventoAuditoria:
    accion: str
    entidad: str
    entidad_id: str | None
    usuario_id: UUID | None
    conjunto_id: UUID | None = None
    datos: dict[str, object] = field(default_factory=dict)
