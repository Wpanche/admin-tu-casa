"""Utilidades comunes de los repositorios PostgreSQL."""

from collections.abc import Sequence

from psycopg import AsyncConnection
from psycopg.rows import DictRow

Fila = DictRow


class RepositorioBase:
    def __init__(self, conexion: AsyncConnection[Fila]) -> None:
        self._conexion = conexion

    async def _uno(self, sql: str, parametros: Sequence[object] = ()) -> Fila | None:
        cursor = await self._conexion.execute(sql, parametros)
        return await cursor.fetchone()

    async def _uno_obligatorio(self, sql: str, parametros: Sequence[object] = ()) -> Fila:
        fila = await self._uno(sql, parametros)
        if fila is None:
            raise LookupError("La consulta no devolvió filas")
        return fila

    async def _todos(self, sql: str, parametros: Sequence[object] = ()) -> list[Fila]:
        cursor = await self._conexion.execute(sql, parametros)
        return await cursor.fetchall()

    async def _ejecutar(self, sql: str, parametros: Sequence[object] = ()) -> int:
        cursor = await self._conexion.execute(sql, parametros)
        return cursor.rowcount
