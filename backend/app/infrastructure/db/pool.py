from psycopg import AsyncConnection
from psycopg.rows import DictRow, dict_row
from psycopg_pool import AsyncConnectionPool

Pool = AsyncConnectionPool[AsyncConnection[DictRow]]


def crear_pool(dsn: str, minimo: int, maximo: int, zona_horaria: str) -> Pool:
    """Pool de conexiones en la zona horaria de operación.

    Así ``current_date``, los valores por defecto de las fechas y las fechas que devuelve la
    base coinciden con el "hoy" de la aplicación, también entre la medianoche UTC y la local.
    """
    return AsyncConnectionPool(
        conninfo=dsn,
        connection_class=AsyncConnection[DictRow],
        min_size=minimo,
        max_size=maximo,
        kwargs={
            "row_factory": dict_row,
            "autocommit": False,
            "options": f"-c TimeZone={zona_horaria}",
        },
        open=False,
    )
