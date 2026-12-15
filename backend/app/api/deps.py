"""Raíz de composición y dependencias de FastAPI.

Aquí se conectan los puertos del dominio con sus implementaciones. Los
routers piden lo que necesitan (unidad de trabajo, usuario, contexto,
roles) y nunca crean conexiones ni clientes por su cuenta.
"""

import asyncio
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass, field, replace
from datetime import date, datetime
from typing import Annotated
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import Depends, Header, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.application import habeas_data
from app.application.avisos import Avisos
from app.application.configuracion.administradores import SeccionAdministradores
from app.application.configuracion.auditoria import SeccionAuditoria
from app.application.configuracion.cartera import SeccionCartera
from app.application.configuracion.coeficientes import SeccionCoeficientes
from app.application.configuracion.comercio import SeccionComercio
from app.application.configuracion.contabilidad import SeccionContabilidad
from app.application.configuracion.convivencia import SeccionConvivencia
from app.application.configuracion.domicilios import SeccionDomicilios
from app.application.configuracion.egresos import SeccionEgresos
from app.application.configuracion.general import SeccionGeneral
from app.application.configuracion.motor import MotorConfiguracion
from app.application.configuracion.parqueaderos import SeccionParqueaderos
from app.application.configuracion.porteria import SeccionPorteria
from app.application.configuracion.recaudo import SeccionRecaudo
from app.application.configuracion.reglamento import SeccionReglamento
from app.application.configuracion.retencion import SeccionRetencion
from app.application.configuracion.zonas import SeccionZonasComunes
from app.application.documentos_pdf import ServicioDocumentos
from app.application.domicilios import CacheSecretosFirma, ParametrosEnvioDomicilios
from app.application.facturacion_electronica import ParametrosEnvio
from app.application.identidad import (
    contexto_en_conjunto,
    es_super_admin,
    usuario_actual,
    usuario_titular,
)
from app.application.notificaciones import ServicioNotificaciones
from app.application.suscripciones import verificar_acceso
from app.application.tiempo_real import Difusion
from app.core.errores import AccesoDenegado, NoAutenticado
from app.domain.entidades import ContextoConjunto, Identidad, Usuario
from app.domain.enums import ROLES_CON_MFA, Rol
from app.domain.mensajeria import HOSTS_PUSH_CONOCIDOS, PoliticaReintentos
from app.domain.puertos import (
    AlmacenArchivos,
    AlmacenSecretos,
    CanalPush,
    ColaTrabajos,
    EnviadorCorreo,
    FuenteTasaReferencia,
    GeneradorPdf,
    LimpiadorImagenes,
    OyenteEventos,
    PasarelaWompi,
    ProveedorIdentidad,
    ProveedorLlamadas,
    Reloj,
    UnidadDeTrabajo,
    VerificadorTokens,
)
from app.domain.puertos_domicilios import ProveedorDomicilios
from app.domain.puertos_facturacion import ProveedorFacturacion
from app.domain.puertos_fraude import AnalizadorIA
from app.infrastructure.contabilidad import escritores
from app.infrastructure.db.pool import Pool
from app.infrastructure.facturacion.lector_dian import LectorFacturaDian
from app.infrastructure.imagenes import LimpiadorImagenesPillow
from app.infrastructure.repositories.postgres import UnidadDeTrabajoPostgres, transaccion

_MAX_CUENTAS_EN_CACHE = 10_000


class VerificadorMfa:
    """Consulta si la cuenta tiene MFA activo. Solo guarda (por poco tiempo) las respuestas
    positivas: quien acaba de activar el MFA no espera a que venza la caché, y al restablecerlo
    se olvida la cuenta."""

    def __init__(self, proveedor: ProveedorIdentidad, segundos: int) -> None:
        self._proveedor = proveedor
        self._segundos = segundos
        self._cache: dict[str, tuple[float, bool]] = {}

    async def activo(self, sub: str) -> bool:
        ahora = time.monotonic()
        guardado = self._cache.get(sub)
        if guardado is not None and ahora - guardado[0] < self._segundos:
            return guardado[1]
        activo = await self._proveedor.mfa_activo(sub)
        if activo:
            if len(self._cache) >= _MAX_CUENTAS_EN_CACHE:
                self._cache.clear()
            self._cache[sub] = (ahora, True)
        else:
            self._cache.pop(sub, None)
        return activo

    def olvidar(self, sub: str) -> None:
        self._cache.pop(sub, None)


