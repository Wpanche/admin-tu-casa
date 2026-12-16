"""Puertos de las asambleas de copropietarios (Fase 15)."""

from collections.abc import Sequence
from datetime import datetime, timedelta
from typing import Protocol
from uuid import UUID

from app.domain.asambleas import (
    Asamblea,
    AsambleaPorDepurar,
    Asistencia,
    NuevaAsamblea,
    NuevaAsistencia,
    NuevaPostulacion,
    NuevaVotacion,
    NuevoPoder,
    NuevoVoto,
    Poder,
    Postulacion,
    Quorum,
    ReglamentoAsambleas,
    UnidadAsamblea,
    Votacion,
    Voto,
)
from app.domain.enums import EstadoAsamblea, RetiroAsistencia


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

    async def adjuntar_acta(self, asamblea_id: UUID, archivo_id: UUID, ahora: datetime) -> bool:
        """Adjunta el acta (con la fecha desde la que corre el plazo de impugnación) solo si
        la asamblea no tiene una; ``False`` si ya la tenía."""
        ...

    async def por_recordar(
        self, desde: datetime, hasta: datetime, antelacion_minima: timedelta
    ) -> Sequence[Asamblea]:
        """Convocadas que empiezan en el intervalo, no se han recordado y se convocaron con al
        menos ``antelacion_minima``. Quedan tomadas (las que otra transacción ya tomó se
        saltan) hasta el fin de la transacción."""
        ...

    async def marcar_recordada(self, asamblea_id: UUID, cuando: datetime) -> bool:
        """Marca el recordatorio solo si no estaba marcado; ``False`` si otro ya lo hizo."""
        ...

    async def unidades(self, conjunto_id: UUID) -> Sequence[UnidadAsamblea]:
        """Unidades privadas activas: son el total de la copropiedad."""
        ...

    # -- reglamento -----------------------------------------------------------------------

    async def reglamento(self, conjunto_id: UUID) -> ReglamentoAsambleas: ...

    async def guardar_reglamento(self, reglamento: ReglamentoAsambleas) -> None: ...

    # -- retención de los poderes escaneados ----------------------------------------------

    async def por_depurar(self, ahora: datetime) -> Sequence[AsambleaPorDepurar]:
        """Asambleas terminadas cuya fecha más los años de retención que guardaron al
        convocarse ya pasó y cuyos poderes no se han depurado."""
        ...

    async def depurar_poderes(
        self, conjunto_id: UUID, asamblea_id: UUID, ahora: datetime
    ) -> Sequence[UUID] | None:
        """Borra el documento del apoderado y la referencia a la copia escaneada de cada
        poder, y marca la asamblea. (La asistencia en el salón de un apoderado no guarda su
        documento: está solo en el poder.)

        Devuelve los archivos escaneados que quedaron sin referencia (para borrarlos), o
        ``None`` si otra transacción ya la depuró o la tiene tomada."""
        ...

    # -- poderes --------------------------------------------------------------------------

    async def crear_poder(self, nuevo: NuevoPoder) -> Poder: ...

    async def poderes(self, asamblea_id: UUID, *, vigentes: bool = True) -> Sequence[Poder]: ...

    async def poder_vigente(self, asamblea_id: UUID, unidad_id: UUID) -> Poder | None: ...

    async def poder_por_id(self, asamblea_id: UUID, poder_id: UUID) -> Poder | None: ...

    async def revocar_poder(self, poder_id: UUID, cuando: datetime) -> None: ...

    async def revocar_poderes_de_saliente(
        self,
        conjunto_id: UUID,
        unidad_id: UUID,
        usuario_id: UUID,
        *,
        como_apoderado_en_todo_el_conjunto: bool,
        cuando: datetime,
    ) -> Sequence[tuple[UUID, UUID]]:
        """Revoca los poderes vigentes de asambleas aún no instaladas que la persona otorgó o
        recibió para la unidad (y, si sale del conjunto, los que recibió de cualquier unidad).
        Devuelve ``(poder_id, asamblea_id)`` de los revocados."""
        ...

    async def conjuntos_con_poder_de(self, usuario_id: UUID) -> frozenset[UUID]:
        """Conjuntos en los que la persona es apoderada en un poder vigente (sin revocar) de
        alguna asamblea."""
        ...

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

    async def retirar(
        self,
        asistencia_id: UUID,
        cuando: datetime,
        retirada_por: RetiroAsistencia,
        motivo: str | None = None,
    ) -> None: ...

    async def retirar_todas(self, asamblea_id: UUID, cuando: datetime) -> None:
        """Cierra las asistencias abiertas al terminar la asamblea (retiro por cierre)."""
        ...

    # -- votaciones -----------------------------------------------------------------------

    async def crear_votacion(self, nueva: NuevaVotacion) -> Votacion: ...

    async def votaciones(self, asamblea_id: UUID) -> Sequence[Votacion]: ...

    async def votacion(self, asamblea_id: UUID, votacion_id: UUID) -> Votacion | None: ...

    async def abrir_votacion(self, votacion_id: UUID, cuando: datetime, quorum: Quorum) -> None:
        """Guarda lo representado y el total de la copropiedad al abrir."""
        ...

    async def cerrar_votacion(
        self, votacion_id: UUID, cuando: datetime, quorum: Quorum, sin_quorum: bool
    ) -> None:
        """Guarda lo representado y el total al cerrar, y si había quórum para decidir."""
        ...

    async def votar(self, nuevo: NuevoVoto) -> None: ...

    async def votos(self, asamblea_id: UUID) -> Sequence[Voto]: ...

    async def unidades_que_votaron(self, votacion_id: UUID) -> frozenset[UUID]: ...

    # -- elección del consejo -------------------------------------------------------------

    async def marcar_elige_consejo(self, asamblea_id: UUID) -> None: ...

    async def postular(self, nueva: NuevaPostulacion) -> Postulacion: ...

    async def postulaciones(self, asamblea_id: UUID) -> Sequence[Postulacion]:
        """Postulaciones vigentes (sin retirar), por orden de llegada."""
        ...

    async def retirar_postulacion(self, postulacion_id: UUID, cuando: datetime) -> None: ...

    async def asamblea_de_votacion(self, conjunto_id: UUID, votacion_id: UUID) -> UUID | None:
        """Asamblea a la que pertenece una votación del conjunto."""
        ...
