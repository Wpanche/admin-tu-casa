"""Esquemas de «Mis datos»: copias de los datos y solicitudes de los titulares."""

from datetime import date, datetime
from uuid import UUID

from pydantic import Field

from app.api.schemas.base import Esquema
from app.application.derechos_titular import DetalleSolicitud, MisDatos
from app.domain.derechos_titular import (
    AlcanceSupresion,
    ConjuntoDelTitular,
    EstadoExportacion,
    EstadoSolicitudTitular,
    Exportacion,
    SolicitudTitular,
    TipoSolicitudTitular,
)


class AmbitoTitularSalida(Esquema):
    conjunto_id: UUID
    nombre: str
    vigente: bool

    @classmethod
    def desde(cls, c: ConjuntoDelTitular) -> "AmbitoTitularSalida":
        return cls(conjunto_id=c.conjunto_id, nombre=c.nombre, vigente=c.vigente)


class CopiaDatosSalida(Esquema):
    id: UUID
    estado: EstadoExportacion
    solicitada_en: datetime
    lista_en: datetime | None
    expira_en: datetime | None
    tamano_bytes: int | None

    @classmethod
    def desde(cls, e: Exportacion) -> "CopiaDatosSalida":
        return cls(
            id=e.id,
            estado=e.estado,
            solicitada_en=e.solicitada_en,
            lista_en=e.lista_en,
            expira_en=e.expira_en,
            tamano_bytes=e.tamano_bytes,
        )


class SolicitudTitularSalida(Esquema):
    id: UUID
    radicado: str
    conjunto_id: UUID | None
    conjunto_nombre: str | None
    titular_nombre: str
    titular_email: str
    tipo: TipoSolicitudTitular
    descripcion: str
    estado: EstadoSolicitudTitular
    radicada_en: datetime
    vence_el: date
    prorrogada_en: datetime | None
    motivo_prorroga: str | None
    respuesta: str | None
    respondida_por: str | None
    resuelta_en: datetime | None
    conservado: list[str]
    supresion_aplicada_en: datetime | None

    @classmethod
    def desde(cls, s: SolicitudTitular) -> "SolicitudTitularSalida":
        return cls(
            id=s.id,
            radicado=s.radicado,
            conjunto_id=s.conjunto_id,
            conjunto_nombre=s.conjunto_nombre,
            titular_nombre=s.titular_nombre,
            titular_email=s.titular_email,
            tipo=s.tipo,
            descripcion=s.descripcion,
            estado=s.estado,
            radicada_en=s.radicada_en,
            vence_el=s.vence_el,
            prorrogada_en=s.prorrogada_en,
            motivo_prorroga=s.motivo_prorroga,
            respuesta=s.respuesta,
            respondida_por=s.respondida_por_nombre,
            resuelta_en=s.resuelta_en,
            conservado=list(s.conservado),
            supresion_aplicada_en=s.supresion_aplicada_en,
        )


class MisDatosSalida(Esquema):
    ambitos: list[AmbitoTitularSalida]
    copias: list[CopiaDatosSalida]
    solicitudes: list[SolicitudTitularSalida]
    # Días que se guarda una copia lista antes de borrarse.
    dias_retencion_copia: int

    @classmethod
    def desde(cls, d: MisDatos) -> "MisDatosSalida":
        return cls(
            ambitos=[AmbitoTitularSalida.desde(a) for a in d.ambitos],
            copias=[CopiaDatosSalida.desde(e) for e in d.exportaciones],
            solicitudes=[SolicitudTitularSalida.desde(s) for s in d.solicitudes],
            dias_retencion_copia=d.dias_retencion,
        )


class SolicitudTitularEntrada(Esquema):
    # Sin conjunto: la solicitud es para la plataforma (la atiende el SUPER_ADMIN).
    conjunto_id: UUID | None = None
    tipo: TipoSolicitudTitular
    descripcion: str = Field(max_length=5000)


class AlcanceSupresionSalida(Esquema):
    obligaciones: list[str]
    familiares: list[str]
    roles_vigentes: list[str]

    @classmethod
    def desde(cls, a: AlcanceSupresion) -> "AlcanceSupresionSalida":
        return cls(
            obligaciones=list(a.obligaciones),
            familiares=list(a.familiares),
            roles_vigentes=list(a.roles_vigentes),
        )


class DetalleSolicitudTitularSalida(Esquema):
    solicitud: SolicitudTitularSalida
    alcance: AlcanceSupresionSalida | None
    # Días hábiles que faltan para el vencimiento (negativo: vencida hace tantos).
    dias_habiles_restantes: int
    # Abierta y a pocos días hábiles de vencer (según la configuración) o ya vencida.
    por_vencer: bool

    @classmethod
    def desde(cls, d: DetalleSolicitud) -> "DetalleSolicitudTitularSalida":
        return cls(
            solicitud=SolicitudTitularSalida.desde(d.solicitud),
            alcance=AlcanceSupresionSalida.desde(d.alcance) if d.alcance else None,
            dias_habiles_restantes=d.dias_habiles_restantes,
            por_vencer=d.por_vencer,
        )


class ProrrogaSolicitudEntrada(Esquema):
    motivo: str = Field(max_length=2000)


class RespuestaSolicitudEntrada(Esquema):
    # Falso: la solicitud no procede (queda RECHAZADA con la respuesta como motivo).
    procede: bool
    respuesta: str = Field(max_length=10000)
