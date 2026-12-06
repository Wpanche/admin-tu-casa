"""Derechos de los titulares de datos personales (Ley 1581 de 2012): «Mis datos».

- **Acceso:** el titular pide una copia de sus datos; un trabajo arma un ZIP con un JSON por
  módulo, lo sube al almacén privado y se entrega por URL firmada hasta que vence.
- **Consulta y reclamos:** solicitudes con radicado, tipo, plazo legal en días hábiles
  (prorrogable una vez) y respuesta escrita al titular. Las atiende la administración del
  conjunto o, si son de la plataforma, el SUPER_ADMIN.
- **Supresión y revocación:** al aprobarse se anonimiza lo que no es obligatorio conservar y se
  cierra el acceso; lo obligatorio queda bloqueado con el titular marcado como suprimido.
"""

from dataclasses import dataclass
from datetime import date, datetime
from enum import StrEnum
from uuid import UUID

# Nombre visible de un titular suprimido (reemplaza su nombre donde no hay deber de conservarlo)
# y marca de los textos suyos que se borraron.
NOMBRE_SUPRIMIDO = "Titular suprimido"
TEXTO_SUPRIMIDO = "[Suprimido por solicitud del titular]"
# Dominio reservado (RFC 2606): un correo anonimizado nunca se entrega a nadie.
DOMINIO_SUPRIMIDO = "suprimido.invalid"


class TipoSolicitudTitular(StrEnum):
    CONSULTA = "CONSULTA"
    RECTIFICACION = "RECTIFICACION"
    SUPRESION = "SUPRESION"
    REVOCACION = "REVOCACION"

    @property
    def es_reclamo(self) -> bool:
        """Rectificación, supresión y revocación son reclamos (Art. 15); la consulta, Art. 14."""
        return self != TipoSolicitudTitular.CONSULTA

    @property
    def suprime(self) -> bool:
        """La revocación de la autorización equivale a pedir la supresión."""
        return self in {TipoSolicitudTitular.SUPRESION, TipoSolicitudTitular.REVOCACION}


class EstadoSolicitudTitular(StrEnum):
    RADICADA = "RADICADA"
    EN_TRAMITE = "EN_TRAMITE"
    RESUELTA = "RESUELTA"
    RECHAZADA = "RECHAZADA"


ESTADOS_ABIERTOS = frozenset({EstadoSolicitudTitular.RADICADA, EstadoSolicitudTitular.EN_TRAMITE})


class EstadoExportacion(StrEnum):
    PENDIENTE = "PENDIENTE"
    LISTA = "LISTA"
    FALLIDA = "FALLIDA"
    EXPIRADA = "EXPIRADA"


@dataclass(frozen=True, slots=True)
class ConfiguracionDerechos:
    """Plazos de la Ley 1581 y retención de las copias (tabla de configuración de la plataforma,
    con los valores legales por defecto desde la migración)."""

    dias_habiles_consulta: int
    dias_habiles_reclamo: int
    dias_habiles_prorroga_consulta: int
    dias_habiles_prorroga_reclamo: int
    dias_habiles_aviso_vencimiento: int
    dias_retencion_exportacion: int
    minutos_enlace_exportacion: int

    def plazo(self, tipo: TipoSolicitudTitular) -> int:
        return self.dias_habiles_reclamo if tipo.es_reclamo else self.dias_habiles_consulta

    def prorroga(self, tipo: TipoSolicitudTitular) -> int:
        if tipo.es_reclamo:
            return self.dias_habiles_prorroga_reclamo
        return self.dias_habiles_prorroga_consulta


@dataclass(frozen=True, slots=True)
class SolicitudTitular:
    id: UUID
    # ``None``: solicitud de la plataforma (la atiende el SUPER_ADMIN).
    conjunto_id: UUID | None
    conjunto_nombre: str | None
    titular_id: UUID
    titular_nombre: str
    titular_email: str
    anio: int
    numero: int
    tipo: TipoSolicitudTitular
    descripcion: str
    estado: EstadoSolicitudTitular
    radicada_en: datetime
    vence_el: date
    prorrogada_en: datetime | None
    motivo_prorroga: str | None
    respuesta: str | None
    respondida_por_nombre: str | None
    resuelta_en: datetime | None
    # Lo que se conservó al aplicar una supresión (y por qué), en el orden en que se informó.
    conservado: tuple[str, ...]
    supresion_aplicada_en: datetime | None

    @property
    def radicado(self) -> str:
        prefijo = "HD" if self.conjunto_id is not None else "HDP"
        return f"{prefijo}-{self.anio}-{self.numero:04d}"

    @property
    def abierta(self) -> bool:
        return self.estado in ESTADOS_ABIERTOS


@dataclass(frozen=True, slots=True)
class NuevaSolicitudTitular:
    conjunto_id: UUID | None
    titular_id: UUID
    anio: int
    tipo: TipoSolicitudTitular
    descripcion: str
    radicada_en: datetime
    vence_el: date


@dataclass(frozen=True, slots=True)
class SolicitudPorVencer:
    """Solicitud abierta que la tarea de alertas revisa."""

    id: UUID
    conjunto_id: UUID | None
    radicado: str
    vence_el: date
    avisada_por_vencer: bool
    avisada_vencida: bool


@dataclass(frozen=True, slots=True)
class Exportacion:
    id: UUID
    usuario_id: UUID
    estado: EstadoExportacion
    solicitada_en: datetime
    lista_en: datetime | None
    expira_en: datetime | None
    llave: str | None
    tamano_bytes: int | None
    intentos: int
    ultimo_error: str | None


@dataclass(frozen=True, slots=True)
class ConjuntoDelTitular:
    """Conjunto en el que el titular tiene o tuvo una membresía."""

    conjunto_id: UUID
    nombre: str
    vigente: bool


@dataclass(frozen=True, slots=True)
class AlcanceSupresion:
    """Lo que obliga a conservar datos del titular y lo que arrastra la supresión."""

    # Deberes legales que impiden borrar del todo (saldo, procesos abiertos, propiedad).
    obligaciones: tuple[str, ...]
    # Familiares que salen con el titular del hogar (su membresía depende de la suya).
    familiares: tuple[str, ...]
    # Roles que no son de residente (administración, portería, consejo...): se retiran antes
    # por el flujo de configuración, que exige la aprobación del consejo.
    roles_vigentes: tuple[str, ...]
