from datetime import date, datetime
from decimal import Decimal
from typing import Annotated
from uuid import UUID

from pydantic import EmailStr, Field, StringConstraints

from app.api.schemas.base import Esquema
from app.application.vitrina import IdentidadPortal
from app.domain.entidades import (
    Conjunto,
    Membresia,
    MembresiaDetallada,
    MiembroConjunto,
    PoliticaDatos,
    Unidad,
    Usuario,
)
from app.domain.enums import EtapaConjunto, Periodicidad, Rol, TipoResidente, TipoUnidad
from app.domain.mensajeria import normalizar_correo

Texto = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
TextoOpcional = Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)] | None
Nit = Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^[0-9]{6,12}(-[0-9])?$")]


class UsuarioSalida(Esquema):
    id: UUID
    email: str
    nombre_completo: str
    telefono: str | None
    documento_identidad: str | None

    @classmethod
    def desde(cls, usuario: Usuario) -> "UsuarioSalida":
        return cls(
            id=usuario.id,
            email=usuario.email,
            nombre_completo=usuario.nombre_completo,
            telefono=usuario.telefono,
            documento_identidad=usuario.documento_identidad,
        )


def ve_finanzas(m: Membresia) -> bool:
    """La misma regla de ``cartera.unidades_con_finanzas``, para una membresía."""
    return (
        m.rol == Rol.RESIDENT
        and m.unidad_id is not None
        and (m.tipo_residente != TipoResidente.FAMILIAR or m.ve_finanzas)
    )


class MembresiaSalida(Esquema):
    id: UUID
    conjunto_id: UUID
    conjunto_nombre: str
    rol: Rol
    unidad_id: UUID | None
    unidad: str | None
    tipo_residente: TipoResidente | None
    # Si vive en la unidad: el propietario no residente no reserva, no autoriza visitas,
    # no recibe domicilios ni publica emprendimientos del conjunto.
    reside_en_unidad: bool
    fecha_fin: date | None
    # Si ve las finanzas de la unidad (estado de cuenta, pagos, certificados): el propietario y
    # el arrendatario siempre; el familiar, solo si su titular se lo permite. Falso sin unidad.
    ve_finanzas: bool

    @classmethod
    def desde(cls, detalle: MembresiaDetallada) -> "MembresiaSalida":
        m = detalle.membresia
        return cls(
            id=m.id,
            conjunto_id=m.conjunto_id,
            conjunto_nombre=detalle.conjunto_nombre,
            rol=m.rol,
            unidad_id=m.unidad_id,
            unidad=detalle.unidad_etiqueta,
            tipo_residente=m.tipo_residente,
            reside_en_unidad=m.reside_en_unidad,
            fecha_fin=m.fecha_fin,
            ve_finanzas=ve_finanzas(m),
        )


class PerfilSalida(Esquema):
    usuario: UsuarioSalida
    super_admin: bool
    membresias: list[MembresiaSalida]
    politica_datos_aceptada: bool
    politica_datos_publicada: bool
    mfa_requerido: bool
    # Sin membresías vigentes porque terminó su arriendo: desde cuándo (la app se lo explica).
    arriendo_terminado_el: date | None = None
    # Conjuntos en los que la persona tiene un poder vigente para una asamblea: entra a ellas
    # aunque no sea propietaria (el menú las muestra solo en esos conjuntos).
    conjuntos_con_poder: list[UUID]


class PerfilEntrada(Esquema):
    nombre_completo: Texto
    telefono: (
        Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^\+?[0-9 ]{7,20}$")]
        | None
    ) = None
    documento_identidad: (
        Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^[0-9A-Za-z-]{4,20}$")]
        | None
    ) = None


class PoliticaSalida(Esquema):
    id: UUID
    version: str
    texto: str
    vigente_desde: datetime
    publicada_en: datetime

    @classmethod
    def desde(cls, politica: PoliticaDatos) -> "PoliticaSalida":
        return cls(
            id=politica.id,
            version=politica.version,
            texto=politica.texto,
            vigente_desde=politica.vigente_desde,
            publicada_en=politica.publicada_en,
        )


