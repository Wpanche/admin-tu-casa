from psycopg import AsyncConnection
from psycopg.rows import DictRow, dict_row
from psycopg_pool import AsyncConnectionPool

Pool = AsyncConnectionPool[AsyncConnection[DictRow]]


def crear_pool(dsn: str, minimo: int, maximo: int) -> Pool:
    return AsyncConnectionPool(
        conninfo=dsn,
        connection_class=AsyncConnection[DictRow],
        min_size=minimo,
        max_size=maximo,
        kwargs={"row_factory": dict_row, "autocommit": False},
        open=False,
    )
