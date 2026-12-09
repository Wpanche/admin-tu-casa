"""Puerto del repositorio de reservas de zonas y celdas para externos."""

from collections.abc import Sequence
from datetime import datetime
from typing import Protocol
from uuid import UUID

from app.domain.enums import ModoWompi
from app.domain.reservas_externas import (
    CanceladaPor,
    EstadoPagoExterno,
    EstadoReservaExterna,
    MetodoPagoExterno,
    NuevaReservaExterna,
    PagoReservaExterna,
    ReservaExterna,
)


class RepositorioReservasExternas(Protocol):
    async def crear(self, nueva: NuevaReservaExterna, ahora: datetime) -> UUID:
        """Crea la solicitud. La exclusión de la base impide dos reservas vivas cruzadas del
        mismo recurso (``Conflicto`` en el caso de uso, que bloquea antes el recurso)."""
        ...

    async def reserva(
        self, conjunto_id: UUID, reserva_id: UUID, *, bloquear: bool = False
    ) -> ReservaExterna | None: ...

    async def por_token(
        self, token_hash: str, *, bloquear: bool = False
    ) -> ReservaExterna | None: ...

    async def listar(self, conjunto_id: UUID, desde: datetime) -> Sequence[ReservaExterna]:
        """Reservas cuya franja termina después de ``desde`` o que siguen abiertas."""
        ...

    async def abiertas(self, conjunto_id: UUID, correo: str | None = None) -> int:
        """Solicitudes sin pagar del conjunto (o solo las de ese correo)."""
        ...

    async def cruza_zona(
        self, conjunto_id: UUID, zona_id: UUID, desde: datetime, hasta: datetime
    ) -> bool:
        """Si la franja se cruza con una reserva viva de externos o de residentes."""
        ...

    async def cruza_celda(
        self, conjunto_id: UUID, parqueadero_id: UUID, desde: datetime, hasta: datetime
    ) -> bool:
        """Si la franja se cruza con otra reserva viva de la celda."""
        ...

    async def vivas_en(
        self, conjunto_id: UUID, desde: datetime, hasta: datetime
    ) -> Sequence[ReservaExterna]:
        """Reservas vivas cuya franja se cruza con el intervalo (calendarios y portería)."""
        ...

    async def resolver(
        self,
        conjunto_id: UUID,
        reserva_id: UUID,
        estado: EstadoReservaExterna,
        usuario_id: UUID,
        pagar_antes: datetime | None,
        motivo: str | None,
        ahora: datetime,
    ) -> None:
        """Aprobación (APROBADA o CONFIRMADA si no hay valor) o rechazo de la administración."""
        ...

    async def cambiar_estado(
        self, conjunto_id: UUID, reserva_id: UUID, estado: EstadoReservaExterna, ahora: datetime
    ) -> None: ...

    async def confirmar_pago(self, conjunto_id: UUID, reserva_id: UUID, ahora: datetime) -> None:
        """CONFIRMADA con la fecha del recaudo."""
        ...

    async def cancelar(
        self,
        conjunto_id: UUID,
        reserva_id: UUID,
        por: CanceladaPor,
        motivo: str | None,
        ahora: datetime,
    ) -> None: ...

    async def vencer(self, ahora: datetime) -> Sequence[ReservaExterna]:
        """Vence las solicitudes sin resolver a tiempo (o cuya franja ya empezó) y las
        aprobadas sin pagar dentro del plazo. Devuelve las vencidas para avisar al externo."""
        ...

    async def anonimizar(self, conjunto_id: UUID, limite: datetime, ahora: datetime) -> int:
        """Borra los datos personales de las reservas cerradas cuya franja terminó antes del
        límite (la retención de datos de visitantes del conjunto)."""
        ...

    # -- pagos ---------------------------------------------------------------------------

    async def crear_pago(
        self,
        conjunto_id: UUID,
        reserva_id: UUID,
        metodo: MetodoPagoExterno,
        monto: int,
        referencia: str,
        estado: EstadoPagoExterno,
        referencia_transferencia: str | None,
        wompi_modo: ModoWompi | None,
        ahora: datetime,
    ) -> PagoReservaExterna | None:
        """``None`` si la referencia de la transferencia ya se reportó en el conjunto."""
        ...

    async def pago(
        self, conjunto_id: UUID, pago_id: UUID, *, bloquear: bool = False
    ) -> PagoReservaExterna | None: ...

    async def pago_por_referencia(
        self, referencia: str, *, bloquear: bool = False
    ) -> PagoReservaExterna | None: ...

    async def pagos(self, conjunto_id: UUID, reserva_id: UUID) -> Sequence[PagoReservaExterna]: ...

    async def pagos_en_revision(self, conjunto_id: UUID) -> Sequence[PagoReservaExterna]: ...

    async def pagos_pendientes_wompi(self, antes: datetime) -> Sequence[PagoReservaExterna]: ...

    async def registrar_transaccion(
        self, conjunto_id: UUID, pago_id: UUID, transaccion_id: str, ahora: datetime
    ) -> None: ...

    async def resolver_pago(
        self,
        conjunto_id: UUID,
        pago_id: UUID,
        estado: EstadoPagoExterno,
        usuario_id: UUID | None,
        motivo: str | None,
        ahora: datetime,
    ) -> None: ...

    async def anular_pagos_pendientes(
        self, conjunto_id: UUID, reserva_id: UUID, ahora: datetime
    ) -> None:
        """Anula los checkouts de Wompi sin usar de una reserva que ya no se puede pagar."""
        ...
