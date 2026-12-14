"""Esquemas de visitas, portería, correspondencia, minuta, trasteos, llamadas y push.

Los esquemas que recibe el GUARD excluyen los datos sensibles: los teléfonos van enmascarados
y nunca se incluyen los códigos de las autorizaciones ni datos de contacto de los residentes.
"""

from datetime import date, datetime, time
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AwareDatetime, Field, StringConstraints

from app.api.schemas.base import Esquema
from app.api.schemas.registros import VehiculoSalida
from app.application.porteria import FichaUnidad, ResultadoBusqueda
from app.application.visitas import codigos_visibles, enmascarar_telefono
from app.domain.entidades import Unidad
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
    TipoResidente,
    TipoTrasteo,
    TipoUnidad,
)
from app.domain.porteria import (
    AutorizacionVisita,
    Correspondencia,
    EntradaMinuta,
    LlamadaPorteria,
    RegistroAcceso,
    Trasteo,
)

Nombre = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=120)]
Documento = Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=30)]
Corto = Annotated[str, StringConstraints(strip_whitespace=True, max_length=30)]
Observaciones = Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)]


# -- visitas -----------------------------------------------------------------------------


class VisitaEntrada(Esquema):
    unidad_id: UUID
    nombre_visitante: Nombre
    documento_visitante: Documento
    telefono_visitante: Corto | None = None
    placa_vehiculo: Corto | None = None
    fecha_inicio: AwareDatetime
    fecha_fin: AwareDatetime
    # El residente declara que informó al visitante sobre el uso de sus datos (Ley 1581).
    aviso_privacidad_informado: Literal[True]


class RespuestaVisitaEntrada(Esquema):
    aprobar: bool


class VisitaSalida(Esquema):
    """Vista del residente: incluye el QR y el código corto para compartirlos, solo mientras
    la visita sirve para entrar (``visitas.codigos_visibles``); si no, son nulos."""

    id: UUID
    unidad_id: UUID
    unidad_etiqueta: str
    creado_por_nombre: str
    nombre_visitante: str | None
    documento_visitante: str | None
    telefono_visitante: str | None
    placa_vehiculo: str | None
    codigo_qr: UUID | None
    codigo_corto: str | None
    fecha_inicio: datetime
    fecha_fin: datetime
    origen: OrigenVisita
    estado: EstadoVisita
    respondida_en: datetime | None
    creada_en: datetime

    @classmethod
    def desde(cls, v: AutorizacionVisita, ahora: datetime) -> "VisitaSalida":
        con_codigos = codigos_visibles(v, ahora)
        return cls(
            id=v.id,
            unidad_id=v.unidad_id,
            unidad_etiqueta=v.unidad_etiqueta,
            creado_por_nombre=v.creado_por_nombre,
            nombre_visitante=v.nombre_visitante,
            documento_visitante=v.documento_visitante,
            telefono_visitante=v.telefono_visitante,
            placa_vehiculo=v.placa_vehiculo,
            codigo_qr=v.codigo_qr if con_codigos else None,
            codigo_corto=v.codigo_corto if con_codigos else None,
            fecha_inicio=v.fecha_inicio,
            fecha_fin=v.fecha_fin,
            origen=v.origen,
            estado=v.estado,
            respondida_en=v.respondida_en,
            creada_en=v.creada_en,
        )


class VisitaPorteriaSalida(Esquema):
    """Vista del guarda: sin códigos y con el teléfono enmascarado."""

    id: UUID
    unidad_id: UUID
    unidad_etiqueta: str
    autorizada_por: str
    nombre_visitante: str | None
    documento_visitante: str | None
    telefono_visitante: str | None
    placa_vehiculo: str | None
    fecha_inicio: datetime
    fecha_fin: datetime
    origen: OrigenVisita
    estado: EstadoVisita
    vigente: bool

    @classmethod
    def desde(cls, v: AutorizacionVisita, ahora: datetime) -> "VisitaPorteriaSalida":
        return cls(
            id=v.id,
            unidad_id=v.unidad_id,
            unidad_etiqueta=v.unidad_etiqueta,
            autorizada_por=v.creado_por_nombre,
            nombre_visitante=v.nombre_visitante,
            documento_visitante=v.documento_visitante,
            telefono_visitante=enmascarar_telefono(v.telefono_visitante),
            placa_vehiculo=v.placa_vehiculo,
            fecha_inicio=v.fecha_inicio,
            fecha_fin=v.fecha_fin,
            origen=v.origen,
            estado=v.estado,
            vigente=v.vigente(ahora),
        )


class BusquedaCodigoEntrada(Esquema):
    valor: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64)]


class ResultadoCodigoSalida(Esquema):
    visita: VisitaPorteriaSalida
    metodo: MetodoValidacion


