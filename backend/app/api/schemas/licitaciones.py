"""Esquemas del registro de proveedores y las licitaciones."""

from datetime import datetime
from enum import StrEnum
from typing import Literal
from uuid import UUID

from pydantic import Field

from app.api.schemas.base import Esquema
from app.application.licitaciones import (
    DetalleLicitacion,
    LicitacionPublica,
    PortalPropuesta,
    ResumenLicitacion,
)
from app.domain.enums import DecisionVoto, ReglaAprobacion
from app.domain.licitaciones import (
    DatosLicitacion,
    EstadoLicitacion,
    EstadoRegistro,
    Invitacion,
    Licitacion,
    Propuesta,
    RegistroProveedor,
    VotoLicitacion,
)

# -- registro de proveedores ------------------------------------------------------------------


class RegistroRecibidoSalida(Esquema):
    """Lo que ve quien se registra: solo la confirmación."""

    recibido_en: datetime


class RegistroSalida(Esquema):
    id: UUID
    nombre: str
    nit: str
    contacto_nombre: str
    correo: str
    telefono: str
    servicios: str
    tiene_camara: bool
    recibido_en: datetime
    estado: EstadoRegistro
    proveedor_id: UUID | None
    motivo_rechazo: str | None
    resuelto_en: datetime | None

    @classmethod
    def desde(cls, r: RegistroProveedor) -> "RegistroSalida":
        return cls(
            id=r.id,
            nombre=r.datos.nombre,
            nit=r.datos.nit,
            contacto_nombre=r.datos.contacto_nombre,
            correo=r.datos.correo,
            telefono=r.datos.telefono,
            servicios=r.datos.servicios,
            tiene_camara=r.camara_archivo_id is not None,
            recibido_en=r.recibido_en,
            estado=r.estado,
            proveedor_id=r.proveedor_id,
            motivo_rechazo=r.motivo_rechazo,
            resuelto_en=r.resuelto_en,
        )


class RechazoRegistroEntrada(Esquema):
    motivo: str = Field(max_length=2000)


# -- licitaciones ---------------------------------------------------------------------------


class LicitacionEntrada(Esquema):
    titulo: str = Field(max_length=150)
    descripcion: str = Field(max_length=4000)
    categoria_id: UUID
    publica: bool
    cierra_en: datetime

    def datos(self) -> DatosLicitacion:
        return DatosLicitacion(
            titulo=self.titulo,
            descripcion=self.descripcion,
            categoria_id=self.categoria_id,
            publica=self.publica,
            cierra_en=self.cierra_en,
        )


class AmpliacionEntrada(Esquema):
    cierra_en: datetime


class InvitacionEntrada(Esquema):
    proveedor_id: UUID
    correo: str = Field(max_length=254)


class TerminoEntrada(Esquema):
    estado: Literal[EstadoLicitacion.DESIERTA, EstadoLicitacion.CANCELADA]
    motivo: str = Field(max_length=2000)


class AdjudicacionEntrada(Esquema):
    propuesta_id: UUID
    motivo: str | None = Field(default=None, max_length=2000)
    justificacion: str | None = Field(default=None, max_length=2000)


class VotoLicitacionEntrada(Esquema):
    decision: DecisionVoto
    comentario: str | None = Field(default=None, max_length=1000)


class LicitacionSalida(Esquema):
    id: UUID
    titulo: str
    descripcion: str
    categoria_id: UUID
    categoria_nombre: str
    publica: bool
    cierra_en: datetime
    estado: EstadoLicitacion
    abierta_en: datetime | None
    propuesta_id: UUID | None
    motivo_eleccion: str | None
    justificacion: str | None
    propuestas_recibidas: int | None
    regla_aprobacion: ReglaAprobacion | None
    motivo_cierre: str | None
    resuelta_en: datetime | None
    creada_en: datetime

    @classmethod
    def desde(cls, lic: Licitacion) -> "LicitacionSalida":
        return cls(
            id=lic.id,
            titulo=lic.datos.titulo,
            descripcion=lic.datos.descripcion,
            categoria_id=lic.datos.categoria_id,
            categoria_nombre=lic.categoria_nombre,
            publica=lic.datos.publica,
            cierra_en=lic.datos.cierra_en,
            estado=lic.estado,
            abierta_en=lic.abierta_en,
            propuesta_id=lic.propuesta_id,
            motivo_eleccion=lic.motivo_eleccion,
            justificacion=lic.justificacion,
            propuestas_recibidas=lic.propuestas_recibidas,
            regla_aprobacion=lic.regla_aprobacion,
            motivo_cierre=lic.motivo_cierre,
            resuelta_en=lic.resuelta_en,
            creada_en=lic.creada_en,
        )


class ResumenLicitacionSalida(LicitacionSalida):
    invitados: int
    recibidas: int

    @classmethod
    def de_resumen(cls, r: ResumenLicitacion) -> "ResumenLicitacionSalida":
        base = LicitacionSalida.desde(r.licitacion).model_dump()
        return cls(**base, invitados=r.invitados, recibidas=r.propuestas)


class InvitacionSalida(Esquema):
    id: UUID
    proveedor_id: UUID
    proveedor_nombre: str
    proveedor_nit: str
    correo: str
    creada_en: datetime

    @classmethod
    def desde(cls, i: Invitacion) -> "InvitacionSalida":
        return cls(
            id=i.id,
            proveedor_id=i.proveedor_id,
            proveedor_nombre=i.proveedor_nombre,
            proveedor_nit=i.proveedor_nit,
            correo=i.correo,
            creada_en=i.creada_en,
        )


