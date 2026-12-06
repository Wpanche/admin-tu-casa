import os
import uuid
from collections.abc import AsyncIterator, Iterator
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

import httpx
import psycopg
import pytest

from app.api.deps import (
    Dependencias,
    ParametrosCorreo,
    ParametrosPagos,
    ParametrosPorteria,
    ParametrosPush,
)
from app.application.avisos import Avisos
from app.application.domicilios import ParametrosEnvioDomicilios
from app.application.facturacion_electronica import ParametrosEnvio
from app.application.tiempo_real import Difusion
from app.domain.enums import GRUPO_SUPER_ADMIN, Rol, TipoResidente
from app.domain.mensajeria import HOSTS_PUSH_CONOCIDOS
from app.infrastructure.cognito.verificador import VerificadorAccessTokenCognito
from app.infrastructure.db.migrador import migrar
from app.infrastructure.db.oyente import OyenteEventosPostgres
from app.infrastructure.db.pool import Pool, crear_pool
from app.infrastructure.domicilios.contrato_estandar import ContratoEstandar
from app.infrastructure.pdf.generador import GeneradorPdfWeasyprint
from app.infrastructure.reloj import RelojSistema
from app.main import crear_app
from tests.dobles import (
    AlmacenEnMemoria,
    AlmacenSecretosEnMemoria,
    AppDomiciliosEnMemoria,
    CanalPushEnMemoria,
    EmisorTokens,
    EnviadorEnMemoria,
    LlavesLocales,
    PasarelaWompiEnMemoria,
    ProveedorFacturacionEnMemoria,
    ProveedorIdentidadEnMemoria,
    ProveedorLlamadasEnMemoria,
    TransporteAsgiEnVivo,
)

MIGRACIONES = Path(__file__).resolve().parent.parent / "migrations"
ISSUER_PRUEBAS = "https://emisor-de-pruebas.invalid/pool"
CLIENTE_PRUEBAS = "cliente-de-pruebas"


def _dsn() -> str:
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.exit("Define TEST_DATABASE_URL con una base PostgreSQL vacía para las pruebas", 2)
    return dsn


@pytest.fixture(scope="session")
def dsn() -> Iterator[str]:
    url = _dsn()
    with psycopg.connect(url, autocommit=True) as conexion:
        conexion.execute("DROP SCHEMA public CASCADE")
        conexion.execute("CREATE SCHEMA public")
    migrar(url, MIGRACIONES)
    yield url


@pytest.fixture(autouse=True)
def base_limpia(dsn: str) -> None:
    with psycopg.connect(dsn, autocommit=True) as conexion:
        tablas = [
            fila[0]
            for fila in conexion.execute(
                "SELECT tablename FROM pg_tables WHERE schemaname = 'public' "
                "AND tablename <> 'schema_migrations'"
            )
        ]
        if tablas:
            conexion.execute(
                "TRUNCATE " + ", ".join(f'"{t}"' for t in tablas) + " RESTART IDENTITY CASCADE"
            )


@pytest.fixture(scope="session")
def llaves() -> LlavesLocales:
    return LlavesLocales()


@pytest.fixture(scope="session")
def emisor(llaves: LlavesLocales) -> EmisorTokens:
    return EmisorTokens(llaves=llaves, issuer=ISSUER_PRUEBAS, client_id=CLIENTE_PRUEBAS)


@pytest.fixture
def identidad() -> ProveedorIdentidadEnMemoria:
    return ProveedorIdentidadEnMemoria()


@pytest.fixture
def almacen() -> AlmacenEnMemoria:
    return AlmacenEnMemoria()


@pytest.fixture
def enviador() -> EnviadorEnMemoria:
    return EnviadorEnMemoria()


@pytest.fixture
def push() -> CanalPushEnMemoria:
    return CanalPushEnMemoria()


@pytest.fixture
def salas() -> ProveedorLlamadasEnMemoria:
    return ProveedorLlamadasEnMemoria()


@pytest.fixture
def secretos() -> AlmacenSecretosEnMemoria:
    return AlmacenSecretosEnMemoria()


@pytest.fixture
def facturador() -> ProveedorFacturacionEnMemoria:
    return ProveedorFacturacionEnMemoria()


@pytest.fixture
def app_domicilios() -> AppDomiciliosEnMemoria:
    return AppDomiciliosEnMemoria()


@pytest.fixture
def wompi() -> PasarelaWompiEnMemoria:
    return PasarelaWompiEnMemoria()


URL_APP_PRUEBAS = "https://app-de-pruebas.invalid"
# Zona horaria de operación: la misma para la aplicación y para las conexiones a la base.
ZONA_PRUEBAS = "America/Bogota"
MAX_BYTES_PRUEBAS = 200_000
HOST_PUSH_PRUEBAS = "push-de-pruebas.invalid"


@pytest.fixture
async def pool(dsn: str) -> AsyncIterator[Pool]:
    p = crear_pool(dsn, 1, 4, ZONA_PRUEBAS)
    await p.open(wait=True)
    yield p
    await p.close()


