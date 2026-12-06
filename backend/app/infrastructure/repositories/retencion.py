"""Repositorio PostgreSQL de los plazos de retención (migración 0036)."""

from datetime import datetime
from uuid import UUID

from app.domain.retencion import RetencionConjunto, RetencionPlataforma
from app.infrastructure.repositories.base import Fila, RepositorioBase

_COLUMNAS_PLATAFORMA = """
    dias_eventos_domicilios, dias_cuerpo_correos, dias_avisos_push, actualizado_por_id,
    actualizado_en
"""


def _plataforma(fila: Fila) -> RetencionPlataforma:
    return RetencionPlataforma(
        dias_eventos_domicilios=fila["dias_eventos_domicilios"],
        dias_cuerpo_correos=fila["dias_cuerpo_correos"],
        dias_avisos_push=fila["dias_avisos_push"],
        actualizado_por_id=fila["actualizado_por_id"],
        actualizado_en=fila["actualizado_en"],
    )


class RepositorioRetencionPostgres(RepositorioBase):
    async def configuracion(self, conjunto_id: UUID) -> RetencionConjunto:
        fila = await self._uno_obligatorio(
            "SELECT dias_emprendimientos_cerrados FROM configuracion_retencion "
            "WHERE conjunto_id = %s",
            (conjunto_id,),
        )
        return RetencionConjunto(
            conjunto_id=conjunto_id,
            dias_emprendimientos_cerrados=fila["dias_emprendimientos_cerrados"],
        )

    async def guardar_configuracion(self, configuracion: RetencionConjunto) -> None:
        await self._ejecutar(
            "UPDATE configuracion_retencion SET dias_emprendimientos_cerrados = %s "
            "WHERE conjunto_id = %s",
            (configuracion.dias_emprendimientos_cerrados, configuracion.conjunto_id),
        )

    async def plataforma(self, *, bloquear: bool = False) -> RetencionPlataforma:
        # Los valores por defecto son los de la columna en la base, nunca del código.
        await self._ejecutar(
            "INSERT INTO retencion_plataforma DEFAULT VALUES ON CONFLICT (unica) DO NOTHING"
        )
        bloqueo = " FOR UPDATE" if bloquear else ""
        fila = await self._uno_obligatorio(
            f"SELECT {_COLUMNAS_PLATAFORMA} FROM retencion_plataforma{bloqueo}"
        )
        return _plataforma(fila)

    async def guardar_plataforma(
        self, retencion: RetencionPlataforma, usuario_id: UUID, cuando: datetime
    ) -> RetencionPlataforma:
        fila = await self._uno_obligatorio(
            f"""
            UPDATE retencion_plataforma
               SET dias_eventos_domicilios = %(eventos)s, dias_cuerpo_correos = %(correos)s,
                   dias_avisos_push = %(push)s, actualizado_por_id = %(usuario)s,
                   actualizado_en = %(cuando)s
            RETURNING {_COLUMNAS_PLATAFORMA}
            """,
            {
                "eventos": retencion.dias_eventos_domicilios,
                "correos": retencion.dias_cuerpo_correos,
                "push": retencion.dias_avisos_push,
                "usuario": usuario_id,
                "cuando": cuando,
            },
        )
        return _plataforma(fila)
