"""Esquemas de la Fase 17: comercio vecinal (tiendas cercanas, pautas y emprendimientos)."""

from datetime import date, datetime
from decimal import Decimal
from typing import Annotated
from uuid import UUID

from pydantic import Field, StringConstraints

from app.api.schemas.base import Esquema
from app.application.comercio import Disponibilidad
from app.domain.comercio import (
    Categoria,
    Contacto,
    Coordenadas,
    DatosPlan,
    DatosTienda,
    Emprendimiento,
    EstadisticaMensual,
    Pauta,
    PlanPublicidad,
    Reporte,
    Tienda,
    TiendaCercana,
    TiendaEnConjunto,
    UbicacionConjunto,
)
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

Motivo = Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=500)]
Nombre = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=100)]
Descripcion = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=10, max_length=1000)
]
Horario = Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=200)]
Celular = Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^\+?[0-9]{7,15}$")]
SitioWeb = Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^https://\S{4,300}$")]
Latitud = Annotated[Decimal, Field(ge=-90, le=90, max_digits=9, decimal_places=6)]
Longitud = Annotated[Decimal, Field(ge=-180, le=180, max_digits=9, decimal_places=6)]


class ContactoEsquema(Esquema):
    whatsapp: Celular | None = None
    telefono: Celular | None = None
    sitio_web: SitioWeb | None = None

    @classmethod
    def desde(cls, c: Contacto) -> "ContactoEsquema":
        return cls(whatsapp=c.whatsapp, telefono=c.telefono, sitio_web=c.sitio_web)

    def a_dominio(self) -> Contacto:
        return Contacto(whatsapp=self.whatsapp, telefono=self.telefono, sitio_web=self.sitio_web)


# -- plataforma ---------------------------------------------------------------------------


class CategoriaEntrada(Esquema):
    nombre: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=60)]
    activa: bool = True


class CategoriaSalida(Esquema):
    id: UUID
    nombre: str
    activa: bool

    @classmethod
    def desde(cls, c: Categoria) -> "CategoriaSalida":
        return cls(id=c.id, nombre=c.nombre, activa=c.activa)


class UbicacionEntrada(Esquema):
    latitud: Latitud
    longitud: Longitud

    def a_dominio(self) -> Coordenadas:
        return Coordenadas(latitud=self.latitud, longitud=self.longitud)


class UbicacionConjuntoSalida(Esquema):
    conjunto_id: UUID
    conjunto_nombre: str
    ciudad: str
    latitud: Decimal | None
    longitud: Decimal | None

    @classmethod
    def desde(cls, u: UbicacionConjunto) -> "UbicacionConjuntoSalida":
        return cls(
            conjunto_id=u.conjunto_id,
            conjunto_nombre=u.conjunto_nombre,
            ciudad=u.ciudad,
            latitud=u.coordenadas.latitud if u.coordenadas else None,
            longitud=u.coordenadas.longitud if u.coordenadas else None,
        )


class TiendaEntrada(Esquema):
    razon_social: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=2, max_length=150)
    ]
    nombre_comercial: Nombre
    tipo_documento: TipoDocumentoTienda
    documento: Annotated[
        str, StringConstraints(strip_whitespace=True, pattern=r"^[0-9]{5,15}(-[0-9])?$")
    ]
    direccion: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=5, max_length=200)
    ]
    latitud: Latitud
    longitud: Longitud
    categoria_id: UUID
    descripcion: Descripcion
    horario: Horario | None = None
    contacto: ContactoEsquema

    def a_dominio(self) -> DatosTienda:
        return DatosTienda(
            razon_social=self.razon_social,
            nombre_comercial=self.nombre_comercial,
            tipo_documento=self.tipo_documento,
            documento=self.documento,
            direccion=self.direccion,
            coordenadas=Coordenadas(latitud=self.latitud, longitud=self.longitud),
            categoria_id=self.categoria_id,
            descripcion=self.descripcion,
            horario=self.horario,
            contacto=self.contacto.a_dominio(),
        )


