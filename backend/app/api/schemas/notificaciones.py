"""Bandeja de notificaciones de la web y trámites pendientes."""

from datetime import datetime
from uuid import UUID

from app.api.schemas.base import Esquema
from app.application.bandeja import Bandeja, Pendiente
from app.application.novedades import Novedad, TipoNovedad
from app.domain.puertos import Notificacion


class NotificacionSalida(Esquema):
    id: UUID
    tipo: str
    titulo: str
    cuerpo: str
    ruta: str
    creada_en: datetime
    leida: bool

    @classmethod
    def desde(cls, n: Notificacion) -> "NotificacionSalida":
        return cls(
            id=n.id,
            tipo=n.tipo,
            titulo=n.titulo,
            cuerpo=n.cuerpo,
            ruta=n.ruta,
            creada_en=n.creada_en,
            leida=n.leida_en is not None,
        )


class BandejaSalida(Esquema):
    sin_leer: int
    notificaciones: list[NotificacionSalida]

    @classmethod
    def desde(cls, b: Bandeja) -> "BandejaSalida":
        return cls(
            sin_leer=b.sin_leer,
            notificaciones=[NotificacionSalida.desde(n) for n in b.notificaciones],
        )


class PendienteSalida(Esquema):
    clave: str
    texto: str
    cantidad: int
    ruta: str

    @classmethod
    def desde(cls, p: Pendiente) -> "PendienteSalida":
        return cls(clave=p.clave, texto=p.texto, cantidad=p.cantidad, ruta=p.ruta)


class NovedadSalida(Esquema):
    clave: str
    tipo: TipoNovedad
    titulo: str
    detalle: str | None
    fecha: datetime
    ruta: str | None
    destacada: bool

    @classmethod
    def desde(cls, n: Novedad) -> "NovedadSalida":
        return cls(
            clave=n.clave,
            tipo=n.tipo,
            titulo=n.titulo,
            detalle=n.detalle,
            fecha=n.fecha,
            ruta=n.ruta,
            destacada=n.destacada,
        )
