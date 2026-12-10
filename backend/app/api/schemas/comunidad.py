"""Esquemas de zonas comunes y reservas, comunicados y PQRS."""

from datetime import date, datetime, time
from uuid import UUID

from pydantic import Field

from app.api.schemas.base import Esquema
from app.application.pqrs import DetallePqrs
from app.domain.comunidad import (
    Comunicado,
    DevolucionReserva,
    MensajePqrs,
    Pqrs,
    Reserva,
    ResumenPqrs,
    TramoDevolucion,
    ZonaComun,
)
from app.domain.enums import (
    CategoriaComunicado,
    EstadoDevolucion,
    EstadoPqrs,
    EstadoReserva,
    MedioPagoEgreso,
    TipoPqrs,
)

# -- zonas comunes y reservas --------------------------------------------------------------


class ZonaComunSalida(Esquema):
    id: UUID
    nombre: str
    descripcion: str | None
    capacidad: int
    valor_alquiler: int
    requiere_aprobacion: bool
    bloquear_si_en_mora: bool
    horario_apertura: time
    horario_cierre: time
    max_horas: int
    anticipacion_dias: int
    activa: bool
    esencial: bool

    @classmethod
    def desde(cls, z: ZonaComun) -> "ZonaComunSalida":
        d = z.datos
        return cls(
            id=z.id,
            nombre=d.nombre,
            descripcion=d.descripcion,
            capacidad=d.capacidad,
            valor_alquiler=d.valor_alquiler,
            requiere_aprobacion=d.requiere_aprobacion,
            bloquear_si_en_mora=d.bloquear_si_en_mora,
            horario_apertura=d.horario_apertura,
            horario_cierre=d.horario_cierre,
            max_horas=d.max_horas,
            anticipacion_dias=d.anticipacion_dias,
            activa=d.activa,
            esencial=d.esencial,
        )


class ReservaEntrada(Esquema):
    zona_id: UUID
    unidad_id: UUID
    fecha: date
    hora_inicio: time
    hora_fin: time
    asistentes: int = Field(ge=1, le=5000)
    observaciones: str | None = Field(default=None, max_length=1000)
    acepto_reglamento: bool


class TramoDevolucionSalida(Esquema):
    horas_minimas: int
    porcentaje: int

    @classmethod
    def desde(cls, t: TramoDevolucion) -> "TramoDevolucionSalida":
        return cls(horas_minimas=t.horas_minimas, porcentaje=t.porcentaje)


class DevolucionSalida(Esquema):
    """Devolución del alquiler de una reserva pagada que se canceló."""

    estado: EstadoDevolucion
    valor_pagado: int
    porcentaje: int
    valor: int
    motivo: str
    # Horas de anticipación de la cancelación y tramo aplicado (sin datos si es migrada).
    horas_anticipacion: str | None
    horas_minimas_tramo: int | None
    creada_en: datetime
    medio: MedioPagoEgreso | None
    fecha_pago: date | None
    referencia: str | None
    tiene_soporte: bool
    pagada_en: datetime | None
    pagada_por_nombre: str | None

    @classmethod
    def desde(cls, d: DevolucionReserva) -> "DevolucionSalida":
        horas = d.calculo.get("horasAnticipacion")
        tramo = d.calculo.get("tramo")
        minimas = tramo.get("horasMinimas") if isinstance(tramo, dict) else None
        return cls(
            estado=d.estado,
            valor_pagado=d.valor_pagado,
            porcentaje=d.porcentaje,
            valor=d.valor,
            motivo=d.motivo,
            horas_anticipacion=str(horas) if horas is not None else None,
            horas_minimas_tramo=minimas if isinstance(minimas, int) else None,
            creada_en=d.creada_en,
            medio=d.medio,
            fecha_pago=d.fecha_pago,
            referencia=d.referencia,
            tiene_soporte=d.soporte_archivo_id is not None,
            pagada_en=d.pagada_en,
            pagada_por_nombre=d.pagada_por_nombre,
        )


class ReservaSalida(Esquema):
    id: UUID
    zona_id: UUID
    zona_nombre: str
    unidad_id: UUID
    unidad_etiqueta: str
    solicitante_nombre: str
    fecha: date
    hora_inicio: time
    hora_fin: time
    asistentes: int
    observaciones: str | None
    valor: int
    estado: EstadoReserva
    motivo: str | None
    creada_en: datetime
    # Recaudo del alquiler y su devolución, si la reserva se canceló después de pagada.
    pagada_en: datetime | None
    devolucion: DevolucionSalida | None
    # Pago del alquiler reportado por quien reservó, mientras la administración lo verifica.
    pago_reportado_en: datetime | None
    pago_referencia: str | None
    pago_devuelto_motivo: str | None

    @classmethod
    def desde(cls, r: Reserva) -> "ReservaSalida":
        return cls(
            id=r.id,
            zona_id=r.zona_id,
            zona_nombre=r.zona_nombre,
            unidad_id=r.unidad_id,
            unidad_etiqueta=r.unidad_etiqueta,
            solicitante_nombre=r.solicitante_nombre,
            fecha=r.fecha,
            hora_inicio=r.hora_inicio,
            hora_fin=r.hora_fin,
            asistentes=r.asistentes,
            observaciones=r.observaciones,
            valor=r.valor,
            estado=r.estado,
            motivo=r.motivo,
            creada_en=r.creada_en,
            pagada_en=r.pagada_en,
            devolucion=DevolucionSalida.desde(r.devolucion) if r.devolucion else None,
            pago_reportado_en=r.pago_reportado_en,
            pago_referencia=r.pago_referencia,
            pago_devuelto_motivo=r.pago_devuelto_motivo,
        )


