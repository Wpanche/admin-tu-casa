"""Esquemas de la Fase 14: radicación de facturas y cuentas de cobro de proveedores."""

from datetime import date, datetime
from uuid import UUID

from pydantic import Field

from app.api.schemas.base import Esquema
from app.api.schemas.transparencia import EgresoSalida
from app.application.radicacion import (
    EnlaceCreado,
    EstadoParaProveedor,
    PortalProveedor,
    estado_para_proveedor,
)
from app.domain.enums import (
    EstadoEgreso,
    EstadoRadicado,
    MedioPagoEgreso,
    OrigenRadicado,
    TipoDocumentoProveedor,
)
from app.domain.radicacion import EnlaceRadicacion, Radicado
from app.domain.transparencia import Egreso


class RadicadoSalida(Esquema):
    id: UUID
    rotulo: str
    proveedor_id: UUID
    proveedor_nombre: str
    proveedor_nit: str
    tipo: TipoDocumentoProveedor
    numero: str
    fecha_emision: date
    fecha_vencimiento: date | None
    valor: int
    iva: int
    cufe: str | None
    concepto: str
    tiene_xml: bool
    origen: OrigenRadicado
    radicado_por: str | None
    radicado_en: datetime
    estado: EstadoRadicado
    egreso_id: UUID | None
    egreso_rotulo: str | None
    egreso_estado: EstadoEgreso | None
    motivo_devolucion: str | None
    resuelto_en: datetime | None

    @classmethod
    def desde(cls, r: Radicado) -> "RadicadoSalida":
        d = r.datos
        return cls(
            id=r.id,
            rotulo=r.rotulo,
            proveedor_id=r.proveedor_id,
            proveedor_nombre=r.proveedor_nombre,
            proveedor_nit=r.proveedor_nit,
            tipo=d.tipo,
            numero=d.numero,
            fecha_emision=d.fecha_emision,
            fecha_vencimiento=d.fecha_vencimiento,
            valor=d.valor,
            iva=d.iva,
            cufe=d.cufe,
            concepto=d.concepto,
            tiene_xml=r.xml_archivo_id is not None,
            origen=r.origen,
            radicado_por=r.radicado_por_nombre,
            radicado_en=r.radicado_en,
            estado=r.estado,
            egreso_id=r.egreso_id,
            egreso_rotulo=(
                f"E-{r.egreso_anio}-{r.egreso_numero:04d}"
                if r.egreso_anio is not None and r.egreso_numero is not None
                else None
            ),
            egreso_estado=r.egreso_estado,
            motivo_devolucion=r.motivo_devolucion,
            resuelto_en=r.resuelto_en,
        )


class EgresoDesdeRadicadoEntrada(Esquema):
    categoria_id: UUID
    medio_pago: MedioPagoEgreso
    descripcion: str | None = Field(default=None, max_length=1000)
    contrato_id: UUID | None = None


class RadicadoConEgresoSalida(Esquema):
    radicado: RadicadoSalida
    egreso: EgresoSalida

    @classmethod
    def desde(cls, radicado: Radicado, egreso: Egreso) -> "RadicadoConEgresoSalida":
        return cls(radicado=RadicadoSalida.desde(radicado), egreso=EgresoSalida.desde(egreso))


class DevolucionRadicadoEntrada(Esquema):
    motivo: str = Field(min_length=1, max_length=1000)


class EnlaceRadicacionEntrada(Esquema):
    proveedor_id: UUID
    correo: str | None = Field(default=None, max_length=254)
    dias: int = Field(ge=1, le=365)


class EnlaceRadicacionSalida(Esquema):
    id: UUID
    proveedor_id: UUID
    proveedor_nombre: str
    correo: str | None
    creado_en: datetime
    vence_en: datetime

    @classmethod
    def desde(cls, e: EnlaceRadicacion) -> "EnlaceRadicacionSalida":
        return cls(
            id=e.id,
            proveedor_id=e.proveedor_id,
            proveedor_nombre=e.proveedor_nombre,
            correo=e.correo,
            creado_en=e.creado_en,
            vence_en=e.vence_en,
        )


class EnlaceCreadoSalida(Esquema):
    enlace: EnlaceRadicacionSalida
    url: str

    @classmethod
    def desde(cls, creado: EnlaceCreado) -> "EnlaceCreadoSalida":
        return cls(enlace=EnlaceRadicacionSalida.desde(creado.enlace), url=creado.url)


# -- página pública del proveedor ------------------------------------------------------------


class RadicadoProveedorSalida(Esquema):
    """Lo que el proveedor ve de cada documento: sin datos internos del conjunto."""

    rotulo: str
    tipo: TipoDocumentoProveedor
    numero: str
    valor: int
    radicado_en: datetime
    estado: EstadoParaProveedor
    motivo_devolucion: str | None

    @classmethod
    def desde(cls, r: Radicado) -> "RadicadoProveedorSalida":
        return cls(
            rotulo=r.rotulo,
            tipo=r.datos.tipo,
            numero=r.datos.numero,
            valor=r.datos.valor,
            radicado_en=r.radicado_en,
            estado=estado_para_proveedor(r),
            motivo_devolucion=r.motivo_devolucion,
        )


class PortalProveedorSalida(Esquema):
    conjunto: str
    proveedor: str
    proveedor_nit: str
    vence_en: datetime
    radicados: list[RadicadoProveedorSalida]

    @classmethod
    def desde(cls, p: PortalProveedor) -> "PortalProveedorSalida":
        return cls(
            conjunto=p.enlace.conjunto_nombre,
            proveedor=p.enlace.proveedor_nombre,
            proveedor_nit=p.enlace.proveedor_nit,
            vence_en=p.enlace.vence_en,
            radicados=[RadicadoProveedorSalida.desde(r) for r in p.radicados],
        )
