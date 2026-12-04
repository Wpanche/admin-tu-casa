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
        self, conjunto_id: UUID, anio: int, hasta: date
    ) -> Mapping[UUID, MovimientosCategoria]:
        """Por categoría: lo pagado en cada mes del año hasta ``hasta``, lo aprobado sin pagar
        y lo que está en votación del consejo (egresos fechados en el año)."""
        ...
