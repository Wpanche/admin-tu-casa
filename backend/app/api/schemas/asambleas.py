"""Esquemas de la Fase 15: asambleas de copropietarios.

Los coeficientes y pesos salen como número con cuatro decimales; el porcentaje, con dos.
"""

from datetime import datetime
from decimal import Decimal
from typing import Annotated
from uuid import UUID

from pydantic import Field

from app.api.schemas.base import Esquema
from app.api.schemas.consejo import PersonaCambioSalida
from app.application.asambleas import DetalleAsamblea, MiUnidad, VotacionConResultado
from app.domain.asambleas import (
    Asamblea,
    Asistencia,
    Poder,
    Postulacion,
    Quorum,
    ReglamentoAsambleas,
    Voto,
    porcentaje,
)
from app.domain.enums import (
    Convocatoria,
    EstadoAsamblea,
    EstadoEscaneoPoder,
    EstadoVotacion,
    MayoriaVotacion,
    ModalidadAsamblea,
    OrigenAsistencia,
    Representacion,
    RetiroAsistencia,
    SistemaVotacion,
    TipoAsamblea,
    TipoVotacion,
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
    # Cuándo se adjuntó el acta: desde ahí corren los dos meses del plazo de impugnación.
    acta_adjuntada_en: datetime | None
    # Reglas del reglamento que la asamblea guardó al convocarse (un cambio posterior del
    # reglamento no las afecta).
    minutos_tolerancia_quorum: int
    anios_retencion_poderes: int
    # Cuándo se borraron las copias escaneadas de los poderes (retención del reglamento).
    poderes_depurados_en: datetime | None
    # La asamblea elige consejo: los propietarios se postulan hasta que se prepara la elección.
    elige_consejo: bool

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
            acta_adjuntada_en=a.acta_adjuntada_en,
            minutos_tolerancia_quorum=a.reglas.minutos_tolerancia_quorum,
            anios_retencion_poderes=a.reglas.anios_retencion_poderes,
            poderes_depurados_en=a.poderes_depurados_en,
            elige_consejo=a.elige_consejo,
        )


class ConvocatoriaEntrada(Esquema):
    """En la segunda convocatoria (``asambleaPreviaId``) el tipo, el orden del día, el sistema
    de votación y el límite de poderes se copian de la primera: lo que se envíe se ignora.
    En la primera, el tipo y el orden del día son obligatorios (``400 DATO_REQUERIDO`` u
    ``ORDEN_DEL_DIA_VACIO``); si no se envía ``sistemaVotacion`` (o llega ``null``) o no se
    envía ``maxPoderes``, se toman del reglamento del conjunto. ``maxPoderes: null`` enviado
    expresamente es «sin límite» para esta asamblea."""

    tipo: TipoAsamblea | None = None
    modalidad: ModalidadAsamblea
    titulo: str = Field(min_length=1, max_length=200)
    orden_del_dia: list[str] | None = Field(default=None, max_length=40)
    fecha_hora: datetime
    lugar: str | None = Field(default=None, max_length=300)
    enlace_reunion: str | None = Field(default=None, max_length=500)
    sistema_votacion: SistemaVotacion | None = None
    max_poderes: int | None = Field(default=None, ge=1, le=100)
    # Solo para convocar la segunda reunión de una asamblea sin quórum.
    asamblea_previa_id: UUID | None = None


class ReglamentoSalida(Esquema):
    """Valores del reglamento con que arranca la convocatoria (sección «Reglamento»)."""

    sistema_votacion: SistemaVotacion
    max_poderes: int | None
    minutos_tolerancia_quorum: int
    anios_retencion_poderes: int

    @classmethod
    def desde(cls, r: ReglamentoAsambleas) -> "ReglamentoSalida":
        return cls(
            sistema_votacion=r.sistema_votacion,
            max_poderes=r.max_poderes,
            minutos_tolerancia_quorum=r.minutos_tolerancia_quorum,
            anios_retencion_poderes=r.anios_retencion_poderes,
        )


class CancelacionEntrada(Esquema):
    motivo: str = Field(min_length=1, max_length=1000)


class QuorumSalida(Esquema):
    unidades_presentes: int
    unidades_total: int
    coeficiente_presente: float
    coeficiente_total: float
    porcentaje: float
    deliberatorio: bool
    # Personas distintas (propietarios o apoderados) presentes: la segunda convocatoria
    # decide con al menos dos (art. 41).
    representantes: int

    @classmethod
    def desde(cls, q: Quorum) -> "QuorumSalida":
        return cls(
            unidades_presentes=q.unidades_presentes,
            unidades_total=q.unidades_total,
            coeficiente_presente=float(q.coeficiente_presente),
            coeficiente_total=float(q.coeficiente_total),
            porcentaje=float(q.porcentaje),
            deliberatorio=q.deliberatorio,
            representantes=q.representantes,
        )


