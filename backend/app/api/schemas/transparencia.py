"""Esquemas de la Fase 7: egresos, alertas de control, auditoría, contabilidad e informes."""

from datetime import date, datetime
from uuid import UUID

from pydantic import Field

from app.api.schemas.base import Esquema
from app.application.auditores import CompromisoVerificado
from app.application.egresos import DetalleEgreso
from app.application.hallazgos import DetalleHallazgo
from app.domain.enums import (
    DecisionVoto,
    EstadoCompromisoSorteo,
    EstadoEgreso,
    EstadoHallazgo,
    EstadoTurnoAuditoria,
    MedioPagoEgreso,
    ReglaAprobacion,
    Rol,
    SeveridadHallazgo,
    TipoAlertaControl,
    TipoEvidencia,
)
from app.domain.sorteos import ALGORITMO_COMPROMISO
from app.domain.transparencia import (
    AccesoSensible,
    AlertaControl,
    CategoriaEgreso,
    Egreso,
    Evidencia,
    Hallazgo,
    Inscripcion,
    RespuestaHallazgo,
    TurnoAuditoria,
    VotoEgreso,
)

# -- egresos ---------------------------------------------------------------------------------


class CategoriaEgresoSalida(Esquema):
    id: UUID
    nombre: str
    activa: bool
    presupuestos: dict[str, int]

    @classmethod
    def desde(cls, c: CategoriaEgreso) -> "CategoriaEgresoSalida":
        return cls(
            id=c.id,
            nombre=c.datos.nombre,
            activa=c.datos.activa,
            presupuestos={str(a): v for a, v in sorted(c.datos.presupuestos.items())},
        )


class EgresoSalida(Esquema):
    id: UUID
    anio: int
    numero: int
    fecha: date
    categoria_id: UUID
    categoria_nombre: str
    proveedor_id: UUID
    proveedor_nombre: str
    proveedor_nit: str
    contrato_id: UUID | None
    descripcion: str
    valor: int
    medio_pago: MedioPagoEgreso
    tiene_comprobante: bool
    movimiento_bancario_id: UUID | None
    urgente: bool
    motivo_urgencia: str | None
    regla_aprobacion: ReglaAprobacion | None
    valor_acumulado: int | None
    estado: EstadoEgreso
    enviado_en: datetime | None
    resuelto_en: datetime | None
    fecha_pago: date | None
    retenciones: int
    motivo_anulacion: str | None
    registrado_por_nombre: str
    registrado_en: datetime

    @classmethod
    def desde(cls, e: Egreso) -> "EgresoSalida":
        d = e.datos
        return cls(
            id=e.id,
            anio=e.anio,
            numero=e.numero,
            fecha=d.fecha,
            categoria_id=d.categoria_id,
            categoria_nombre=e.categoria_nombre,
            proveedor_id=d.proveedor_id,
            proveedor_nombre=e.proveedor_nombre,
            proveedor_nit=e.proveedor_nit,
            contrato_id=d.contrato_id,
            descripcion=d.descripcion,
            valor=d.valor,
            medio_pago=d.medio_pago,
            tiene_comprobante=e.comprobante_archivo_id is not None,
            movimiento_bancario_id=e.movimiento_bancario_id,
            urgente=e.urgente,
            motivo_urgencia=e.motivo_urgencia,
            regla_aprobacion=e.regla_aprobacion,
            valor_acumulado=e.valor_acumulado,
            estado=e.estado,
            enviado_en=e.enviado_en,
            resuelto_en=e.resuelto_en,
            fecha_pago=e.fecha_pago,
            retenciones=e.retenciones,
            motivo_anulacion=e.motivo_anulacion,
            registrado_por_nombre=e.registrado_por_nombre,
            registrado_en=e.registrado_en,
        )


class VotoEgresoSalida(Esquema):
    consejero_id: UUID
    consejero_nombre: str
    decision: DecisionVoto
    comentario: str | None
    fecha: datetime

    @classmethod
    def desde(cls, v: VotoEgreso) -> "VotoEgresoSalida":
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


class DetalleEgresoSalida(Esquema):
    egreso: EgresoSalida
    votos: list[VotoEgresoSalida]
    escrutinio: EscrutinioSalida | None
    puedo_votar: bool

    @classmethod
    def desde(cls, d: DetalleEgreso) -> "DetalleEgresoSalida":
        e = d.escrutinio
        return cls(
            egreso=EgresoSalida.desde(d.egreso),
            votos=[VotoEgresoSalida.desde(v) for v in d.votos],
            escrutinio=(
                EscrutinioSalida(
                    a_favor=e.a_favor, en_contra=e.en_contra, habilitados=e.habilitados
                )
                if e is not None
                else None
            ),
            puedo_votar=d.puedo_votar,
        )


