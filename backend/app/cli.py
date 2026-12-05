"""Comandos de operación.

    python -m app.cli migrar
    python -m app.cli crear-super-admin --email persona@dominio --nombre "Nombre Apellido"
    python -m app.cli tareas-periodicas
    python -m app.cli worker
    python -m app.cli generar-cartera --conjunto <id> --periodo AAAA-MM
    python -m app.cli recalcular-mora
    python -m app.cli llaves-vapid
    python -m app.cli evaluar-fraude --casos casos.json [--con-ia --limite-usd 1]
    python -m app.cli probar-factus --credenciales cuenta.json [--emitir --total 11900
        --descripcion "Prueba" --iva 19 --rango <id>]

Los datos los da quien opera; el código no contiene datos de ningún usuario.
"""

import argparse
import asyncio
import base64
import json
import sys
from collections.abc import Awaitable, Callable
from dataclasses import asdict
from decimal import Decimal
from pathlib import Path
from uuid import UUID, uuid4

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from email_validator import EmailNotValidError, validate_email

from app.api.deps import Dependencias
from app.application.cartera import generar_facturacion, liquidar_intereses
from app.application.evaluacion_fraude import cargar_casos, evaluar
from app.application.usuarios import crear_super_admin
from app.core.config import SettingsFactus, obtener_settings
from app.core.errores import ErrorDominio
from app.domain.enums import MedioPagoFactura, ModoFacturacion, OrigenFactura, TipoAdquiriente
from app.domain.facturacion_electronica import (
    Adquiriente,
    CuentaFacturacion,
    DocumentoPorEnviar,
    TipoResultado,
    cuerpo_factura,
    interpretar,
    referencia_factura,
)
from app.domain.puertos import UnidadDeTrabajo
from app.infrastructure.aws.cola_sqs import ColaSqs
from app.infrastructure.cognito.proveedor import ProveedorIdentidadCognito
from app.infrastructure.db.migrador import migrar
from app.infrastructure.db.pool import crear_pool
from app.infrastructure.facturacion.factus import ProveedorFactus
from app.infrastructure.repositories.postgres import UnidadDeTrabajoPostgres
from app.main import (
    analizador_ia,
    contrato_openapi,
    dependencias_de_produccion,
    ejecutar_tareas_periodicas,
    en_transaccion,
)
from app.worker import ejecutar_worker

DIRECTORIO_MIGRACIONES = Path(__file__).resolve().parent.parent / "migrations"


def _migrar() -> int:
    aplicadas = migrar(obtener_settings().dsn, DIRECTORIO_MIGRACIONES)
    print("Migraciones aplicadas:", ", ".join(aplicadas) if aplicadas else "ninguna pendiente")
    return 0


async def _crear_super_admin(email: str, nombre: str) -> int:
    settings = obtener_settings()
    proveedor = ProveedorIdentidadCognito(settings.aws_region, settings.cognito_user_pool_id)
    pool = crear_pool(settings.dsn, 1, 1, settings.zona_horaria)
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


async def _con_dependencias(
    trabajo: Callable[[Dependencias, UnidadDeTrabajo], Awaitable[object]],
) -> int:
    """Ejecuta un comando de operación en una transacción e imprime su resultado."""
    dependencias = dependencias_de_produccion(obtener_settings())
    await dependencias.pool.open(wait=True)
    resultado: list[object] = []

    async def ejecutar(uow: UnidadDeTrabajo) -> int:
        resultado.append(await trabajo(dependencias, uow))
        return 0

    try:
        await en_transaccion(dependencias, ejecutar)
    finally:
        await dependencias.pool.close()
    print(resultado[0])
    return 0


def _generar_cartera(conjunto_id: UUID, periodo: str) -> int:
    return asyncio.run(
        _con_dependencias(
            lambda deps, uow: generar_facturacion(
                uow, deps.reloj, deps.hoy(), conjunto_id, periodo, None
            )
        )
    )


def _recalcular_mora() -> int:
    return asyncio.run(
        _con_dependencias(
            lambda deps, uow: liquidar_intereses(uow, deps.reloj, deps.hoy(), forzar=True)
        )
    )


