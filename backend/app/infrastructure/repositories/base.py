"""Utilidades comunes de los repositorios PostgreSQL."""

from collections.abc import Mapping, Sequence
from datetime import date
from uuid import UUID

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

    def historial(
        self,
        columna_unidad: str,
        columna_fecha: str,
        desde: Mapping[UUID, date | None],
        *,
        propias: tuple[str, UUID] | None = None,
    ) -> None:
        """Solo filas de las unidades dadas creadas desde su fecha (``None``: sin límite).

        ``columna_fecha`` es un ``timestamptz``: la fecha se compara a la medianoche en la zona
        horaria de la sesión, que es la del conjunto. ``propias`` (columna, usuario): también
        las filas de esas unidades que son de ese usuario, aunque sean anteriores."""
        unidades = list(desde)
        propia = ""
        parametros: list[object] = [unidades, [desde[u] for u in unidades]]
        if propias is not None:
            propia = f" OR {propias[0]} = %s"
            parametros.append(propias[1])
        self.y(
            f"EXISTS (SELECT 1 FROM unnest(%s::uuid[], %s::date[]) AS h(unidad_id, desde) "
            f"WHERE h.unidad_id = {columna_unidad} "
            f"AND (h.desde IS NULL OR {columna_fecha} >= h.desde{propia}))",
            *parametros,
        )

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
