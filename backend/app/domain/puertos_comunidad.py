"""Puertos de la Fase 6 (zonas comunes, comunicados, PQRS, convivencia y mantenimientos).

Se separan de ``puertos.py`` para que cada módulo dependa solo de lo que usa.
"""

from collections.abc import Mapping, Sequence
from datetime import date, datetime
from typing import Protocol
from uuid import UUID

from app.domain.comunidad import (
    ActivoMantenimiento,
    Actuacion,
    CambioProceso,
    Comunicado,
    Conducta,
    ConfiguracionConvivencia,
    ConfiguracionZonas,
    Contrato,
    DatosActivo,
    DatosComunicado,
    DatosConducta,
    DatosContrato,
    DatosPlan,
    DatosPoliza,
    DatosProveedor,
    DatosZona,
    Ejecucion,
    MensajePqrs,
    MultaPendiente,
    NuevaActuacion,
    NuevaDevolucion,
    NuevaEjecucion,
    NuevaPqrs,
    NuevaReserva,
    NuevoProceso,
    PagoDevolucion,
    PlanMantenimiento,
    Poliza,
    Pqrs,
    ProcesoSancion,
    Proveedor,
    Reserva,
    ResumenPqrs,
    VotoSancion,
    ZonaComun,
)
from app.domain.enums import (
    CategoriaComunicado,
    EstadoDevolucion,
    EstadoPqrs,
    EstadoReserva,
    EstadoSancion,
    RondaSancion,
)


class RepositorioZonas(Protocol):
    async def listar(self, conjunto_id: UUID, solo_activas: bool) -> Sequence[ZonaComun]: ...

    async def por_id(
        self, conjunto_id: UUID, zona_id: UUID, *, bloquear: bool = False
    ) -> ZonaComun | None: ...

    async def crear(self, conjunto_id: UUID, datos: DatosZona) -> ZonaComun: ...

    async def actualizar(self, conjunto_id: UUID, zona_id: UUID, datos: DatosZona) -> None: ...

    async def configuracion(self, conjunto_id: UUID) -> ConfiguracionZonas: ...

    async def guardar_configuracion(self, configuracion: ConfiguracionZonas) -> None: ...