async def _worker() -> int:
    settings = obtener_settings()
    dependencias = dependencias_de_produccion(settings)

    def cola(url: str | None) -> ColaSqs | None:
        return ColaSqs(settings.aws_region, url, settings.sqs_endpoint_url) if url else None

    await dependencias.pool.open(wait=True)
    try:
        await ejecutar_worker(
            dependencias,
            cola(settings.sqs_documentos_url),
            cola(settings.sqs_eventos_correo_url),
            settings.worker_espera_segundos,
        )
    finally:
        await dependencias.pool.close()
    return 0


async def _evaluar_fraude(texto: str, base: Path, con_ia: bool, limite_usd: Decimal | None) -> int:
    """Corre el motor sobre un archivo de casos e imprime aciertos y falsas alarmas. Con IA usa
    el modelo configurado en BEDROCK_MODELO (gasta tokens reales)."""
    parametros, cargados = cargar_casos(texto, base)
    analizador = None
    if con_ia:
        analizador = analizador_ia(obtener_settings())
        if analizador is None:
            print("Configura BEDROCK_MODELO y sus precios para evaluar con IA", file=sys.stderr)
            return 2
    metricas = await evaluar(parametros, cargados, analizador, limite_usd)
    print(json.dumps(metricas.como_dict(), ensure_ascii=False, indent=2))
    return 0


_CAMPOS_FACTUS = ("clientId", "clientSecret", "usuario", "contrasena")


def _cuenta_factus(archivo: Path) -> CuentaFacturacion:
    """Lee las credenciales de un archivo JSON local (nunca se guardan en el código)."""
    datos = json.loads(archivo.read_text(encoding="utf-8"))
    faltantes = [c for c in _CAMPOS_FACTUS if not str(datos.get(c) or "").strip()]
    if faltantes:
        raise ValueError(f"Faltan en el archivo de credenciales: {', '.join(faltantes)}")
    return CuentaFacturacion(
        modo=ModoFacturacion(str(datos.get("modo") or ModoFacturacion.PRUEBAS.value)),
        referencia=f"cli:{archivo.name}",
        client_id=str(datos["clientId"]),
        client_secret=str(datos["clientSecret"]),
        usuario=str(datos["usuario"]),
        contrasena=str(datos["contrasena"]),
    )


