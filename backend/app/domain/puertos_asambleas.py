"""Puertos de las asambleas de copropietarios (Fase 15)."""

from collections.abc import Sequence
from datetime import datetime
from decimal import Decimal
from typing import Protocol
from uuid import UUID

from app.domain.asambleas import (
    Asamblea,
    Asistencia,
    NuevaAsamblea,
    NuevaAsistencia,
    NuevaVotacion,
    NuevoPoder,
    NuevoVoto,
    Poder,
    UnidadAsamblea,
    Votacion,
    Voto,
)
from app.domain.enums import EstadoAsamblea


class RepositorioAsambleas(Protocol):
    # -- asambleas ------------------------------------------------------------------------

    async def crear(self, nueva: NuevaAsamblea) -> Asamblea: ...

    async def por_id(
        self, conjunto_id: UUID, asamblea_id: UUID, *, bloquear: bool = False
    ) -> Asamblea | None:
        """Con ``bloquear`` la fila queda tomada hasta el fin de la transacción: así se
        ordenan los cambios de estado, la asistencia y los votos de una misma asamblea."""
        ...

    async def listar(self, conjunto_id: UUID) -> Sequence[Asamblea]: ...

    async def segunda_de(self, conjunto_id: UUID, asamblea_id: UUID) -> Asamblea | None:
        """La segunda convocatoria vigente (no cancelada) de una asamblea sin quórum."""
        ...

    async def iniciar(self, asamblea_id: UUID, cuando: datetime) -> None: ...

    async def terminar(
        self,
        asamblea_id: UUID,
        estado: EstadoAsamblea,
        cuando: datetime,
        motivo: str | None = None,
    ) -> None: ...

    async def adjuntar_acta(self, asamblea_id: UUID, archivo_id: UUID) -> None: ...

    async def por_recordar(self, desde: datetime, hasta: datetime) -> Sequence[Asamblea]:
        """Convocadas que empiezan en el intervalo y no se han recordado."""
        ...

    async def marcar_recordada(self, asamblea_id: UUID, cuando: datetime) -> None: ...

    async def unidades(self, conjunto_id: UUID) -> Sequence[UnidadAsamblea]:
        """Unidades privadas activas: son el total de la copropiedad."""
        ...

    # -- poderes --------------------------------------------------------------------------

    async def crear_poder(self, nuevo: NuevoPoder) -> Poder: ...

    async def poderes(self, asamblea_id: UUID, *, vigentes: bool = True) -> Sequence[Poder]: ...

    async def poder_vigente(self, asamblea_id: UUID, unidad_id: UUID) -> Poder | None: ...

    async def poder_por_id(self, asamblea_id: UUID, poder_id: UUID) -> Poder | None: ...

    async def revocar_poder(self, poder_id: UUID, cuando: datetime) -> None: ...

    async def contar_poderes_de(
        self, asamblea_id: UUID, usuario_id: UUID | None, documento: str
    ) -> int:
        """Poderes vigentes que recibe una misma persona (por cuenta o por documento)."""
        ...

    # -- asistencia -----------------------------------------------------------------------

    async def registrar_asistencia(self, nueva: NuevaAsistencia) -> Asistencia: ...

    async def asistencias(self, asamblea_id: UUID) -> Sequence[Asistencia]:
        """Toda la historia de llegadas y retiros, en orden de llegada."""
        ...

    async def presentes(self, asamblea_id: UUID) -> Sequence[Asistencia]: ...

    async def retirar(self, asistencia_id: UUID, cuando: datetime) -> None: ...

    async def retirar_todas(self, asamblea_id: UUID, cuando: datetime) -> None: ...

    # -- votaciones -----------------------------------------------------------------------

    async def crear_votacion(self, nueva: NuevaVotacion) -> Votacion: ...

    async def votaciones(self, asamblea_id: UUID) -> Sequence[Votacion]: ...

    async def votacion(self, asamblea_id: UUID, votacion_id: UUID) -> Votacion | None: ...

    async def abrir_votacion(
        self, votacion_id: UUID, cuando: datetime, presentes: int, peso: Decimal
    ) -> None: ...

    async def cerrar_votacion(
        self, votacion_id: UUID, cuando: datetime, presentes: int, peso: Decimal
    ) -> None: ...

    async def votar(self, nuevo: NuevoVoto) -> None: ...

    async def votos(self, asamblea_id: UUID) -> Sequence[Voto]: ...

    async def unidades_que_votaron(self, votacion_id: UUID) -> frozenset[UUID]: ...