class TiendaSalida(Esquema):
    id: UUID
    razon_social: str
    nombre_comercial: str
    tipo_documento: TipoDocumentoTienda
    documento: str
    direccion: str
    latitud: Decimal
    longitud: Decimal
    categoria_id: UUID
    categoria_nombre: str
    descripcion: str
    horario: str | None
    contacto: ContactoEsquema
    estado: EstadoTienda
    verificada_en: datetime | None
    motivo_suspension: str | None
    creada_en: datetime

    @classmethod
    def desde(cls, t: Tienda) -> "TiendaSalida":
        d = t.datos
        return cls(
            id=t.id,
            razon_social=d.razon_social,
            nombre_comercial=d.nombre_comercial,
            tipo_documento=d.tipo_documento,
            documento=d.documento,
            direccion=d.direccion,
            latitud=d.coordenadas.latitud,
            longitud=d.coordenadas.longitud,
            categoria_id=d.categoria_id,
            categoria_nombre=t.categoria_nombre,
            descripcion=d.descripcion,
            horario=d.horario,
            contacto=ContactoEsquema.desde(d.contacto),
            estado=t.estado,
            verificada_en=t.verificada_en,
            motivo_suspension=t.motivo_suspension,
            creada_en=t.creada_en,
        )


class MotivoComercioEntrada(Esquema):
    motivo: Motivo


class PlanPublicidadEntrada(Esquema):
    nombre: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=80)]
    radio_km: Annotated[Decimal, Field(ge=Decimal("0.5"), le=50, max_digits=5, decimal_places=2)]
    valor_mensual: int = Field(ge=1, le=1_000_000_000)
    descuento_anual_pct: Annotated[Decimal, Field(ge=0, le=90, max_digits=5, decimal_places=2)] = (
        Decimal(0)
    )
    vigente_desde: date

    def a_dominio(self) -> DatosPlan:
        return DatosPlan(
            nombre=self.nombre,
            radio_km=self.radio_km,
            valor_mensual=self.valor_mensual,
            descuento_anual_pct=self.descuento_anual_pct,
            vigente_desde=self.vigente_desde,
        )


class PlanPublicidadSalida(Esquema):
    id: UUID
    nombre: str
    radio_km: Decimal
    valor_mensual: int
    descuento_anual_pct: Decimal
    vigente_desde: date
    vigente_hasta: date | None
    creado_en: datetime

    @classmethod
    def desde(cls, p: PlanPublicidad) -> "PlanPublicidadSalida":
        return cls(
            id=p.id,
            nombre=p.datos.nombre,
            radio_km=p.datos.radio_km,
            valor_mensual=p.datos.valor_mensual,
            descuento_anual_pct=p.datos.descuento_anual_pct,
            vigente_desde=p.datos.vigente_desde,
            vigente_hasta=p.vigente_hasta,
            creado_en=p.creado_en,
        )


class PautaEntrada(Esquema):
    plan_id: UUID
    periodicidad: Periodicidad
    desde: date


class PagoPautaEntrada(Esquema):
    referencia: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=3, max_length=100)
    ]


class PautaSalida(Esquema):
    id: UUID
    tienda_id: UUID
    plan_id: UUID
    plan_nombre: str
    periodicidad: Periodicidad
    desde: date
    # Exclusivo: la pauta cubre hasta el día anterior.
    hasta: date
    radio_km: Decimal
    valor: int
    estado: EstadoPauta
    vigente: bool
    referencia_pago: str | None
    pagada_en: datetime | None
    motivo_anulacion: str | None
    creada_en: datetime

    @classmethod
    def desde_pauta(cls, p: Pauta, hoy: date) -> "PautaSalida":
        return cls(
            id=p.id,
            tienda_id=p.tienda_id,
            plan_id=p.plan_id,
            plan_nombre=p.plan_nombre,
            periodicidad=p.periodicidad,
            desde=p.desde,
            hasta=p.hasta,
            radio_km=p.radio_km,
            valor=p.valor,
            estado=p.estado,
            vigente=p.vigente(hoy),
            referencia_pago=p.referencia_pago,
            pagada_en=p.pagada_en,
            motivo_anulacion=p.motivo_anulacion,
            creada_en=p.creada_en,
        )


class EstadisticaSalida(Esquema):
    mes: str
    conjunto_id: UUID
    conjunto_nombre: str
    impresiones: int
    clics_contacto: int

    @classmethod
    def desde(cls, e: EstadisticaMensual) -> "EstadisticaSalida":
        return cls(
            mes=e.mes,
            conjunto_id=e.conjunto_id,
            conjunto_nombre=e.conjunto_nombre,
            impresiones=e.impresiones,
            clics_contacto=e.clics_contacto,
        )


class AtencionReporteEntrada(Esquema):
    estado: EstadoReporte
    respuesta: Motivo


