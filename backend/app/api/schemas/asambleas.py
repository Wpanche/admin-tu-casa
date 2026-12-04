"""Esquemas de la Fase 15: asambleas de copropietarios.

Los coeficientes y pesos salen como número con cuatro decimales; el porcentaje, con dos.
"""

from datetime import datetime
from uuid import UUID

from pydantic import Field

from app.api.schemas.base import Esquema
from app.application.asambleas import DetalleAsamblea, MiUnidad, VotacionConResultado
from app.domain.asambleas import Asamblea, Asistencia, Poder, Quorum, Voto
from app.domain.enums import (
    Convocatoria,
    EstadoAsamblea,
    EstadoVotacion,
    MayoriaVotacion,
    ModalidadAsamblea,
    Representacion,
    SistemaVotacion,
    TipoAsamblea,
)


class AsambleaSalida(Esquema):
    id: UUID
    tipo: TipoAsamblea
    convocatoria: Convocatoria
    modalidad: ModalidadAsamblea
    titulo: str
    orden_del_dia: list[str]
    fecha_hora: datetime
    lugar: str | None
    enlace_reunion: str | None
    sistema_votacion: SistemaVotacion
    max_poderes: int | None
    asamblea_previa_id: UUID | None
    estado: EstadoAsamblea
    convocada_por: str
    convocada_en: datetime
    iniciada_en: datetime | None
    cerrada_en: datetime | None
    motivo_cancelacion: str | None
    tiene_acta: bool

    @classmethod
    def desde(cls, a: Asamblea) -> "AsambleaSalida":
        d = a.datos
        return cls(
            id=a.id,
            tipo=d.tipo,
            convocatoria=a.convocatoria,
            modalidad=d.modalidad,
            titulo=d.titulo,
            orden_del_dia=list(d.orden_del_dia),
            fecha_hora=d.fecha_hora,
            lugar=d.lugar,
            enlace_reunion=d.enlace_reunion,
            sistema_votacion=d.sistema_votacion,
            max_poderes=d.max_poderes,
            asamblea_previa_id=a.asamblea_previa_id,
            estado=a.estado,
            convocada_por=a.convocada_por_nombre,
            convocada_en=a.convocada_en,
            iniciada_en=a.iniciada_en,
            cerrada_en=a.cerrada_en,
            motivo_cancelacion=a.motivo_cancelacion,
            tiene_acta=a.acta_archivo_id is not None,
        )


class ConvocatoriaEntrada(Esquema):
    tipo: TipoAsamblea
    modalidad: ModalidadAsamblea
    titulo: str = Field(min_length=1, max_length=200)
    orden_del_dia: list[str] = Field(min_length=1, max_length=40)
    fecha_hora: datetime
    lugar: str | None = Field(default=None, max_length=300)
    enlace_reunion: str | None = Field(default=None, max_length=500)
    sistema_votacion: SistemaVotacion
    max_poderes: int | None = Field(default=None, ge=1, le=100)
    # Solo para convocar la segunda reunión de una asamblea sin quórum.
    asamblea_previa_id: UUID | None = None


class CancelacionEntrada(Esquema):
    motivo: str = Field(min_length=1, max_length=1000)


class QuorumSalida(Esquema):
    unidades_presentes: int
    unidades_total: int
    coeficiente_presente: float
    coeficiente_total: float
    porcentaje: float
    deliberatorio: bool

    @classmethod
    def desde(cls, q: Quorum) -> "QuorumSalida":
        return cls(
            unidades_presentes=q.unidades_presentes,
            unidades_total=q.unidades_total,
            coeficiente_presente=float(q.coeficiente_presente),
            coeficiente_total=float(q.coeficiente_total),
            porcentaje=float(q.porcentaje),
            deliberatorio=q.deliberatorio,
        )


class PoderSalida(Esquema):
    id: UUID
    unidad_id: UUID
    unidad: str
    otorgado_por: str | None
    apoderado_nombre: str
    apoderado_documento: str
    apoderado_tiene_cuenta: bool
    en_papel: bool
    registrado_en: datetime

    @classmethod
    def desde(cls, p: Poder) -> "PoderSalida":
        return cls(
            id=p.id,
            unidad_id=p.unidad_id,
            unidad=p.unidad_etiqueta,
            otorgado_por=p.otorgado_por_nombre,
            apoderado_nombre=p.apoderado_nombre,
            apoderado_documento=p.apoderado_documento,
            apoderado_tiene_cuenta=p.apoderado_usuario_id is not None,
            en_papel=p.documento_archivo_id is not None,
            registrado_en=p.registrado_en,
        )


class PoderEntrada(Esquema):
    unidad_id: UUID
    apoderado_nombre: str = Field(min_length=1, max_length=200)
    apoderado_documento: str = Field(min_length=3, max_length=30)
    apoderado_correo: str | None = Field(default=None, max_length=254)


class AsistenciaSalida(Esquema):
    id: UUID
    unidad_id: UUID
    unidad: str
    representacion: Representacion
    asistente: str | None
    coeficiente: float
    llegada_en: datetime
    retiro_en: datetime | None

    @classmethod
    def desde(cls, a: Asistencia) -> "AsistenciaSalida":
        return cls(
            id=a.id,
            unidad_id=a.unidad_id,
            unidad=a.unidad_etiqueta,
            representacion=a.representacion,
            asistente=a.asistente_nombre,
            coeficiente=float(a.coeficiente),
            llegada_en=a.llegada_en,
            retiro_en=a.retiro_en,
        )


