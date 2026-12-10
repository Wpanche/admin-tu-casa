"""Esquemas del cambio del consejo de administración."""

from datetime import date, datetime
from uuid import UUID

from pydantic import Field

from app.api.schemas.base import Esquema
from app.application.consejo import DetalleCambio, PersonaCambio, VistaConsejo
from app.domain.consejo import (
    EstadoCambioConsejo,
    RevisorCambioConsejo,
    VotoCambioConsejo,
    VotoConsejero,
)
from app.domain.entidades import MiembroConjunto


class PersonaCambioSalida(Esquema):
    id: UUID
    nombre_completo: str
    unidad: str | None

    @classmethod
    def desde(cls, persona: PersonaCambio) -> "PersonaCambioSalida":
        return cls(id=persona.id, nombre_completo=persona.nombre_completo, unidad=persona.unidad)


class ConsejeroSalida(Esquema):
    membresia_id: UUID
    usuario_id: UUID
    nombre_completo: str
    desde: date

    @classmethod
    def desde_miembro(cls, miembro: MiembroConjunto) -> "ConsejeroSalida":
        return cls(
            membresia_id=miembro.membresia.id,
            usuario_id=miembro.usuario.id,
            nombre_completo=miembro.usuario.nombre_completo,
            desde=miembro.membresia.fecha_inicio,
        )


class VotoConsejeroSalida(Esquema):
    usuario_id: UUID
    nombre_completo: str
    voto: VotoCambioConsejo
    comentario: str | None
    votado_en: datetime

    @classmethod
    def desde(cls, voto: VotoConsejero) -> "VotoConsejeroSalida":
        return cls(
            usuario_id=voto.usuario_id,
            nombre_completo=voto.nombre_completo,
            voto=voto.voto,
            comentario=voto.comentario,
            votado_en=voto.votado_en,
        )


class CambioConsejoSalida(Esquema):
    id: UUID
    conjunto_id: UUID
    conjunto_nombre: str
    fecha_asamblea: date
    periodo_hasta: date
    entrantes: list[PersonaCambioSalida]
    salientes: list[PersonaCambioSalida]
    revisa: RevisorCambioConsejo
    estado: EstadoCambioConsejo
    motivo_rechazo: str | None
    propuesto_en: datetime
    resuelto_en: datetime | None
    votos: list[VotoConsejeroSalida]
    consejeros_vigentes: int
    votos_necesarios: int

    @classmethod
    def desde(cls, detalle: DetalleCambio) -> "CambioConsejoSalida":
        c = detalle.cambio
        return cls(
            id=c.id,
            conjunto_id=c.conjunto_id,
            conjunto_nombre=detalle.conjunto_nombre,
            fecha_asamblea=c.fecha_asamblea,
            periodo_hasta=c.periodo_hasta,
            entrantes=[PersonaCambioSalida.desde(p) for p in detalle.entrantes],
            salientes=[PersonaCambioSalida.desde(p) for p in detalle.salientes],
            revisa=c.revisa,
            estado=c.estado,
            motivo_rechazo=c.motivo_rechazo,
            propuesto_en=c.propuesto_en,
            resuelto_en=c.resuelto_en,
            votos=[VotoConsejeroSalida.desde(v) for v in c.votos],
            consejeros_vigentes=detalle.consejeros_vigentes,
            votos_necesarios=detalle.votos_necesarios,
        )


class ConsejoSalida(Esquema):
    miembros: list[ConsejeroSalida]
    candidatos: list[PersonaCambioSalida]
    periodo_hasta: date | None
    vencido: bool
    pendiente: CambioConsejoSalida | None
    historial: list[CambioConsejoSalida]
    puede_votar: bool
    ya_voto: bool

    @classmethod
    def desde(cls, vista: VistaConsejo) -> "ConsejoSalida":
        return cls(
            miembros=[ConsejeroSalida.desde_miembro(m) for m in vista.miembros],
            candidatos=[PersonaCambioSalida.desde(p) for p in vista.candidatos],
            periodo_hasta=vista.periodo_hasta,
            vencido=vista.vencido,
            pendiente=CambioConsejoSalida.desde(vista.pendiente) if vista.pendiente else None,
            historial=[CambioConsejoSalida.desde(d) for d in vista.historial],
            puede_votar=vista.puede_votar,
            ya_voto=vista.ya_voto,
        )


class VotoCambioConsejoEntrada(Esquema):
    voto: VotoCambioConsejo
    comentario: str | None = Field(default=None, max_length=500)


class ResolucionCambioConsejoEntrada(Esquema):
    aprobar: bool
    motivo: str | None = Field(default=None, max_length=500)


class ResultadoVotoSalida(Esquema):
    estado: EstadoCambioConsejo
