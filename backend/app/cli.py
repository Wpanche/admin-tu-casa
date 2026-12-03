"""Comandos de operación.

    python -m app.cli migrar
    python -m app.cli crear-super-admin --email persona@dominio --nombre "Nombre Apellido"
    python -m app.cli tareas-periodicas

Los datos los da quien opera; el código no contiene datos de ningún usuario.
"""

import argparse
import asyncio
import json
import sys
from pathlib import Path

from email_validator import EmailNotValidError, validate_email

from app.application.usuarios import crear_super_admin
from app.core.config import obtener_settings
from app.infrastructure.cognito.proveedor import ProveedorIdentidadCognito
from app.infrastructure.db.migrador import migrar
from app.infrastructure.db.pool import crear_pool
from app.infrastructure.repositories.postgres import UnidadDeTrabajoPostgres
from app.main import (
    contrato_openapi,
    dependencias_de_produccion,
    ejecutar_tareas_periodicas,
)

DIRECTORIO_MIGRACIONES = Path(__file__).resolve().parent.parent / "migrations"


def _migrar() -> int:
    aplicadas = migrar(obtener_settings().dsn, DIRECTORIO_MIGRACIONES)
    print("Migraciones aplicadas:", ", ".join(aplicadas) if aplicadas else "ninguna pendiente")
    return 0


async def _crear_super_admin(email: str, nombre: str) -> int:
    settings = obtener_settings()
    proveedor = ProveedorIdentidadCognito(settings.aws_region, settings.cognito_user_pool_id)
    pool = crear_pool(settings.dsn, 1, 1)
    await pool.open(wait=True)
    try:
        async with pool.connection() as conexion, conexion.transaction():
            usuario = await crear_super_admin(
                UnidadDeTrabajoPostgres(conexion), proveedor, email, nombre
            )
    finally:
        await pool.close()
    print(f"SUPER_ADMIN registrado: {usuario.email}. Cognito envió la invitación por correo.")
    return 0


async def _tareas_periodicas() -> int:
    dependencias = dependencias_de_produccion(obtener_settings())
    await dependencias.pool.open(wait=True)
    try:
        resultado = await ejecutar_tareas_periodicas(dependencias)
    finally:
        await dependencias.pool.close()
    print(json.dumps(resultado, ensure_ascii=False))
    return 1 if any(valor < 0 for valor in resultado.values()) else 0


def main(argumentos: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    comandos = parser.add_subparsers(dest="comando", required=True)
    comandos.add_parser("migrar", help="Aplica las migraciones SQL pendientes")
    openapi = comandos.add_parser("openapi", help="Escribe el contrato OpenAPI en un archivo")
    openapi.add_argument("--salida", required=True, type=Path)
    super_admin = comandos.add_parser("crear-super-admin", help="Registra un SUPER_ADMIN")
    super_admin.add_argument("--email", required=True)
    super_admin.add_argument("--nombre", required=True)
    comandos.add_parser(
        "tareas-periodicas",
        help="Vence solicitudes, envía recordatorios, cierra arriendos y despacha correos",
    )
    args = parser.parse_args(argumentos)

    if args.comando == "migrar":
        return _migrar()
    if args.comando == "tareas-periodicas":
        return asyncio.run(_tareas_periodicas())
    if args.comando == "openapi":
        args.salida.write_text(
            json.dumps(contrato_openapi(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        return 0
    try:
        email = validate_email(args.email, check_deliverability=False).normalized
    except EmailNotValidError as error:
        parser.error(str(error))
    if not args.nombre.strip():
        parser.error("El nombre no puede estar vacío")
    return asyncio.run(_crear_super_admin(email, args.nombre.strip()))


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