class IngresoEntrada(Esquema):
    metodo: MetodoValidacion
    documento_verificado: bool
    observaciones: Observaciones | None = None


class AprobacionEnPorteriaEntrada(Esquema):
    unidad_id: UUID
    nombre_visitante: Nombre
    documento_visitante: Documento
    telefono_visitante: Corto | None = None
    placa_vehiculo: Corto | None = None


class ProtocoloEntrada(Esquema):
    documento_verificado: bool
    observaciones: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)
    ]


class AccesoManualEntrada(Esquema):
    unidad_id: UUID
    tipo: TipoAcceso
    nombre_persona: Nombre
    documento: Documento | None = None
    placa: Corto | None = None
    documento_verificado: bool
    observaciones: Observaciones | None = None


class AccesoSalida(Esquema):
    id: UUID
    unidad_id: UUID
    unidad_etiqueta: str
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

    @classmethod
    def desde(cls, r: RegistroAcceso) -> "AccesoSalida":
        return cls(
            id=r.id,
            unidad_id=r.unidad_id,
            unidad_etiqueta=r.unidad_etiqueta,
            guarda_nombre=r.guarda_nombre,
            autorizacion_id=r.autorizacion_id,
            tipo=r.tipo,
            nombre_persona=r.nombre_persona,
            documento=r.documento,
            placa=r.placa,
            metodo_validacion=r.metodo_validacion,
            documento_verificado=r.documento_verificado,
            observaciones=r.observaciones,
            hora_entrada=r.hora_entrada,
            hora_salida=r.hora_salida,
        )


# -- buscador y ficha --------------------------------------------------------------------


class UnidadPorteriaSalida(Esquema):
    id: UUID
    torre_bloque: str
    numero: str
    tipo: TipoUnidad

    @classmethod
    def desde(cls, u: Unidad) -> "UnidadPorteriaSalida":
        return cls(id=u.id, torre_bloque=u.torre_bloque, numero=u.numero, tipo=u.tipo)


class ResultadoBusquedaSalida(Esquema):
    unidad: UnidadPorteriaSalida
    placas: list[str]

    @classmethod
    def desde(cls, r: ResultadoBusqueda) -> "ResultadoBusquedaSalida":
        return cls(unidad=UnidadPorteriaSalida.desde(r.unidad), placas=list(r.placas))


class ResidenteVisibleSalida(Esquema):
    nombre: str
    tipo: TipoResidente | None


class CorrespondenciaSalida(Esquema):
    id: UUID
    unidad_id: UUID
    unidad_etiqueta: str
    guarda_nombre: str
    tipo: TipoCorrespondencia
    remitente: str | None
    tiene_foto: bool
    estado: EstadoCorrespondencia
    fecha_recepcion: datetime
    fecha_entrega: datetime | None
    recibido_por_nombre: str | None

    @classmethod
    def desde(cls, c: Correspondencia) -> "CorrespondenciaSalida":
        return cls(
            id=c.id,
            unidad_id=c.unidad_id,
            unidad_etiqueta=c.unidad_etiqueta,
            guarda_nombre=c.guarda_nombre,
            tipo=c.tipo,
            remitente=c.remitente,
            tiene_foto=c.foto is not None,
            estado=c.estado,
            fecha_recepcion=c.fecha_recepcion,
            fecha_entrega=c.fecha_entrega,
            recibido_por_nombre=c.recibido_por_nombre,
        )


class EntregaEntrada(Esquema):
    recibido_por: Nombre


class PersonaTrasteoEsquema(Esquema):
    nombre: Nombre
    documento: Documento


class TrasteoEntrada(Esquema):
    unidad_id: UUID
    tipo: TipoTrasteo
    fecha: date
    hora_inicio: time
    hora_fin: time
    placa_vehiculo: Corto
    empresa: Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)] | None = None
    personal: list[PersonaTrasteoEsquema]


class TrasteoSalida(Esquema):
    id: UUID
    unidad_id: UUID
    unidad_etiqueta: str
    solicitado_por_nombre: str
    tipo: TipoTrasteo
    fecha: date
    hora_inicio: time
    hora_fin: time
    placa_vehiculo: str | None
    empresa: str | None
    personal: list[PersonaTrasteoEsquema]
    estado: EstadoTrasteo
    motivo_rechazo: str | None
    iniciado_en: datetime | None
    terminado_en: datetime | None
    observaciones_porteria: str | None
    novedades_danos: str | None
    tiene_foto_novedad: bool
    creado_en: datetime

    @classmethod
    def desde(cls, t: Trasteo) -> "TrasteoSalida":
        d = t.datos
        return cls(
            id=t.id,
            unidad_id=t.unidad_id,
            unidad_etiqueta=t.unidad_etiqueta,
            solicitado_por_nombre=t.solicitado_por_nombre,
            tipo=d.tipo,
            fecha=d.fecha,
            hora_inicio=d.hora_inicio,
            hora_fin=d.hora_fin,
            placa_vehiculo=d.placa_vehiculo,
            empresa=d.empresa,
            personal=[
                PersonaTrasteoEsquema(nombre=p.nombre, documento=p.documento) for p in d.personal
            ],
            estado=t.estado,
            motivo_rechazo=t.motivo_rechazo,
            iniciado_en=t.iniciado_en,
            terminado_en=t.terminado_en,
            observaciones_porteria=t.observaciones_porteria,
            novedades_danos=t.novedades_danos,
            tiene_foto_novedad=t.foto_novedad is not None,
            creado_en=t.creado_en,
        )