class AsistenciaEntrada(Esquema):
    unidad_id: UUID
    representacion: Representacion


class MiUnidadSalida(Esquema):
    unidad_id: UUID
    unidad: str
    coeficiente: float
    representacion: Representacion
    # Apoderado al que el propietario dio poder (la unidad la representa esa persona).
    poder_otorgado_id: UUID | None
    poder_otorgado_a: str | None
    presente: bool

    @classmethod
    def desde(cls, m: MiUnidad) -> "MiUnidadSalida":
        return cls(
            unidad_id=m.unidad.id,
            unidad=m.unidad.etiqueta,
            coeficiente=float(m.unidad.coeficiente),
            representacion=m.representacion,
            poder_otorgado_id=m.poder_otorgado.id if m.poder_otorgado else None,
            poder_otorgado_a=m.poder_otorgado.apoderado_nombre if m.poder_otorgado else None,
            presente=m.asistencia is not None,
        )


class ConteoSalida(Esquema):
    opcion: str
    unidades: int
    peso: float


class VotacionSalida(Esquema):
    id: UUID
    orden: int
    enunciado: str
    opciones: list[str]
    mayoria: MayoriaVotacion
    estado: EstadoVotacion
    abierta_en: datetime | None
    cerrada_en: datetime | None
    # Quórum (porcentaje del coeficiente) al abrir y al cerrar: constancia para el acta.
    quorum_apertura: float | None
    quorum_cierre: float | None
    conteo: list[ConteoSalida]
    votos_emitidos: int
    # Base de la mayoría (lo representado o el total) y el mínimo que exigía.
    base: float
    umbral: float
    opcion_ganadora: int | None
    decision_adoptada: bool
    # Opción con que votó cada una de mis unidades.
    mis_votos: dict[str, int]

    @classmethod
    def desde(cls, v: VotacionConResultado, coeficiente_total: float) -> "VotacionSalida":
        votacion = v.votacion

        def quorum(peso: object) -> float | None:
            if peso is None or coeficiente_total <= 0:
                return None
            return round(float(str(peso)) * 100 / coeficiente_total, 2)

        return cls(
            id=votacion.id,
            orden=votacion.orden,
            enunciado=votacion.enunciado,
            opciones=list(votacion.opciones),
            mayoria=votacion.mayoria,
            estado=votacion.estado,
            abierta_en=votacion.abierta_en,
            cerrada_en=votacion.cerrada_en,
            quorum_apertura=quorum(votacion.peso_apertura),
            quorum_cierre=quorum(votacion.peso_cierre),
            conteo=[
                ConteoSalida(opcion=o, unidades=c.unidades, peso=float(c.peso))
                for o, c in zip(votacion.opciones, votacion.conteo, strict=True)
            ],
            votos_emitidos=sum(c.unidades for c in votacion.conteo),
            base=float(v.resultado.base),
            umbral=float(v.resultado.umbral),
            opcion_ganadora=v.resultado.opcion_ganadora,
            decision_adoptada=v.resultado.decision_adoptada,
            mis_votos={str(u): o for u, o in v.mis_votos.items()},
        )


class VotacionEntrada(Esquema):
    enunciado: str = Field(min_length=1, max_length=500)
    opciones: list[str] = Field(min_length=2, max_length=10)
    mayoria: MayoriaVotacion


class VotoEntrada(Esquema):
    opcion: int = Field(ge=0)
    # Sin unidades: vota por todas las presentes que representa y que no han votado.
    unidad_ids: list[UUID] | None = None


class VotoMesaEntrada(Esquema):
    unidad_id: UUID
    opcion: int = Field(ge=0)


class VotosEmitidosSalida(Esquema):
    votos: int


class VotoSalida(Esquema):
    votacion_id: UUID
    unidad_id: UUID
    unidad: str
    opcion: int
    peso: float
    votante: str | None
    registrado_por: str
    emitido_en: datetime

    @classmethod
    def desde(cls, v: Voto) -> "VotoSalida":
        return cls(
            votacion_id=v.votacion_id,
            unidad_id=v.unidad_id,
            unidad=v.unidad_etiqueta,
            opcion=v.opcion,
            peso=float(v.peso),
            votante=v.votante_nombre,
            registrado_por=v.registrado_por_nombre,
            emitido_en=v.emitido_en,
        )


class DetalleAsambleaSalida(Esquema):
    asamblea: AsambleaSalida
    quorum: QuorumSalida
    es_control: bool
    mis_unidades: list[MiUnidadSalida]
    poderes: list[PoderSalida]
    asistencias: list[AsistenciaSalida]
    votaciones: list[VotacionSalida]
    votos: list[VotoSalida]
    segunda_convocatoria_id: UUID | None

    @classmethod
    def desde(cls, d: DetalleAsamblea) -> "DetalleAsambleaSalida":
        total = float(d.quorum.coeficiente_total)
        return cls(
            asamblea=AsambleaSalida.desde(d.asamblea),
            quorum=QuorumSalida.desde(d.quorum),
            es_control=d.es_control,
            mis_unidades=[MiUnidadSalida.desde(m) for m in d.mis_unidades],
            poderes=[PoderSalida.desde(p) for p in d.poderes],
            asistencias=[AsistenciaSalida.desde(a) for a in d.asistencias],
            votaciones=[VotacionSalida.desde(v, total) for v in d.votaciones],
            votos=[VotoSalida.desde(v) for v in d.votos],
            segunda_convocatoria_id=d.segunda_convocatoria_id,
        )