class PoderSalida(Esquema):
    id: UUID
    unidad_id: UUID
    unidad: str
    otorgado_por: str | None
    apoderado_nombre: str
    # ``null`` cuando se borró al vencer la retención del reglamento.
    apoderado_documento: str | None
    # Solo para la administración (``null`` para los demás): no se revela a un propietario
    # si un correo tiene cuenta en tuCasa.
    apoderado_tiene_cuenta: bool | None
    en_papel: bool
    # Copia escaneada del poder en papel (``null`` si se dio desde la app).
    estado_escaneo: EstadoEscaneoPoder | None
    registrado_en: datetime

    @classmethod
    def desde(
        cls, p: Poder, *, ver_cuenta: bool, estado_escaneo: EstadoEscaneoPoder | None
    ) -> "PoderSalida":
        return cls(
            id=p.id,
            unidad_id=p.unidad_id,
            unidad=p.unidad_etiqueta,
            otorgado_por=p.otorgado_por_nombre,
            apoderado_nombre=p.apoderado_nombre,
            apoderado_documento=p.apoderado_documento,
            apoderado_tiene_cuenta=p.apoderado_usuario_id is not None if ver_cuenta else None,
            en_papel=p.en_papel,
            estado_escaneo=estado_escaneo,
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
    # APP: la registró el asistente desde la app (vota desde la app). MESA: la registró la
    # mesa en el salón (la mesa registra sus votos).
    origen: OrigenAsistencia
    asistente: str | None
    coeficiente: float
    llegada_en: datetime
    retiro_en: datetime | None
    retirada_por: RetiroAsistencia | None
    motivo_retiro: str | None

    @classmethod
    def desde(cls, a: Asistencia) -> "AsistenciaSalida":
        return cls(
            id=a.id,
            unidad_id=a.unidad_id,
            unidad=a.unidad_etiqueta,
            representacion=a.representacion,
            origen=a.origen,
            asistente=a.asistente_nombre,
            coeficiente=float(a.coeficiente),
            llegada_en=a.llegada_en,
            retiro_en=a.retiro_en,
            retirada_por=a.retirada_por,
            motivo_retiro=a.motivo_retiro,
        )


class AsistenciaEntrada(Esquema):
    unidad_id: UUID
    representacion: Representacion
    # Documento de quien llega por su unidad (obligatorio en segunda convocatoria).
    asistente_documento: str | None = Field(default=None, max_length=30)


class RetiroAsistenciaEntrada(Esquema):
    # Obligatorio si la asistencia se registró desde la app.
    motivo: str | None = Field(default=None, max_length=1000)


class MiUnidadSalida(Esquema):
    unidad_id: UUID
    unidad: str
    coeficiente: float
    representacion: Representacion
    # Apoderado al que el propietario dio poder (la unidad la representa esa persona).
    poder_otorgado_id: UUID | None
    poder_otorgado_a: str | None
    presente: bool
    # Cómo se registró la asistencia de la unidad: «Retirarme» solo aplica a la de la app.
    origen: OrigenAsistencia | None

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
            origen=m.asistencia.origen if m.asistencia else None,
        )


class ConteoSalida(Esquema):
    opcion: str
    unidades: int
    peso: float


class EleccionSalida(Esquema):
    puestos: int
    # Opciones (postulantes) elegidas, de más a menos peso.
    elegidos: list[int]
    # Empatados en el último puesto que no caben todos: la asamblea desempata.
    empatados: list[int]
    puestos_libres: int


