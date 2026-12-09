"""Esquemas de las unidades en arriendo y en venta (README, 6.30)."""

from datetime import datetime
from decimal import Decimal
from uuid import UUID

from pydantic import Field

from app.api.schemas.base import Esquema
from app.application.anuncios import AnuncioConFotos, MisAnuncios
from app.domain.anuncios import (
    MAX_DESCRIPCION_FOTO,
    DatosAnuncio,
    EstadoAnuncio,
    FotoAnuncio,
    TipoAnuncio,
)
from app.domain.entidades import Unidad
from app.domain.enums import TipoUnidad


class AnuncioDatosEntrada(Esquema):
    titulo: str = Field(max_length=120)
    descripcion: str = Field(max_length=2000)
    precio: int = Field(gt=0, le=100_000_000_000)
    area_m2: float | None = Field(default=None, gt=0, le=99_999)
    habitaciones: int | None = Field(default=None, ge=0, le=20)
    banos: int | None = Field(default=None, ge=0, le=20)
    parqueaderos: int | None = Field(default=None, ge=0, le=10)
    contacto_nombre: str = Field(max_length=120)
    telefono: str | None = Field(default=None, max_length=20)
    correo: str | None = Field(default=None, max_length=254)

    def datos(self) -> DatosAnuncio:
        return DatosAnuncio(
            titulo=self.titulo,
            descripcion=self.descripcion,
            precio=self.precio,
            area_m2=None if self.area_m2 is None else Decimal(str(self.area_m2)),
            habitaciones=self.habitaciones,
            banos=self.banos,
            parqueaderos=self.parqueaderos,
            contacto_nombre=self.contacto_nombre,
            telefono=self.telefono,
            correo=self.correo,
        )


class NuevoAnuncioEntrada(AnuncioDatosEntrada):
    unidad_id: UUID
    tipo: TipoAnuncio


class RetiroAnuncioEntrada(Esquema):
    motivo: str | None = Field(default=None, max_length=1000)


class RechazoAnuncioEntrada(Esquema):
    motivo: str = Field(max_length=1000)


class FotoAnuncioSalida(Esquema):
    id: UUID
    descripcion: str = Field(max_length=MAX_DESCRIPCION_FOTO)

    @classmethod
    def desde(cls, f: FotoAnuncio) -> "FotoAnuncioSalida":
        return cls(id=f.id, descripcion=f.descripcion)


class AnuncioPublicoSalida(Esquema):
    """Lo que ve el público: sin la unidad exacta ni quién lo publicó."""

    id: UUID
    tipo: TipoAnuncio
    tipo_unidad: TipoUnidad
    titulo: str
    descripcion: str
    precio: int
    area_m2: float | None
    habitaciones: int | None
    banos: int | None
    parqueaderos: int | None
    contacto_nombre: str
    telefono: str | None
    correo: str | None
    fotos: list[FotoAnuncioSalida]

    @classmethod
    def desde(cls, v: AnuncioConFotos) -> "AnuncioPublicoSalida":
        a, d = v.anuncio, v.anuncio.datos
        return cls(
            id=a.id,
            tipo=a.tipo,
            tipo_unidad=a.tipo_unidad,
            titulo=d.titulo,
            descripcion=d.descripcion,
            precio=d.precio,
            area_m2=None if d.area_m2 is None else float(d.area_m2),
            habitaciones=d.habitaciones,
            banos=d.banos,
            parqueaderos=d.parqueaderos,
            contacto_nombre=d.contacto_nombre,
            telefono=d.telefono,
            correo=d.correo,
            fotos=[FotoAnuncioSalida.desde(f) for f in v.fotos],
        )


class AnuncioSalida(AnuncioPublicoSalida):
    unidad_id: UUID
    unidad_etiqueta: str
    publicado_por_nombre: str
    estado: EstadoAnuncio
    motivo_rechazo: str | None
    motivo_retiro: str | None
    revisado_en: datetime | None
    vence_en: datetime | None
    retirado_en: datetime | None
    creado_en: datetime
    actualizado_en: datetime

    @classmethod
    def desde(cls, v: AnuncioConFotos) -> "AnuncioSalida":
        a = v.anuncio
        return cls(
            **AnuncioPublicoSalida.desde(v).model_dump(),
            unidad_id=a.unidad_id,
            unidad_etiqueta=a.unidad_etiqueta,
            publicado_por_nombre=a.publicado_por_nombre,
            estado=a.estado,
            motivo_rechazo=a.motivo_rechazo,
            motivo_retiro=a.motivo_retiro,
            revisado_en=a.revisado_en,
            vence_en=a.vence_en,
            retirado_en=a.retirado_en,
            creado_en=a.creado_en,
            actualizado_en=a.actualizado_en,
        )


class UnidadPropiaSalida(Esquema):
    id: UUID
    torre_bloque: str
    numero: str
    tipo: TipoUnidad

    @classmethod
    def desde(cls, u: Unidad) -> "UnidadPropiaSalida":
        return cls(id=u.id, torre_bloque=u.torre_bloque, numero=u.numero, tipo=u.tipo)


class MisAnunciosSalida(Esquema):
    anuncios: list[AnuncioSalida]
    unidades: list[UnidadPropiaSalida]

    @classmethod
    def desde(cls, m: MisAnuncios) -> "MisAnunciosSalida":
        return cls(
            anuncios=[AnuncioSalida.desde(a) for a in m.anuncios],
            unidades=[UnidadPropiaSalida.desde(u) for u in m.unidades],
        )
