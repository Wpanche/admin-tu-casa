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
    ParametrosSuscripcion,
    PlanTarifario,
    PresenciaComercial,
    ResumenPlataforma,
    Suscripcion,
)


@dataclass(frozen=True, slots=True)
class ConjuntoSinSuscripcion:
    id: UUID
    nombre: str
    # Fecha de creación del conjunto: su prueba sin suscripción se cuenta desde ahí.
    creado_el: date
    # Último día con acceso completo (lo calcula la aplicación).
    gracia_hasta: date | None = None


@dataclass(frozen=True, slots=True)
class NuevaReactivacion:
    suscripcion_id: UUID
    cancelada_en: datetime
    motivo_cancelacion: str
    motivo: str
    # Nuevo ancla de los periodos (``None`` conserva el inicio original: el cobro no había
    # empezado al cancelarse).
    reanudada_desde: date | None
    # Primer día que se cobra después de reactivar (queda en el historial).
    inicio_cobro: date
    estado: EstadoSuscripcion
    reactivada_por_id: UUID
    reactivada_en: datetime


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
    # Conjuntos activos que aún no tienen suscripción: en prueba desde su creación y, al
    # vencer, con la administración en solo lectura hasta que se registre la suscripción.
    sin_suscripcion: tuple[ConjuntoSinSuscripcion, ...] = ()


class RepositorioSuscripciones(Protocol):
    # -- tarifa base ---------------------------------------------------------------------
    async def planes(self) -> Sequence[PlanTarifario]: ...

    async def crear_plan(self, plan: NuevoPlanTarifario) -> PlanTarifario: ...

    async def datos_facturacion(self) -> DatosFacturacion | None: ...

    async def guardar_datos_facturacion(
        self, datos: DatosFacturacion, usuario_id: UUID, cuando: datetime
    ) -> None: ...

    async def presencia_comercial(self) -> PresenciaComercial | None: ...

    async def guardar_presencia_comercial(
        self, datos: PresenciaComercial, usuario_id: UUID, cuando: datetime
    ) -> None: ...

    async def resumen_plataforma(self) -> ResumenPlataforma:
        """Conjuntos activos con suscripción vigente (en prueba, activa o en mora) y sus
        viviendas activas."""
        ...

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

    async def reactivar(self, nueva: NuevaReactivacion) -> None:
        """Deja la suscripción en ``nueva.estado``, borra los datos de la cancelación, fija el
        nuevo inicio del cobro y guarda la reactivación en el historial."""
        ...

    async def cobrables(self) -> Sequence[UUID]:
        """Suscripciones que la tarea diaria revisa: todas menos las canceladas."""
        ...

    # -- conjuntos sin suscripción -------------------------------------------------------
    async def parametros(self) -> ParametrosSuscripcion:
        """Parámetros de la plataforma; si la fila falta, la crea con los valores por defecto
        de la tabla."""
        ...

    async def guardar_parametros(
        self, parametros: ParametrosSuscripcion, usuario_id: UUID, cuando: datetime
    ) -> None: ...

    async def creado_el(self, conjunto_id: UUID) -> date | None:
        """Fecha (en la zona de operación) en que se creó el conjunto."""
        ...

    async def sin_suscripcion(self) -> Sequence[ConjuntoSinSuscripcion]:
        """Conjuntos activos que no tienen suscripción."""
        ...

    async def registrar_aviso_gracia(
        self, conjunto_id: UUID, motivo: str, gracia_hasta: date, cuando: datetime
    ) -> bool:
        """Registra el aviso; ``False`` si ya se había enviado ese mismo aviso."""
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
