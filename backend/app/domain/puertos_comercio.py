"""Puerto del comercio vecinal (Fase 17)."""

from collections.abc import Sequence
from datetime import date, datetime
from typing import Protocol
from uuid import UUID

from app.domain.comercio import (
    Categoria,
    ConfiguracionComercio,
    Coordenadas,
    DatosPlan,
    DatosTienda,
    Emprendimiento,
    EstadisticaMensual,
    NuevaPauta,
    NuevoEmprendimiento,
    NuevoReporte,
    Pauta,
    PlanPublicidad,
    Reporte,
    Tienda,
    TiendaCercana,
    TiendaEnConjunto,
    UbicacionConjunto,
)
from app.domain.enums import (
    EstadoEmprendimiento,
    EstadoReporte,
    EstadoTienda,
    TipoPublicacion,
)


class RepositorioComercio(Protocol):
    # -- configuración del conjunto ---------------------------------------------------------

    async def configuracion(self, conjunto_id: UUID) -> ConfiguracionComercio: ...

    async def guardar_configuracion(self, c: ConfiguracionComercio, ahora: datetime) -> None:
        """Guarda los parámetros y deja bloqueadas exactamente las tiendas de la lista."""
        ...

    async def tiendas_existentes(self, ids: Sequence[UUID]) -> frozenset[UUID]: ...

    # -- ubicación de los conjuntos ---------------------------------------------------------

    async def ubicaciones(self) -> Sequence[UbicacionConjunto]:
        """Conjuntos activos con su ubicación, si la tienen."""
        ...

    async def coordenadas(self, conjunto_id: UUID) -> Coordenadas | None: ...

    async def guardar_ubicacion(
        self, conjunto_id: UUID, coordenadas: Coordenadas, usuario_id: UUID, ahora: datetime
    ) -> None: ...

    # -- categorías -------------------------------------------------------------------------

    async def categorias(self, solo_activas: bool) -> Sequence[Categoria]: ...

    async def categoria(self, categoria_id: UUID) -> Categoria | None: ...

    async def crear_categoria(self, nombre: str, ahora: datetime) -> Categoria: ...

    async def actualizar_categoria(self, categoria_id: UUID, nombre: str, activa: bool) -> bool: ...

    # -- tiendas ----------------------------------------------------------------------------

    async def crear_tienda(self, datos: DatosTienda, usuario_id: UUID, ahora: datetime) -> UUID: ...

    async def actualizar_tienda(
        self, tienda_id: UUID, datos: DatosTienda, ahora: datetime
    ) -> bool: ...

    async def tienda(self, tienda_id: UUID, bloquear: bool = False) -> Tienda | None: ...

    async def tiendas(self) -> Sequence[Tienda]: ...

    async def cambiar_estado_tienda(
        self,
        tienda_id: UUID,
        estado: EstadoTienda,
        usuario_id: UUID,
        motivo: str | None,
        ahora: datetime,
    ) -> None:
        """VERIFICADA registra quién verificó (si aún no estaba verificada); SUSPENDIDA guarda el
        motivo."""
        ...

    # -- planes y pautas --------------------------------------------------------------------

    async def crear_plan(self, datos: DatosPlan, usuario_id: UUID, ahora: datetime) -> UUID: ...

    async def planes(self) -> Sequence[PlanPublicidad]: ...

    async def plan(self, plan_id: UUID) -> PlanPublicidad | None: ...

    async def retirar_plan(self, plan_id: UUID, hasta: date) -> None: ...

    async def crear_pauta(self, nueva: NuevaPauta) -> UUID:
        """Lanza ``ExclusionViolation`` si se cruza con otra pauta no anulada de la tienda."""
        ...

    async def pautas(self, tienda_id: UUID) -> Sequence[Pauta]: ...

    async def pauta(self, pauta_id: UUID, bloquear: bool = False) -> Pauta | None: ...

    async def registrar_pago(
        self, pauta_id: UUID, referencia: str, usuario_id: UUID, ahora: datetime
    ) -> None: ...

    async def anular_pauta(self, pauta_id: UUID, motivo: str, ahora: datetime) -> None: ...

    # -- lo que ve el residente -------------------------------------------------------------

    async def cercanas(
        self,
        conjunto_id: UUID,
        hoy: date,
        reportes_para_pausar: int,
        categoria_id: UUID | None = None,
    ) -> Sequence[TiendaCercana]:
        """Tiendas verificadas con pauta pagada vigente cuyo radio alcanza al conjunto, sin
        bloqueo ni pausa por reportes, de la más cercana a la más lejana."""
        ...

    async def rotacion(
        self, conjunto_id: UUID, hoy: date, reportes_para_pausar: int, limite: int
    ) -> Sequence[TiendaCercana]:
        """Las mismas tiendas en un orden que cambia cada día y no depende del pago."""
        ...

    async def tiendas_en_conjunto(
        self, conjunto_id: UUID, hoy: date
    ) -> Sequence[TiendaEnConjunto]: ...

    async def sumar_impresiones(
        self, pauta_ids: Sequence[UUID], conjunto_id: UUID, fecha: date
    ) -> None: ...

    async def sumar_clic(self, pauta_id: UUID, conjunto_id: UUID, fecha: date) -> None: ...

    async def estadisticas(self, tienda_id: UUID, desde: date) -> Sequence[EstadisticaMensual]: ...

    async def oculta_tarjeta(self, usuario_id: UUID) -> bool: ...

    async def guardar_preferencia(
        self, usuario_id: UUID, oculta: bool, ahora: datetime
    ) -> None: ...

    # -- emprendimientos --------------------------------------------------------------------

    async def crear_emprendimiento(self, nuevo: NuevoEmprendimiento) -> UUID: ...

    async def emprendimiento(
        self, conjunto_id: UUID, emprendimiento_id: UUID, bloquear: bool = False
    ) -> Emprendimiento | None: ...

    async def emprendimientos(
        self,
        conjunto_id: UUID,
        estados: frozenset[EstadoEmprendimiento] | None,
        usuario_id: UUID | None = None,
    ) -> Sequence[Emprendimiento]: ...

    async def cambiar_estado_emprendimiento(
        self,
        conjunto_id: UUID,
        emprendimiento_id: UUID,
        estado: EstadoEmprendimiento,
        revisado_por_id: UUID | None,
        motivo: str | None,
        ahora: datetime,
    ) -> None: ...

    async def retirar_sin_residencia(
        self, conjunto_id: UUID, usuario_id: UUID, hoy: date, ahora: datetime
    ) -> Sequence[UUID]:
        """Retira los emprendimientos activos (pendientes, publicados o pausados) del autor en el
        conjunto si ya no es residente: los del conjunto, si ya no vive en su unidad; los del
        vecindario, si ya no tiene ninguna residencia en el conjunto. Devuelve los retirados."""
        ...

    async def conjuntos_con_cerrados(self, ahora: datetime) -> Sequence[tuple[UUID, datetime]]:
        """Conjuntos con emprendimientos rechazados o retirados aún sin anonimizar que ya
        cumplieron el plazo de retención vigente del conjunto, con el corte de cada uno."""
        ...

    async def anonimizar_cerrados(
        self, conjunto_id: UUID, antes_de: datetime, ahora: datetime
    ) -> Sequence[Sequence[UUID]]:
        """Borra los canales de contacto y las fotos de esos emprendimientos; devuelve las fotos
        que tenía cada uno para borrarlas del almacén."""
        ...

    # -- reportes ---------------------------------------------------------------------------

    async def crear_reporte(self, nuevo: NuevoReporte) -> bool:
        """``False`` si el usuario ya tiene un reporte abierto de esa publicación."""
        ...

    async def reportes_abiertos(
        self, conjunto_id: UUID, tipo: TipoPublicacion, publicacion_id: UUID
    ) -> int:
        """Usuarios distintos con un reporte abierto de la publicación en el conjunto."""
        ...

    async def reportes(
        self,
        tipo: TipoPublicacion,
        conjunto_id: UUID | None,
        estados: frozenset[EstadoReporte] | None,
    ) -> Sequence[Reporte]: ...

    async def reporte(self, reporte_id: UUID, bloquear: bool = False) -> Reporte | None: ...

    async def atender_reporte(
        self,
        reporte_id: UUID,
        estado: EstadoReporte,
        usuario_id: UUID,
        respuesta: str,
        ahora: datetime,
    ) -> None: ...

    async def atender_reportes_de(
        self,
        conjunto_id: UUID,
        tipo: TipoPublicacion,
        publicacion_id: UUID,
        usuario_id: UUID,
        respuesta: str,
        ahora: datetime,
    ) -> int:
        """Cierra como ATENDIDOS los reportes abiertos de la publicación en el conjunto."""
        ...
