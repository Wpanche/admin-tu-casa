"""Esquemas de convivencia, proveedores, contratos, pólizas, mantenimientos y tablero."""

from datetime import date, datetime
from uuid import UUID

from pydantic import Field

from app.api.schemas.base import Esquema
from app.application.convivencia import Expediente
from app.application.tablero import Tablero
from app.domain.comunidad import (
    ActivoMantenimiento,
    Actuacion,
    Conducta,
    Contrato,
    Ejecucion,
    PlanMantenimiento,
    Poliza,
    ProcesoSancion,
    Proveedor,
    VotoSancion,
)
from app.domain.enums import (
    EstadoSancion,
    OrganoDecisor,
    OrigenSancion,
    RondaSancion,
    TipoActuacion,
    TipoPoliza,
)

# -- convivencia -----------------------------------------------------------------------------


class ConductaSalida(Esquema):
    id: UUID
    nombre: str
    articulo: str
    organo_decisor: OrganoDecisor
    valor_multa: int
    activa: bool
    dias_restriccion: int

    @classmethod
    def desde(cls, c: Conducta) -> "ConductaSalida":
        d = c.datos
        return cls(
            id=c.id,
            nombre=d.nombre,
            articulo=d.articulo,
            organo_decisor=d.organo_decisor,
            valor_multa=d.valor_multa,
            activa=d.activa,
            dias_restriccion=d.dias_restriccion,
        )


class ProcesoEntrada(Esquema):
    unidad_id: UUID
    conducta_id: UUID
    hechos: str = Field(min_length=1, max_length=20_000)
    origen: OrigenSancion
    pqrs_id: UUID | None = None


class TextoEntrada(Esquema):
    texto: str = Field(min_length=1, max_length=20_000)


class VotoSancionEntrada(Esquema):
    sancionar: bool
    comentario: str | None = Field(default=None, max_length=5000)


class DecisionAsambleaEntrada(Esquema):
    sancionar: bool
    texto: str = Field(min_length=1, max_length=20_000)
    acta_documento_id: UUID


class ProcesoSalida(Esquema):
    id: UUID
    radicado: str
    unidad_id: UUID
    unidad_etiqueta: str
    conducta: str
    articulo: str
    organo_decisor: OrganoDecisor
    hechos: str
    origen: OrigenSancion
    pqrs_id: UUID | None
    estado: EstadoSancion
    plazo_descargos: date | None
    plazo_recurso: date | None
    ronda: RondaSancion | None
    consejeros_requeridos: int
    valor_multa: int | None
    en_firme_en: datetime | None
    cobrada: bool
    abierto_en: datetime
    actualizado_en: datetime
    dias_restriccion: int | None
    restriccion_desde: date | None
    restriccion_hasta: date | None

    @classmethod
    def desde(cls, p: ProcesoSancion) -> "ProcesoSalida":
        return cls(
            id=p.id,
            radicado=p.radicado,
            unidad_id=p.unidad_id,
            unidad_etiqueta=p.unidad_etiqueta,
            conducta=p.conducta,
            articulo=p.articulo,
            organo_decisor=p.organo_decisor,
            hechos=p.hechos,
            origen=p.origen,
            pqrs_id=p.pqrs_id,
            estado=p.estado,
            plazo_descargos=p.plazo_descargos,
            plazo_recurso=p.plazo_recurso,
            ronda=p.ronda,
            consejeros_requeridos=len(p.consejeros_requeridos),
            valor_multa=p.valor_multa,
            en_firme_en=p.en_firme_en,
            cobrada=p.cuenta_cobro_id is not None,
            abierto_en=p.abierto_en,
            actualizado_en=p.actualizado_en,
            dias_restriccion=p.dias_restriccion,
            restriccion_desde=p.restriccion_desde,
            restriccion_hasta=p.restriccion_hasta,
        )


class RestriccionSalida(Esquema):
    """Sanción en firme que impide a la unidad reservar zonas comunes no esenciales."""

    proceso_id: UUID
    radicado: str
    unidad_id: UUID
    unidad_etiqueta: str
    desde: date
    hasta: date

    @classmethod
    def desde_proceso(cls, p: ProcesoSancion) -> "RestriccionSalida":
        if p.restriccion_desde is None or p.restriccion_hasta is None:
            raise ValueError("El proceso no tiene restricción")
        return cls(
            proceso_id=p.id,
            radicado=p.radicado,
            unidad_id=p.unidad_id,
            unidad_etiqueta=p.unidad_etiqueta,
            desde=p.restriccion_desde,
            hasta=p.restriccion_hasta,
        )