class RepositorioReservas(Protocol):
    async def crear(self, nueva: NuevaReserva) -> Reserva: ...

    async def cruces(self, nueva: NuevaReserva) -> int:
        """Reservas activas de la misma zona que se cruzan con la franja pedida."""
        ...

    async def por_id(
        self, conjunto_id: UUID, reserva_id: UUID, *, bloquear: bool = False
    ) -> Reserva | None: ...

    async def listar(
        self,
        conjunto_id: UUID,
        desde: date,
        hasta: date,
        zona_id: UUID | None = None,
        unidad_ids: frozenset[UUID] | None = None,
        estados: frozenset[EstadoReserva] | None = None,
        historial: Mapping[UUID, date | None] | None = None,
    ) -> Sequence[Reserva]:
        """``historial``: por unidad, desde qué fecha de creación se ven (``None``: todas)."""
        ...

    async def resolver(
        self,
        conjunto_id: UUID,
        reserva_id: UUID,
        estado: EstadoReserva,
        resuelta_por_id: UUID | None,
        motivo: str | None,
        cuando: datetime,
        pagada_en: datetime | None = None,
        *,
        aprobada_en: datetime | None = None,
    ) -> None:
        """Cambia el estado; ``pagada_en`` fija el recaudo del alquiler y ``aprobada_en`` el
        inicio del plazo para pagarlo (no se borran después)."""
        ...

    async def cancelar_futuras_sin_pago(
        self,
        conjunto_id: UUID,
        unidad_id: UUID,
        solicitante_id: UUID,
        resuelta_por_id: UUID | None,
        motivo: str,
        cuando: datetime,
    ) -> Sequence[UUID]:
        """Cancela las reservas activas que la persona hizo para la unidad y que aún no
        empiezan, si no tienen pago reportado ni recaudado (las que tienen dinero siguen su
        curso con la administración). Devuelve las canceladas."""
        ...

    async def registrar_devolucion(self, nueva: NuevaDevolucion) -> None:
        """Devolución calculada al cancelar una reserva pagada (PENDIENTE o SIN_DEVOLUCION)."""
        ...

    async def pagar_devolucion(
        self, conjunto_id: UUID, reserva_id: UUID, pago: PagoDevolucion
    ) -> None: ...

    async def reportar_pago(
        self,
        conjunto_id: UUID,
        reserva_id: UUID,
        referencia: str | None,
        comprobante_id: UUID,
        cuando: datetime,
    ) -> None:
        """Quien reservó sube el comprobante del alquiler; borra un rechazo anterior."""
        ...

    async def devolver_pago(self, conjunto_id: UUID, reserva_id: UUID, motivo: str) -> None:
        """La administración no pudo verificar el comprobante: se puede reportar de nuevo."""
        ...

    async def con_devolucion(
        self, conjunto_id: UUID, estado: EstadoDevolucion | None
    ) -> Sequence[Reserva]:
        """Reservas canceladas con devolución (en ese estado), las más antiguas primero."""
        ...

    async def activas_de_unidad(
        self, conjunto_id: UUID, zona_id: UUID, unidad_id: UUID, hoy: date
    ) -> int:
        """Reservas pendientes o confirmadas de la unidad en la zona desde ``hoy``."""
        ...

    async def pendientes_vencidas(self, ahora_local: datetime) -> Sequence[Reserva]:
        """Reservas pendientes de todos los conjuntos que superaron su plazo de espera o cuya
        franja ya empezó, bloqueadas (salta las tomadas por otra transacción)."""
        ...

    async def pendientes(self, conjunto_id: UUID) -> int: ...

    async def del_dia(self, conjunto_id: UUID, fecha: date) -> int:
        """Reservas confirmadas (aprobadas y pagadas si tienen costo) de las zonas comunes para
        ese día: las mismas que portería espera."""
        ...


class RepositorioComunicados(Protocol):
    async def crear(
        self,
        conjunto_id: UUID,
        autor_id: UUID,
        datos: DatosComunicado,
        adjunto_archivo_id: UUID | None,
        cuando: datetime,
    ) -> Comunicado: ...

    async def actualizar(
        self, conjunto_id: UUID, comunicado_id: UUID, datos: DatosComunicado, cuando: datetime
    ) -> None: ...

    async def retirar(self, conjunto_id: UUID, comunicado_id: UUID, cuando: datetime) -> None: ...

    async def por_id(self, conjunto_id: UUID, comunicado_id: UUID) -> Comunicado | None: ...

    async def listar(
        self, conjunto_id: UUID, categoria: CategoriaComunicado | None, limite: int
    ) -> Sequence[Comunicado]: ...


class RepositorioPqrs(Protocol):
    async def crear(self, nueva: NuevaPqrs) -> Pqrs:
        """Asigna el radicado con el consecutivo del conjunto y el año (sin colisiones)."""
        ...

    async def por_id(
        self, conjunto_id: UUID, pqrs_id: UUID, *, bloquear: bool = False
    ) -> Pqrs | None: ...

    async def listar(
        self,
        conjunto_id: UUID,
        historial: Mapping[UUID, date | None] | None = None,
        estados: frozenset[EstadoPqrs] | None = None,
    ) -> Sequence[Pqrs]:
        """``historial``: por unidad, desde qué fecha de radicación se ven (``None``: todas)."""
        ...

    async def cambiar_estado(
        self, conjunto_id: UUID, pqrs_id: UUID, estado: EstadoPqrs, cuando: datetime
    ) -> None: ...

    async def agregar_mensaje(
        self,
        conjunto_id: UUID,
        pqrs_id: UUID,
        autor_id: UUID,
        mensaje: str,
        adjunto_archivo_id: UUID | None,
        de_administracion: bool,
        es_respuesta_oficial: bool,
        cuando: datetime,
    ) -> MensajePqrs: ...

    async def mensajes(self, conjunto_id: UUID, pqrs_id: UUID) -> Sequence[MensajePqrs]: ...

    async def resumen(self, conjunto_id: UUID) -> ResumenPqrs: ...


