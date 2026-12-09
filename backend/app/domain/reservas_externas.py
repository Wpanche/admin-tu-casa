"""Reservas de zonas comunes y celdas de parqueadero para externos (README, 6.31).

Una persona que no vive en el conjunto pide desde la página pública una franja de una zona
común que el conjunto alquila a externos, o una celda de visitantes por días completos. La
administración aprueba o rechaza; aprobada, el externo paga dentro del plazo que fija el
conjunto con Wompi o con una transferencia a la llave Bre-B (que la administración verifica).
Si el valor es cero, aprobar la confirma. El externo consulta, paga o cancela con el enlace que
recibe en su correo; el enlace es la única credencial y solo se guarda su hash.
"""

import re
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, tzinfo
from enum import StrEnum
from uuid import UUID

from app.core.errores import DatosInvalidos
from app.domain.enums import TipoDocumentoAdquiriente, TipoVehiculo

# Solicitudes abiertas (sin pagar) que admite un mismo correo en un conjunto y el conjunto
# entero: frenan el abuso del formulario público, que no exige cuenta.
MAX_ABIERTAS_POR_CORREO = 3
MAX_ABIERTAS_POR_CONJUNTO = 50
LARGO_NOMBRE = (3, 120)
LARGO_MAX_CORREO = 254
LARGO_OBSERVACIONES = 1000
LARGO_MOTIVO = (5, 1000)
LARGO_REFERENCIA_TRANSFERENCIA = (4, 60)
PREFIJO_REFERENCIA = "externa-"
# Anticipación máxima para reservar una celda (las zonas usan la suya).
MAX_ANTICIPACION_DIAS_CELDA = 90
# Tipo de los correos al externo y de los avisos a la administración: llevan su nombre (y la
# placa), así que se purgan con la retención de datos de visitantes.
TIPO_CORREO = "RESERVA_EXTERNA"
TIPOS_CORREO_RESERVA_EXTERNA = frozenset({TIPO_CORREO})
# Documentos que acepta la reserva: los de un adquiriente de factura, salvo la tarjeta de
# identidad (un menor no contrata el alquiler).
DOCUMENTOS = frozenset(TipoDocumentoAdquiriente) - {TipoDocumentoAdquiriente.TI}
_CORREO = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_DOCUMENTO = re.compile(r"^[A-Za-z0-9-]{3,20}$")
_TELEFONO = re.compile(r"^\+?[0-9 ]{7,20}$")
_PLACA = re.compile(r"^[A-Z0-9]{3,8}$")


class RecursoExterno(StrEnum):
    ZONA = "ZONA"
    PARQUEADERO = "PARQUEADERO"


class EstadoReservaExterna(StrEnum):
    SOLICITADA = "SOLICITADA"
    APROBADA = "APROBADA"
    PAGO_EN_REVISION = "PAGO_EN_REVISION"
    CONFIRMADA = "CONFIRMADA"
    RECHAZADA = "RECHAZADA"
    VENCIDA = "VENCIDA"
    CANCELADA = "CANCELADA"


# Estados que ocupan la franja: ninguna otra reserva (de residentes o de externos) la toma.
ESTADOS_VIVOS = frozenset(
    {
        EstadoReservaExterna.SOLICITADA,
        EstadoReservaExterna.APROBADA,
        EstadoReservaExterna.PAGO_EN_REVISION,
        EstadoReservaExterna.CONFIRMADA,
    }
)
# Estados en que el externo aún no ha pagado: los que cuenta el tope de solicitudes abiertas.
ESTADOS_ABIERTOS = ESTADOS_VIVOS - {EstadoReservaExterna.CONFIRMADA}


class CanceladaPor(StrEnum):
    EXTERNO = "EXTERNO"
    ADMINISTRACION = "ADMINISTRACION"


class MetodoPagoExterno(StrEnum):
    WOMPI = "WOMPI"
    LLAVE_BRE_B = "LLAVE_BRE_B"


class EstadoPagoExterno(StrEnum):
    PENDIENTE = "PENDIENTE"
    EN_REVISION = "EN_REVISION"
    APROBADO = "APROBADO"
    RECHAZADO = "RECHAZADO"
    ANULADO = "ANULADO"


@dataclass(frozen=True, slots=True)
class Solicitante:
    nombre: str
    tipo_documento: TipoDocumentoAdquiriente
    documento: str
    correo: str
    telefono: str


@dataclass(frozen=True, slots=True)
class FranjaExterna:
    """Lo que se reserva: una franja de una zona o días completos de una celda."""

    recurso: RecursoExterno
    recurso_id: UUID
    fecha: date
    desde: datetime
    hasta: datetime
    hora_inicio: time | None = None
    hora_fin: time | None = None
    asistentes: int | None = None
    dias: int | None = None
    tipo_vehiculo: TipoVehiculo | None = None
    placa: str | None = None


@dataclass(frozen=True, slots=True)
class NuevaReservaExterna:
    conjunto_id: UUID
    franja: FranjaExterna
    solicitante: Solicitante
    observaciones: str | None
    valor: int
    token_hash: str


