"""Esquemas de la contabilidad: catálogo de mapeos, exportaciones y facturas electrónicas."""

from datetime import datetime
from decimal import Decimal
from uuid import UUID

from pydantic import Field

from app.api.schemas.base import Esquema
from app.application.contabilidad import ElementoCatalogo, ExportacionGenerada, descripcion_origen
from app.domain.enums import EstadoFactura, FormatoContable, OrigenFactura, OrigenMapeo
from app.domain.transparencia import ExportacionContable, FacturaElectronica


class ElementoCatalogoSalida(Esquema):
    origen: OrigenMapeo
    origen_descripcion: str
    clave: str
    nombre: str
    obligatorio: bool
    parametro: str
    cuenta: str | None
    centro_costo: str | None

    @classmethod
    def desde(cls, e: ElementoCatalogo) -> "ElementoCatalogoSalida":
        return cls(
            origen=e.origen,
            origen_descripcion=descripcion_origen(e.origen),
            clave=e.clave,
            nombre=e.nombre,
            obligatorio=e.obligatorio,
            parametro=f"contabilidad.mapeo.{e.origen.value}.{e.clave}",
            cuenta=e.mapeo.cuenta_puc if e.mapeo else None,
            centro_costo=e.mapeo.centro_costo if e.mapeo else None,
        )


class ExportacionEntrada(Esquema):
    periodo: str = Field(pattern=r"^[0-9]{4}-(0[1-9]|1[0-2])$")
    # Si no se indica, el formato configurado para el conjunto.
    formato: FormatoContable | None = None


class ExportacionSalida(Esquema):
    id: UUID
    periodo: str
    formato: FormatoContable
    hash_sha256: str
    registros: int
    generada_por_nombre: str
    generada_en: datetime

    @classmethod
    def desde(cls, x: ExportacionContable) -> "ExportacionSalida":
        return cls(
            id=x.id,
            periodo=x.periodo,
            formato=x.formato,
            hash_sha256=x.hash_sha256,
            registros=x.registros,
            generada_por_nombre=x.generada_por_nombre,
            generada_en=x.generada_en,
        )


class ExportacionGeneradaSalida(Esquema):
    exportacion: ExportacionSalida
    url: str

    @classmethod
    def desde(cls, g: ExportacionGenerada) -> "ExportacionGeneradaSalida":
        return cls(exportacion=ExportacionSalida.desde(g.exportacion), url=g.url)


class FacturaSalida(Esquema):
    id: UUID
    origen: OrigenFactura
    origen_id: UUID
    adquiriente_nombre: str | None
    adquiriente_documento: str | None
    base: int
    iva: int
    total: int
    porcentaje_iva: Decimal
    cufe: str | None
    estado: EstadoFactura
    creada_en: datetime
    detalle_rechazo: str | None

    @classmethod
    def desde(cls, f: FacturaElectronica) -> "FacturaSalida":
        return cls(
            id=f.id,
            origen=f.origen,
            origen_id=f.origen_id,
            adquiriente_nombre=f.adquiriente.get("nombre"),
            adquiriente_documento=f.adquiriente.get("documento"),
            base=f.base,
            iva=f.iva,
            total=f.total,
            porcentaje_iva=f.porcentaje_iva,
            cufe=f.cufe,
            estado=f.estado,
            creada_en=f.creada_en,
            detalle_rechazo=f.detalle_rechazo,
        )