@pytest.fixture
def dependencias(
    pool: Pool,
    llaves: LlavesLocales,
    identidad: ProveedorIdentidadEnMemoria,
    almacen: AlmacenEnMemoria,
    enviador: EnviadorEnMemoria,
    push: CanalPushEnMemoria,
    salas: ProveedorLlamadasEnMemoria,
    secretos: AlmacenSecretosEnMemoria,
    wompi: PasarelaWompiEnMemoria,
    facturador: ProveedorFacturacionEnMemoria,
    app_domicilios: AppDomiciliosEnMemoria,
    dsn: str,
) -> Dependencias:
    difusion = Difusion()
    return Dependencias(
        pool=pool,
        verificador_tokens=VerificadorAccessTokenCognito(
            llaves, issuer=ISSUER_PRUEBAS, client_id=CLIENTE_PRUEBAS
        ),
        proveedor_identidad=identidad,
        reloj=RelojSistema(),
        almacen=almacen,
        enviador_correo=enviador,
        avisos=Avisos(URL_APP_PRUEBAS),
        correo=ParametrosCorreo(
            intervalo_segundos=1, lote=50, max_intentos=3, despachar_en_segundo_plano=False
        ),
        archivo_max_bytes=MAX_BYTES_PRUEBAS,
        push=push,
        llamadas=salas,
        porteria=ParametrosPorteria(intentos_por_minuto=3, timbre_segundos=60),
        zona_horaria=ZoneInfo(ZONA_PRUEBAS),
        secretos=secretos,
        wompi=wompi,
        pagos=ParametrosPagos(minutos_enlace=30, sse_keepalive_segundos=1, sse_max_segundos=3),
        difusion=difusion,
        oyente=OyenteEventosPostgres(dsn, difusion),
        generador_pdf=GeneradorPdfWeasyprint(ZoneInfo(ZONA_PRUEBAS)),
        mfa_cache_segundos=0,
        facturador=facturador,
        envio_facturas=ParametrosEnvio(minutos_abandono=10, max_minutos_reintento=60),
        domicilios=ContratoEstandar(5, transporte=app_domicilios.transporte()),
        envio_domicilios=ParametrosEnvioDomicilios(
            minutos_abandono=10, max_intentos=3, max_minutos_reintento=60
        ),
        # Los dobles de push usan un host de pruebas que no resuelve (``.invalid``).
        parametros_push=ParametrosPush(hosts_permitidos=(*HOSTS_PUSH_CONOCIDOS, HOST_PUSH_PRUEBAS)),
    )


@pytest.fixture
async def cliente(dependencias: Dependencias) -> AsyncIterator[httpx.AsyncClient]:
    app = crear_app(dependencias, cors_origins=[])
    transporte = httpx.ASGITransport(app=app)
    # ASGITransport no ejecuta el ciclo de vida: el oyente de eventos se inicia aquí.
    await dependencias.oyente.iniciar()
    try:
        async with httpx.AsyncClient(transport=transporte, base_url="http://api") as c:
            yield c
    finally:
        await dependencias.oyente.detener()


@pytest.fixture
async def cliente_en_vivo(
    cliente: httpx.AsyncClient, dependencias: Dependencias
) -> AsyncIterator[httpx.AsyncClient]:
    """Cliente que recibe el cuerpo de la respuesta a medida que llega (flujos SSE). Depende
    de ``cliente`` para que el oyente de eventos esté iniciado."""
    app = crear_app(dependencias, cors_origins=[])
    async with httpx.AsyncClient(transport=TransporteAsgiEnVivo(app), base_url="http://api") as c:
        yield c


@dataclass
class Persona:
    id: UUID
    sub: str
    email: str
    token: str

    def encabezados(self, conjunto_id: UUID | None = None) -> dict[str, str]:
        encabezados = {"Authorization": f"Bearer {self.token}"}
        if conjunto_id is not None:
            encabezados["X-Conjunto-Id"] = str(conjunto_id)
        return encabezados