class VotoEgresoEntrada(Esquema):
    decision: DecisionVoto
    comentario: str | None = Field(default=None, max_length=1000)


class MotivoEntrada(Esquema):
    motivo: str = Field(min_length=1, max_length=1000)


class LigarDebitoEntrada(Esquema):
    movimiento_id: UUID


# -- alertas ---------------------------------------------------------------------------------


class AlertaSalida(Esquema):
    id: UUID
    tipo: TipoAlertaControl
    entidad_id: UUID
    descripcion: str
    valor: int | None
    fecha: date
    creada_en: datetime

    @classmethod
    def desde(cls, a: AlertaControl) -> "AlertaSalida":
        return cls(
            id=a.id,
            tipo=a.tipo,
            entidad_id=a.entidad_id,
            descripcion=a.descripcion,
            valor=a.valor,
            fecha=a.fecha,
            creada_en=a.creada_en,
        )


# -- propietarios auditores ------------------------------------------------------------------


class InscripcionEntrada(Esquema):
    unidad_id: UUID


class InscripcionSalida(Esquema):
    id: UUID
    usuario_id: UUID
    usuario_nombre: str
    unidad_id: UUID
    unidad_etiqueta: str
    inscrita_en: datetime

    @classmethod
    def desde(cls, i: Inscripcion) -> "InscripcionSalida":
        return cls(
            id=i.id,
            usuario_id=i.usuario_id,
            usuario_nombre=i.usuario_nombre,
            unidad_id=i.unidad_id,
            unidad_etiqueta=i.unidad_etiqueta,
            inscrita_en=i.inscrita_en,
        )


class CandidatoSorteoSalida(Esquema):
    usuario_id: UUID
    turnos: int
    ultimo_periodo: str | None
    desempate: str


class TurnoSalida(Esquema):
    id: UUID
    periodo: str
    auditor_id: UUID
    auditor_nombre: str
    estado: EstadoTurnoAuditoria
    semilla: str
    candidatos: list[CandidatoSorteoSalida]
    sorteado_en: datetime
    acepta_antes_de: datetime
    inicio: date
    fin: date
    fin_cierre: date
    aceptado_en: datetime | None
    informe_cierre: str | None
    cerrado_en: datetime | None
    # Compromiso previo con el que se sorteó (nulo en los turnos anteriores al compromiso).
    compromiso_id: UUID | None = None

    @classmethod
    def desde(cls, t: TurnoAuditoria) -> "TurnoSalida":
        return cls(
            id=t.id,
            periodo=t.periodo,
            auditor_id=t.auditor_id,
            auditor_nombre=t.auditor_nombre,
            estado=t.estado,
            semilla=t.semilla,
            candidatos=[
                CandidatoSorteoSalida(
                    usuario_id=UUID(str(c["usuarioId"])),
                    turnos=int(str(c["turnos"])),
                    ultimo_periodo=str(c["ultimoPeriodo"]) if c.get("ultimoPeriodo") else None,
                    desempate=str(c["desempate"]),
                )
                for c in t.candidatos
            ],
            sorteado_en=t.sorteado_en,
            acepta_antes_de=t.acepta_antes_de,
            inicio=t.inicio,
            fin=t.fin,
            fin_cierre=t.fin_cierre,
            aceptado_en=t.aceptado_en,
            informe_cierre=t.informe_cierre,
            cerrado_en=t.cerrado_en,
            compromiso_id=t.compromiso_id,
        )


class CandidatoCompromisoSalida(Esquema):
    usuario_id: UUID
    unidad_id: UUID
    turnos: int
    ultimo_periodo: str | None


class CompromisoAuditoriaSalida(Esquema):
    """Compromiso previo del sorteo de auditores: el hash se publica antes del sorteo; la
    semilla (nula mientras sea secreta) se revela al sortear o al anular, y con ella cualquiera
    comprueba que SHA-256(semilla + "\\n" + listaCanonica) es el hash publicado."""

    id: UUID
    periodo: str
    publicado_en: datetime
    ejecutable_desde: datetime
    hash: str
    algoritmo_compromiso: str
    lista_canonica: str
    candidatos: list[CandidatoCompromisoSalida]
    estado: EstadoCompromisoSorteo
    semilla: str | None
    hash_coincide: bool | None
    reproducido: bool | None
    ejecutado_en: datetime | None
    anulado_en: datetime | None
    motivo_anulacion: str | None

    @classmethod
    def desde(cls, v: CompromisoVerificado) -> "CompromisoAuditoriaSalida":
        c = v.compromiso
        return cls(
            id=c.id,
            periodo=c.periodo,
            publicado_en=c.publicado_en,
            ejecutable_desde=c.ejecutable_desde,
            hash=c.hash,
            algoritmo_compromiso=ALGORITMO_COMPROMISO,
            lista_canonica=c.lista_canonica,
            candidatos=[
                CandidatoCompromisoSalida(
                    usuario_id=x.usuario_id,
                    unidad_id=x.unidad_id,
                    turnos=x.turnos,
                    ultimo_periodo=x.ultimo_periodo,
                )
                for x in c.candidatos
            ],
            estado=c.estado,
            semilla=c.semilla_revelada,
            hash_coincide=v.hash_coincide,
            reproducido=v.reproducido,
            ejecutado_en=c.ejecutado_en,
            anulado_en=c.anulado_en,
            motivo_anulacion=c.motivo_anulacion,
        )