class PropuestaSalida(Esquema):
    id: UUID
    proveedor_id: UUID
    proveedor_nombre: str
    proveedor_nit: str
    valor: int
    plazo_dias: int
    descripcion: str
    versiones: int
    enviada_en: datetime
    actualizada_en: datetime

    @classmethod
    def desde(cls, p: Propuesta) -> "PropuestaSalida":
        return cls(
            id=p.id,
            proveedor_id=p.proveedor_id,
            proveedor_nombre=p.proveedor_nombre,
            proveedor_nit=p.proveedor_nit,
            valor=p.datos.valor,
            plazo_dias=p.datos.plazo_dias,
            descripcion=p.datos.descripcion,
            versiones=p.versiones,
            enviada_en=p.enviada_en,
            actualizada_en=p.actualizada_en,
        )


class VotoLicitacionSalida(Esquema):
    consejero_id: UUID
    consejero_nombre: str
    decision: DecisionVoto
    comentario: str | None
    fecha: datetime

    @classmethod
    def desde(cls, v: VotoLicitacion) -> "VotoLicitacionSalida":
        return cls(
            consejero_id=v.consejero_id,
            consejero_nombre=v.consejero_nombre,
            decision=v.decision,
            comentario=v.comentario,
            fecha=v.fecha,
        )


class EscrutinioSalida(Esquema):
    a_favor: int
    en_contra: int
    habilitados: int


class DetalleLicitacionSalida(Esquema):
    licitacion: LicitacionSalida
    invitaciones: list[InvitacionSalida]
    recibidas: int
    # Vacía hasta el cierre: las propuestas son selladas.
    propuestas: list[PropuestaSalida]
    cerrada: bool
    min_propuestas: int
    umbral: int
    votos: list[VotoLicitacionSalida]
    escrutinio: EscrutinioSalida | None
    puede_editar: bool
    puede_votar: bool

    @classmethod
    def desde(cls, d: DetalleLicitacion) -> "DetalleLicitacionSalida":
        return cls(
            licitacion=LicitacionSalida.desde(d.licitacion),
            invitaciones=[InvitacionSalida.desde(i) for i in d.invitaciones],
            recibidas=d.recibidas,
            propuestas=[PropuestaSalida.desde(p) for p in d.propuestas],
            cerrada=d.cerrada,
            min_propuestas=d.min_propuestas,
            umbral=d.umbral,
            votos=[VotoLicitacionSalida.desde(v) for v in d.votos],
            escrutinio=(
                EscrutinioSalida(
                    a_favor=d.escrutinio.a_favor,
                    en_contra=d.escrutinio.en_contra,
                    habilitados=d.escrutinio.habilitados,
                )
                if d.escrutinio
                else None
            ),
            puede_editar=d.puede_editar,
            puede_votar=d.puede_votar,
        )


class CreadaSalida(Esquema):
    id: UUID


# -- página del proveedor invitado ----------------------------------------------------------


class MiPropuestaSalida(Esquema):
    valor: int
    plazo_dias: int
    descripcion: str
    versiones: int
    actualizada_en: datetime


class PortalPropuestaSalida(Esquema):
    conjunto: str
    ciudad: str
    proveedor: str
    titulo: str
    descripcion: str
    categoria: str
    cierra_en: datetime
    abierta: bool
    propuesta: MiPropuestaSalida | None

    @classmethod
    def desde(cls, p: PortalPropuesta) -> "PortalPropuestaSalida":
        propia = p.propuesta
        return cls(
            conjunto=p.conjunto.nombre,
            ciudad=p.conjunto.ciudad,
            proveedor=p.invitacion.proveedor_nombre,
            titulo=p.licitacion.datos.titulo,
            descripcion=p.licitacion.datos.descripcion,
            categoria=p.licitacion.categoria_nombre,
            cierra_en=p.licitacion.datos.cierra_en,
            abierta=p.abierta,
            propuesta=(
                MiPropuestaSalida(
                    valor=propia.datos.valor,
                    plazo_dias=propia.datos.plazo_dias,
                    descripcion=propia.datos.descripcion,
                    versiones=propia.versiones,
                    actualizada_en=propia.actualizada_en,
                )
                if propia
                else None
            ),
        )


# -- página pública ---------------------------------------------------------------------------


class EstadoPublico(StrEnum):
    ABIERTA = "ABIERTA"
    EN_EVALUACION = "EN_EVALUACION"
    ADJUDICADA = "ADJUDICADA"
    DESIERTA = "DESIERTA"


class LicitacionPublicaSalida(Esquema):
    id: UUID
    titulo: str
    descripcion: str
    categoria: str
    cierra_en: datetime
    estado: EstadoPublico
    adjudicada_a: str | None
    valor_adjudicado: int | None
    propuestas_recibidas: int | None
    motivo_desierta: str | None

    @classmethod
    def desde(cls, p: LicitacionPublica) -> "LicitacionPublicaSalida":
        lic = p.licitacion
        if lic.estado == EstadoLicitacion.ADJUDICADA:
            estado = EstadoPublico.ADJUDICADA
        elif lic.estado == EstadoLicitacion.DESIERTA:
            estado = EstadoPublico.DESIERTA
        elif p.cerrada:
            estado = EstadoPublico.EN_EVALUACION
        else:
            estado = EstadoPublico.ABIERTA
        return cls(
            id=lic.id,
            titulo=lic.datos.titulo,
            descripcion=lic.datos.descripcion,
            categoria=lic.categoria_nombre,
            cierra_en=lic.datos.cierra_en,
            estado=estado,
            adjudicada_a=p.adjudicada_a,
            valor_adjudicado=p.valor_adjudicado,
            propuestas_recibidas=(
                lic.propuestas_recibidas if estado == EstadoPublico.ADJUDICADA else None
            ),
            motivo_desierta=lic.motivo_cierre if estado == EstadoPublico.DESIERTA else None,
        )
