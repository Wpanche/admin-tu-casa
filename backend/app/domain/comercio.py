"""Comercio vecinal (Fase 17): tiendas cercanas que pagan una pauta a la plataforma y
emprendimientos del conjunto y del vecindario, sin costo.

Una tienda aparece en un conjunto solo si está verificada, tiene una pauta pagada vigente, el
conjunto está dentro del radio de la pauta y no la tiene bloqueada ni pausada por reportes.
"""

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from app.domain.enums import (
    EstadoEmprendimiento,
    EstadoPauta,
    EstadoReporte,
    EstadoTienda,
    OrigenEmprendimiento,
    Periodicidad,
    TipoDocumentoTienda,
    TipoPublicacion,
)

# Máximo de fotos de un emprendimiento.
MAX_FOTOS_EMPRENDIMIENTO = 5
# Días que un emprendimiento rechazado o retirado conserva sus canales de contacto y sus fotos
# (para que el autor o la administración aclaren la decisión). Después se borran; se conservan
# el nombre, la categoría, el estado y el motivo como historia de la publicación.
DIAS_RETENCION_EMPRENDIMIENTO_CERRADO = 90


@dataclass(frozen=True, slots=True)
class Coordenadas:
    latitud: Decimal
    longitud: Decimal


@dataclass(frozen=True, slots=True)
class Contacto:
    """Canales que elige el vendedor; al menos uno."""

    whatsapp: str | None
    telefono: str | None
    sitio_web: str | None


@dataclass(frozen=True, slots=True)
class ConfiguracionComercio:
    conjunto_id: UUID
    emprendimientos_habilitados: bool
    reportes_para_pausar: int
    tiendas_bloqueadas: tuple[UUID, ...]
    # Apagada, ninguna tienda cercana aparece en el conjunto (la decide el consejo).
    tiendas_habilitadas: bool = True


@dataclass(frozen=True, slots=True)
class UbicacionConjunto:
    conjunto_id: UUID
    conjunto_nombre: str
    ciudad: str
    coordenadas: Coordenadas | None


@dataclass(frozen=True, slots=True)
class Categoria:
    id: UUID
    nombre: str
    activa: bool


# -- tiendas y pautas (plataforma) --------------------------------------------------------


@dataclass(frozen=True, slots=True)
class DatosTienda:
    razon_social: str
    nombre_comercial: str
    tipo_documento: TipoDocumentoTienda
    documento: str
    direccion: str
    coordenadas: Coordenadas
    categoria_id: UUID
    descripcion: str
    horario: str | None
    contacto: Contacto


@dataclass(frozen=True, slots=True)
class Tienda:
    id: UUID
    datos: DatosTienda
    categoria_nombre: str
    estado: EstadoTienda
    verificada_en: datetime | None
    motivo_suspension: str | None
    creada_en: datetime


@dataclass(frozen=True, slots=True)
class DatosPlan:
    nombre: str
    radio_km: Decimal
    valor_mensual: int
    descuento_anual_pct: Decimal
    vigente_desde: date


@dataclass(frozen=True, slots=True)
class PlanPublicidad:
    id: UUID
    datos: DatosPlan
    vigente_hasta: date | None
    creado_en: datetime

    def vigente(self, hoy: date) -> bool:
        return self.datos.vigente_desde <= hoy and (
            self.vigente_hasta is None or hoy <= self.vigente_hasta
        )


@dataclass(frozen=True, slots=True)
class NuevaPauta:
    tienda_id: UUID
    plan_id: UUID
    periodicidad: Periodicidad
    desde: date
    # Exclusivo: la pauta cubre de ``desde`` al día anterior a ``hasta``.
    hasta: date
    radio_km: Decimal
    valor: int
    creada_por_id: UUID
    creada_en: datetime


@dataclass(frozen=True, slots=True)
class Pauta:
    id: UUID
    tienda_id: UUID
    plan_id: UUID
    plan_nombre: str
    periodicidad: Periodicidad
    desde: date
    hasta: date
    radio_km: Decimal
    valor: int
    estado: EstadoPauta
    referencia_pago: str | None
    pagada_en: datetime | None
    motivo_anulacion: str | None
    creada_en: datetime

    def vigente(self, hoy: date) -> bool:
        return self.estado == EstadoPauta.PAGADA and self.desde <= hoy < self.hasta


@dataclass(frozen=True, slots=True)
class TiendaCercana:
    """Lo que ve el residente: la ficha de la tienda y su distancia al conjunto."""

    id: UUID
    nombre_comercial: str
    razon_social: str
    tipo_documento: TipoDocumentoTienda
    documento: str
    direccion: str
    categoria_id: UUID
    categoria_nombre: str
    descripcion: str
    horario: str | None
    contacto: Contacto
    distancia_km: Decimal
    pauta_id: UUID


@dataclass(frozen=True, slots=True)
class TiendaEnConjunto:
    """Tienda con pauta vigente cuyo radio alcanza al conjunto, bloqueada o no."""

    id: UUID
    nombre_comercial: str
    categoria_nombre: str
    distancia_km: Decimal
    bloqueada: bool


@dataclass(frozen=True, slots=True)
class EstadisticaMensual:
    mes: str
    conjunto_id: UUID
    conjunto_nombre: str
    impresiones: int
    clics_contacto: int


# -- emprendimientos ----------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class DatosEmprendimiento:
    origen: OrigenEmprendimiento
    unidad_id: UUID | None
    nombre: str
    responsable_nombre: str
    categoria_id: UUID
    descripcion: str
    horario: str | None
    contacto: Contacto
    mostrar_unidad: bool


@dataclass(frozen=True, slots=True)
class NuevoEmprendimiento:
    conjunto_id: UUID
    usuario_id: UUID
    datos: DatosEmprendimiento
    foto_ids: tuple[UUID, ...]
    creado_en: datetime


@dataclass(frozen=True, slots=True)
class Emprendimiento:
    id: UUID
    conjunto_id: UUID
    usuario_id: UUID
    usuario_nombre: str
    datos: DatosEmprendimiento
    unidad_etiqueta: str | None
    categoria_nombre: str
    foto_ids: tuple[UUID, ...]
    estado: EstadoEmprendimiento
    motivo: str | None
    revisado_en: datetime | None
    creado_en: datetime


# -- reportes -----------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class NuevoReporte:
    conjunto_id: UUID
    tipo: TipoPublicacion
    publicacion_id: UUID
    usuario_id: UUID
    motivo: str
    creado_en: datetime


@dataclass(frozen=True, slots=True)
class Reporte:
    id: UUID
    conjunto_id: UUID
    conjunto_nombre: str
    tipo: TipoPublicacion
    publicacion_id: UUID
    publicacion_nombre: str
    motivo: str
    estado: EstadoReporte
    respuesta: str | None
    creado_en: datetime
    atendido_en: datetime | None