@dataclass(frozen=True, slots=True)
class ParametrosCorreo:
    intervalo_segundos: int
    lote: int
    max_intentos: int
    # Si es falso, la API no despacha la cola (lo hace solo la tarea programada).
    despachar_en_segundo_plano: bool
    # Espera exponencial entre reintentos de un correo que falló (segundos).
    segundos_reintento: int = 60
    max_segundos_reintento: int = 3600
    # Minutos tras los cuales un correo ENVIANDO se da por abandonado y se vuelve a tomar.
    minutos_abandono: int = 10

    @property
    def reintentos(self) -> PoliticaReintentos:
        return PoliticaReintentos(
            self.max_intentos, self.segundos_reintento, self.max_segundos_reintento
        )


@dataclass(frozen=True, slots=True)
class ParametrosPush:
    """Despacho de la bandeja de salida de avisos push."""

    # Avisos que toma cada ronda y envíos simultáneos a los servicios de push.
    lote: int = 50
    concurrencia: int = 10
    max_intentos: int = 5
    segundos_reintento: int = 30
    max_segundos_reintento: int = 900
    # Minutos tras los cuales un aviso tomado se da por abandonado y se vuelve a tomar.
    minutos_abandono: int = 5
    # Servicios de push admitidos para las suscripciones (protección contra SSRF).
    hosts_permitidos: tuple[str, ...] = HOSTS_PUSH_CONOCIDOS

    @property
    def reintentos(self) -> PoliticaReintentos:
        return PoliticaReintentos(
            self.max_intentos, self.segundos_reintento, self.max_segundos_reintento
        )


@dataclass(frozen=True, slots=True)
class ParametrosPorteria:
    # Intentos fallidos de búsqueda por código que admite cada guarda por minuto.
    intentos_por_minuto: int
    # Segundos que timbra una llamada antes de darse por no contestada.
    timbre_segundos: int


@dataclass(frozen=True, slots=True)
class ParametrosPagos:
    # Minutos que dura el enlace de pago de Wompi.
    minutos_enlace: int
    # Segundos entre mensajes de mantenimiento del flujo de eventos (SSE).
    sse_keepalive_segundos: int
    # Duración máxima de un flujo de eventos: el cliente se reconecta con un token vigente.
    sse_max_segundos: int


