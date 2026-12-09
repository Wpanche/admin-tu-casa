"""Repositorio PostgreSQL de los anuncios de unidades en arriendo y en venta."""

from collections.abc import Sequence
from datetime import datetime
from uuid import UUID

from app.domain.anuncios import (
    Anuncio,
    DatosAnuncio,
    EstadoAnuncio,
    FotoAnuncio,
    TipoAnuncio,
)
from app.domain.enums import TipoUnidad
from app.infrastructure.repositories.base import ETIQUETA_UNIDAD, Fila, RepositorioBase

_CONSULTA = f"""
    SELECT a.*, un.tipo AS tipo_unidad, {ETIQUETA_UNIDAD},
           u.nombre_completo AS publicado_por_nombre
      FROM anuncios_unidad a
      JOIN unidades un ON un.id = a.unidad_id
      JOIN usuarios u ON u.id = a.publicado_por_id
"""

# El autor sigue siendo propietario activo de la unidad (con las mismas fechas que usa el acceso
# al portal): si la vendió, el anuncio deja de verse.
_AUTOR_PROPIETARIO = """
    EXISTS (SELECT 1 FROM membresias m
             WHERE m.usuario_id = a.publicado_por_id AND m.unidad_id = a.unidad_id
               AND m.conjunto_id = a.conjunto_id AND m.rol = 'RESIDENT'
               AND m.tipo_residente = 'PROPIETARIO' AND m.activo
               AND m.fecha_inicio <= current_date
               AND (m.fecha_fin IS NULL OR m.fecha_fin >= current_date))
"""

_COLUMNAS_DATOS = (
    "titulo, descripcion, precio, area_m2, habitaciones, banos, parqueaderos, "
    "contacto_nombre, telefono, correo"
)


def _valores(d: DatosAnuncio) -> tuple[object, ...]:
    return (
        d.titulo,
        d.descripcion,
        d.precio,
        d.area_m2,
        d.habitaciones,
        d.banos,
        d.parqueaderos,
        d.contacto_nombre,
        d.telefono,
        d.correo,
    )


def _anuncio(f: Fila) -> Anuncio:
    return Anuncio(
        id=f["id"],
        conjunto_id=f["conjunto_id"],
        unidad_id=f["unidad_id"],
        unidad_etiqueta=f["unidad_etiqueta"],
        tipo_unidad=TipoUnidad(f["tipo_unidad"]),
        tipo=TipoAnuncio(f["tipo"]),
        publicado_por_id=f["publicado_por_id"],
        publicado_por_nombre=f["publicado_por_nombre"],
        datos=DatosAnuncio(
            titulo=f["titulo"],
            descripcion=f["descripcion"],
            precio=int(f["precio"]),
            area_m2=f["area_m2"],
            habitaciones=f["habitaciones"],
            banos=f["banos"],
            parqueaderos=f["parqueaderos"],
            contacto_nombre=f["contacto_nombre"],
            telefono=f["telefono"],
            correo=f["correo"],
        ),
        estado=EstadoAnuncio(f["estado"]),
        motivo_rechazo=f["motivo_rechazo"],
        motivo_retiro=f["motivo_retiro"],
        revisado_en=f["revisado_en"],
        vence_en=f["vence_en"],
        retirado_en=f["retirado_en"],
        creado_en=f["creado_en"],
        actualizado_en=f["actualizado_en"],
    )


def _foto(f: Fila) -> FotoAnuncio:
    return FotoAnuncio(
        id=f["id"],
        anuncio_id=f["anuncio_id"],
        archivo_id=f["archivo_id"],
        descripcion=f["descripcion"],
        orden=f["orden"],
    )


