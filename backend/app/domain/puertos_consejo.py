"""Puerto del repositorio de los cambios del consejo de administración."""

from collections.abc import Sequence
from datetime import date, datetime
from typing import Protocol
from uuid import UUID

from app.domain.consejo import (
    CambioConsejo,
    EstadoCambioConsejo,
    NuevoCambioConsejo,
    VotoCambioConsejo,
)


class RepositorioCambiosConsejo(Protocol):
    async def crear(self, nuevo: NuevoCambioConsejo) -> CambioConsejo: ...

    async def por_id(self, cambio_id: UUID, *, bloquear: bool = False) -> CambioConsejo | None:
        """Sin filtrar por conjunto: la plataforma resuelve cambios de cualquiera."""
        ...

    async def pendiente(self, conjunto_id: UUID) -> CambioConsejo | None: ...

    async def de_conjunto(self, conjunto_id: UUID, limite: int) -> Sequence[CambioConsejo]:
        """Los más recientes primero."""
        ...

    async def ultimo_aprobado(self, conjunto_id: UUID) -> CambioConsejo | None: ...

    async def pendientes(self) -> Sequence[CambioConsejo]:
        """Todos los pendientes de la plataforma, los más antiguos primero."""
        ...

    async def votar(
        self,
        cambio_id: UUID,
        usuario_id: UUID,
        voto: VotoCambioConsejo,
        comentario: str | None,
        ahora: datetime,
    ) -> None: ...

    async def resolver(
        self,
        cambio_id: UUID,
        estado: EstadoCambioConsejo,
        resuelto_por_id: UUID | None,
        ahora: datetime,
        motivo_rechazo: str | None = None,
    ) -> None: ...

    async def periodos_vencidos(self, hoy: date) -> Sequence[CambioConsejo]:
        """El último aprobado de cada conjunto, con el periodo vencido, sin cambio pendiente y
        sin aviso de vencimiento."""
        ...

    async def marcar_vencimiento_avisado(self, cambio_id: UUID, ahora: datetime) -> None: ...
