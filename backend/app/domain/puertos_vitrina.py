"""Puerto del repositorio de la vitrina pública del conjunto."""

from collections.abc import Sequence
from datetime import datetime
from typing import Protocol
from uuid import UUID

from app.domain.vitrina import DatosVacante, FotoVitrina, Vacante, Vitrina


class RepositorioVitrina(Protocol):
    async def de_conjunto(self, conjunto_id: UUID) -> Vitrina | None: ...

    async def por_direccion(self, direccion_web: str) -> Vitrina | None: ...

    async def direccion_ocupada(self, direccion_web: str, salvo_conjunto: UUID) -> bool: ...

    async def guardar(self, vitrina: Vitrina, usuario_id: UUID, ahora: datetime) -> None: ...

    async def fotos(self, conjunto_id: UUID) -> Sequence[FotoVitrina]: ...

    async def foto(self, conjunto_id: UUID, foto_id: UUID) -> FotoVitrina | None: ...

    async def agregar_foto(
        self,
        conjunto_id: UUID,
        archivo_id: UUID,
        descripcion: str,
        usuario_id: UUID,
        ahora: datetime,
    ) -> FotoVitrina:
        """Agrega la foto al final. Bloquea la vitrina para que dos subidas no compitan por el
        cupo de fotos."""
        ...

    async def contar_fotos(self, conjunto_id: UUID) -> int: ...

    async def quitar_foto(self, conjunto_id: UUID, foto_id: UUID) -> UUID | None:
        """Borra la foto y devuelve el id de su archivo (``None`` si no existía)."""
        ...

    async def ordenar_fotos(self, conjunto_id: UUID, ids: Sequence[UUID]) -> None: ...

    async def cambiar_banner(
        self, conjunto_id: UUID, archivo_id: UUID | None
    ) -> tuple[bool, UUID | None]:
        """Pone (o quita, con ``None``) la imagen de portada. Devuelve si la vitrina existe y el
        archivo de la portada anterior, para borrarlo."""
        ...

    async def vacantes(self, conjunto_id: UUID) -> Sequence[Vacante]: ...

    async def vacante(self, conjunto_id: UUID, vacante_id: UUID) -> Vacante | None: ...

    async def crear_vacante(
        self, conjunto_id: UUID, datos: DatosVacante, usuario_id: UUID, ahora: datetime
    ) -> Vacante: ...

    async def actualizar_vacante(
        self, conjunto_id: UUID, vacante_id: UUID, datos: DatosVacante, ahora: datetime
    ) -> Vacante | None: ...

    async def cerrar_vacante(
        self, conjunto_id: UUID, vacante_id: UUID, ahora: datetime
    ) -> bool: ...