class ActuacionSalida(Esquema):
    id: UUID
    tipo: TipoActuacion
    autor_nombre: str | None
    texto: str
    tiene_adjunto: bool
    acta_documento_id: UUID | None
    fecha: datetime

    @classmethod
    def desde(cls, a: Actuacion) -> "ActuacionSalida":
        return cls(
            id=a.id,
            tipo=a.tipo,
            autor_nombre=a.autor_nombre,
            texto=a.texto,
            tiene_adjunto=a.adjunto_archivo_id is not None,
            acta_documento_id=a.acta_documento_id,
            fecha=a.fecha,
        )


class VotoSancionSalida(Esquema):
    consejero_id: UUID
    consejero_nombre: str
    sancionar: bool
    comentario: str | None
    votado_en: datetime

    @classmethod
    def desde(cls, v: VotoSancion) -> "VotoSancionSalida":
        return cls(
            consejero_id=v.consejero_id,
            consejero_nombre=v.consejero_nombre,
            sancionar=v.a_favor,
            comentario=v.comentario,
            votado_en=v.votado_en,
        )


class ExpedienteSalida(Esquema):
    proceso: ProcesoSalida
    actuaciones: list[ActuacionSalida]
    votos: list[VotoSancionSalida] | None
    puedo_votar: bool

    @classmethod
    def desde(cls, e: Expediente) -> "ExpedienteSalida":
        return cls(
            proceso=ProcesoSalida.desde(e.proceso),
            actuaciones=[ActuacionSalida.desde(a) for a in e.actuaciones],
            votos=[VotoSancionSalida.desde(v) for v in e.votos] if e.votos is not None else None,
            puedo_votar=e.puedo_votar,
        )


# -- proveedores, contratos y pólizas --------------------------------------------------------


class ProveedorEntrada(Esquema):
    nombre: str = Field(min_length=1, max_length=150)
    nit: str = Field(min_length=5, max_length=20)
    contacto: str | None = Field(default=None, max_length=300)
    activo: bool = True


class ProveedorSalida(Esquema):
    id: UUID
    nombre: str
    nit: str
    contacto: str | None
    activo: bool

    @classmethod
    def desde(cls, p: Proveedor) -> "ProveedorSalida":
        return cls(
            id=p.id,
            nombre=p.datos.nombre,
            nit=p.datos.nit,
            contacto=p.datos.contacto,
            activo=p.datos.activo,
        )


class ContratoSalida(Esquema):
    id: UUID
    proveedor_id: UUID
    proveedor_nombre: str
    objeto: str
    valor_mensual: int | None
    inicio: date
    fin: date
    renovacion_automatica: bool
    dias_alerta: int
    cotizaciones: int | None
    terminado_en: datetime | None

    @classmethod
    def desde(cls, c: Contrato) -> "ContratoSalida":
        d = c.datos
        return cls(
            id=c.id,
            proveedor_id=d.proveedor_id,
            proveedor_nombre=c.proveedor_nombre,
            objeto=d.objeto,
            valor_mensual=d.valor_mensual,
            inicio=d.inicio,
            fin=d.fin,
            renovacion_automatica=d.renovacion_automatica,
            dias_alerta=d.dias_alerta,
            cotizaciones=d.cotizaciones,
            terminado_en=c.terminado_en,
        )


class PolizaSalida(Esquema):
    id: UUID
    tipo: TipoPoliza
    aseguradora: str
    numero: str
    valor_asegurado: int
    inicio: date
    vence: date
    # Póliza que esta renueva y la que la renovó (si ya se renovó, no cuenta como vigente).
    reemplaza_a_id: UUID | None
    reemplazada_por_id: UUID | None

    @classmethod
    def desde(cls, p: Poliza) -> "PolizaSalida":
        d = p.datos
        return cls(
            id=p.id,
            tipo=d.tipo,
            aseguradora=d.aseguradora,
            numero=d.numero,
            valor_asegurado=d.valor_asegurado,
            inicio=d.inicio,
            vence=d.vence,
            reemplaza_a_id=d.reemplaza_a_id,
            reemplazada_por_id=p.reemplazada_por_id,
        )


# -- mantenimientos --------------------------------------------------------------------------


class ActivoEntrada(Esquema):
    nombre: str = Field(min_length=1, max_length=150)
    tipo: str = Field(min_length=1, max_length=80)
    ubicacion: str | None = Field(default=None, max_length=150)
    requiere_certificacion: bool
    activo: bool = True
    # Obligatorio para quitar la exigencia de certificación.
    motivo: str | None = Field(default=None, max_length=1000)