class AceptacionTurnoEntrada(Esquema):
    acepta_confidencialidad: bool


class InformeEntrada(Esquema):
    informe: str = Field(min_length=1, max_length=5000)


# -- hallazgos -------------------------------------------------------------------------------


class EvidenciaEsquema(Esquema):
    tipo: TipoEvidencia
    id: UUID


class HallazgoEntrada(Esquema):
    titulo: str = Field(min_length=1, max_length=150)
    descripcion: str = Field(min_length=1, max_length=20_000)
    severidad: SeveridadHallazgo
    evidencias: list[EvidenciaEsquema] = Field(default_factory=list, max_length=50)

    def evidencias_dominio(self) -> list[Evidencia]:
        return [Evidencia(tipo=e.tipo, id=e.id) for e in self.evidencias]


class HallazgoSalida(Esquema):
    id: UUID
    numero: int
    autor_nombre: str
    rol_autor: Rol
    titulo: str
    descripcion: str
    evidencias: list[EvidenciaEsquema]
    severidad: SeveridadHallazgo
    estado: EstadoHallazgo
    fecha_limite_respuesta: date
    respondido_en: datetime | None
    publicado: bool
    cerrado_en: datetime | None
    creado_en: datetime

    @classmethod
    def desde(cls, h: Hallazgo) -> "HallazgoSalida":
        return cls(
            id=h.id,
            numero=h.numero,
            autor_nombre=h.autor_nombre,
            rol_autor=h.rol_autor,
            titulo=h.titulo,
            descripcion=h.descripcion,
            evidencias=[EvidenciaEsquema(tipo=e.tipo, id=e.id) for e in h.evidencias],
            severidad=h.severidad,
            estado=h.estado,
            fecha_limite_respuesta=h.fecha_limite_respuesta,
            respondido_en=h.respondido_en,
            publicado=h.publicado,
            cerrado_en=h.cerrado_en,
            creado_en=h.creado_en,
        )


class RespuestaHallazgoSalida(Esquema):
    id: UUID
    autor_nombre: str
    rol_autor: Rol
    mensaje: str
    tiene_adjunto: bool
    fecha: datetime

    @classmethod
    def desde(cls, r: RespuestaHallazgo) -> "RespuestaHallazgoSalida":
        return cls(
            id=r.id,
            autor_nombre=r.autor_nombre,
            rol_autor=r.rol_autor,
            mensaje=r.mensaje,
            tiene_adjunto=r.adjunto_archivo_id is not None,
            fecha=r.fecha,
        )


class DetalleHallazgoSalida(Esquema):
    hallazgo: HallazgoSalida
    respuestas: list[RespuestaHallazgoSalida]
    vencido: bool
    puedo_responder: bool
    puedo_gestionar: bool

    @classmethod
    def desde(cls, d: DetalleHallazgo) -> "DetalleHallazgoSalida":
        return cls(
            hallazgo=HallazgoSalida.desde(d.hallazgo),
            respuestas=[RespuestaHallazgoSalida.desde(r) for r in d.respuestas],
            vencido=d.vencido,
            puedo_responder=d.puedo_responder,
            puedo_gestionar=d.puedo_gestionar,
        )


# -- accesos a datos sensibles ---------------------------------------------------------------


class AccesoSensibleSalida(Esquema):
    usuario_id: UUID
    usuario_nombre: str
    rol: Rol
    recurso: str
    entidad_id: UUID
    fecha: datetime

    @classmethod
    def desde(cls, a: AccesoSensible) -> "AccesoSensibleSalida":
        return cls(
            usuario_id=a.usuario_id,
            usuario_nombre=a.usuario_nombre,
            rol=a.rol,
            recurso=a.recurso,
            entidad_id=a.entidad_id,
            fecha=a.fecha,
        )
