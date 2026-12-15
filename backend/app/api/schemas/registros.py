"""Esquemas de residentes, órganos de control, vehículos, mascotas y documentos."""

from datetime import date, datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import EmailStr, Field, StringConstraints

from app.api.schemas.base import Esquema
from app.api.schemas.esquemas import MiembroSalida, Texto, TextoOpcional
from app.application.residencia import ResidenciaUnidad
from app.domain.entidades import (
    Archivo,
    Documento,
    DocumentoVehiculo,
    Mascota,
    MiembroConjunto,
    PeriodoResidencia,
    RequisitoVehiculo,
    Vehiculo,
)
from app.domain.enums import (
    CategoriaDocumento,
    EstadoVehiculo,
    OrigenResidencia,
    TipoResidente,
    TipoVehiculo,
)
from app.domain.puertos import EstadoCuenta, VencimientoMascota

Placa = Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=10)]


class InvitacionResidenteEntrada(Esquema):
    email: EmailStr
    nombre_completo: Texto
    tipo: TipoResidente
    reside_en_unidad: bool = True
    fecha_inicio: date | None = None
    fecha_fin: date | None = None
    hogar_de_id: UUID | None = None


class NuevoPropietarioEntrada(Esquema):
    email: EmailStr
    nombre_completo: Texto
    reside_en_unidad: bool = True


class TraspasoPropiedadEntrada(Esquema):
    """Venta de la unidad: quiénes venden, quiénes compran y desde cuándo."""

    fecha: date
    salientes: list[UUID] = Field(min_length=1, max_length=10)
    nuevos: list[NuevoPropietarioEntrada] = Field(min_length=1, max_length=10)


class InvitacionGuardaEntrada(Esquema):
    email: EmailStr
    nombre_completo: Texto


class OcupanteSalida(MiembroSalida):
    """Ocupante de una unidad. El correo y el estado de la cuenta (``email``, ``cuentaActiva``,
    ``correoSuprimido``) solo van a la administración y a la propia persona; para los demás
    ocupantes son nulos (``residentes.ve_datos_de_cuenta``)."""

    email: str | None  # type: ignore[assignment]
    cuenta_activa: bool | None  # type: ignore[assignment]
    correo_suprimido: bool | None  # type: ignore[assignment]
    reside_en_unidad: bool
    hogar_de_id: UUID | None
    fecha_inicio: date
    fecha_fin: date | None
    ve_finanzas: bool

    @classmethod
    def desde(
        cls,
        miembro: MiembroConjunto,
        suprimidos: frozenset[str] = frozenset(),
        *,
        con_datos_de_cuenta: bool = True,
    ) -> "OcupanteSalida":
        m = miembro.membresia
        base = MiembroSalida.desde(miembro, suprimidos).model_dump()
        if not con_datos_de_cuenta:
            base.update(email=None, cuenta_activa=None, correo_suprimido=None)
        return cls(
            **base,
            hogar_de_id=m.hogar_de_id,
            fecha_inicio=m.fecha_inicio,
            fecha_fin=m.fecha_fin,
            ve_finanzas=m.ve_finanzas,
        )


class VeFinanzasEntrada(Esquema):
    ve_finanzas: bool


class FinArriendoEntrada(Esquema):
    """Nueva fecha de fin del arriendo (prórroga o renovación)."""

    fecha_fin: date


class CambioResidenciaEntrada(Esquema):
    reside_en_unidad: bool
    motivo: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
    fecha_efectiva: date


class PeriodoResidenciaSalida(Esquema):
    id: UUID
    membresia_id: UUID
    usuario_id: UUID
    nombre_completo: str
    tipo_residente: TipoResidente
    reside: bool
    desde: date
    hasta: date | None
    origen: OrigenResidencia
    motivo: str | None
    por_confirmar: bool

    @classmethod
    def desde_periodo(cls, p: PeriodoResidencia) -> "PeriodoResidenciaSalida":
        return cls(
            id=p.id,
            membresia_id=p.membresia_id,
            usuario_id=p.usuario_id,
            nombre_completo=p.nombre_completo,
            tipo_residente=p.tipo_residente,
            reside=p.reside,
            desde=p.desde,
            hasta=p.hasta,
            origen=p.origen,
            motivo=p.motivo,
            por_confirmar=p.por_confirmar,
        )


class ResidenciaUnidadSalida(Esquema):
    """Quién vive hoy en la unidad, qué falta por confirmar y el historial de residencia."""

    residentes: list[OcupanteSalida]
    por_confirmar: list[PeriodoResidenciaSalida]
    historial: list[PeriodoResidenciaSalida]

    @classmethod
    def desde(cls, r: ResidenciaUnidad) -> "ResidenciaUnidadSalida":
        return cls(
            residentes=[OcupanteSalida.desde(m) for m in r.residentes],
            por_confirmar=[PeriodoResidenciaSalida.desde_periodo(p) for p in r.por_confirmar],
            historial=[PeriodoResidenciaSalida.desde_periodo(p) for p in r.historial],
        )


class EstadoCuentaSalida(Esquema):
    estado: str
    habilitada: bool
    mfa: bool

    @classmethod
    def desde(cls, e: EstadoCuenta) -> "EstadoCuentaSalida":
        return cls(estado=e.estado, habilitada=e.habilitada, mfa=e.mfa)


class ConsejeroEntrada(Esquema):
    usuario_id: UUID
    acta_id: UUID


