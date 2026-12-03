"""Ejecutor de migraciones SQL versionadas.

- Aplica en orden los archivos ``NNNN_nombre.sql`` que aún no estén en
  ``schema_migrations``, cada uno en su propia transacción.
- Guarda el checksum de cada archivo: si un archivo ya aplicado cambia,
  se detiene con un error en lugar de dejar la base en un estado dudoso.
- Usa un bloqueo consultivo para que dos procesos no migren a la vez.
"""

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path

import psycopg

_PATRON = re.compile(r"^(\d{4})_[a-z0-9_]+\.sql$")
_LLAVE_BLOQUEO = 7_405_118_301  # Identificador del bloqueo consultivo de migraciones.


class ErrorMigracion(Exception):
    pass


@dataclass(frozen=True, slots=True)
class Migracion:
    version: str
    nombre: str
    sql: str

    @property
    def checksum(self) -> str:
        return hashlib.sha256(self.sql.encode("utf-8")).hexdigest()


def leer_migraciones(directorio: Path) -> list[Migracion]:
    migraciones: list[Migracion] = []
    for archivo in sorted(directorio.glob("*.sql")):
        coincidencia = _PATRON.match(archivo.name)
        if coincidencia is None:
            raise ErrorMigracion(f"Nombre de migración inválido: {archivo.name}")
        migraciones.append(
            Migracion(coincidencia.group(1), archivo.name, archivo.read_text(encoding="utf-8"))
        )
    versiones = [m.version for m in migraciones]
    if len(versiones) != len(set(versiones)):
        raise ErrorMigracion("Hay versiones de migración repetidas")
    return migraciones


def migrar(dsn: str, directorio: Path) -> list[str]:
    """Aplica las migraciones pendientes y devuelve los nombres aplicados."""
    migraciones = leer_migraciones(directorio)
    aplicadas: list[str] = []
    with psycopg.connect(dsn, autocommit=True) as conexion:
        conexion.execute("SELECT pg_advisory_lock(%s)", (_LLAVE_BLOQUEO,))
        try:
            conexion.execute(
                """
                CREATE TABLE IF NOT EXISTS schema_migrations (
                    version     text PRIMARY KEY,
                    nombre      text NOT NULL,
                    checksum    text NOT NULL,
                    aplicada_en timestamptz NOT NULL DEFAULT now()
                )
                """
            )
            registradas = {
                fila[0]: fila[1]
                for fila in conexion.execute("SELECT version, checksum FROM schema_migrations")
            }
            for migracion in migraciones:
                checksum = registradas.get(migracion.version)
                if checksum is not None:
                    if checksum != migracion.checksum:
                        raise ErrorMigracion(
                            f"La migración {migracion.nombre} cambió después de aplicarse"
                        )
                    continue
                with conexion.transaction():
                    conexion.execute(migracion.sql.encode("utf-8"))
                    conexion.execute(
                        "INSERT INTO schema_migrations (version, nombre, checksum) "
                        "VALUES (%s, %s, %s)",
                        (migracion.version, migracion.nombre, migracion.checksum),
                    )
                aplicadas.append(migracion.nombre)
        finally:
            conexion.execute("SELECT pg_advisory_unlock(%s)", (_LLAVE_BLOQUEO,))
    return aplicadas