class RepositorioConvivencia(Protocol):
    async def configuracion(self, conjunto_id: UUID) -> ConfiguracionConvivencia: ...

    async def guardar_configuracion(self, configuracion: ConfiguracionConvivencia) -> None: ...

    async def conductas(self, conjunto_id: UUID) -> Sequence[Conducta]: ...

    async def conducta(self, conjunto_id: UUID, conducta_id: UUID) -> Conducta | None: ...

    async def crear_conducta(self, conjunto_id: UUID, datos: DatosConducta) -> Conducta: ...

    async def actualizar_conducta(
        self, conjunto_id: UUID, conducta_id: UUID, datos: DatosConducta
    ) -> None: ...

    async def crear_proceso(self, nuevo: NuevoProceso) -> ProcesoSancion:
        """Asigna el radicado con el consecutivo del conjunto y el año."""
        ...

    async def proceso(
        self, conjunto_id: UUID, proceso_id: UUID, *, bloquear: bool = False
    ) -> ProcesoSancion | None: ...

    async def procesos(
        self,
        conjunto_id: UUID,
        historial: Mapping[UUID, date | None] | None = None,
        estados: frozenset[EstadoSancion] | None = None,
    ) -> Sequence[ProcesoSancion]:
        """``historial``: por unidad, desde qué fecha de apertura se ven (``None``: todos)."""
        ...

    async def actualizar_proceso(
        self, conjunto_id: UUID, proceso_id: UUID, cambio: CambioProceso, cuando: datetime
    ) -> None: ...

    async def agregar_actuacion(self, nueva: NuevaActuacion) -> Actuacion: ...

    async def actuacion(
        self, conjunto_id: UUID, proceso_id: UUID, actuacion_id: UUID
    ) -> Actuacion | None: ...

    async def actuaciones(self, conjunto_id: UUID, proceso_id: UUID) -> Sequence[Actuacion]: ...

    async def votar(
        self,
        conjunto_id: UUID,
        proceso_id: UUID,
        ronda: RondaSancion,
        consejero_id: UUID,
        a_favor: bool,
        comentario: str | None,
        cuando: datetime,
    ) -> bool:
        """Registra el voto; devuelve ``False`` si el consejero ya había votado."""
        ...

    async def votos(
        self, conjunto_id: UUID, proceso_id: UUID, ronda: RondaSancion
    ) -> Sequence[VotoSancion]: ...

    async def restricciones_vigentes(
        self, conjunto_id: UUID, unidad_ids: frozenset[UUID] | None, desde: date
    ) -> Sequence[ProcesoSancion]:
        """Sanciones en firme cuya restricción de zonas comunes termina en ``desde`` o después."""
        ...

    async def por_firmar(self, hoy: date) -> Sequence[ProcesoSancion]:
        """Procesos sancionados de todos los conjuntos con el plazo de recurso vencido,
        bloqueados (salta los que otra transacción tiene tomados)."""
        ...

    async def rondas_del_consejo_abiertas(self) -> Sequence[ProcesoSancion]:
        """Procesos de todos los conjuntos con una votación del consejo en curso."""
        ...

    async def multas_pendientes(self, conjunto_id: UUID) -> Sequence[MultaPendiente]: ...

    async def incluir_multa(self, conjunto_id: UUID, proceso_id: UUID, cuenta_id: UUID) -> None: ...

    async def liberar_multas(self, conjunto_id: UUID, cuenta_id: UUID) -> int:
        """Las multas de una cuenta anulada vuelven a quedar pendientes de facturar."""
        ...