class ReporteSalida(Esquema):
    id: UUID
    conjunto_id: UUID
    conjunto_nombre: str
    tipo_publicacion: TipoPublicacion
    publicacion_id: UUID
    publicacion_nombre: str
    motivo: str
    estado: EstadoReporte
    respuesta: str | None
    creado_en: datetime
    atendido_en: datetime | None

    @classmethod
    def desde(cls, r: Reporte) -> "ReporteSalida":
        return cls(
            id=r.id,
            conjunto_id=r.conjunto_id,
            conjunto_nombre=r.conjunto_nombre,
            tipo_publicacion=r.tipo,
            publicacion_id=r.publicacion_id,
            publicacion_nombre=r.publicacion_nombre,
            motivo=r.motivo,
            estado=r.estado,
            respuesta=r.respuesta,
            creado_en=r.creado_en,
            atendido_en=r.atendido_en,
        )


# -- conjunto -----------------------------------------------------------------------------


class DisponibilidadComercioSalida(Esquema):
    emprendimientos: bool
    tiendas: bool
    oculta_tarjeta: bool

    @classmethod
    def desde(cls, d: Disponibilidad) -> "DisponibilidadComercioSalida":
        return cls(
            emprendimientos=d.emprendimientos, tiendas=d.tiendas, oculta_tarjeta=d.oculta_tarjeta
        )


class PreferenciaPublicidadEntrada(Esquema):
    oculta_tarjeta_inicio: bool


class TiendaCercanaSalida(Esquema):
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
    contacto: ContactoEsquema
    distancia_km: Decimal

    @classmethod
    def desde(cls, t: TiendaCercana) -> "TiendaCercanaSalida":
        return cls(
            id=t.id,
            nombre_comercial=t.nombre_comercial,
            razon_social=t.razon_social,
            tipo_documento=t.tipo_documento,
            documento=t.documento,
            direccion=t.direccion,
            categoria_id=t.categoria_id,
            categoria_nombre=t.categoria_nombre,
            descripcion=t.descripcion,
            horario=t.horario,
            contacto=ContactoEsquema.desde(t.contacto),
            distancia_km=t.distancia_km,
        )


class TiendaEnConjuntoSalida(Esquema):
    id: UUID
    nombre_comercial: str
    categoria_nombre: str
    distancia_km: Decimal
    bloqueada: bool

    @classmethod
    def desde(cls, t: TiendaEnConjunto) -> "TiendaEnConjuntoSalida":
        return cls(
            id=t.id,
            nombre_comercial=t.nombre_comercial,
            categoria_nombre=t.categoria_nombre,
            distancia_km=t.distancia_km,
            bloqueada=t.bloqueada,
        )


class EmprendimientoSalida(Esquema):
    id: UUID
    origen: OrigenEmprendimiento
    nombre: str
    responsable_nombre: str
    categoria_id: UUID
    categoria_nombre: str
    descripcion: str
    horario: str | None
    contacto: ContactoEsquema
    mostrar_unidad: bool
    # Solo si el emprendedor autorizó mostrarla (o para él y la administración).
    unidad_etiqueta: str | None
    foto_ids: list[UUID]
    estado: EstadoEmprendimiento
    motivo: str | None
    propio: bool
    publicado_por_nombre: str | None
    creado_en: datetime

    @classmethod
    def para(cls, e: Emprendimiento, usuario_id: UUID, ve_autor: bool) -> "EmprendimientoSalida":
        d = e.datos
        return cls(
            id=e.id,
            origen=d.origen,
            nombre=d.nombre,
            responsable_nombre=d.responsable_nombre,
            categoria_id=d.categoria_id,
            categoria_nombre=e.categoria_nombre,
            descripcion=d.descripcion,
            horario=d.horario,
            contacto=ContactoEsquema.desde(d.contacto),
            mostrar_unidad=d.mostrar_unidad,
            unidad_etiqueta=e.unidad_etiqueta,
            foto_ids=list(e.foto_ids),
            estado=e.estado,
            motivo=e.motivo,
            propio=e.usuario_id == usuario_id,
            publicado_por_nombre=e.usuario_nombre if ve_autor else None,
            creado_en=e.creado_en,
        )


class ReporteEntrada(Esquema):
    tipo_publicacion: TipoPublicacion
    publicacion_id: UUID
    motivo: Motivo