class ReservaPorteriaSalida(Esquema):
    """Lo que portería necesita para permitir el uso de la zona: sin valor, observaciones ni
    nombre de quien reservó."""

    id: UUID
    zona_nombre: str
    unidad_etiqueta: str
    fecha: date
    hora_inicio: time
    hora_fin: time
    asistentes: int
    estado: EstadoReserva

    @classmethod
    def desde(cls, r: Reserva) -> "ReservaPorteriaSalida":
        return cls(
            id=r.id,
            zona_nombre=r.zona_nombre,
            unidad_etiqueta=r.unidad_etiqueta,
            fecha=r.fecha,
            hora_inicio=r.hora_inicio,
            hora_fin=r.hora_fin,
            asistentes=r.asistentes,
            estado=r.estado,
        )


class FranjaOcupadaSalida(Esquema):
    """Franja del calendario de una zona, sin datos de quién reservó."""

    fecha: date
    hora_inicio: time
    hora_fin: time
    estado: EstadoReserva
    propia: bool


class ResolucionReservaEntrada(Esquema):
    aprobar: bool
    motivo: str | None = Field(default=None, max_length=1000)


class CancelacionEntrada(Esquema):
    motivo: str | None = Field(default=None, max_length=1000)


class DevolucionPagoEntrada(Esquema):
    motivo: str = Field(min_length=1, max_length=1000)


# -- comunicados ---------------------------------------------------------------------------


class ComunicadoEntrada(Esquema):
    titulo: str = Field(min_length=1, max_length=150)
    contenido: str = Field(min_length=1, max_length=40_000)
    categoria: CategoriaComunicado
    fijado: bool = False


class ComunicadoSalida(Esquema):
    id: UUID
    titulo: str
    contenido: str
    categoria: CategoriaComunicado
    fijado: bool
    autor_nombre: str
    adjunto_nombre: str | None
    publicado_en: datetime
    editado_en: datetime | None

    @classmethod
    def desde(cls, c: Comunicado) -> "ComunicadoSalida":
        return cls(
            id=c.id,
            titulo=c.datos.titulo,
            contenido=c.datos.contenido,
            categoria=c.datos.categoria,
            fijado=c.datos.fijado,
            autor_nombre=c.autor_nombre,
            adjunto_nombre=c.adjunto_nombre,
            publicado_en=c.publicado_en,
            editado_en=c.editado_en,
        )


# -- PQRS ----------------------------------------------------------------------------------


class PqrsSalida(Esquema):
    id: UUID
    radicado: str
    unidad_id: UUID
    unidad_etiqueta: str
    creado_por_nombre: str
    tipo: TipoPqrs
    asunto: str
    descripcion: str
    tiene_evidencia: bool
    estado: EstadoPqrs
    creado_en: datetime
    actualizado_en: datetime
    resuelto_en: datetime | None
    cerrado_en: datetime | None

    @classmethod
    def desde(cls, p: Pqrs) -> "PqrsSalida":
        return cls(
            id=p.id,
            radicado=p.radicado,
            unidad_id=p.unidad_id,
            unidad_etiqueta=p.unidad_etiqueta,
            creado_por_nombre=p.creado_por_nombre,
            tipo=p.tipo,
            asunto=p.asunto,
            descripcion=p.descripcion,
            tiene_evidencia=p.evidencia_archivo_id is not None,
            estado=p.estado,
            creado_en=p.creado_en,
            actualizado_en=p.actualizado_en,
            resuelto_en=p.resuelto_en,
            cerrado_en=p.cerrado_en,
        )


class MensajePqrsSalida(Esquema):
    id: UUID
    autor_nombre: str
    mensaje: str
    tiene_adjunto: bool
    de_administracion: bool
    es_respuesta_oficial: bool
    creado_en: datetime

    @classmethod
    def desde(cls, m: MensajePqrs) -> "MensajePqrsSalida":
        return cls(
            id=m.id,
            autor_nombre=m.autor_nombre,
            mensaje=m.mensaje,
            tiene_adjunto=m.adjunto_archivo_id is not None,
            de_administracion=m.de_administracion,
            es_respuesta_oficial=m.es_respuesta_oficial,
            creado_en=m.creado_en,
        )


class DetallePqrsSalida(Esquema):
    pqrs: PqrsSalida
    mensajes: list[MensajePqrsSalida]
    # La administración, quien la radicó o su hogar vigente: escriben en el hilo y la cierran.
    puedo_responder: bool

    @classmethod
    def desde(cls, d: DetallePqrs) -> "DetallePqrsSalida":
        return cls(
            pqrs=PqrsSalida.desde(d.pqrs),
            mensajes=[MensajePqrsSalida.desde(m) for m in d.mensajes],
            puedo_responder=d.puedo_responder,
        )


class ResumenPqrsSalida(Esquema):
    abiertas: int
    en_proceso: int
    resueltas: int
    cerradas: int
    horas_promedio_respuesta: float | None

    @classmethod
    def desde(cls, r: ResumenPqrs) -> "ResumenPqrsSalida":
        return cls(
            abiertas=r.abiertas,
            en_proceso=r.en_proceso,
            resueltas=r.resueltas,
            cerradas=r.cerradas,
            horas_promedio_respuesta=r.horas_promedio_respuesta,
        )
