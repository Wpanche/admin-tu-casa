"""Puertos de la radicación de documentos de proveedores."""

from collections.abc import Sequence
from datetime import date, datetime
from typing import Protocol
from uuid import UUID

from app.domain.enums import EstadoRadicado
from app.domain.radicacion import (
    EnlaceRadicacion,
    NuevoEnlace,
    NuevoRadicado,
    PaqueteFactura,
    Radicado,
    RadicadoPorVencer,
)


class LectorFacturaElectronica(Protocol):
    """Lee una factura electrónica de la DIAN: el XML (``AttachedDocument`` o ``Invoice``)
    o el ZIP que la acompaña en el correo del proveedor (XML y PDF).

    Lanza ``DatosInvalidos`` si el archivo no es una factura electrónica legible.
    """

    def leer(self, contenido: bytes) -> PaqueteFactura: ...


class RepositorioRadicacion(Protocol):
    # -- enlaces ------------------------------------------------------------------------

    async def crear_enlace(self, nuevo: NuevoEnlace) -> EnlaceRadicacion:
        """Crea el enlace y revoca el que el proveedor tuviera vigente."""
        ...

    async def enlaces(self, conjunto_id: UUID, ahora: datetime) -> Sequence[EnlaceRadicacion]:
        """Enlaces sin revocar y sin vencer."""
        ...

    async def enlace_por_token(self, token_hash: str) -> EnlaceRadicacion | None: ...

    async def revocar_enlace(self, conjunto_id: UUID, enlace_id: UUID, ahora: datetime) -> bool:
        """``False`` si no existe o ya estaba revocado."""
        ...

    # -- radicados ----------------------------------------------------------------------

    async def crear(self, nuevo: NuevoRadicado) -> Radicado: ...

    async def por_id(
        self, conjunto_id: UUID, radicado_id: UUID, bloquear: bool = False
    ) -> Radicado | None: ...

    async def listar(
        self, conjunto_id: UUID, estados: frozenset[EstadoRadicado] | None
    ) -> Sequence[Radicado]: ...

    async def de_enlace(self, enlace_id: UUID, limite: int) -> Sequence[Radicado]: ...

    async def vigente_igual(
        self, conjunto_id: UUID, proveedor_id: UUID, numero: str, cufe: str | None
    ) -> Radicado | None:
        """Un radicado no devuelto con el mismo número del proveedor o el mismo CUFE."""
        ...

    async def contar_de_enlace(self, enlace_id: UUID, desde: datetime) -> int:
        """Radicados del enlace desde ``desde``. Bloquea el enlace hasta el fin de la
        transacción, para que el límite diario no se pase con peticiones simultáneas."""
        ...

    async def marcar_en_egreso(
        self, conjunto_id: UUID, radicado_id: UUID, egreso_id: UUID, por_id: UUID, ahora: datetime
    ) -> None: ...

    async def devolver(
        self, conjunto_id: UUID, radicado_id: UUID, motivo: str, por_id: UUID, ahora: datetime
    ) -> None: ...

    async def liberar_egreso(self, conjunto_id: UUID, egreso_id: UUID) -> None:
        """Si el egreso se anula, su documento vuelve a la bandeja como radicado."""
        ...

    async def por_vencer(self, hoy: date) -> Sequence[RadicadoPorVencer]:
        """Radicados sin egreso, sin aviso previo y dentro de los días de aviso del conjunto."""
        ...

    async def marcar_avisados(self, ids: Sequence[UUID], ahora: datetime) -> None: ...