class VotacionSalida(Esquema):
    id: UUID
    tipo: TipoVotacion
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
    # Al cerrar no había quórum para decidir: no se adoptó decisión.
    sin_quorum_al_cierre: bool
    conteo: list[ConteoSalida]
    votos_emitidos: int
    # Base de la mayoría (lo representado o el total) y el mínimo que exigía.
    base: float
    umbral: float
    opcion_ganadora: int | None
    decision_adoptada: bool
    # Opción con que votó cada una de mis unidades (la primera, en la elección del consejo).
    mis_votos: dict[str, int]
    # Todas las opciones que marcó cada una de mis unidades (varias en la elección).
    mis_opciones: dict[str, list[int]]
    # Solo en la elección del consejo.
    eleccion: EleccionSalida | None

    @classmethod
    def desde(cls, v: VotacionConResultado, coeficiente_actual: Decimal) -> "VotacionSalida":
        """Los porcentajes de quórum usan el total guardado al abrir y al cerrar la votación."""
        votacion = v.votacion

        def quorum(peso: Decimal | None, total: Decimal | None) -> float | None:
            base = coeficiente_actual if total is None else total
            if peso is None or base <= 0:
                return None
            return float(porcentaje(peso, base))

        return cls(
            id=votacion.id,
            tipo=votacion.tipo,
            orden=votacion.orden,
            enunciado=votacion.enunciado,
            opciones=list(votacion.opciones),
            mayoria=votacion.mayoria,
            estado=votacion.estado,
            abierta_en=votacion.abierta_en,
            cerrada_en=votacion.cerrada_en,
            quorum_apertura=quorum(votacion.peso_apertura, votacion.coeficiente_total_apertura),
            quorum_cierre=quorum(votacion.peso_cierre, votacion.coeficiente_total_cierre),
            sin_quorum_al_cierre=votacion.sin_quorum_al_cierre,
            conteo=[
                ConteoSalida(opcion=o, unidades=c.unidades, peso=float(c.peso))
                for o, c in zip(votacion.opciones, votacion.conteo, strict=True)
            ],
            # Unidades que votaron (en la elección cada una marca varios postulantes).
            votos_emitidos=votacion.unidades_votantes,
            base=float(v.resultado.base),
            umbral=float(v.resultado.umbral),
            opcion_ganadora=v.resultado.opcion_ganadora,
            decision_adoptada=v.resultado.decision_adoptada,
            mis_votos={str(u): o[0] for u, o in v.mis_votos.items()},
            mis_opciones={str(u): list(o) for u, o in v.mis_votos.items()},
            eleccion=EleccionSalida(
                puestos=votacion.puestos or 0,
                elegidos=list(v.eleccion.elegidos),
                empatados=list(v.eleccion.empatados),
                puestos_libres=v.eleccion.puestos_libres,
            )
            if v.eleccion
            else None,
        )


class VotacionEntrada(Esquema):
    enunciado: str = Field(min_length=1, max_length=500)
    opciones: list[str] = Field(min_length=2, max_length=10)
    mayoria: MayoriaVotacion


class _Opciones(Esquema):
    """Una opción (``opcion``) o, en la elección del consejo, varias (``opciones``)."""

    opcion: int | None = Field(default=None, ge=0)
    opciones: list[Annotated[int, Field(ge=0)]] | None = Field(default=None, max_length=40)

    @property
    def marcadas(self) -> list[int]:
        return [*([] if self.opcion is None else [self.opcion]), *(self.opciones or [])]


class VotoEntrada(_Opciones):
    # Sin unidades: vota por todas las presentes que representa y que no han votado.
    unidad_ids: list[UUID] | None = None


class VotoMesaEntrada(_Opciones):
    unidad_id: UUID


class PostulacionEntrada(Esquema):
    presentacion: str | None = Field(default=None, max_length=500)


class PostulacionMesaEntrada(PostulacionEntrada):
    usuario_id: UUID


class EleccionEntrada(Esquema):
    puestos: int = Field(ge=1, le=15)


class PostulacionSalida(Esquema):
    id: UUID
    usuario_id: UUID
    nombre_completo: str
    presentacion: str | None
    postulada_en: datetime
    por_la_mesa: bool

    @classmethod
    def desde(cls, p: Postulacion) -> "PostulacionSalida":
        return cls(
            id=p.id,
            usuario_id=p.usuario_id,
            nombre_completo=p.nombre_completo,
            presentacion=p.presentacion,
            postulada_en=p.postulada_en,
            por_la_mesa=p.por_la_mesa,
        )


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
    # Desde cuándo las copias escaneadas de los poderes solo las descarga la administración
    # (dos meses después del cierre: vence el plazo de impugnación).
    escaneos_solo_admin_desde: datetime | None
    # Elección del consejo.
    postulaciones: list[PostulacionSalida]
    puede_postularse: bool
    mi_postulacion_id: UUID | None
    elegibles: list[PersonaCambioSalida]

    @classmethod
    def desde(cls, d: DetalleAsamblea) -> "DetalleAsambleaSalida":
        total = d.quorum.coeficiente_total
        return cls(
            asamblea=AsambleaSalida.desde(d.asamblea),
            quorum=QuorumSalida.desde(d.quorum),
            es_control=d.es_control,
            mis_unidades=[MiUnidadSalida.desde(m) for m in d.mis_unidades],
            poderes=[
                PoderSalida.desde(p, ver_cuenta=d.es_admin, estado_escaneo=d.escaneos.get(p.id))
                for p in d.poderes
            ],
            asistencias=[AsistenciaSalida.desde(a) for a in d.asistencias],
            votaciones=[VotacionSalida.desde(v, total) for v in d.votaciones],
            votos=[VotoSalida.desde(v) for v in d.votos],
            segunda_convocatoria_id=d.segunda_convocatoria_id,
            escaneos_solo_admin_desde=d.escaneos_solo_admin_desde,
            postulaciones=[PostulacionSalida.desde(p) for p in d.postulaciones],
            puede_postularse=d.puede_postularse,
            mi_postulacion_id=d.mi_postulacion_id,
            elegibles=[PersonaCambioSalida.desde(p) for p in d.elegibles],
        )
