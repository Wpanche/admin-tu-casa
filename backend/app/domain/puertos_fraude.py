"""Puertos de la revisión de fraude: persistencia y el modelo de IA que lee los soportes."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import Protocol
from uuid import UUID

from app.domain.enums import EstadoRevisionIA, EstadoSenal
from app.domain.fraude import (
    ConsumoLlamada,
    ConsumoMensual,
    DatosRevision,
    EntradaBitacora,
    HabilitacionIA,
    NuevaEntradaBitacora,
    NuevaHabilitacion,
    PeriodoRevisado,
    ResultadoRevision,
    RevisionIA,
    SenalDetectada,
    SenalRiesgo,
)


@dataclass(frozen=True, slots=True)
class ResumenSenales:
    """Para el informe de transparencia: solo cifras, sin detalle de las descartadas."""

    revisadas: int
    convertidas: int


@dataclass(frozen=True, slots=True)
class EgresosLeidos:
    """Egresos cuyos soportes ya leyó la IA: en intentos anteriores de la misma revisión
    (``propios``) y en otras revisiones del calendario del mismo periodo (``del_periodo``)."""

    propios: frozenset[UUID]
    del_periodo: frozenset[UUID]


class RepositorioFraude(Protocol):
    # -- habilitación ------------------------------------------------------------------
    async def habilitacion(self, conjunto_id: UUID) -> HabilitacionIA | None: ...

    async def habilitaciones(self) -> Sequence[HabilitacionIA]: ...

    async def habilitar(self, nueva: NuevaHabilitacion) -> HabilitacionIA:
        """Crea o actualiza la habilitación y la deja activa."""
        ...

    async def deshabilitar(
        self, conjunto_id: UUID, por_id: UUID, motivo: str, ahora: datetime
    ) -> HabilitacionIA: ...

    async def registrar_bitacora(self, nueva: NuevaEntradaBitacora) -> bool:
        """Agrega una entrada (solo inserción). False si la pausa de ese mes ya estaba."""
        ...

    async def bitacora(self, conjunto_id: UUID, limite: int) -> Sequence[EntradaBitacora]: ...

    async def consumo(self, desde: date, hasta: date, zona: str) -> Sequence[ConsumoMensual]:
        """Costo de la IA por conjunto y mes (en la zona horaria dada) entre dos fechas."""
        ...

    # -- revisiones --------------------------------------------------------------------
    async def encolar(
        self,
        conjunto_id: UUID,
        desde: date,
        hasta: date,
        ahora: datetime,
        solicitada_por_id: UUID | None,
        *,
        reintento: bool = False,
    ) -> RevisionIA | None:
        """None si ya hay una revisión pendiente en el conjunto o si el periodo del calendario ya
        tiene una revisión vigente. Sin ``reintento``, el calendario solo encola un periodo que no
        tenga ninguna revisión (salvo canceladas)."""
        ...

    async def periodos_por_reintentar(self, conjunto_id: UUID) -> Sequence[PeriodoRevisado]:
        """Periodos del calendario cuya última revisión quedó FALLIDA o detenida por el tope."""
        ...

    async def tomar(
        self, ahora: datetime, abandonada_antes: datetime, max_intentos: int
    ) -> RevisionIA | None:
        """Toma la revisión pendiente más antigua (o una en proceso sin latido desde
        ``abandonada_antes`` y con menos de ``max_intentos``) y la deja EN_PROCESO con un intento
        más, sin bloquear a otros workers."""
        ...

    async def agotadas(self, abandonada_antes: datetime, max_intentos: int) -> Sequence[RevisionIA]:
        """Revisiones abandonadas que ya usaron todos sus intentos (bloqueadas para cerrarlas)."""
        ...

    async def latir(self, revision_id: UUID, intento: int, ahora: datetime) -> bool:
        """Renueva el latido. False si la revisión ya no está EN_PROCESO en ese intento."""
        ...

    async def registrar_consumo(
        self, revision_id: UUID, intento: int, consumo: ConsumoLlamada, ahora: datetime
    ) -> None:
        """Suma el gasto, el egreso leído y las señales de una llamada a la IA."""
        ...

    async def senales_ia_pendientes(self, revision_id: UUID) -> Sequence[SenalDetectada]:
        """Señales de la IA guardadas llamada por llamada que aún no son señales de riesgo."""
        ...

    async def egresos_leidos(self, revision: RevisionIA) -> EgresosLeidos: ...

    async def cancelar_pendientes(self, conjunto_id: UUID, motivo: str, ahora: datetime) -> int:
        """Deja CANCELADA las revisiones EN_COLA y EN_PROCESO del conjunto."""
        ...

    async def terminar(
        self,
        revision_id: UUID,
        intento: int,
        estado: EstadoRevisionIA,
        resultado: ResultadoRevision,
        ahora: datetime,
    ) -> RevisionIA | None:
        """Guarda el resultado y las señales si la revisión sigue EN_PROCESO en ese intento;
        None si otro worker ya la cerró, la retomó o se canceló."""
        ...

    async def revision(self, revision_id: UUID) -> RevisionIA | None: ...

    async def revisiones(self, conjunto_id: UUID, limite: int) -> Sequence[RevisionIA]: ...

    async def costo_entre(self, conjunto_id: UUID, desde: datetime, hasta: datetime) -> Decimal:
        """Costo de las revisiones iniciadas en el rango (para el límite mensual)."""
        ...

    async def datos(
        self,
        conjunto_id: UUID,
        desde: date,
        hasta: date,
        historial_desde: date,
        consignaciones_hasta: date,
        pagos_desde: date,
    ) -> DatosRevision:
        """Foto de lo que se revisa. ``consignaciones_hasta`` limita los créditos del extracto
        sin conciliar con los que se compara el efectivo recibido; ``pagos_desde`` es desde
        cuándo se cargan los pagos de cuota."""
        ...

    # -- señales -----------------------------------------------------------------------
    async def senales(
        self,
        conjunto_id: UUID,
        estado: EstadoSenal | None,
        limite: int,
        excluir_involucrado: UUID | None = None,
    ) -> Sequence[SenalRiesgo]:
        """Sin las señales en las que ``excluir_involucrado`` está involucrado."""
        ...

    async def senal(
        self, conjunto_id: UUID, senal_id: UUID, *, bloquear: bool = False
    ) -> SenalRiesgo | None: ...

    async def revisar(
        self,
        senal_id: UUID,
        estado: EstadoSenal,
        usuario_id: UUID,
        ahora: datetime,
        motivo_descarte: str | None = None,
        hallazgo_id: UUID | None = None,
    ) -> None: ...

    async def resumen(self, conjunto_id: UUID, desde: date, hasta: date) -> ResumenSenales: ...


@dataclass(frozen=True, slots=True)
class DocumentoIA:
    nombre: str
    tipo_contenido: str
    contenido: bytes


@dataclass(frozen=True, slots=True)
class RespuestaIA:
    """``texto`` es None si el modelo rechazó la solicitud o no terminó la respuesta."""

    texto: str | None
    tokens_entrada: int
    tokens_salida: int
    motivo_fin: str | None


class AnalizadorIA(Protocol):
    """Modelo de IA que lee los soportes y responde con salida estructurada."""

    @property
    def modelo(self) -> str: ...

    @property
    def precio_entrada_usd_millon(self) -> Decimal: ...

    @property
    def precio_salida_usd_millon(self) -> Decimal: ...

    async def analizar(
        self,
        instrucciones: str,
        contexto: str,
        documentos: Sequence[DocumentoIA],
        esquema: Mapping[str, object],
    ) -> RespuestaIA:
        """Lanza ``ErrorIA`` si la llamada falla después de los reintentos."""
        ...


class LectorArchivos(Protocol):
    """Lo único que la revisión necesita del almacén: leer los soportes."""

    async def leer(self, llave: str) -> bytes: ...


class ErrorIA(Exception):
    """El modelo no respondió después de los reintentos."""
