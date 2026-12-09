"""Registro de proveedores y licitaciones del conjunto (README, 6.29).

Las propuestas son selladas: hasta el cierre nadie ve valores ni archivos, solo cuántas
llegaron. Al adjudicar, elegir una propuesta que no es la de menor valor exige un motivo, y
desde el umbral con menos propuestas que el mínimo exige una justificación que vota el
consejo con la misma regla de los egresos.
"""

import re
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum
from uuid import UUID

from app.core.errores import DatosInvalidos
from app.domain.enums import DecisionVoto, ReglaAprobacion
from app.domain.facturacion_electronica import digito_verificacion

LARGO_NOMBRE = (2, 150)
LARGO_CONTACTO = (3, 120)
LARGO_TELEFONO = (7, 20)
LARGO_SERVICIOS = (10, 1000)
LARGO_MOTIVO_RECHAZO = (5, 1000)
LARGO_TITULO = (5, 150)
LARGO_DESCRIPCION = (20, 4000)
LARGO_DESCRIPCION_PROPUESTA = (10, 2000)
LARGO_MOTIVO = (10, 2000)
LARGO_JUSTIFICACION = (20, 2000)
MAX_PLAZO_DIAS = 3650
MAX_VERSIONES_PROPUESTA = 20
# Una licitación queda abierta al menos un día: los invitados necesitan tiempo para cotizar.
MIN_HORAS_ABIERTA = 24
MAX_DIAS_ABIERTA = 180
# Registros pendientes que admite un conjunto antes de pedir que se revisen (contra el abuso
# del formulario público).
MAX_REGISTROS_PENDIENTES = 100
_NIT = re.compile(r"^([0-9]{5,15})(?:-([0-9]))?$")


class EstadoRegistro(StrEnum):
    PENDIENTE = "PENDIENTE"
    APROBADO = "APROBADO"
    RECHAZADO = "RECHAZADO"


class EstadoLicitacion(StrEnum):
    BORRADOR = "BORRADOR"
    ABIERTA = "ABIERTA"
    EN_JUSTIFICACION = "EN_JUSTIFICACION"
    ADJUDICADA = "ADJUDICADA"
    DESIERTA = "DESIERTA"
    CANCELADA = "CANCELADA"


def largo(valor: str, limites: tuple[int, int], codigo: str, campo: str) -> str:
    limpio = valor.strip()
    minimo, maximo = limites
    if not minimo <= len(limpio) <= maximo:
        raise DatosInvalidos(codigo, f"{campo} debe tener entre {minimo} y {maximo} caracteres")
    return limpio


def normalizar_nit(nit: str) -> str:
    """NIT sin puntos ni espacios. Si trae dígito de verificación, debe coincidir."""
    limpio = "".join(nit.split()).replace(".", "")
    coincide = _NIT.match(limpio)
    if coincide is None:
        raise DatosInvalidos("NIT_INVALIDO", "Escribe el NIT con números (p. ej. 900123456-7)")
    numero, dv = coincide.groups()
    if dv is not None and dv != digito_verificacion(numero):
        raise DatosInvalidos("NIT_INVALIDO", "El dígito de verificación no corresponde al NIT")
    return limpio


# -- registro de proveedores -----------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class DatosRegistro:
    nombre: str
    nit: str
    contacto_nombre: str
    correo: str
    telefono: str
    servicios: str


@dataclass(frozen=True, slots=True)
class RegistroProveedor:
    id: UUID
    conjunto_id: UUID
    datos: DatosRegistro
    rut_archivo_id: UUID
    camara_archivo_id: UUID | None
    recibido_en: datetime
    estado: EstadoRegistro
    proveedor_id: UUID | None
    motivo_rechazo: str | None
    resuelto_en: datetime | None


def validar_registro(datos: DatosRegistro) -> DatosRegistro:
    telefono = "".join(datos.telefono.split())
    if not LARGO_TELEFONO[0] <= len(telefono) <= LARGO_TELEFONO[1]:
        raise DatosInvalidos("TELEFONO_INVALIDO", "El teléfono debe tener entre 7 y 20 caracteres")
    return DatosRegistro(
        nombre=largo(datos.nombre, LARGO_NOMBRE, "NOMBRE_INVALIDO", "La razón social"),
        nit=normalizar_nit(datos.nit),
        contacto_nombre=largo(
            datos.contacto_nombre, LARGO_CONTACTO, "CONTACTO_INVALIDO", "El nombre de contacto"
        ),
        correo=datos.correo,
        telefono=telefono,
        servicios=largo(
            datos.servicios, LARGO_SERVICIOS, "SERVICIOS_INVALIDOS", "La descripción de servicios"
        ),
    )


# -- licitaciones ----------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class DatosLicitacion:
    titulo: str
    descripcion: str
    categoria_id: UUID
    publica: bool
    cierra_en: datetime


