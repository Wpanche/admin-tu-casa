"""Esquemas de la Fase 7: egresos, alertas de control, auditoría, contabilidad e informes."""

from datetime import date, datetime
from uuid import UUID

from pydantic import Field

from app.api.schemas.base import Esquema
from app.application.egresos import DetalleEgreso
from app.domain.enums import (
    DecisionVoto,
    EstadoEgreso,
    MedioPagoEgreso,
    ReglaAprobacion,
    TipoAlertaControl,
)
from app.domain.transparencia import AlertaControl, CategoriaEgreso, Egreso, VotoEgreso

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