class RepositorioProveedores(Protocol):
    async def listar(self, conjunto_id: UUID) -> Sequence[Proveedor]: ...

    async def por_id(self, conjunto_id: UUID, proveedor_id: UUID) -> Proveedor | None: ...

    async def crear(self, conjunto_id: UUID, datos: DatosProveedor) -> Proveedor: ...

    async def actualizar(
        self, conjunto_id: UUID, proveedor_id: UUID, datos: DatosProveedor
    ) -> None: ...


class RepositorioContratos(Protocol):
    async def listar(self, conjunto_id: UUID) -> Sequence[Contrato]: ...

    async def por_id(self, conjunto_id: UUID, contrato_id: UUID) -> Contrato | None: ...

    async def crear(
        self, conjunto_id: UUID, datos: DatosContrato, documento_archivo_id: UUID
    ) -> Contrato: ...

    async def terminar(self, conjunto_id: UUID, contrato_id: UUID, cuando: datetime) -> None: ...

    async def por_alertar(self, hoy: date) -> Sequence[Contrato]:
        """Contratos vigentes de todos los conjuntos dentro de su ventana de alerta, sin aviso."""
        ...

    async def marcar_alerta(
        self, conjunto_id: UUID, contrato_id: UUID, cuando: datetime
    ) -> None: ...


class RepositorioPolizas(Protocol):
    async def listar(self, conjunto_id: UUID) -> Sequence[Poliza]: ...

    async def por_id(
        self, conjunto_id: UUID, poliza_id: UUID, *, bloquear: bool = False
    ) -> Poliza | None: ...

    async def crear(
        self, conjunto_id: UUID, datos: DatosPoliza, documento_archivo_id: UUID
    ) -> Poliza: ...

    async def vigentes_o_recientes(self, hoy: date) -> Sequence[Poliza]:
        """Pólizas de todos los conjuntos que vencen en los próximos 60 días o ya vencieron
        y aún no tienen el último aviso. Las renovadas (otra las reemplaza) no se incluyen."""
        ...

    async def marcar_alerta(self, conjunto_id: UUID, poliza_id: UUID, dias: int) -> None: ...


class RepositorioMantenimiento(Protocol):
    async def activos(self, conjunto_id: UUID) -> Sequence[ActivoMantenimiento]: ...

    async def activo(self, conjunto_id: UUID, activo_id: UUID) -> ActivoMantenimiento | None: ...

    async def crear_activo(self, conjunto_id: UUID, datos: DatosActivo) -> ActivoMantenimiento: ...

    async def actualizar_activo(
        self, conjunto_id: UUID, activo_id: UUID, datos: DatosActivo
    ) -> None: ...

    async def planes(self, conjunto_id: UUID) -> Sequence[PlanMantenimiento]: ...

    async def plan(
        self, conjunto_id: UUID, plan_id: UUID, *, bloquear: bool = False
    ) -> PlanMantenimiento | None: ...

    async def crear_plan(self, conjunto_id: UUID, datos: DatosPlan) -> PlanMantenimiento: ...

    async def actualizar_plan(self, conjunto_id: UUID, plan_id: UUID, datos: DatosPlan) -> None: ...

    async def registrar_ejecucion(self, nueva: NuevaEjecucion) -> Ejecucion: ...

    async def ejecuciones(self, conjunto_id: UUID, plan_id: UUID) -> Sequence[Ejecucion]: ...

    async def por_alertar(self, hoy: date) -> Sequence[PlanMantenimiento]:
        """Planes activos de todos los conjuntos con aviso pendiente (próximos o vencidos)."""
        ...

    async def marcar_alerta(
        self, conjunto_id: UUID, plan_id: UUID, admin_para: date | None, consejo_para: date | None
    ) -> None: ...
