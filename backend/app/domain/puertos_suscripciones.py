"""Puerto de persistencia de la plataforma SaaS (tarifa, suscripciones, facturas y pagos)."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import Protocol
from uuid import UUID

from app.domain.enums import EstadoSuscripcion, MetodoPagoSuscripcion, Periodicidad
from app.domain.suscripciones import (
    CondicionNegociada,
    DatosFacturacion,
    FacturaSuscripcion,
    NuevaCondicion,
    NuevaFacturaSuscripcion,
    NuevaSuscripcion,
    NuevoPagoSuscripcion,
    NuevoPlanTarifario,
    PagoSuscripcion,
    PlanTarifario,
    Suscripcion,
)


@dataclass(frozen=True, slots=True)
class ConjuntoSinSuscripcion:
    id: UUID
    nombre: str


@dataclass(frozen=True, slots=True)
class MetricasPlataforma:
    conjuntos_activos: int
    viviendas_totales: int
    # Suscripciones por estado (solo los estados que tienen alguna).
    suscripciones: dict[EstadoSuscripcion, int]
    # Valor mensual equivalente de la última factura de cada suscripción activa o en mora.
    ingresos_recurrentes_mensuales: Decimal
    saldo_vencido: int
    recaudado_mes: int
    # Conjuntos activos que aún no tienen suscripción (operan sin cobro: decisión pendiente).
    sin_suscripcion: tuple[ConjuntoSinSuscripcion, ...] = ()


class RepositorioSuscripciones(Protocol):
    # -- tarifa base ---------------------------------------------------------------------
    async def planes(self) -> Sequence[PlanTarifario]: ...

    async def crear_plan(self, plan: NuevoPlanTarifario) -> PlanTarifario: ...

    async def datos_facturacion(self) -> DatosFacturacion | None: ...

    async def guardar_datos_facturacion(
        self, datos: DatosFacturacion, usuario_id: UUID, cuando: datetime
    ) -> None: ...

    # -- suscripciones -------------------------------------------------------------------
    async def crear(self, nueva: NuevaSuscripcion, estado: EstadoSuscripcion) -> Suscripcion: ...

    async def listar(self) -> Sequence[Suscripcion]: ...

    async def por_id(self, suscripcion_id: UUID, *, bloquear: bool = False) -> Suscripcion | None:
        """Con ``bloquear``, toma la fila para que la tarea y el SUPER_ADMIN no se crucen."""
        ...

    async def por_conjunto(self, conjunto_id: UUID) -> Suscripcion | None: ...

    async def estado_de(self, conjunto_id: UUID) -> EstadoSuscripcion | None:
        """Estado de la suscripción del conjunto (``None`` si aún no tiene)."""
        ...

    async def cambiar_estado(self, suscripcion_id: UUID, estado: EstadoSuscripcion) -> None: ...

    async def cambiar_periodicidad(
        self, suscripcion_id: UUID, periodicidad: Periodicidad
    ) -> None: ...

    async def fijar_fin_prueba(self, suscripcion_id: UUID, fin_prueba: date | None) -> None: ...

    async def cancelar(self, suscripcion_id: UUID, motivo: str, cuando: datetime) -> None: ...

    async def cobrables(self) -> Sequence[UUID]:
        """Suscripciones que la tarea diaria revisa: todas menos las canceladas."""
        ...

    # -- condiciones negociadas ----------------------------------------------------------
    async def condiciones(self, suscripcion_id: UUID) -> Sequence[CondicionNegociada]: ...

    async def crear_condicion(self, nueva: NuevaCondicion) -> CondicionNegociada: ...

    async def terminar_condicion(self, condicion_id: UUID, hasta: date) -> None: ...

    # -- facturas ------------------------------------------------------------------------
    async def viviendas_activas(self, conjunto_id: UUID) -> int:
        """Unidades activas de tipo APARTAMENTO o CASA (locales y parqueaderos no cuentan)."""
        ...

    async def bloquear_facturacion(self) -> None:
        """Candado transaccional del consecutivo de facturas. Quien puede emitir lo toma antes
        de bloquear cualquier suscripción, para que todos tomen los candados en el mismo orden
        y no haya interbloqueos."""
        ...

    async def crear_factura(self, nueva: NuevaFacturaSuscripcion) -> FacturaSuscripcion:
        """Asigna el siguiente consecutivo de la plataforma."""
        ...

    async def factura(
        self, factura_id: UUID, *, bloquear: bool = False
    ) -> FacturaSuscripcion | None: ...

    async def facturas(
        self, *, suscripcion_id: UUID | None = None, conjunto_id: UUID | None = None
    ) -> Sequence[FacturaSuscripcion]: ...

    async def vencer_facturas(self, suscripcion_id: UUID, hoy: date) -> int:
        """Pasa a VENCIDA las facturas pendientes con saldo cuyo vencimiento ya pasó."""
        ...

    async def vencidas_con_saldo(self, suscripcion_id: UUID) -> Sequence[FacturaSuscripcion]: ...

    async def anular_factura(self, factura_id: UUID, motivo: str, cuando: datetime) -> None: ...

    async def abonar(self, factura_id: UUID, monto: int) -> FacturaSuscripcion:
        """Suma el abono y, si completa el total, deja la factura PAGADA."""
        ...

    # -- pagos y métricas ----------------------------------------------------------------
    async def crear_pago(self, nuevo: NuevoPagoSuscripcion) -> PagoSuscripcion: ...

    async def referencia_usada(self, metodo: MetodoPagoSuscripcion, referencia: str) -> bool:
        """Si ya hay un pago con ese método y esa referencia (sin distinguir mayúsculas)."""
        ...

    async def pagos(self, factura_id: UUID) -> Sequence[PagoSuscripcion]: ...

    async def metricas(self, desde_mes: date, hasta_mes: date) -> MetricasPlataforma:
        """``recaudado_mes`` suma los pagos con fecha entre ``desde_mes`` y ``hasta_mes``."""
        ...