class RepositorioAnunciosPostgres(RepositorioBase):
    async def crear(
        self,
        conjunto_id: UUID,
        unidad_id: UUID,
        tipo: TipoAnuncio,
        usuario_id: UUID,
        datos: DatosAnuncio,
        ahora: datetime,
    ) -> UUID | None:
        # El índice único parcial impide un segundo anuncio vigente de la unidad y el tipo.
        fila = await self._uno(
            f"""
            INSERT INTO anuncios_unidad (conjunto_id, unidad_id, tipo, publicado_por_id,
                                         {_COLUMNAS_DATOS}, creado_en, actualizado_en)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT DO NOTHING
            RETURNING id
            """,
            (conjunto_id, unidad_id, tipo, usuario_id, *_valores(datos), ahora, ahora),
        )
        return fila["id"] if fila else None

    async def anuncio(
        self, conjunto_id: UUID, anuncio_id: UUID, *, bloquear: bool = False
    ) -> Anuncio | None:
        if bloquear:
            await self._ejecutar(
                "SELECT 1 FROM anuncios_unidad WHERE conjunto_id = %s AND id = %s FOR UPDATE",
                (conjunto_id, anuncio_id),
            )
        fila = await self._uno(
            f"{_CONSULTA} WHERE a.conjunto_id = %s AND a.id = %s", (conjunto_id, anuncio_id)
        )
        return _anuncio(fila) if fila else None

    async def listar(self, conjunto_id: UUID) -> Sequence[Anuncio]:
        filas = await self._todos(
            f"{_CONSULTA} WHERE a.conjunto_id = %s ORDER BY a.actualizado_en DESC",
            (conjunto_id,),
        )
        return [_anuncio(f) for f in filas]

    async def de_usuario(self, conjunto_id: UUID, usuario_id: UUID) -> Sequence[Anuncio]:
        filas = await self._todos(
            f"{_CONSULTA} WHERE a.conjunto_id = %s AND a.publicado_por_id = %s "
            "ORDER BY a.actualizado_en DESC",
            (conjunto_id, usuario_id),
        )
        return [_anuncio(f) for f in filas]

    async def retirar_de_exautores(
        self, conjunto_id: UUID, unidad_id: UUID, tipo: TipoAnuncio, motivo: str, ahora: datetime
    ) -> int:
        filas = await self._todos(
            f"""
            UPDATE anuncios_unidad a
               SET estado = 'RETIRADO', motivo_retiro = %s, retirado_en = %s,
                   actualizado_en = %s
             WHERE a.conjunto_id = %s AND a.unidad_id = %s AND a.tipo = %s
               AND a.estado IN ('PENDIENTE', 'APROBADO') AND NOT {_AUTOR_PROPIETARIO}
            RETURNING a.id
            """,
            (motivo, ahora, ahora, conjunto_id, unidad_id, tipo),
        )
        return len(filas)

    async def autor_es_propietario(self, conjunto_id: UUID, anuncio_id: UUID) -> bool:
        fila = await self._uno(
            f"SELECT 1 FROM anuncios_unidad a WHERE a.conjunto_id = %s AND a.id = %s "
            f"AND {_AUTOR_PROPIETARIO}",
            (conjunto_id, anuncio_id),
        )
        return fila is not None

    async def hay_vigente(
        self, unidad_id: UUID, tipo: TipoAnuncio, salvo_id: UUID | None = None
    ) -> bool:
        fila = await self._uno(
            """
            SELECT 1 FROM anuncios_unidad
             WHERE unidad_id = %s AND tipo = %s AND estado IN ('PENDIENTE', 'APROBADO')
               AND id IS DISTINCT FROM %s
            """,
            (unidad_id, tipo, salvo_id),
        )
        return fila is not None

    async def actualizar(
        self, conjunto_id: UUID, anuncio_id: UUID, datos: DatosAnuncio, ahora: datetime
    ) -> None:
        await self._ejecutar(
            """
            UPDATE anuncios_unidad
               SET titulo = %s, descripcion = %s, precio = %s, area_m2 = %s,
                   habitaciones = %s, banos = %s, parqueaderos = %s, contacto_nombre = %s,
                   telefono = %s, correo = %s, actualizado_en = %s
             WHERE conjunto_id = %s AND id = %s
            """,
            (*_valores(datos), ahora, conjunto_id, anuncio_id),
        )
        await self.a_revision(conjunto_id, anuncio_id, ahora)

    async def a_revision(self, conjunto_id: UUID, anuncio_id: UUID, ahora: datetime) -> None:
        await self._ejecutar(
            """
            UPDATE anuncios_unidad
               SET estado = 'PENDIENTE', motivo_rechazo = NULL, revisado_por_id = NULL,
                   revisado_en = NULL, vence_en = NULL, actualizado_en = %s
             WHERE conjunto_id = %s AND id = %s AND estado <> 'RETIRADO'
            """,
            (ahora, conjunto_id, anuncio_id),
        )

    async def aprobar(
        self,
        conjunto_id: UUID,
        anuncio_id: UUID,
        usuario_id: UUID,
        vence_en: datetime,
        ahora: datetime,
    ) -> None:
        await self._ejecutar(
            """
            UPDATE anuncios_unidad
               SET estado = 'APROBADO', revisado_por_id = %s, revisado_en = %s, vence_en = %s,
                   actualizado_en = %s
             WHERE conjunto_id = %s AND id = %s
            """,
            (usuario_id, ahora, vence_en, ahora, conjunto_id, anuncio_id),
        )

    async def rechazar(
        self, conjunto_id: UUID, anuncio_id: UUID, usuario_id: UUID, motivo: str, ahora: datetime
    ) -> None:
        await self._ejecutar(
            """
            UPDATE anuncios_unidad
               SET estado = 'RECHAZADO', motivo_rechazo = %s, revisado_por_id = %s,
                   revisado_en = %s, vence_en = NULL, actualizado_en = %s
             WHERE conjunto_id = %s AND id = %s
            """,
            (motivo, usuario_id, ahora, ahora, conjunto_id, anuncio_id),
        )

    async def retirar(
        self,
        conjunto_id: UUID,
        anuncio_id: UUID,
        usuario_id: UUID,
        motivo: str | None,
        ahora: datetime,
    ) -> None:
        await self._ejecutar(
            """
            UPDATE anuncios_unidad
               SET estado = 'RETIRADO', motivo_retiro = %s, retirado_por_id = %s,
                   retirado_en = %s, actualizado_en = %s
             WHERE conjunto_id = %s AND id = %s
            """,
            (motivo, usuario_id, ahora, ahora, conjunto_id, anuncio_id),
        )

    async def renovar(
        self, conjunto_id: UUID, anuncio_id: UUID, vence_en: datetime, ahora: datetime
    ) -> None:
        await self._ejecutar(
            "UPDATE anuncios_unidad SET vence_en = %s, actualizado_en = %s "
            "WHERE conjunto_id = %s AND id = %s",
            (vence_en, ahora, conjunto_id, anuncio_id),
        )

    async def fotos(self, conjunto_id: UUID, anuncio_ids: Sequence[UUID]) -> Sequence[FotoAnuncio]:
        if not anuncio_ids:
            return []
        filas = await self._todos(
            "SELECT * FROM anuncio_fotos WHERE conjunto_id = %s AND anuncio_id = ANY(%s) "
            "ORDER BY anuncio_id, orden, creado_en",
            (conjunto_id, list(anuncio_ids)),
        )
        return [_foto(f) for f in filas]

    async def foto(self, conjunto_id: UUID, anuncio_id: UUID, foto_id: UUID) -> FotoAnuncio | None:
        fila = await self._uno(
            "SELECT * FROM anuncio_fotos WHERE conjunto_id = %s AND anuncio_id = %s AND id = %s",
            (conjunto_id, anuncio_id, foto_id),
        )
        return _foto(fila) if fila else None

    async def contar_fotos(self, anuncio_id: UUID) -> int:
        fila = await self._uno_obligatorio(
            "SELECT count(*) AS n FROM anuncio_fotos WHERE anuncio_id = %s", (anuncio_id,)
        )
        return int(fila["n"])

    async def agregar_foto(
        self,
        conjunto_id: UUID,
        anuncio_id: UUID,
        archivo_id: UUID,
        descripcion: str,
        ahora: datetime,
    ) -> None:
        await self._ejecutar(
            """
            INSERT INTO anuncio_fotos (conjunto_id, anuncio_id, archivo_id, descripcion, orden,
                                       creado_en)
            SELECT %s, %s, %s, %s, COALESCE(max(orden) + 1, 0), %s
              FROM anuncio_fotos WHERE anuncio_id = %s
            """,
            (conjunto_id, anuncio_id, archivo_id, descripcion, ahora, anuncio_id),
        )

    async def quitar_foto(self, conjunto_id: UUID, anuncio_id: UUID, foto_id: UUID) -> UUID | None:
        fila = await self._uno(
            "DELETE FROM anuncio_fotos WHERE conjunto_id = %s AND anuncio_id = %s AND id = %s "
            "RETURNING archivo_id",
            (conjunto_id, anuncio_id, foto_id),
        )
        return fila["archivo_id"] if fila else None

    async def publicos(self, conjunto_id: UUID, ahora: datetime) -> Sequence[Anuncio]:
        filas = await self._todos(
            f"""{_CONSULTA}
             WHERE a.conjunto_id = %s AND a.estado = 'APROBADO' AND a.vence_en > %s
               AND {_AUTOR_PROPIETARIO}
             ORDER BY a.revisado_en DESC
            """,
            (conjunto_id, ahora),
        )
        return [_anuncio(f) for f in filas]