class ActivoSalida(Esquema):
    id: UUID
    nombre: str
    tipo: str
    ubicacion: str | None
    requiere_certificacion: bool
    activo: bool

    @classmethod
    def desde(cls, a: ActivoMantenimiento) -> "ActivoSalida":
        d = a.datos
        return cls(
            id=a.id,
            nombre=d.nombre,
            tipo=d.tipo,
            ubicacion=d.ubicacion,
            requiere_certificacion=d.requiere_certificacion,
            activo=d.activo,
        )


class PlanEntrada(Esquema):
    activo_id: UUID
    actividad: str = Field(min_length=1, max_length=300)
    frecuencia_dias: int = Field(ge=1, le=3650)
    proveedor_id: UUID | None = None
    proxima_fecha: date
    dias_alerta: int = Field(ge=1, le=365)
    activo: bool = True
    # Obligatorio para aplazar la próxima fecha o desactivar el plan.
    motivo: str | None = Field(default=None, max_length=1000)


class PlanSalida(Esquema):
    id: UUID
    activo_id: UUID
    activo_nombre: str
    actividad: str
    frecuencia_dias: int
    proveedor_id: UUID | None
    proveedor_nombre: str | None
    proxima_fecha: date
    dias_alerta: int
    activo: bool

    @classmethod
    def desde(cls, p: PlanMantenimiento) -> "PlanSalida":
        d = p.datos
        return cls(
            id=p.id,
            activo_id=d.activo_id,
            activo_nombre=p.activo_nombre,
            actividad=d.actividad,
            frecuencia_dias=d.frecuencia_dias,
            proveedor_id=d.proveedor_id,
            proveedor_nombre=p.proveedor_nombre,
            proxima_fecha=d.proxima_fecha,
            dias_alerta=d.dias_alerta,
            activo=d.activo,
        )


class EjecucionSalida(Esquema):
    id: UUID
    fecha: date
    proveedor_nombre: str | None
    observaciones: str | None
    tiene_soporte: bool
    tiene_certificado: bool
    certificado_vence: date | None
    registrado_por_nombre: str
    registrado_en: datetime

    @classmethod
    def desde(cls, e: Ejecucion) -> "EjecucionSalida":
        return cls(
            id=e.id,
            fecha=e.fecha,
            proveedor_nombre=e.proveedor_nombre,
            observaciones=e.observaciones,
            tiene_soporte=e.soporte_archivo_id is not None,
            tiene_certificado=e.certificado_archivo_id is not None,
            certificado_vence=e.certificado_vence,
            registrado_por_nombre=e.registrado_por_nombre,
            registrado_en=e.registrado_en,
        )


# -- tablero ---------------------------------------------------------------------------------


class TableroSalida(Esquema):
    pqrs_abiertas: int
    pqrs_horas_promedio_respuesta: float | None
    accesos_hoy: int
    reservas_pendientes: int
    procesos_convivencia_activos: int
    polizas_vencidas: int
    polizas_por_vencer: int
    contratos_por_vencer: int
    mantenimientos_vencidos: int
    # Porcentaje recaudado del capital facturado en las cuentas de cobro del mes (0 a 100, un
    # decimal); None si en el mes aún no se emiten cuentas.
    recaudo_mes_porcentaje: float | None = None
    # Visitantes que entraron por portería en las últimas 24 horas y siguen sin salida.
    visitantes_activos_ahora: int = 0
    # Reservas de zonas comunes confirmadas para hoy (las que portería espera).
    reservas_hoy: int = 0

    @classmethod
    def desde(cls, t: Tablero) -> "TableroSalida":
        return cls(
            pqrs_abiertas=t.pqrs_abiertas,
            pqrs_horas_promedio_respuesta=t.pqrs_horas_promedio_respuesta,
            accesos_hoy=t.accesos_hoy,
            reservas_pendientes=t.reservas_pendientes,
            procesos_convivencia_activos=t.procesos_convivencia_activos,
            polizas_vencidas=t.polizas_vencidas,
            polizas_por_vencer=t.polizas_por_vencer,
            contratos_por_vencer=t.contratos_por_vencer,
            mantenimientos_vencidos=t.mantenimientos_vencidos,
            recaudo_mes_porcentaje=t.recaudo_mes_porcentaje,
            visitantes_activos_ahora=t.visitantes_activos_ahora,
            reservas_hoy=t.reservas_hoy,
        )