class ResolucionTrasteoEntrada(Esquema):
    aprobar: bool
    motivo: Observaciones | None = None


class InicioTrasteoEntrada(Esquema):
    personal_verificado: bool
    observaciones: Observaciones | None = None


class FichaUnidadSalida(Esquema):
    unidad: UnidadPorteriaSalida
    residentes: list[ResidenteVisibleSalida]
    vehiculos: list[VehiculoSalida]
    visitas: list[VisitaPorteriaSalida]
    correspondencia: list[CorrespondenciaSalida]
    trasteos: list[TrasteoSalida]

    @classmethod
    def desde(cls, f: FichaUnidad, ahora: datetime) -> "FichaUnidadSalida":
        return cls(
            unidad=UnidadPorteriaSalida.desde(f.unidad),
            residentes=[ResidenteVisibleSalida(nombre=r.nombre, tipo=r.tipo) for r in f.residentes],
            vehiculos=[VehiculoSalida.desde(v) for v in f.vehiculos],
            visitas=[VisitaPorteriaSalida.desde(v, ahora) for v in f.visitas],
            correspondencia=[CorrespondenciaSalida.desde(c) for c in f.correspondencia],
            trasteos=[TrasteoSalida.desde(t) for t in f.trasteos],
        )


# -- minuta ------------------------------------------------------------------------------


class MinutaSalida(Esquema):
    id: UUID
    guarda_nombre: str
    categoria: CategoriaMinuta
    descripcion: str
    tiene_foto: bool
    creado_en: datetime

    @classmethod
    def desde(cls, e: EntradaMinuta) -> "MinutaSalida":
        return cls(
            id=e.id,
            guarda_nombre=e.guarda_nombre,
            categoria=e.categoria,
            descripcion=e.descripcion,
            tiene_foto=e.foto is not None,
            creado_en=e.creado_en,
        )


# -- llamadas ----------------------------------------------------------------------------


class LlamadaEntrada(Esquema):
    unidad_id: UUID
    autorizacion_id: UUID | None = None


class LlamadaSalida(Esquema):
    id: UUID
    unidad_id: UUID
    unidad_etiqueta: str
    guarda_nombre: str
    autorizacion_id: UUID | None
    estado: EstadoLlamada
    inicio: datetime
    contestada_en: datetime | None
    fin: datetime | None

    @classmethod
    def desde(cls, l: LlamadaPorteria) -> "LlamadaSalida":  # noqa: E741
        return cls(
            id=l.id,
            unidad_id=l.unidad_id,
            unidad_etiqueta=l.unidad_etiqueta,
            guarda_nombre=l.guarda_nombre,
            autorizacion_id=l.autorizacion_id,
            estado=l.estado,
            inicio=l.inicio,
            contestada_en=l.contestada_en,
            fin=l.fin,
        )


class ConexionLlamadaSalida(Esquema):
    llamada: LlamadaSalida
    # Datos de la sala y del participante, tal como los entrega Amazon Chime SDK.
    sala: dict[str, object]
    participante: dict[str, object]
    timbre_segundos: int


# -- push --------------------------------------------------------------------------------


class LlavePublicaSalida(Esquema):
    llave: str


class LlavesPush(Esquema):
    # El navegador envía ``p256dh`` en minúscula; el alias camelCase sería ``p256Dh``.
    p256dh: Annotated[str, Field(alias="p256dh"), StringConstraints(min_length=20, max_length=200)]
    auth: Annotated[str, StringConstraints(min_length=8, max_length=100)]


class SuscripcionPushEntrada(Esquema):
    """El objeto ``PushSubscription.toJSON()`` del navegador."""

    endpoint: Annotated[str, StringConstraints(pattern=r"^https://", max_length=1000)]
    keys: LlavesPush


class BajaPushEntrada(Esquema):
    endpoint: Annotated[str, StringConstraints(pattern=r"^https://", max_length=1000)]


class CoberturaPushSalida(Esquema):
    con_push: int
    total: int
