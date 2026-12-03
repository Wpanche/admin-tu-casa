"""Esquemas de la contabilidad: catálogo de mapeos, exportaciones y facturas electrónicas."""

from datetime import datetime
from decimal import Decimal
from uuid import UUID

from pydantic import Field

from app.api.schemas.base import Esquema
from app.application.contabilidad import ElementoCatalogo, ExportacionGenerada, descripcion_origen
from app.domain.enums import (
    EstadoFactura,
    EstadoNotaCredito,
    FormatoContable,
    MedioPagoFactura,
    ModoFacturacion,
    OrigenFactura,
    OrigenMapeo,
    TipoAdquiriente,
    TipoDocumentoAdquiriente,
)
from app.domain.transparencia import ExportacionContable, FacturaElectronica, NotaCredito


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


class NotaCreditoSalida(Esquema):
    id: UUID
    motivo: str
    referencia: str
    estado: EstadoNotaCredito
    numero: str | None
    cufe: str | None
    url_publica: str | None
    intentos: int
    ultimo_error: str | None
    detalle_rechazo: str | None
    solicitada_por_nombre: str | None
    creada_en: datetime
    validada_en: datetime | None

    @classmethod
    def desde(cls, n: NotaCredito) -> "NotaCreditoSalida":
        return cls(
            id=n.id,
            motivo=n.motivo,
            referencia=n.referencia,
            estado=n.estado,
            numero=n.numero,
            cufe=n.cufe,
            url_publica=n.url_publica,
            intentos=n.intentos,
            ultimo_error=n.ultimo_error,
            detalle_rechazo=n.detalle_rechazo,
            solicitada_por_nombre=n.solicitada_por_nombre,
            creada_en=n.creada_en,
            validada_en=n.validada_en,
        )


class FacturaSalida(Esquema):
    id: UUID
    origen: OrigenFactura
    origen_id: UUID
    descripcion: str
    medio_pago: MedioPagoFactura
    adquiriente_tipo: str | None
    adquiriente_tipo_documento: str | None
    adquiriente_nombre: str | None
    adquiriente_documento: str | None
    adquiriente_correo: str | None
    base: int
    iva: int
    total: int
    porcentaje_iva: Decimal
    referencia: str | None
    modo: ModoFacturacion | None
    numero: str | None
    cufe: str | None
    url_publica: str | None
    qr_url: str | None
    estado: EstadoFactura
    intentos: int
    proximo_intento: datetime | None
    ultimo_error: str | None
    creada_en: datetime
    validada_en: datetime | None
    anulada_en: datetime | None
    detalle_rechazo: str | None
    nota_credito: NotaCreditoSalida | None

    @classmethod
    def desde(cls, f: FacturaElectronica) -> "FacturaSalida":
        return cls(
            id=f.id,
            origen=f.origen,
            origen_id=f.origen_id,
            descripcion=f.descripcion,
            medio_pago=f.medio_pago,
            adquiriente_tipo=f.adquiriente.get("tipo"),
            adquiriente_tipo_documento=f.adquiriente.get("tipoDocumento"),
            adquiriente_nombre=f.adquiriente.get("nombre"),
            adquiriente_documento=f.adquiriente.get("documento"),
            adquiriente_correo=f.adquiriente.get("correo"),
            base=f.base,
            iva=f.iva,
            total=f.total,
            porcentaje_iva=f.porcentaje_iva,
            referencia=f.referencia,
            modo=f.modo,
            numero=f.numero,
            cufe=f.cufe,
            url_publica=f.url_publica,
            qr_url=f.qr_url,
            estado=f.estado,
            intentos=f.intentos,
            proximo_intento=f.proximo_intento,
            ultimo_error=f.ultimo_error,
            creada_en=f.creada_en,
            validada_en=f.validada_en,
            anulada_en=f.anulada_en,
            detalle_rechazo=f.detalle_rechazo,
            nota_credito=NotaCreditoSalida.desde(f.nota_credito) if f.nota_credito else None,
        )


class AdquirienteEntrada(Esquema):
    tipo: TipoAdquiriente
    tipo_documento: TipoDocumentoAdquiriente | None = None
    documento: str | None = Field(default=None, max_length=20)
    nombre: str | None = Field(default=None, max_length=200)
    correo: str | None = Field(default=None, max_length=254)


class ReenvioFacturaEntrada(Esquema):
    adquiriente: AdquirienteEntrada


class AnulacionFacturaEntrada(Esquema):
    motivo: str = Field(max_length=500)