async def _probar_factus(
    archivo: Path,
    emitir: bool,
    total: int | None,
    descripcion: str | None,
    iva: Decimal | None,
    rango: int | None,
) -> int:
    """Prueba una cuenta de Factus: lista los rangos de numeración y, con ``--emitir``, envía
    una factura de consumidor final al ambiente de pruebas e imprime la respuesta."""
    settings = SettingsFactus()
    cuenta = _cuenta_factus(archivo)
    proveedor = ProveedorFactus(
        settings.factus_url_pruebas,
        settings.factus_url_produccion,
        settings.factus_timeout_segundos,
    )
    rangos = {
        documento: [asdict(r) for r in await proveedor.rangos(cuenta, documento)]
        for documento in ("21", "22")
    }
    print(json.dumps({"rangos": rangos}, ensure_ascii=False, indent=2, default=str))
    if not emitir:
        return 0
    if cuenta.modo != ModoFacturacion.PRUEBAS:
        print("Solo se emiten facturas de prueba en el ambiente de PRUEBAS", file=sys.stderr)
        return 2
    if total is None or not descripcion or iva is None:
        print("Indica --total, --descripcion e --iva para emitir", file=sys.stderr)
        return 2
    documento = DocumentoPorEnviar(
        referencia=referencia_factura(uuid4(), 0),
        origen=OrigenFactura.OTRO_INGRESO_GRAVADO,
        descripcion=descripcion,
        adquiriente=Adquiriente(TipoAdquiriente.CONSUMIDOR_FINAL),
        total=total,
        porcentaje_iva=iva,
        medio_pago=MedioPagoFactura.EFECTIVO,
    )
    respuesta = await proveedor.emitir_factura(cuenta, cuerpo_factura(documento, rango))
    resultado = interpretar(respuesta)
    if resultado.tipo in {TipoResultado.RECHAZADO, TipoResultado.BLOQUEADO}:
        # Un documento rechazado bloquea los siguientes envíos de la cuenta.
        await proveedor.eliminar_factura(cuenta, documento.referencia)
    print(
        json.dumps(
            {
                "referencia": documento.referencia,
                "resultado": resultado.tipo.value,
                "numero": resultado.numero,
                "cufe": resultado.cufe,
                "urlPublica": resultado.url_publica,
                "respuesta": resultado.respuesta(),
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


def _base64url(datos: bytes) -> str:
    return base64.urlsafe_b64encode(datos).rstrip(b"=").decode("ascii")


def _llaves_vapid() -> int:
    """Genera un par de llaves P-256 para Web Push. La privada va a Secrets Manager."""
    privada = ec.generate_private_key(ec.SECP256R1())
    publica = privada.public_key().public_bytes(
        serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
    )
    numero = privada.private_numbers().private_value.to_bytes(32, "big")
    print(json.dumps({"llavePublica": _base64url(publica), "llavePrivada": _base64url(numero)}))
    return 0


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
        help="Vence solicitudes y visitas, envía recordatorios, cierra arriendos, anonimiza "
        "visitantes y despacha correos",
    )
    comandos.add_parser("llaves-vapid", help="Genera las llaves VAPID para notificaciones push")
    comandos.add_parser(
        "worker", help="Genera documentos PDF, registra entregas de SES y despacha correos"
    )
    cartera = comandos.add_parser(
        "generar-cartera", help="Genera las cuentas de cobro de un periodo (idempotente)"
    )
    cartera.add_argument("--conjunto", required=True, type=UUID)
    cartera.add_argument("--periodo", required=True)
    comandos.add_parser(
        "recalcular-mora", help="Vuelve a liquidar hoy los intereses de mora de todos los conjuntos"
    )
    evaluacion = comandos.add_parser(
        "evaluar-fraude",
        help="Mide aciertos y falsas alarmas del motor de fraude con un archivo de casos",
    )
    evaluacion.add_argument("--casos", required=True, type=Path)
    evaluacion.add_argument("--con-ia", action="store_true")
    evaluacion.add_argument("--limite-usd", type=Decimal, help="Costo máximo por caso con IA")
    factus = comandos.add_parser(
        "probar-factus",
        help="Prueba una cuenta de Factus (rangos de numeración y, opcionalmente, una factura)",
    )
    factus.add_argument(
        "--credenciales",
        required=True,
        type=Path,
        help="JSON local con modo, clientId, clientSecret, usuario y contrasena",
    )
    factus.add_argument("--emitir", action="store_true", help="Emite una factura de prueba")
    factus.add_argument("--total", type=int, help="Valor con IVA incluido, en pesos")
    factus.add_argument("--descripcion")
    factus.add_argument("--iva", type=Decimal, help="Porcentaje de IVA de la factura")
    factus.add_argument("--rango", type=int, help="Id del rango de numeración de facturas")
    args = parser.parse_args(argumentos)

    simples: dict[str, Callable[[], int]] = {
        "migrar": _migrar,
        "llaves-vapid": _llaves_vapid,
        "tareas-periodicas": lambda: asyncio.run(_tareas_periodicas()),
        "worker": lambda: asyncio.run(_worker()),
        "recalcular-mora": _recalcular_mora,
        "generar-cartera": lambda: _generar_cartera(args.conjunto, args.periodo),
    }
    if args.comando in simples:
        return simples[args.comando]()
    if args.comando == "evaluar-fraude":
        if args.con_ia and args.limite_usd is None:
            parser.error("Con --con-ia indica --limite-usd")
        texto = args.casos.read_text(encoding="utf-8")
        return asyncio.run(_evaluar_fraude(texto, args.casos.parent, args.con_ia, args.limite_usd))
    if args.comando == "probar-factus":
        try:
            return asyncio.run(
                _probar_factus(
                    args.credenciales,
                    args.emitir,
                    args.total,
                    args.descripcion,
                    args.iva,
                    args.rango,
                )
            )
        except (ErrorDominio, ValueError, OSError) as error:
            print(getattr(error, "mensaje", None) or str(error), file=sys.stderr)
            return 1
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
