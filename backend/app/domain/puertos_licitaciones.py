"""Puerto del repositorio de registro de proveedores y licitaciones."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol
from uuid import UUID

from app.domain.enums import DecisionVoto
from app.domain.licitaciones import (
    Adjudicacion,
    DatosLicitacion,
    DatosPropuesta,
    DatosRegistro,
    EstadoLicitacion,
    EstadoRegistro,
    Invitacion,
    Licitacion,
    Propuesta,
    RegistroProveedor,
    VotoLicitacion,
)


@dataclass(frozen=True, slots=True)
class NuevaInvitacion:
    conjunto_id: UUID
    licitacion_id: UUID
    proveedor_id: UUID
    correo: str
    token_hash: str
    creada_por_id: UUID
    creada_en: datetime


class RepositorioLicitaciones(Protocol):
    # -- registro de proveedores ----------------------------------------------------------

    async def crear_registro(
        self,
        conjunto_id: UUID,
        datos: DatosRegistro,
        rut_archivo_id: UUID,
        camara_archivo_id: UUID | None,
        ahora: datetime,
    ) -> RegistroProveedor: ...

    async def contar_pendientes(self, conjunto_id: UUID) -> int: ...

    async def hay_pendiente(self, conjunto_id: UUID, nit_base: str) -> bool: ...

    async def registros(self, conjunto_id: UUID) -> Sequence[RegistroProveedor]: ...

    async def registro(
        self, conjunto_id: UUID, registro_id: UUID, bloquear: bool = False
    ) -> RegistroProveedor | None: ...

    async def resolver_registro(
        self,
        conjunto_id: UUID,
        registro_id: UUID,
        estado: EstadoRegistro,
        proveedor_id: UUID | None,
        motivo: str | None,
        usuario_id: UUID,
        ahora: datetime,
    ) -> None: ...

    # -- licitaciones ---------------------------------------------------------------------

    async def crear(
        self, conjunto_id: UUID, datos: DatosLicitacion, usuario_id: UUID, ahora: datetime
    ) -> UUID: ...

    async def licitacion(
        self, conjunto_id: UUID, licitacion_id: UUID, bloquear: bool = False
    ) -> Licitacion | None: ...

    async def listar(self, conjunto_id: UUID) -> Sequence[Licitacion]: ...

    async def publicas(self, conjunto_id: UUID) -> Sequence[Licitacion]:
        """Públicas abiertas, adjudicadas o desiertas, de la más reciente a la más antigua."""
        ...

    async def actualizar(
        self, conjunto_id: UUID, licitacion_id: UUID, datos: DatosLicitacion, ahora: datetime
    ) -> None: ...

    async def abrir(self, conjunto_id: UUID, licitacion_id: UUID, ahora: datetime) -> None: ...

    async def ampliar(
        self, conjunto_id: UUID, licitacion_id: UUID, cierra_en: datetime, ahora: datetime
    ) -> None: ...

    async def terminar(
        self,
        conjunto_id: UUID,
        licitacion_id: UUID,
        estado: EstadoLicitacion,
        motivo: str,
        usuario_id: UUID,
        ahora: datetime,
    ) -> None:
        """Declara la licitación desierta o la cancela."""
        ...

    async def adjudicar(
        self, conjunto_id: UUID, licitacion_id: UUID, adjudicacion: Adjudicacion
    ) -> None:
        """Adjudica o, si exige justificación, abre una ronda de votación del consejo."""
        ...

    async def resolver_justificacion(
        self, conjunto_id: UUID, licitacion_id: UUID, aprobada: bool, ahora: datetime
    ) -> None:
        """Aprobada, queda adjudicada; rechazada, vuelve a esperar una decisión."""
        ...

    # -- invitaciones y propuestas --------------------------------------------------------

    async def invitar(self, invitacion: NuevaInvitacion) -> Invitacion | None:
        """``None`` si el proveedor ya estaba invitado."""
        ...

    async def invitaciones(
        self, conjunto_id: UUID, licitacion_id: UUID
    ) -> Sequence[Invitacion]: ...

    async def invitacion_por_token(self, token_hash: str) -> Invitacion | None: ...

    async def contar_propuestas(self, conjunto_id: UUID, licitacion_id: UUID) -> int: ...

    async def propuestas(self, conjunto_id: UUID, licitacion_id: UUID) -> Sequence[Propuesta]: ...

    async def propuesta_de(self, invitacion_id: UUID) -> Propuesta | None: ...

    async def guardar_propuesta(
        self,
        invitacion: Invitacion,
        datos: DatosPropuesta,
        archivo_id: UUID,
        ahora: datetime,
    ) -> Propuesta:
        """Crea la propuesta o la reemplaza (sube la versión)."""
        ...

    # -- votación de la justificación -----------------------------------------------------

    async def votos(self, licitacion_id: UUID, ronda: int) -> Sequence[VotoLicitacion]: ...

    async def votar(
        self,
        conjunto_id: UUID,
        licitacion_id: UUID,
        ronda: int,
        consejero_id: UUID,
        decision: DecisionVoto,
        comentario: str | None,
        ahora: datetime,
    ) -> bool:
        """``False`` si el consejero ya votó esta ronda."""
        ...
