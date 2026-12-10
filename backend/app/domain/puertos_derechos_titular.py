"""Puertos de «Mis datos»: solicitudes de los titulares, copias de sus datos y supresión."""

from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Protocol
from uuid import UUID

from app.domain.derechos_titular import (
    ConfiguracionDerechos,
    ConjuntoDelTitular,
    EstadoSolicitudTitular,
    Exportacion,
    NuevaSolicitudTitular,
    SolicitudPorVencer,
    SolicitudTitular,
)

# Un registro exportado: columnas legibles con valores serializables a JSON.
Registro = Mapping[str, object]


@dataclass(frozen=True, slots=True)
class SaldoUnidad:
    unidad: str
    saldo: int


@dataclass(frozen=True, slots=True)
class ProcesoAbierto:
    unidad: str
    radicado: str


@dataclass(frozen=True, slots=True)
class ObligacionesTitular:
    """Lo que obliga a la copropiedad a conservar los datos del titular en un conjunto."""

    # Unidades de las que es propietario hoy (registro de propietarios, Ley 675).
    propiedades: tuple[str, ...] = ()
    saldos: tuple[SaldoUnidad, ...] = ()
    procesos: tuple[ProcesoAbierto, ...] = ()

    @property
    def hay(self) -> bool:
        return bool(self.propiedades or self.saldos or self.procesos)


@dataclass(frozen=True, slots=True)
class ResultadoAnonimizacion:
    """Lo anonimizado en un conjunto y los archivos cuyos objetos hay que borrar del almacén."""

    emprendimientos: int = 0
    anuncios: int = 0
    pqrs: int = 0
    mensajes_pqrs: int = 0
    reservas: int = 0
    correos: int = 0
    avisos_push: int = 0
    notificaciones: int = 0
    archivos: tuple[UUID, ...] = field(default=())


class RepositorioDerechosTitular(Protocol):
    # -- configuración --------------------------------------------------------------------

    async def configuracion(self) -> ConfiguracionDerechos: ...

    # -- solicitudes ----------------------------------------------------------------------

    async def crear(self, nueva: NuevaSolicitudTitular) -> SolicitudTitular:
        """Radica la solicitud con el consecutivo siguiente de su conjunto (o de la plataforma)
        en su año."""
        ...

    async def por_id(
        self, conjunto_id: UUID | None, solicitud_id: UUID, *, bloquear: bool = False
    ) -> SolicitudTitular | None:
        """Solicitud del conjunto (``None``: de la plataforma)."""
        ...

    async def del_titular(
        self, titular_id: UUID, solicitud_id: UUID
    ) -> SolicitudTitular | None: ...

    async def listar(
        self, conjunto_id: UUID | None, estados: Collection[EstadoSolicitudTitular] | None
    ) -> Sequence[SolicitudTitular]: ...

    async def de_titular(self, titular_id: UUID) -> Sequence[SolicitudTitular]: ...

    async def supresion_abierta(self, titular_id: UUID, conjunto_id: UUID | None) -> bool:
        """Si el titular ya tiene una supresión o revocación en trámite en ese ámbito."""
        ...

    async def tramitar(self, solicitud_id: UUID) -> None: ...

    async def prorrogar(
        self, solicitud_id: UUID, vence_el: date, motivo: str, ahora: datetime
    ) -> None: ...

    async def resolver(
        self,
        solicitud_id: UUID,
        estado: EstadoSolicitudTitular,
        respuesta: str,
        respondida_por_id: UUID,
        ahora: datetime,
        conservado: Sequence[str],
        supresion_aplicada: bool,
    ) -> None: ...

    async def por_vencer(self, hasta: date) -> Sequence[SolicitudPorVencer]:
        """Solicitudes abiertas que vencen a más tardar ``hasta``, bloqueadas para avisarlas."""
        ...

    async def marcar_aviso(self, solicitud_id: UUID, vencida: bool, ahora: datetime) -> None: ...

    # -- copias de los datos (derecho de acceso) ------------------------------------------

    async def exportacion_en_curso(self, usuario_id: UUID) -> bool: ...

    async def crear_exportacion(self, usuario_id: UUID, ahora: datetime) -> Exportacion: ...

    async def exportaciones_de(self, usuario_id: UUID) -> Sequence[Exportacion]: ...

    async def exportacion(self, usuario_id: UUID, exportacion_id: UUID) -> Exportacion | None: ...

    async def tomar_pendientes(self, ahora: datetime, lote: int) -> Sequence[Exportacion]:
        """Pendientes cuyo siguiente intento ya llegó, bloqueadas (``SKIP LOCKED``)."""
        ...

    async def marcar_lista(
        self,
        exportacion_id: UUID,
        llave: str,
        tamano_bytes: int,
        ahora: datetime,
        expira_en: datetime,
    ) -> None: ...

    async def marcar_fallo(
        self, exportacion_id: UUID, error: str, siguiente_intento_en: datetime | None
    ) -> None:
        """Suma un intento; sin siguiente intento queda FALLIDA."""
        ...

    async def vencidas(self, ahora: datetime, lote: int) -> Sequence[Exportacion]:
        """Copias listas cuyo plazo de descarga pasó, bloqueadas (``SKIP LOCKED``)."""
        ...

    async def marcar_expirada(self, exportacion_id: UUID) -> None: ...

    async def eliminar_exportaciones(self, usuario_id: UUID) -> Sequence[str]:
        """Borra las copias del titular y devuelve las llaves de sus objetos en el almacén."""
        ...

    # -- datos que se exportan ------------------------------------------------------------

    async def conjuntos_del_titular(self, usuario_id: UUID) -> Sequence[ConjuntoDelTitular]: ...

    async def datos_de_plataforma(self, usuario_id: UUID) -> Mapping[str, Sequence[Registro]]:
        """Perfil, consentimientos, membresías, correos, avisos y solicitudes del titular."""
        ...

    async def datos_en_conjunto(
        self,
        usuario_id: UUID,
        conjunto_id: UUID,
        finanzas_desde: Mapping[UUID, str | None],
        historial_desde: Mapping[UUID, date | None],
    ) -> Mapping[str, Sequence[Registro]]:
        """Lo que el conjunto guarda del titular. ``finanzas_desde``: unidades cuya cartera ve y
        desde qué periodo (``None``: toda); ``historial_desde``: unidades en las que reside hoy y
        desde qué fecha ve su historial (``None``: completo)."""
        ...

    # -- supresión ------------------------------------------------------------------------

    async def obligaciones(
        self, conjunto_id: UUID, usuario_id: UUID, hoy: date
    ) -> ObligacionesTitular: ...

    async def anonimizar_en_conjunto(
        self, conjunto_id: UUID, usuario_id: UUID, email: str, ahora: datetime
    ) -> ResultadoAnonimizacion:
        """Anonimiza lo que el titular dejó en el conjunto y no hay deber de conservar."""
        ...

    async def anonimizar_cuenta(
        self, usuario_id: UUID, nombre: str, email: str, conservar_identidad: bool
    ) -> None:
        """Datos de la cuenta: sin obligaciones se reemplazan nombre y correo y se borran
        teléfono y documento; con obligaciones solo se borra el teléfono."""
        ...

    async def marcar_suprimido(
        self,
        usuario_id: UUID,
        conjunto_id: UUID | None,
        solicitud_id: UUID,
        parcial: bool,
        ahora: datetime,
    ) -> None: ...
