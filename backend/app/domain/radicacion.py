"""Radicación de facturas electrónicas y cuentas de cobro de proveedores (Fase 14).

El proveedor (con su enlace) o la administración radican el documento; queda en la bandeja
hasta que la administración lo convierte en egreso o lo devuelve con un motivo.
"""

from dataclasses import dataclass
from datetime import date, datetime
from uuid import UUID

from app.domain.enums import (
    EstadoEgreso,
    EstadoRadicado,
    OrigenRadicado,
    TipoDocumentoProveedor,
)


def nit_base(nit: str) -> str:
    """NIT sin dígito de verificación, separadores ni ceros a la izquierda.

    En el XML de la DIAN el dígito de verificación va aparte (atributo ``schemeID``), mientras
    que el proveedor puede estar registrado como ``900123456-7``; se comparan sin él.
    """
    principal = nit.strip().split("-", 1)[0]
    digitos = "".join(c for c in principal if c.isdigit())
    return digitos.lstrip("0") or "0"


def mismo_nit(a: str, b: str) -> bool:
    return nit_base(a) == nit_base(b)


@dataclass(frozen=True, slots=True)
class FacturaLeida:
    """Datos que trae el XML (UBL 2.1) de una factura electrónica validada por la DIAN."""

    numero: str
    cufe: str
    fecha_emision: date
    fecha_vencimiento: date | None
    nit_emisor: str
    nombre_emisor: str
    nit_adquiriente: str
    # Total a pagar en pesos enteros (``PayableAmount``) y el IVA incluido en él.
    valor: int
    iva: int
    concepto: str
    # True si vino en el ``AttachedDocument`` con la respuesta de la DIAN que la valida; el
    # ``Invoice`` suelto no trae esa prueba.
    validada_dian: bool = False


@dataclass(frozen=True, slots=True)
class PaqueteFactura:
    """Lo que entrega el lector: el XML original, el PDF si venía en el ZIP y los datos."""

    xml: bytes
    pdf: bytes | None
    factura: FacturaLeida


@dataclass(frozen=True, slots=True)
class DatosDocumento:
    tipo: TipoDocumentoProveedor
    numero: str
    fecha_emision: date
    fecha_vencimiento: date | None
    valor: int
    iva: int
    cufe: str | None
    concepto: str


@dataclass(frozen=True, slots=True)
class NuevoRadicado:
    conjunto_id: UUID
    proveedor_id: UUID
    datos: DatosDocumento
    documento_archivo_id: UUID
    xml_archivo_id: UUID | None
    origen: OrigenRadicado
    radicado_por_id: UUID | None
    enlace_id: UUID | None
    radicado_en: datetime


@dataclass(frozen=True, slots=True)
class Radicado:
    id: UUID
    conjunto_id: UUID
    anio: int
    consecutivo: int
    proveedor_id: UUID
    proveedor_nombre: str
    proveedor_nit: str
    datos: DatosDocumento
    documento_archivo_id: UUID
    xml_archivo_id: UUID | None
    origen: OrigenRadicado
    radicado_por_nombre: str | None
    # Correo del enlace con que lo radicó el proveedor (para avisarle si se devuelve).
    enlace_correo: str | None
    radicado_en: datetime
    estado: EstadoRadicado
    egreso_id: UUID | None
    egreso_numero: int | None
    egreso_anio: int | None
    egreso_estado: EstadoEgreso | None
    motivo_devolucion: str | None
    resuelto_en: datetime | None

    @property
    def rotulo(self) -> str:
        return f"R-{self.anio}-{self.consecutivo:04d}"

    def dias_para_vencer(self, hoy: date) -> int | None:
        """Días que faltan para el vencimiento (negativo si ya venció)."""
        vence = self.datos.fecha_vencimiento
        return None if vence is None else (vence - hoy).days


@dataclass(frozen=True, slots=True)
class NuevoEnlace:
    conjunto_id: UUID
    proveedor_id: UUID
    token_hash: str
    correo: str | None
    creado_por_id: UUID
    creado_en: datetime
    vence_en: datetime


@dataclass(frozen=True, slots=True)
class EnlaceRadicacion:
    id: UUID
    conjunto_id: UUID
    conjunto_nombre: str
    proveedor_id: UUID
    proveedor_nombre: str
    proveedor_nit: str
    proveedor_activo: bool
    correo: str | None
    creado_en: datetime
    vence_en: datetime
    revocado_en: datetime | None

    def vigente(self, ahora: datetime) -> bool:
        return self.revocado_en is None and ahora < self.vence_en and self.proveedor_activo


@dataclass(frozen=True, slots=True)
class RadicadoPorVencer:
    conjunto_id: UUID
    radicado_id: UUID
    rotulo: str
    proveedor_nombre: str
    numero_documento: str
    valor: int
    fecha_vencimiento: date