class PoliticaVigenteSalida(Esquema):
    politica: PoliticaSalida | None
    aceptada: bool


class AceptacionEntrada(Esquema):
    politica_id: UUID


class PoliticaEntrada(Esquema):
    version: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)]
    texto: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100_000)
    ]
    # Día del calendario local desde el que rige; vacío u hoy = desde ya.
    vigente_desde: date | None = None


class ConjuntoEntrada(Esquema):
    """Alta de un conjunto: sus datos y la suscripción con la que empieza (en prueba con los
    días de la tarifa elegida, que debe ser la vigente en la fecha de inicio)."""

    nombre: Texto
    nit: Nit
    direccion: Texto
    ciudad: Texto
    telefono: TextoOpcional = None
    email_administracion: EmailStr | None = None
    tarifa_id: UUID
    periodicidad: Periodicidad
    fecha_inicio: date


class ConjuntoSalida(Esquema):
    id: UUID
    nombre: str
    nit: str
    direccion: str
    ciudad: str
    telefono: str | None
    email_administracion: str | None
    etapa: EtapaConjunto
    activo: bool
    # Color de marca del conjunto (el de su página pública, «#1565c0») o None si no eligió.
    color_principal: str | None = None
    # Si la administración pidió que el portal interno también use ese color.
    usar_color_en_portal: bool = False

    @classmethod
    def desde(
        cls, conjunto: Conjunto, identidad: IdentidadPortal | None = None
    ) -> "ConjuntoSalida":
        identidad = identidad or IdentidadPortal()
        return cls(
            color_principal=identidad.color_principal,
            usar_color_en_portal=identidad.usar_color_en_portal,
            id=conjunto.id,
            nombre=conjunto.nombre,
            nit=conjunto.nit,
            direccion=conjunto.direccion,
            ciudad=conjunto.ciudad,
            telefono=conjunto.telefono,
            email_administracion=conjunto.email_administracion,
            etapa=conjunto.etapa,
            activo=conjunto.activo,
        )


class InvitacionAdministradorEntrada(Esquema):
    email: EmailStr
    nombre_completo: Texto


class CorreoSuprimidoEntrada(Esquema):
    email: EmailStr


class MembresiaCreadaSalida(Esquema):
    id: UUID
    usuario_id: UUID
    conjunto_id: UUID
    rol: Rol


class MiembroSalida(Esquema):
    membresia_id: UUID
    usuario_id: UUID
    nombre_completo: str
    email: str
    rol: Rol
    tipo_residente: TipoResidente | None
    unidad: str | None
    unidad_id: UUID | None = None
    reside_en_unidad: bool = False
    activo: bool
    cuenta_activa: bool
    # El correo está en la lista de supresión (rebote permanente o queja): no recibe correos.
    correo_suprimido: bool = False

    @classmethod
    def desde(
        cls, miembro: MiembroConjunto, suprimidos: frozenset[str] = frozenset()
    ) -> "MiembroSalida":
        return cls(
            membresia_id=miembro.membresia.id,
            usuario_id=miembro.usuario.id,
            nombre_completo=miembro.usuario.nombre_completo,
            email=miembro.usuario.email,
            rol=miembro.membresia.rol,
            tipo_residente=miembro.membresia.tipo_residente,
            unidad=miembro.unidad_etiqueta,
            unidad_id=miembro.membresia.unidad_id,
            reside_en_unidad=miembro.membresia.reside_en_unidad,
            activo=miembro.membresia.activo,
            cuenta_activa=miembro.usuario.activo,
            correo_suprimido=normalizar_correo(miembro.usuario.email) in suprimidos,
        )


class UnidadSalida(Esquema):
    id: UUID
    torre_bloque: str
    numero: str
    tipo: TipoUnidad
    coeficiente: Decimal = Field(decimal_places=4)
    activa: bool

    @classmethod
    def desde(cls, unidad: Unidad) -> "UnidadSalida":
        return cls(
            id=unidad.id,
            torre_bloque=unidad.torre_bloque,
            numero=unidad.numero,
            tipo=unidad.tipo,
            coeficiente=unidad.coeficiente,
            activa=unidad.activa,
        )