class Escenario:
    """Crea en la base de datos de pruebas los registros que cada prueba necesita."""

    def __init__(
        self, dsn: str, emisor: EmisorTokens, identidad: ProveedorIdentidadEnMemoria
    ) -> None:
        self._dsn = dsn
        self._emisor = emisor
        self._identidad = identidad

    def _uno(self, sql: str, parametros: tuple[Any, ...]) -> Any:
        with psycopg.connect(
            self._dsn, autocommit=True, options=f"-c TimeZone={ZONA_PRUEBAS}"
        ) as conexion:
            fila = conexion.execute(sql, parametros).fetchone()
            assert fila is not None
            return fila[0]

    def persona(self, *, super_admin: bool = False, mfa: bool = False) -> Persona:
        email = f"persona-{uuid.uuid4().hex[:12]}@pruebas.example.com"
        sub = self._identidad.registrar(email, "Persona de prueba", mfa=mfa)
        usuario_id = self._uno(
            "INSERT INTO usuarios (cognito_sub, email, nombre_completo) "
            "VALUES (%s, %s, %s) RETURNING id",
            (sub, email, "Persona de prueba"),
        )
        grupos = [GRUPO_SUPER_ADMIN] if super_admin else None
        self._identidad.cuentas[sub].grupos.update(grupos or [])
        return Persona(usuario_id, sub, email, self._emisor.access_token(sub, grupos))

    def politica(self, publicada_por: Persona, version: str | None = None) -> UUID:
        return UUID(
            str(
                self._uno(
                    "INSERT INTO politicas_datos (version, texto, vigente_desde, publicada_por_id) "
                    "VALUES (%s, %s, now() - interval '1 minute', %s) RETURNING id",
                    (version or uuid.uuid4().hex[:8], "Texto de la política", publicada_por.id),
                )
            )
        )

    def acepta(self, persona: Persona, politica_id: UUID) -> None:
        self._uno(
            "INSERT INTO aceptaciones_politica (usuario_id, politica_id) VALUES (%s, %s) "
            "RETURNING id",
            (persona.id, politica_id),
        )

    def conjunto(self, creado_por: Persona) -> UUID:
        nit = str(uuid.uuid4().int)[:9]
        return UUID(
            str(
                self._uno(
                    "INSERT INTO conjuntos (nombre, nit, direccion, ciudad, creado_por_id) "
                    "VALUES (%s, %s, %s, %s, %s) RETURNING id",
                    (f"Conjunto {nit}", nit, "Dirección", "Ciudad", creado_por.id),
                )
            )
        )

    def unidad(
        self,
        conjunto_id: UUID,
        numero: str,
        coeficiente: Decimal = Decimal("1.0000"),
        torre: str = "T1",
    ) -> UUID:
        return UUID(
            str(
                self._uno(
                    "INSERT INTO unidades (conjunto_id, torre_bloque, numero, tipo, coeficiente) "
                    "VALUES (%s, %s, %s, 'APARTAMENTO', %s) RETURNING id",
                    (conjunto_id, torre, numero, coeficiente),
                )
            )
        )

    def documento(
        self, conjunto_id: UUID, subido_por: Persona, categoria: str = "ACTA_ASAMBLEA"
    ) -> UUID:
        archivo = self._uno(
            "INSERT INTO archivos (conjunto_id, llave, nombre, tipo_contenido, tamano_bytes, "
            "hash_sha256, subido_por_id) VALUES (%s, %s, 'acta.pdf', 'application/pdf', 10, "
            "%s, %s) RETURNING id",
            (conjunto_id, f"pruebas/{uuid.uuid4()}.pdf", "0" * 64, subido_por.id),
        )
        return UUID(
            str(
                self._uno(
                    "INSERT INTO documentos (conjunto_id, titulo, categoria, archivo_id, "
                    "creado_por_id) VALUES (%s, 'Acta', %s, %s, %s) RETURNING id",
                    (conjunto_id, categoria, archivo, subido_por.id),
                )
            )
        )

    def consejero(self, persona: Persona, conjunto_id: UUID, registrado_por: Persona) -> UUID:
        acta = self.documento(conjunto_id, registrado_por)
        return UUID(
            str(
                self._uno(
                    "INSERT INTO membresias (usuario_id, conjunto_id, rol, acta_documento_id) "
                    "VALUES (%s, %s, 'CONSEJO', %s) RETURNING id",
                    (persona.id, conjunto_id, acta),
                )
            )
        )

    def en_operacion(self, conjunto_id: UUID) -> None:
        self._uno(
            "UPDATE conjuntos SET etapa = 'EN_OPERACION' WHERE id = %s RETURNING id",
            (conjunto_id,),
        )

    def consultar(self, sql: str, parametros: tuple[Any, ...]) -> Any:
        return self._uno(sql, parametros)

    def membresia(
        self,
        persona: Persona,
        conjunto_id: UUID,
        rol: Rol,
        unidad_id: UUID | None = None,
        tipo: TipoResidente | None = None,
    ) -> UUID:
        return UUID(
            str(
                self._uno(
                    "INSERT INTO membresias (usuario_id, conjunto_id, unidad_id, rol, "
                    "tipo_residente, reside_en_unidad) VALUES (%s, %s, %s, %s, %s, %s) "
                    "RETURNING id",
                    (
                        persona.id,
                        conjunto_id,
                        unidad_id,
                        str(rol),
                        str(tipo) if tipo else None,
                        unidad_id is not None,
                    ),
                )
            )
        )

    def con_consentimiento(self, persona: Persona, politica_id: UUID) -> Persona:
        self.acepta(persona, politica_id)
        return persona


@pytest.fixture
def escenario(dsn: str, emisor: EmisorTokens, identidad: ProveedorIdentidadEnMemoria) -> Escenario:
    return Escenario(dsn, emisor, identidad)
