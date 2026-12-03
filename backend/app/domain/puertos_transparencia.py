"""Puertos de la Fase 7 (egresos, auditoría, alertas, contabilidad e informes).

Se separan de ``puertos.py`` para que cada módulo dependa solo de lo que usa.
"""

from collections.abc import Sequence
from datetime import date, datetime
from typing import Protocol
from uuid import UUID

from app.domain.enums import DecisionVoto, EstadoEgreso, TipoAlertaControl
from app.domain.transparencia import (
    AlertaControl,
    CategoriaEgreso,
    ConfiguracionEgresos,
    DatosCategoriaEgreso,
    Egreso,
    EnvioEgreso,
    NuevaAlerta,
    NuevoEgreso,
    PagoEgreso,
    VotoEgreso,
)


class RepositorioEgresos(Protocol):
    async def configuracion(self, conjunto_id: UUID) -> ConfiguracionEgresos: ...

    async def guardar_configuracion(self, configuracion: ConfiguracionEgresos) -> None: ...

    async def categorias(self, conjunto_id: UUID) -> Sequence[CategoriaEgreso]: ...

    async def crear_categoria(
        self, conjunto_id: UUID, datos: DatosCategoriaEgreso
    ) -> CategoriaEgreso: ...

    async def actualizar_categoria(
        self, conjunto_id: UUID, categoria_id: UUID, datos: DatosCategoriaEgreso
    ) -> None: ...

    async def crear(self, nuevo: NuevoEgreso) -> Egreso: ...

    async def por_id(
        self, conjunto_id: UUID, egreso_id: UUID, *, bloquear: bool = False
    ) -> Egreso | None: ...

    async def listar(
        self,
        conjunto_id: UUID,
        *,
        estados: frozenset[EstadoEgreso] | None = None,
        desde: date | None = None,
        hasta: date | None = None,
    ) -> Sequence[Egreso]: ...

    async def acumulado_proveedor(
        self, conjunto_id: UUID, proveedor_id: UUID, desde: date, hasta: date, excluir: UUID
    ) -> int:
        """Suma de los egresos enviados (no rechazados ni anulados) al proveedor en el rango."""
        ...

    async def enviar(self, conjunto_id: UUID, egreso_id: UUID, envio: EnvioEgreso) -> None: ...

    async def resolver(
        self, conjunto_id: UUID, egreso_id: UUID, estado: EstadoEgreso, cuando: datetime
    ) -> None: ...

    async def pagar(
        self, conjunto_id: UUID, egreso_id: UUID, estado: EstadoEgreso, pago: PagoEgreso
    ) -> None: ...

    async def ligar_movimiento(
        self, conjunto_id: UUID, egreso_id: UUID, movimiento_id: UUID
    ) -> None: ...

    async def anular(
        self, conjunto_id: UUID, egreso_id: UUID, motivo: str, usuario_id: UUID, cuando: datetime
    ) -> None: ...

    async def votar(
        self,
        conjunto_id: UUID,
        egreso_id: UUID,
        consejero_id: UUID,
        decision: DecisionVoto,
        comentario: str | None,
        cuando: datetime,
    ) -> bool:
        """Registra el voto; devuelve False si el consejero ya había votado."""
        ...

    async def votos(self, egreso_id: UUID) -> Sequence[VotoEgreso]: ...

    async def en_votacion(self) -> Sequence[Egreso]:
        """Egresos de todos los conjuntos que esperan aprobación o ratificación."""
        ...

    async def marcar_recordado(self, egreso_id: UUID, cuando: datetime) -> None: ...

    async def con_movimiento(self, conjunto_id: UUID, movimiento_id: UUID) -> Egreso | None:
        """Egreso vigente (no anulado) ligado a ese débito del extracto."""
        ...

    async def con_soporte(self, conjunto_id: UUID, hash_sha256: str) -> Sequence[Egreso]:
        """Egresos vigentes (no anulados) cuyo soporte tiene ese contenido."""
        ...


class RepositorioAlertas(Protocol):
    async def registrar(self, nueva: NuevaAlerta) -> AlertaControl | None:
        """Crea la alerta; devuelve None si ya existía una del mismo tipo para la entidad."""
        ...

    async def listar(
        self,
        conjunto_id: UUID,
        *,
        tipo: TipoAlertaControl | None = None,
        desde: date | None = None,
        hasta: date | None = None,
    ) -> Sequence[AlertaControl]: ...
