"""Unidades en arriendo y en venta (README, 6.30).

El propietario de una unidad publica un anuncio para arrendarla o venderla; la administración
lo revisa y, si lo aprueba, sale en la página pública del conjunto durante un tiempo fijo que el
propietario puede renovar. Cualquier cambio del propietario vuelve a pasar por revisión.
"""

import re
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from enum import StrEnum
from uuid import UUID

from app.core.errores import DatosInvalidos
from app.domain.enums import TipoUnidad

DIAS_VIGENCIA = 90
MAX_FOTOS_ANUNCIO = 8
MAX_DESCRIPCION_FOTO = 150
MAX_PRECIO = 100_000_000_000
MAX_AREA = Decimal("99999.99")
LARGO_TITULO = (5, 120)
LARGO_DESCRIPCION = (20, 2000)
LARGO_CONTACTO = (3, 120)
LARGO_TELEFONO = (7, 20)
LARGO_MOTIVO = (5, 1000)
_CORREO = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class TipoAnuncio(StrEnum):
    ARRIENDO = "ARRIENDO"
    VENTA = "VENTA"


class EstadoAnuncio(StrEnum):
    PENDIENTE = "PENDIENTE"
    APROBADO = "APROBADO"
    RECHAZADO = "RECHAZADO"
    RETIRADO = "RETIRADO"


@dataclass(frozen=True, slots=True)
class DatosAnuncio:
    titulo: str
    descripcion: str
    precio: int
    area_m2: Decimal | None
    habitaciones: int | None
    banos: int | None
    parqueaderos: int | None
    contacto_nombre: str
    telefono: str | None
    correo: str | None


@dataclass(frozen=True, slots=True)
class FotoAnuncio:
    id: UUID
    anuncio_id: UUID
    archivo_id: UUID
    descripcion: str
    orden: int


@dataclass(frozen=True, slots=True)
class Anuncio:
    id: UUID
    conjunto_id: UUID
    unidad_id: UUID
    unidad_etiqueta: str
    tipo_unidad: TipoUnidad
    tipo: TipoAnuncio
    publicado_por_id: UUID
    publicado_por_nombre: str
    datos: DatosAnuncio
    estado: EstadoAnuncio
    motivo_rechazo: str | None
    motivo_retiro: str | None
    revisado_en: datetime | None
    vence_en: datetime | None
    retirado_en: datetime | None
    creado_en: datetime
    actualizado_en: datetime

    def vigente(self, ahora: datetime) -> bool:
        """Aprobado y sin vencer: es lo que se ve en la página pública."""
        return (
            self.estado == EstadoAnuncio.APROBADO
            and self.vence_en is not None
            and self.vence_en > ahora
        )

    @property
    def editable(self) -> bool:
        return self.estado != EstadoAnuncio.RETIRADO


def vencimiento(ahora: datetime) -> datetime:
    return ahora + timedelta(days=DIAS_VIGENCIA)


def _texto(valor: str, rango: tuple[int, int], codigo: str, nombre: str) -> str:
    texto = valor.strip()
    if not rango[0] <= len(texto) <= rango[1]:
        raise DatosInvalidos(codigo, f"{nombre} lleva entre {rango[0]} y {rango[1]} caracteres")
    return texto


def _opcional(valor: str | None) -> str | None:
    limpio = (valor or "").strip()
    return limpio or None


def _rango(valor: int | None, maximo: int, codigo: str, nombre: str) -> int | None:
    if valor is not None and not 0 <= valor <= maximo:
        raise DatosInvalidos(codigo, f"{nombre} va de 0 a {maximo}")
    return valor


def validar_anuncio(datos: DatosAnuncio) -> DatosAnuncio:
    if not 0 < datos.precio <= MAX_PRECIO:
        raise DatosInvalidos("PRECIO_INVALIDO", "El precio debe ser mayor que cero")
    # La base guarda dos decimales: 0,001 m² quedaría en cero.
    area = None if datos.area_m2 is None else datos.area_m2.quantize(Decimal("0.01"))
    if area is not None and not Decimal("0.01") <= area <= MAX_AREA:
        raise DatosInvalidos("AREA_INVALIDA", "El área debe ser mayor que cero")
    telefono = _opcional(datos.telefono)
    if telefono is not None and not LARGO_TELEFONO[0] <= len(telefono) <= LARGO_TELEFONO[1]:
        raise DatosInvalidos("TELEFONO_INVALIDO", "El teléfono lleva entre 7 y 20 caracteres")
    correo = _opcional(datos.correo)
    if correo is not None:
        correo = correo.lower()
        if not _CORREO.match(correo):
            raise DatosInvalidos("CORREO_INVALIDO", "El correo no es válido")
    if telefono is None and correo is None:
        raise DatosInvalidos("SIN_CONTACTO", "Indica un teléfono o un correo de contacto")
    return DatosAnuncio(
        titulo=" ".join(_texto(datos.titulo, LARGO_TITULO, "TITULO_INVALIDO", "El título").split()),
        descripcion=_texto(
            datos.descripcion, LARGO_DESCRIPCION, "DESCRIPCION_INVALIDA", "La descripción"
        ),
        precio=datos.precio,
        area_m2=area,
        habitaciones=_rango(datos.habitaciones, 20, "HABITACIONES_INVALIDAS", "Habitaciones"),
        banos=_rango(datos.banos, 20, "BANOS_INVALIDOS", "Baños"),
        parqueaderos=_rango(datos.parqueaderos, 10, "PARQUEADEROS_INVALIDOS", "Parqueaderos"),
        contacto_nombre=_texto(
            datos.contacto_nombre, LARGO_CONTACTO, "CONTACTO_INVALIDO", "El nombre de contacto"
        ),
        telefono=telefono,
        correo=correo,
    )


def validar_motivo(motivo: str) -> str:
    return _texto(motivo, LARGO_MOTIVO, "MOTIVO_INVALIDO", "El motivo")