@dataclass(frozen=True, slots=True)
class Licitacion:
    id: UUID
    conjunto_id: UUID
    datos: DatosLicitacion
    categoria_nombre: str
    estado: EstadoLicitacion
    abierta_en: datetime | None
    propuesta_id: UUID | None
    motivo_eleccion: str | None
    justificacion: str | None
    propuestas_recibidas: int | None
    min_propuestas: int | None
    regla_aprobacion: ReglaAprobacion | None
    aprobadores_requeridos: tuple[UUID, ...]
    ronda: int
    motivo_cierre: str | None
    resuelta_en: datetime | None
    # Quien adjudicó, declaró desierta o canceló; no vota la justificación que propuso.
    resuelta_por_id: UUID | None
    creada_por_id: UUID
    creada_en: datetime

    def recibe_propuestas(self, ahora: datetime) -> bool:
        return self.estado == EstadoLicitacion.ABIERTA and ahora < self.datos.cierra_en

    def cerrada(self, ahora: datetime) -> bool:
        """Pasó la fecha de cierre: ya se pueden abrir las propuestas."""
        return self.estado != EstadoLicitacion.BORRADOR and ahora >= self.datos.cierra_en


def validar_licitacion(datos: DatosLicitacion, ahora: datetime) -> DatosLicitacion:
    if datos.cierra_en < ahora + timedelta(hours=MIN_HORAS_ABIERTA):
        raise DatosInvalidos(
            "CIERRE_MUY_PRONTO",
            f"El cierre debe ser al menos {MIN_HORAS_ABIERTA} horas después de ahora",
        )
    if datos.cierra_en > ahora + timedelta(days=MAX_DIAS_ABIERTA):
        raise DatosInvalidos(
            "CIERRE_MUY_LEJANO", f"El cierre no puede pasar de {MAX_DIAS_ABIERTA} días"
        )
    return DatosLicitacion(
        titulo=largo(datos.titulo, LARGO_TITULO, "TITULO_INVALIDO", "El título"),
        descripcion=largo(
            datos.descripcion, LARGO_DESCRIPCION, "DESCRIPCION_INVALIDA", "La descripción"
        ),
        categoria_id=datos.categoria_id,
        publica=datos.publica,
        cierra_en=datos.cierra_en,
    )


@dataclass(frozen=True, slots=True)
class Invitacion:
    id: UUID
    conjunto_id: UUID
    licitacion_id: UUID
    proveedor_id: UUID
    proveedor_nombre: str
    proveedor_nit: str
    correo: str
    creada_en: datetime


@dataclass(frozen=True, slots=True)
class DatosPropuesta:
    valor: int
    plazo_dias: int
    descripcion: str


def validar_propuesta(datos: DatosPropuesta) -> DatosPropuesta:
    if datos.valor <= 0:
        raise DatosInvalidos("VALOR_INVALIDO", "El valor de la propuesta debe ser mayor que cero")
    if not 1 <= datos.plazo_dias <= MAX_PLAZO_DIAS:
        raise DatosInvalidos(
            "PLAZO_INVALIDO", f"El plazo debe estar entre 1 y {MAX_PLAZO_DIAS} días"
        )
    return DatosPropuesta(
        valor=datos.valor,
        plazo_dias=datos.plazo_dias,
        descripcion=largo(
            datos.descripcion,
            LARGO_DESCRIPCION_PROPUESTA,
            "DESCRIPCION_INVALIDA",
            "La descripción de la propuesta",
        ),
    )


@dataclass(frozen=True, slots=True)
class Propuesta:
    id: UUID
    conjunto_id: UUID
    licitacion_id: UUID
    invitacion_id: UUID
    proveedor_id: UUID
    proveedor_nombre: str
    proveedor_nit: str
    datos: DatosPropuesta
    archivo_id: UUID
    versiones: int
    enviada_en: datetime
    actualizada_en: datetime


@dataclass(frozen=True, slots=True)
class VotoLicitacion:
    licitacion_id: UUID
    ronda: int
    consejero_id: UUID
    consejero_nombre: str
    decision: DecisionVoto
    comentario: str | None
    fecha: datetime


@dataclass(frozen=True, slots=True)
class Requisitos:
    """Lo que exige adjudicar una propuesta según las recibidas y la configuración."""

    motivo: bool
    justificacion: bool


def requisitos_adjudicacion(
    elegida: Propuesta,
    propuestas: list[Propuesta],
    min_propuestas: int,
    umbral: int,
) -> Requisitos:
    menor = min(p.datos.valor for p in propuestas)
    return Requisitos(
        motivo=elegida.datos.valor > menor,
        justificacion=len(propuestas) < min_propuestas and elegida.datos.valor >= umbral,
    )


@dataclass(frozen=True, slots=True)
class Adjudicacion:
    propuesta_id: UUID
    motivo_eleccion: str | None
    justificacion: str | None
    propuestas_recibidas: int
    min_propuestas: int
    regla: ReglaAprobacion | None
    aprobadores: tuple[UUID, ...]
    estado: EstadoLicitacion
    usuario_id: UUID
    cuando: datetime
