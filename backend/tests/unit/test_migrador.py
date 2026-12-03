from pathlib import Path

import psycopg
import pytest

from app.infrastructure.db.migrador import ErrorMigracion, leer_migraciones, migrar
from tests.conftest import MIGRACIONES


def test_migraciones_del_repositorio_tienen_nombres_validos() -> None:
    migraciones = leer_migraciones(MIGRACIONES)
    assert migraciones, "Debe existir al menos la migración del núcleo"
    assert [m.version for m in migraciones] == sorted(m.version for m in migraciones)


def test_volver_a_migrar_no_aplica_nada(dsn: str) -> None:
    assert migrar(dsn, MIGRACIONES) == []


def test_detecta_una_migracion_aplicada_que_cambio(dsn: str, tmp_path: Path) -> None:
    with psycopg.connect(dsn, autocommit=True) as conexion:
        conexion.execute("DROP SCHEMA IF EXISTS prueba_migrador CASCADE")
        conexion.execute("CREATE SCHEMA prueba_migrador")
    dsn_aislado = f"{dsn}{'&' if '?' in dsn else '?'}options=-csearch_path%3Dprueba_migrador"
    archivo = tmp_path / "0001_tabla.sql"
    archivo.write_text("CREATE TABLE ejemplo (id int);", encoding="utf-8")
    assert migrar(dsn_aislado, tmp_path) == ["0001_tabla.sql"]
    archivo.write_text("CREATE TABLE ejemplo (id bigint);", encoding="utf-8")
    try:
        with pytest.raises(ErrorMigracion):
            migrar(dsn_aislado, tmp_path)
    finally:
        with psycopg.connect(dsn, autocommit=True) as conexion:
            conexion.execute("DROP SCHEMA prueba_migrador CASCADE")


def test_rechaza_nombres_invalidos(tmp_path: Path) -> None:
    (tmp_path / "sin_version.sql").write_text("SELECT 1;", encoding="utf-8")
    with pytest.raises(ErrorMigracion):
        leer_migraciones(tmp_path)