class RevisorEntrada(Esquema):
    email: EmailStr
    nombre_completo: Texto
    acta_id: UUID


class ArchivoSalida(Esquema):
    id: UUID
    nombre: str
    tipo_contenido: str
    tamano_bytes: int
    subido_en: datetime

    @classmethod
    def desde(cls, a: Archivo) -> "ArchivoSalida":
        return cls(
            id=a.id,
            nombre=a.nombre,
            tipo_contenido=a.tipo_contenido,
            tamano_bytes=a.tamano_bytes,
            subido_en=a.subido_en,
        )


class DocumentoSalida(Esquema):
    id: UUID
    titulo: str
    categoria: CategoriaDocumento
    visible_para_residentes: bool
    creado_en: datetime
    archivo: ArchivoSalida

    @classmethod
    def desde(cls, d: Documento) -> "DocumentoSalida":
        return cls(
            id=d.id,
            titulo=d.titulo,
            categoria=d.categoria,
            visible_para_residentes=d.visible_para_residentes,
            creado_en=d.creado_en,
            archivo=ArchivoSalida.desde(d.archivo),
        )


class DocumentoEdicionEntrada(Esquema):
    titulo: Texto
    visible_para_residentes: bool


class DescargaSalida(Esquema):
    url: str


class VehiculoEntrada(Esquema):
    placa: Placa
    tipo: TipoVehiculo
    marca_color: TextoOpcional = None


class VehiculoSalida(Esquema):
    id: UUID
    unidad_id: UUID
    placa: str
    tipo: TipoVehiculo
    marca_color: str | None
    estado: EstadoVehiculo
    motivo_rechazo: str | None
    revisado_en: datetime | None
    # Inscrito al sorteo de parqueaderos (README, 6.33).
    solicita_parqueadero: bool

    @classmethod
    def desde(cls, v: Vehiculo) -> "VehiculoSalida":
        return cls(
            id=v.id,
            unidad_id=v.unidad_id,
            placa=v.placa,
            tipo=v.tipo,
            marca_color=v.marca_color,
            estado=v.estado,
            motivo_rechazo=v.motivo_rechazo,
            revisado_en=v.revisado_en,
            solicita_parqueadero=v.solicita_parqueadero,
        )


class SolicitudParqueaderoEntrada(Esquema):
    solicita: bool


NombreRequisito = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=3, max_length=80)
]
DescripcionRequisito = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)
]
MotivoRechazoVehiculo = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=5, max_length=500)
]


class RequisitoVehiculoCambio(Esquema):
    nombre: NombreRequisito
    descripcion: DescripcionRequisito | None = None
    pide_vencimiento: bool = False


class RequisitoVehiculoEntrada(RequisitoVehiculoCambio):
    tipo_vehiculo: TipoVehiculo


class RequisitoVehiculoSalida(Esquema):
    id: UUID
    tipo_vehiculo: TipoVehiculo
    nombre: str
    descripcion: str | None
    pide_vencimiento: bool

    @classmethod
    def desde(cls, r: RequisitoVehiculo) -> "RequisitoVehiculoSalida":
        return cls(
            id=r.id,
            tipo_vehiculo=r.tipo_vehiculo,
            nombre=r.nombre,
            descripcion=r.descripcion,
            pide_vencimiento=r.pide_vencimiento,
        )


class DocumentoVehiculoSalida(Esquema):
    id: UUID
    requisito_id: UUID
    archivo: ArchivoSalida
    vence_en: date | None

    @classmethod
    def desde(cls, d: DocumentoVehiculo) -> "DocumentoVehiculoSalida":
        return cls(
            id=d.id,
            requisito_id=d.requisito_id,
            archivo=ArchivoSalida.desde(d.archivo),
            vence_en=d.vence_en,
        )


class RechazoVehiculoEntrada(Esquema):
    motivo: MotivoRechazoVehiculo


class MascotaEntrada(Esquema):
    nombre: Texto
    especie: Texto
    raza: TextoOpcional = None
    potencialmente_peligrosa: bool = False
    vacunas_vigentes_hasta: date | None = None
    poliza_vence: date | None = None


class MascotaSalida(MascotaEntrada):
    id: UUID
    unidad_id: UUID
    carne_vacunas: ArchivoSalida | None
    poliza: ArchivoSalida | None

    @classmethod
    def desde(cls, m: Mascota) -> "MascotaSalida":
        d = m.datos
        return cls(
            id=m.id,
            unidad_id=m.unidad_id,
            nombre=d.nombre,
            especie=d.especie,
            raza=d.raza,
            potencialmente_peligrosa=d.potencialmente_peligrosa,
            vacunas_vigentes_hasta=d.vacunas_vigentes_hasta,
            poliza_vence=d.poliza_vence,
            carne_vacunas=ArchivoSalida.desde(m.carne_vacunas) if m.carne_vacunas else None,
            poliza=ArchivoSalida.desde(m.poliza) if m.poliza else None,
        )


class VencimientoSalida(Esquema):
    mascota_id: UUID
    unidad_id: UUID
    nombre: str
    tipo: Literal["VACUNAS", "POLIZA"]
    vence: date

    @classmethod
    def desde(cls, v: VencimientoMascota) -> "VencimientoSalida":
        return cls(
            mascota_id=v.mascota_id,
            unidad_id=v.unidad_id,
            nombre=v.nombre,
            tipo=v.tipo,
            vence=v.vence,
        )
