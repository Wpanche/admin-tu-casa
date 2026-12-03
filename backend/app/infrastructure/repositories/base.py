"""Utilidades comunes de los repositorios PostgreSQL."""

from collections.abc import Mapping, Sequence

from psycopg import AsyncConnection
from psycopg.rows import DictRow

Fila = DictRow
Parametros = Sequence[object] | Mapping[str, object]

# Etiqueta legible de la unidad (requiere el alias ``un`` para la tabla unidades).
ETIQUETA_UNIDAD = "btrim(un.torre_bloque || ' ' || un.numero) AS unidad_etiqueta"


class Filtros:
    """Arma un WHERE con condiciones fijas y sus parámetros (nunca interpola valores)."""

    def __init__(self, condicion: str, *parametros: object) -> None:
        self.condiciones = [condicion]
        self.parametros: list[object] = list(parametros)

    def y(self, condicion: str, *parametros: object) -> None:
        self.condiciones.append(condicion)
        self.parametros.extend(parametros)

    @property
    def sql(self) -> str:
        return " AND ".join(self.condiciones)


class RepositorioBase:
    def __init__(self, conexion: AsyncConnection[Fila]) -> None:
        self._conexion = conexion

    async def _uno(self, sql: str, parametros: Parametros = ()) -> Fila | None:
        cursor = await self._conexion.execute(sql, parametros)
        return await cursor.fetchone()

    async def _uno_obligatorio(self, sql: str, parametros: Parametros = ()) -> Fila:
        fila = await self._uno(sql, parametros)
        if fila is None:
            raise LookupError("La consulta no devolvió filas")
        return fila

    async def _todos(self, sql: str, parametros: Parametros = ()) -> list[Fila]:
        cursor = await self._conexion.execute(sql, parametros)
        return await cursor.fetchall()

    async def _ejecutar(self, sql: str, parametros: Parametros = ()) -> int:
        cursor = await self._conexion.execute(sql, parametros)
        return cursor.rowcount
