"""Puerto del repositorio de anuncios de unidades en arriendo y en venta."""

from collections.abc import Sequence
from datetime import datetime
from typing import Protocol
from uuid import UUID

from app.domain.anuncios import Anuncio, DatosAnuncio, FotoAnuncio, TipoAnuncio


class RepositorioAnuncios(Protocol):
    async def crear(
        self,
        conjunto_id: UUID,
        unidad_id: UUID,
        tipo: TipoAnuncio,
        usuario_id: UUID,
        datos: DatosAnuncio,
        ahora: datetime,
    ) -> UUID | None:
        """``None`` si la unidad ya tiene un anuncio vigente de ese tipo."""
        ...

    async def anuncio(
        self, conjunto_id: UUID, anuncio_id: UUID, *, bloquear: bool = False
    ) -> Anuncio | None: ...

    async def listar(self, conjunto_id: UUID) -> Sequence[Anuncio]: ...

    async def de_usuario(self, conjunto_id: UUID, usuario_id: UUID) -> Sequence[Anuncio]: ...

    async def retirar_de_exautores(
        self, conjunto_id: UUID, unidad_id: UUID, tipo: TipoAnuncio, motivo: str, ahora: datetime
    ) -> int:
        """Retira los anuncios vigentes de la unidad y el tipo cuyo autor ya no es propietario
        activo (vendió): no deben bloquear al nuevo propietario ni reaparecer."""
        ...

    async def autor_es_propietario(self, conjunto_id: UUID, anuncio_id: UUID) -> bool: ...

    async def hay_vigente(
        self, unidad_id: UUID, tipo: TipoAnuncio, salvo_id: UUID | None = None
    ) -> bool:
        """Si la unidad tiene otro anuncio por revisar o aprobado de ese tipo."""
        ...

    async def actualizar(
        self, conjunto_id: UUID, anuncio_id: UUID, datos: DatosAnuncio, ahora: datetime
    ) -> None:
        """Guarda los cambios y lo devuelve a revisión."""
        ...

    async def a_revision(self, conjunto_id: UUID, anuncio_id: UUID, ahora: datetime) -> None: ...

    async def aprobar(
        self,
        conjunto_id: UUID,
        anuncio_id: UUID,
        usuario_id: UUID,
        vence_en: datetime,
        ahora: datetime,
    ) -> None: ...

    async def rechazar(
        self, conjunto_id: UUID, anuncio_id: UUID, usuario_id: UUID, motivo: str, ahora: datetime
    ) -> None: ...

    async def retirar(
        self,
        conjunto_id: UUID,
        anuncio_id: UUID,
        usuario_id: UUID,
        motivo: str | None,
        ahora: datetime,
    ) -> None: ...

    async def renovar(
        self, conjunto_id: UUID, anuncio_id: UUID, vence_en: datetime, ahora: datetime
    ) -> None: ...

    async def fotos(self, conjunto_id: UUID, anuncio_ids: Sequence[UUID]) -> Sequence[FotoAnuncio]:
        """Fotos de varios anuncios, en orden."""
        ...

    async def foto(
        self, conjunto_id: UUID, anuncio_id: UUID, foto_id: UUID
    ) -> FotoAnuncio | None: ...

    async def contar_fotos(self, anuncio_id: UUID) -> int: ...

    async def agregar_foto(
        self,
        conjunto_id: UUID,
        anuncio_id: UUID,
        archivo_id: UUID,
        descripcion: str,
        ahora: datetime,
    ) -> None: ...

    async def quitar_foto(self, conjunto_id: UUID, anuncio_id: UUID, foto_id: UUID) -> UUID | None:
        """Quita la foto y devuelve el id del archivo (``None`` si no existe)."""
        ...

    async def publicos(self, conjunto_id: UUID, ahora: datetime) -> Sequence[Anuncio]:
        """Aprobados, sin vencer y cuyo autor sigue siendo propietario de la unidad."""
        ...