@dataclass
class Dependencias:
    pool: Pool
    verificador_tokens: VerificadorTokens
    proveedor_identidad: ProveedorIdentidad
    reloj: Reloj
    almacen: AlmacenArchivos
    enviador_correo: EnviadorCorreo
    avisos: Avisos
    correo: ParametrosCorreo
    archivo_max_bytes: int
    push: CanalPush
    llamadas: ProveedorLlamadas
    porteria: ParametrosPorteria
    zona_horaria: ZoneInfo
    secretos: AlmacenSecretos
    wompi: PasarelaWompi
    pagos: ParametrosPagos
    difusion: Difusion
    oyente: OyenteEventos
    generador_pdf: GeneradorPdf
    verificador_mfa: VerificadorMfa = field(init=False)
    motor: MotorConfiguracion = field(init=False)
    notificaciones: ServicioNotificaciones = field(init=False)
    documentos: ServicioDocumentos = field(init=False)
    mfa_cache_segundos: int = 60
    # Sin cola, los documentos se generan en el proceso de la API (despachador de fondo).
    cola_documentos: ColaTrabajos | None = None
    # Sin fuente configurada, el SUPER_ADMIN registra la tasa certificada a mano.
    fuente_tasa: FuenteTasaReferencia | None = None
    # Trabajos de documentos que procesa cada ronda del relevo.
    lote_documentos: int = 20
    # Copias de datos de los titulares («Mis datos») que prepara cada ronda (usan la misma
    # política de reintentos que los documentos).
    lote_copias_titular: int = 5
    # Intentos de generar un documento y espera exponencial entre ellos (relevo en línea y
    # worker); al agotarlos, el trabajo queda FALLIDO.
    reintentos_documentos: PoliticaReintentos = field(
        default_factory=lambda: PoliticaReintentos(5, 60, 3600)
    )
    parametros_push: ParametrosPush = field(default_factory=ParametrosPush)
    # Sin modelo configurado no se puede habilitar la revisión de fraude con IA.
    analizador_ia: AnalizadorIA | None = None
    ia_minutos_abandono: int = 60
    # Intentos de una revisión abandonada y reintentos del calendario de un periodo FALLIDA.
    ia_max_intentos: int = 3
    # Proveedor tecnológico de facturación electrónica (Factus) y su ciclo de envío.
    facturador: ProveedorFacturacion | None = None
    envio_facturas: ParametrosEnvio | None = None
    # Contrato con las apps de domicilios y el ciclo de envío de sus avisos.
    domicilios: ProveedorDomicilios | None = None
    # Días de recuperación de los secretos reemplazados que se programan para borrado.
    dias_recuperacion_secretos: int = 7
    envio_domicilios: ParametrosEnvioDomicilios | None = None
    # Caché corta de los secretos de firma de las apps de domicilios.
    firmas_domicilios: CacheSecretosFirma = field(init=False)
    # Quita los metadatos (EXIF, GPS) de las fotos que se publican.
    imagenes: LimpiadorImagenes = field(init=False)
    # Se activa al confirmar una transacción que encoló avisos push: despierta al despachador.
    despertar_push: asyncio.Event = field(init=False)

    def __post_init__(self) -> None:
        self.verificador_mfa = VerificadorMfa(self.proveedor_identidad, self.mfa_cache_segundos)
        self.motor = MotorConfiguracion(
            [
                SeccionGeneral(),
                SeccionCoeficientes(),
                SeccionAdministradores(self.proveedor_identidad),
                SeccionPorteria(),
                SeccionParqueaderos(self.reloj),
                SeccionRecaudo(self.secretos, self.reloj),
                SeccionCartera(self.hoy),
                SeccionZonasComunes(),
                SeccionReglamento(),
                SeccionConvivencia(),
                SeccionEgresos(),
                SeccionAuditoria(),
                SeccionComercio(self.reloj),
                SeccionDomicilios(self.reloj),
                SeccionRetencion(),
                SeccionContabilidad(self.reloj, self.secretos, self.facturador),
            ],
            self.avisos,
            self.reloj,
        )
        self.notificaciones = ServicioNotificaciones(self.push, self.reloj, self.avisos.url_app)
        self.documentos = ServicioDocumentos(
            self.generador_pdf, self.almacen, self.reloj, self.avisos.url_app
        )
        self.escritores_contables = escritores()
        self.lector_factura = LectorFacturaDian(self.archivo_max_bytes)
        self.firmas_domicilios = CacheSecretosFirma(self.secretos)
        self.imagenes = LimpiadorImagenesPillow()
        self.despertar_push = asyncio.Event()

    @asynccontextmanager
    async def transaccion(self) -> AsyncIterator[UnidadDeTrabajoPostgres]:
        """Unidad de trabajo en su propia transacción. Si se revierte, compensa los efectos
        externos que registró; si se confirma con avisos push encolados, despierta al
        despachador para que salgan de inmediato."""
        async with self.pool.connection() as conexion, transaccion(conexion) as uow:
            yield uow
        if uow.avisos_push.encolados:
            self.despertar_push.set()

    async def en_transaccion[T](self, trabajo: Callable[[UnidadDeTrabajo], Awaitable[T]]) -> T:
        """Ejecuta el trabajo en su propia transacción corta (implementa ``Transacciones``)."""
        async with self.transaccion() as uow:
            return await trabajo(uow)

    def hoy(self) -> date:
        """Fecha de hoy en la zona horaria de operación."""
        return self.ahora_local().date()

    def ahora_local(self) -> datetime:
        """Fecha y hora actuales en la zona horaria de operación."""
        return self.reloj.ahora().astimezone(self.zona_horaria)


def obtener_dependencias(request: Request) -> Dependencias:
    dependencias: Dependencias = request.app.state.dependencias
    return dependencias


Deps = Annotated[Dependencias, Depends(obtener_dependencias)]


async def obtener_uow(deps: Deps) -> AsyncIterator[UnidadDeTrabajo]:
    """Una transacción por petición: se confirma al terminar o se revierte si hay error."""
    async with deps.transaccion() as uow:
        yield uow


Uow = Annotated[UnidadDeTrabajo, Depends(obtener_uow)]

_bearer = HTTPBearer(auto_error=False)