@dataclass(frozen=True, slots=True)
class ReservaExterna:
    id: UUID
    conjunto_id: UUID
    franja: FranjaExterna
    recurso_nombre: str
    # ``None`` cuando ya se borraron los datos personales (retención de datos de visitantes).
    solicitante: Solicitante | None
    observaciones: str | None
    valor: int
    estado: EstadoReservaExterna
    pagar_antes: datetime | None
    motivo: str | None
    resuelta_en: datetime | None
    pagada_en: datetime | None
    cancelada_por: CanceladaPor | None
    creada_en: datetime

    @property
    def viva(self) -> bool:
        return self.estado in ESTADOS_VIVOS

    def pagable(self, ahora: datetime) -> bool:
        """Aprobada, con valor, dentro del plazo y antes de que empiece la franja."""
        return (
            self.estado == EstadoReservaExterna.APROBADA
            and self.valor > 0
            and self.pagar_antes is not None
            and ahora < self.pagar_antes
            and ahora < self.franja.desde
        )

    def cancelable_por_externo(self, ahora: datetime) -> bool:
        """El externo cancela mientras no haya pagado ni reportado un pago."""
        return (
            self.estado in (EstadoReservaExterna.SOLICITADA, EstadoReservaExterna.APROBADA)
            and ahora < self.franja.desde
        )


@dataclass(frozen=True, slots=True)
class PagoReservaExterna:
    id: UUID
    conjunto_id: UUID
    reserva_id: UUID
    metodo: MetodoPagoExterno
    monto: int
    referencia: str
    wompi_transaccion_id: str | None
    referencia_transferencia: str | None
    estado: EstadoPagoExterno
    motivo_rechazo: str | None
    creado_en: datetime


def _texto(valor: str, rango: tuple[int, int], codigo: str, nombre: str) -> str:
    texto = " ".join(valor.split())
    if not rango[0] <= len(texto) <= rango[1]:
        raise DatosInvalidos(codigo, f"{nombre} lleva entre {rango[0]} y {rango[1]} caracteres")
    return texto


def validar_solicitante(datos: Solicitante) -> Solicitante:
    if datos.tipo_documento not in DOCUMENTOS:
        raise DatosInvalidos("DOCUMENTO_INVALIDO", "El tipo de documento no es válido")
    documento = datos.documento.strip().upper()
    if not _DOCUMENTO.match(documento):
        raise DatosInvalidos(
            "DOCUMENTO_INVALIDO", "El documento lleva entre 3 y 20 letras, números o guiones"
        )
    correo = datos.correo.strip().lower()
    if len(correo) > LARGO_MAX_CORREO or not _CORREO.match(correo):
        raise DatosInvalidos("CORREO_INVALIDO", "El correo no es válido")
    telefono = " ".join(datos.telefono.split())
    if not _TELEFONO.match(telefono):
        raise DatosInvalidos("TELEFONO_INVALIDO", "El teléfono lleva entre 7 y 20 dígitos")
    return Solicitante(
        nombre=_texto(datos.nombre, LARGO_NOMBRE, "NOMBRE_INVALIDO", "El nombre"),
        tipo_documento=datos.tipo_documento,
        documento=documento,
        correo=correo,
        telefono=telefono,
    )


def validar_observaciones(valor: str | None) -> str | None:
    limpio = (valor or "").strip()
    if len(limpio) > LARGO_OBSERVACIONES:
        raise DatosInvalidos(
            "TEXTO_MUY_LARGO", f"Las observaciones admiten máximo {LARGO_OBSERVACIONES} caracteres"
        )
    return limpio or None


def validar_motivo(motivo: str) -> str:
    return _texto(motivo, LARGO_MOTIVO, "MOTIVO_INVALIDO", "El motivo")


def validar_placa(placa: str) -> str:
    limpia = re.sub(r"[\s-]", "", placa).upper()
    if not _PLACA.match(limpia):
        raise DatosInvalidos("PLACA_INVALIDA", "La placa debe tener entre 3 y 8 letras o números")
    return limpia


def validar_referencia_transferencia(referencia: str) -> str:
    """Solo letras y números en mayúscula: «abc-123» y «ABC 123» son la misma transferencia."""
    return _texto(
        re.sub(r"[^0-9A-Za-z]", "", referencia).upper(),
        LARGO_REFERENCIA_TRANSFERENCIA,
        "REFERENCIA_INVALIDA",
        "La referencia de la transferencia",
    )


def instante(fecha: date, hora: time, zona: tzinfo) -> datetime:
    return datetime.combine(fecha, hora, tzinfo=zona)


def dias_completos(fecha: date, dias: int, zona: tzinfo) -> tuple[datetime, datetime]:
    """De la medianoche local del primer día a la medianoche local siguiente al último."""
    return (
        instante(fecha, time(0, 0), zona),
        instante(fecha + timedelta(days=dias), time(0, 0), zona),
    )


def limite_pago(ahora: datetime, horas: int, desde: datetime) -> datetime:
    """Plazo para pagar una reserva aprobada: las horas del conjunto, sin pasar del inicio."""
    return min(ahora + timedelta(hours=horas), desde)
