"""Puerto del repositorio de presupuestos (Fase 13)."""

from collections.abc import Mapping, Sequence
from datetime import date
from typing import Protocol
from uuid import UUID

from app.domain.presupuesto import (
    IngresoPresupuesto,
    MovimientosCategoria,
    NuevoPresupuestoAprobado,
    PresupuestoAprobado,
)


class RepositorioPresupuestos(Protocol):
    async def ingresos(self, conjunto_id: UUID, anio: int) -> Sequence[IngresoPresupuesto]: ...

    async def reemplazar_ingresos(
        self, conjunto_id: UUID, anio: int, ingresos: Sequence[IngresoPresupuesto]
    ) -> None: ...

    async def versiones(self, conjunto_id: UUID, anio: int) -> Sequence[PresupuestoAprobado]:
        """Versiones aprobadas del año, de la más reciente a la primera."""
        ...

    async def aprobar(self, nuevo: NuevoPresupuestoAprobado) -> PresupuestoAprobado: ...

    async def movimientos(
        self, conjunto_id: UUID, anio: int, hasta: date, anio_en_curso: int
    ) -> Mapping[UUID, MovimientosCategoria]:
        """Por categoría: lo pagado en cada mes del año hasta ``hasta``, lo aprobado sin pagar
        y lo que está en votación del consejo. Lo que aún no se paga cuenta en el año de su
        fecha o, si esa fecha ya pasó, en ``anio_en_curso``: es allí donde se pagará."""
        ...

    async def bloquear_categoria(self, conjunto_id: UUID, categoria_id: UUID) -> None:
        """Bloquea la categoría hasta el fin de la transacción: dos pagos simultáneos de la
        misma categoría se suman en orden."""
        ...