def obtener_identidad(
    deps: Deps,
    credenciales: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> Identidad:
    if credenciales is None:
        raise NoAutenticado("TOKEN_REQUERIDO", "Falta el token de acceso")
    return deps.verificador_tokens.verificar(credenciales.credentials)


IdentidadActual = Annotated[Identidad, Depends(obtener_identidad)]


async def obtener_usuario(uow: Uow, identidad: IdentidadActual) -> Usuario:
    """Usuario registrado y activo. No exige el consentimiento de datos."""
    return await usuario_actual(uow, identidad)


UsuarioActual = Annotated[Usuario, Depends(obtener_usuario)]


async def obtener_usuario_con_consentimiento(
    uow: Uow, deps: Deps, usuario: UsuarioActual
) -> Usuario:
    await habeas_data.exigir_consentimiento(uow, deps.reloj, usuario)
    return usuario


UsuarioConsentido = Annotated[Usuario, Depends(obtener_usuario_con_consentimiento)]


async def obtener_usuario_titular(uow: Uow, identidad: IdentidadActual) -> Usuario:
    """Usuario registrado aunque esté inactivo (``identidad.usuario_titular``). No exige el
    consentimiento de datos."""
    return await usuario_titular(uow, identidad)


UsuarioTitular = Annotated[Usuario, Depends(obtener_usuario_titular)]


async def obtener_titular_con_consentimiento(
    uow: Uow, deps: Deps, usuario: UsuarioTitular
) -> Usuario:
    await habeas_data.exigir_consentimiento(uow, deps.reloj, usuario)
    return usuario


TitularConsentido = Annotated[Usuario, Depends(obtener_titular_con_consentimiento)]


async def exigir_mfa(deps: Dependencias, usuario: Usuario) -> None:
    if not await deps.verificador_mfa.activo(usuario.cognito_sub):
        raise AccesoDenegado(
            "MFA_REQUERIDO", "Debes activar la verificación en dos pasos para continuar"
        )


async def obtener_super_admin_sin_consentimiento(
    deps: Deps, identidad: IdentidadActual, usuario: UsuarioActual
) -> Usuario:
    """SUPER_ADMIN con MFA. Solo para publicar la política de datos."""
    if not es_super_admin(identidad):
        raise AccesoDenegado("SOLO_SUPER_ADMIN", "Acción reservada a la plataforma")
    await exigir_mfa(deps, usuario)
    return usuario


SuperAdminSinConsentimiento = Annotated[Usuario, Depends(obtener_super_admin_sin_consentimiento)]


async def obtener_super_admin(
    uow: Uow, deps: Deps, usuario: SuperAdminSinConsentimiento
) -> Usuario:
    await habeas_data.exigir_consentimiento(uow, deps.reloj, usuario)
    return usuario


SuperAdmin = Annotated[Usuario, Depends(obtener_super_admin)]


_LECTURA = frozenset({"GET", "HEAD", "OPTIONS"})


def _es_escritura(request: Request) -> bool:
    return request.method not in _LECTURA


async def obtener_contexto_base(
    uow: Uow,
    deps: Deps,
    usuario: UsuarioConsentido,
    conjunto_id: Annotated[UUID, Header(alias="X-Conjunto-Id")],
) -> ContextoConjunto:
    """Membresías vigentes del usuario en el conjunto. Quien tiene un rol que exige MFA (ADMIN)
    debe tenerlo activo en cualquier ruta del conjunto, aunque tenga otros roles."""
    contexto = await contexto_en_conjunto(uow, usuario, conjunto_id)
    if not contexto.roles.isdisjoint(ROLES_CON_MFA):
        await exigir_mfa(deps, usuario)
    return contexto


ContextoBase = Annotated[ContextoConjunto, Depends(obtener_contexto_base)]


async def _con_suscripcion(
    uow: UnidadDeTrabajo,
    contexto: ContextoConjunto,
    actuan: frozenset[Rol],
    escritura: bool,
    hoy: date,
) -> ContextoConjunto:
    """Aplica el estado de la suscripción a los roles que actúan. Con la suscripción suspendida
    (o sin suscripción y con la prueba vencida), una escritura no puede hacerse como
    administración: si queda otro rol, se actúa solo con él."""
    efectivos = await verificar_acceso(uow, contexto.conjunto_id, actuan, escritura, hoy)
    quitados = actuan - efectivos
    return replace(contexto, roles=contexto.roles - quitados) if quitados else contexto


async def obtener_contexto(
    request: Request, uow: Uow, deps: Deps, contexto: ContextoBase
) -> ContextoConjunto:
    return await _con_suscripcion(
        uow, contexto, frozenset(contexto.roles), _es_escritura(request), deps.hoy()
    )


Contexto = Annotated[ContextoConjunto, Depends(obtener_contexto)]


def requiere_roles(*roles: Rol) -> Callable[..., Awaitable[ContextoConjunto]]:
    """Exige al menos uno de los roles. El MFA ya lo exige el contexto base."""

    async def dependencia(
        request: Request, uow: Uow, deps: Deps, contexto: ContextoBase
    ) -> ContextoConjunto:
        habilitantes = contexto.roles.intersection(roles)
        if not habilitantes:
            raise AccesoDenegado("ROL_INSUFICIENTE", "No tienes permiso para esta acción")
        # Aquí cuentan los roles que habilitan la ruta, no los demás que tenga el usuario.
        return await _con_suscripcion(
            uow, contexto, habilitantes, _es_escritura(request), deps.hoy()
        )

    return dependencia
