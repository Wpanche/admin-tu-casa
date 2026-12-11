"""Esquemas del cambio del consejo de administración."""

from datetime import date, datetime
from uuid import UUID

from pydantic import Field

from app.api.schemas.base import Esquema
from app.application.consejo import DetalleCambio, EleccionConsejo, PersonaCambio, VistaConsejo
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


class EleccionConsejoSalida(Esquema):
    votacion_id: UUID
    asamblea_id: UUID
    asamblea_titulo: str
    fecha: datetime
    puestos: int
    # Usuarios elegidos, de más a menos votos.
    elegidos: list[PersonaCambioSalida]
    # Empatados en el último puesto que no cabían todos: la asamblea desempató.
    empatados: list[PersonaCambioSalida]
    sin_quorum: bool

    @classmethod
    def desde(cls, e: EleccionConsejo) -> "EleccionConsejoSalida":
        return cls(
            votacion_id=e.votacion_id,
            asamblea_id=e.asamblea_id,
            asamblea_titulo=e.asamblea_titulo,
            fecha=e.fecha,
            puestos=e.puestos,
            elegidos=[PersonaCambioSalida.desde(p) for p in e.elegidos],
            empatados=[PersonaCambioSalida.desde(p) for p in e.empatados],
            sin_quorum=e.sin_quorum,
        )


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
    # Elección de la asamblea de la que sale el cambio, si se hizo en tuCasa.
    eleccion: EleccionConsejoSalida | None = None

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
            eleccion=EleccionConsejoSalida.desde(detalle.eleccion) if detalle.eleccion else None,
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
    # Elecciones recientes en asamblea, para registrar el cambio (solo la administración).
    elecciones: list[EleccionConsejoSalida]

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
            elecciones=[EleccionConsejoSalida.desde(e) for e in vista.elecciones],
        )


class VotoCambioConsejoEntrada(Esquema):
    voto: VotoCambioConsejo
    comentario: str | None = Field(default=None, max_length=500)


class ResolucionCambioConsejoEntrada(Esquema):
    aprobar: bool
    motivo: str | None = Field(default=None, max_length=500)


class ResultadoVotoSalida(Esquema):
    estado: EstadoCambioConsejo
