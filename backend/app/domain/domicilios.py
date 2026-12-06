"""Integración abierta de domicilios (Fase 18).

tuCasa no recibe pedidos ni pagos: aporta la entrada del domiciliario por portería. Una app de
domicilios se integra con el contrato estándar; solo conoce un identificador de entrega opaco
y nunca la unidad, el nombre ni el teléfono del residente.
"""

import hashlib
from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import UUID

from app.domain.enums import (
    DireccionEvento,
    EstadoAppDomicilios,
    EstadoDomicilio,
    EstadoEventoDomicilios,
    OrigenDomicilio,
    TipoEventoDomicilios,
)

# El código de vinculación vence a los 10 minutos (README, 6.27).
MINUTOS_CODIGO = 10
# Franja máxima de un domicilio manual y anticipación máxima de una llegada estimada.
HORAS_MAXIMAS_ESPERA = 12
# Un domicilio que entró y no tiene salida registrada deja la lista de portería a las 24 horas:
# se cierra como SALIDA sin aviso a la app (la salida real no se conoce).
HORAS_MAXIMAS_ADENTRO = 24
# Días que se conservan los eventos cerrados con las apps (y las marcas de pedidos cancelados)
# antes de purgarlos. Solo llevan el identificador opaco y la referencia del pedido.
DIAS_RETENCION_EVENTOS = 90


@dataclass(frozen=True, slots=True)
class AppDomicilios:
    id: UUID
    nombre: str
    url_eventos: str
    secreto_ref: str
    secreto_pista: str
    estado: EstadoAppDomicilios
    creado_en: datetime


@dataclass(frozen=True, slots=True)
class NuevaApp:
    nombre: str
    url_eventos: str
    secreto_ref: str
    secreto_pista: str
    creado_por_id: UUID
    creado_en: datetime


@dataclass(frozen=True, slots=True)
class AppEnConjunto:
    id: UUID
    nombre: str
    aceptada: bool


@dataclass(frozen=True, slots=True)
class ConfiguracionDomicilios:
    conjunto_id: UUID
    margen_minutos: int
    apps_aceptadas: tuple[UUID, ...]


@dataclass(frozen=True, slots=True)
class Vinculacion:
    id: UUID
    usuario_id: UUID
    conjunto_id: UUID
    unidad_id: UUID
    unidad_etiqueta: str
    app_id: UUID
    app_nombre: str
    identificador_entrega: str | None
    codigo_vence_en: datetime | None
    consentimiento_en: datetime
    vinculada_en: datetime | None
    revocada_en: datetime | None


@dataclass(frozen=True, slots=True)
class NuevaVinculacion:
    usuario_id: UUID
    conjunto_id: UUID
    unidad_id: UUID
    app_id: UUID
    codigo_hash: str
    codigo_vence_en: datetime
    consentimiento_en: datetime


@dataclass(frozen=True, slots=True)
class DomicilioEsperado:
    id: UUID
    conjunto_id: UUID
    unidad_id: UUID
    unidad_etiqueta: str
    origen: OrigenDomicilio
    app_id: UUID | None
    # Nombre de la app integrada o la que escribió el residente.
    aplicacion: str | None
    vinculacion_id: UUID | None
    referencia_pedido: str | None
    comercio: str | None
    domiciliario_nombre: str | None
    domiciliario_documento: str | None
    placa: str | None
    llegada_estimada: datetime | None
    desde: datetime
    vence_en: datetime
    estado: EstadoDomicilio
    registro_acceso_id: UUID | None
    creado_en: datetime


@dataclass(frozen=True, slots=True)
class NuevoDomicilio:
    conjunto_id: UUID
    unidad_id: UUID
    origen: OrigenDomicilio
    app_id: UUID | None
    vinculacion_id: UUID | None
    referencia_pedido: str | None
    aplicacion: str | None
    comercio: str | None
    domiciliario_nombre: str | None
    domiciliario_documento: str | None
    placa: str | None
    llegada_estimada: datetime | None
    desde: datetime
    vence_en: datetime
    creado_por_id: UUID | None
    creado_en: datetime


@dataclass(frozen=True, slots=True)
class Domiciliario:
    nombre: str
    documento: str


@dataclass(frozen=True, slots=True)
class PedidoEnCamino:
    identificador_entrega: str
    referencia_pedido: str
    comercio: str | None
    domiciliario: Domiciliario
    placa: str | None
    llegada_estimada: datetime


@dataclass(frozen=True, slots=True)
class ActualizacionPedido:
    """Datos que una app puede corregir reenviando ``pedido.en_camino`` mientras el domicilio
    sigue esperado."""

    comercio: str | None
    domiciliario_nombre: str
    domiciliario_documento: str
    placa: str | None
    llegada_estimada: datetime
    vence_en: datetime


@dataclass(frozen=True, slots=True)
class PedidoCancelado:
    identificador_entrega: str
    referencia_pedido: str


@dataclass(frozen=True, slots=True)
class EventoEntrante:
    evento_id: str
    tipo: TipoEventoDomicilios
    pedido: PedidoEnCamino | PedidoCancelado

    def registro(self) -> dict[str, object]:
        """Lo que se guarda del evento: sin datos personales del domiciliario."""
        return {
            "identificadorEntrega": self.pedido.identificador_entrega,
            "referenciaPedido": self.pedido.referencia_pedido,
        }


@dataclass(frozen=True, slots=True)
class EventoSaliente:
    """Aviso de entrada o salida a la app. No lleva nada de la unidad ni del residente."""

    evento_id: str
    tipo: TipoEventoDomicilios
    ocurrido_en: datetime
    identificador_entrega: str
    referencia_pedido: str

    def cuerpo(self) -> dict[str, object]:
        return {
            "eventoId": self.evento_id,
            "tipo": self.tipo.value,
            "ocurridoEn": self.ocurrido_en.isoformat(),
            "datos": {
                "identificadorEntrega": self.identificador_entrega,
                "referenciaPedido": self.referencia_pedido,
            },
        }


@dataclass(frozen=True, slots=True)
class EventoDomicilios:
    id: UUID
    app_id: UUID
    app_nombre: str
    direccion: DireccionEvento
    evento_id: str
    tipo: str
    estado: EstadoEventoDomicilios
    intentos: int
    error: str | None
    creado_en: datetime
    actualizado_en: datetime


@dataclass(frozen=True, slots=True)
class EnvioPendiente:
    """Evento saliente tomado por el worker para enviarlo."""

    id: UUID
    app_id: UUID
    url_eventos: str
    secreto_ref: str
    cuerpo: dict[str, object]
    intentos: int


@dataclass(frozen=True, slots=True)
class ResultadoEnvio:
    exitoso: bool
    error: str | None = None


def hash_codigo(codigo: str) -> str:
    """Solo se guarda el hash del código de vinculación."""
    return hashlib.sha256(codigo.strip().upper().encode()).hexdigest()


def vencimiento_integrado(llegada_estimada: datetime, ahora: datetime, margen: int) -> datetime:
    """Vigente hasta la hora estimada más el margen del conjunto (nunca antes de ahora)."""
    return max(llegada_estimada, ahora) + timedelta(minutes=margen)


def proximo_intento(intentos: int, ahora: datetime, max_minutos: int) -> datetime:
    """Espera exponencial entre reintentos: 1, 2, 4… minutos, hasta ``max_minutos``."""
    return ahora + timedelta(minutes=min(2 ** max(intentos - 1, 0), max_minutos))
