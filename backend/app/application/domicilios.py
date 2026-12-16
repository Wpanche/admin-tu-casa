"""Integración abierta de domicilios (README, 6.27).

- **Plataforma (SUPER_ADMIN):** alta de las apps con su URL de eventos. tuCasa genera el
  secreto de firma, lo guarda en Secrets Manager y lo muestra una sola vez.
- **Conjunto:** acepta las apps por la ventana de configuración (aprobación del consejo).
- **Residente:** se vincula con un código de un solo uso; la app recibe un identificador opaco y
  nunca la unidad, el nombre ni el teléfono. Desvincular invalida el identificador al instante.
  Sin integración, marca «Espero un domicilio» con una franja horaria.
- **App:** anuncia ``pedido.en_camino`` y ``pedido.cancelado`` con eventos firmados e
  idempotentes; recibe ``domicilio.ingreso`` y ``domicilio.salida`` desde una cola con reintentos.
- **Portería:** ve los domicilios esperados cuya franja ya empezó, verifica la cédula física y
  registra la entrada con un toque (``RegistroAcceso`` de tipo DOMICILIO, método
  DOMICILIO_ESPERADO). Un domicilio que sigue adentro sale de su lista a las
  ``HORAS_MAXIMAS_ADENTRO`` horas.
"""

import logging
import secrets
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any
from uuid import UUID

from app.application.eventos_domicilios import encolar_aviso
from app.application.notificaciones import ServicioNotificaciones
from app.application.registros import normalizar_placa
from app.application.visitas import (
    avisar_ingreso,
    normalizar_documento,
    registrar_salida,
    residentes_que_habitan,
)
from app.core.errores import AccesoDenegado, Conflicto, DatosInvalidos, NoAutenticado, NoEncontrado
from app.domain.domicilios import (
    HORAS_MAXIMAS_ADENTRO,
    HORAS_MAXIMAS_ESPERA,
    MINUTOS_CODIGO,
    ActualizacionPedido,
    AppDomicilios,
    AppEnConjunto,
    DomicilioEsperado,
    EnvioPendiente,
    EventoDomicilios,
    EventoEntrante,
    NuevaApp,
    NuevaVinculacion,
    NuevoDomicilio,
    PedidoCancelado,
    PedidoEnCamino,
    ResultadoEnvio,
    Vinculacion,
    hash_codigo,
    proximo_intento,
    vencimiento_integrado,
)
from app.domain.entidades import ContextoConjunto, EventoAuditoria, Usuario
from app.domain.enums import (
    EstadoAppDomicilios,
    EstadoDomicilio,
    EstadoEventoDomicilios,
    MetodoValidacion,
    OrigenDomicilio,
    Rol,
    TipoAcceso,
    TipoEventoDomicilios,
)
from app.domain.porteria import NuevoRegistroAcceso, RegistroAcceso
from app.domain.puertos import AlmacenSecretos, AvisoInmediato, Reloj, UnidadDeTrabajo
from app.domain.puertos_domicilios import ProveedorDomicilios

# Sin caracteres que se confunden al dictarlos o copiarlos (0/O, 1/I/L).
_ALFABETO_CODIGO = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
_LARGO_CODIGO = 8
_INTENTOS_CODIGO = 5
_CAMPO_SECRETO = "secretoFirma"
_LARGO_PISTA = 4
_MAX_EVENTOS = 200
_TEXTO_CORTO = 100
_MIN_NOMBRE = 2
# Un domicilio manual puede marcarse hasta con un día de anticipación.
_ANTICIPACION_MANUAL = timedelta(days=1)
# Segundos que se reutiliza un secreto de firma leído de Secrets Manager. La caché es por
# referencia: rotar el secreto crea una referencia nueva y la anterior se descarta.
SEGUNDOS_CACHE_SECRETO = 60
# Motivo con que se cierran los avisos pendientes de una app suspendida: no se le envían y, si
# se reactiva, no recibe avisos viejos de entradas y salidas.
MOTIVO_APP_SUSPENDIDA = "APP_SUSPENDIDA"
# Motivo con que se cierran los avisos pendientes de un residente que desvinculó la app.
MOTIVO_DESVINCULADA = "VINCULACION_REVOCADA"

_log = logging.getLogger(__name__)


class CacheSecretosFirma:
    """Caché corta de los secretos de firma de las apps, por referencia. Evita una consulta a
    Secrets Manager por cada evento firmado sin guardar el secreto más de unos segundos."""

    def __init__(
        self,
        secretos: AlmacenSecretos,
        segundos: float = SEGUNDOS_CACHE_SECRETO,
        monotono: Callable[[], float] = time.monotonic,
    ) -> None:
        self._secretos = secretos
        self._segundos = segundos
        self._monotono = monotono
        self._guardados: dict[str, tuple[str, float]] = {}

    async def leer(self, referencia: str) -> str:
        ahora = self._monotono()
        guardado = self._guardados.get(referencia)
        if guardado is not None and guardado[1] > ahora:
            return guardado[0]
        secreto = (await self._secretos.leer(referencia))[_CAMPO_SECRETO]
        # Se descartan los vencidos para que la caché no crezca con referencias rotadas.
        self._guardados = {r: g for r, g in self._guardados.items() if g[1] > ahora}
        self._guardados[referencia] = (secreto, ahora + self._segundos)
        return secreto

    def invalidar(self, referencia: str) -> None:
        self._guardados.pop(referencia, None)


@dataclass(frozen=True, slots=True)
class ParametrosEnvioDomicilios:
    # Minutos tras los cuales un envío tomado por el worker se da por abandonado.
    minutos_abandono: int
    # Intentos antes de dar el aviso por FALLIDO.
    max_intentos: int
    # Espera máxima entre reintentos.
    max_minutos_reintento: int


@dataclass(frozen=True, slots=True)
class AppConSecreto:
    """El secreto de firma se muestra una sola vez, al crearlo o rotarlo."""

    app: AppDomicilios
    secreto: str


@dataclass(frozen=True, slots=True)
class VinculacionConCodigo:
    vinculacion: Vinculacion
    codigo: str


@dataclass(frozen=True, slots=True)
class DatosEspera:
    unidad_id: UUID
    aplicacion: str | None
    comercio: str | None
    desde: datetime
    hasta: datetime


@dataclass(frozen=True, slots=True)
class DatosIngreso:
    documento_verificado: bool
    # Solo para un domicilio manual: los datos del domiciliario se toman al llegar.
    nombre: str | None
    documento: str | None
    placa: str | None


@dataclass(frozen=True, slots=True)
class ResultadoEvento:
    resultado: str
    motivo: str | None = None


REPETIDO = ResultadoEvento("EVENTO_REPETIDO")


# -- utilidades ---------------------------------------------------------------------------


def _exigir_guarda(contexto: ContextoConjunto) -> None:
    if not contexto.tiene_rol(Rol.GUARD):
        raise AccesoDenegado("ROL_INSUFICIENTE", "Acción reservada a la portería")


def _exigir_habitante(contexto: ContextoConjunto, unidad_id: UUID) -> None:
    if not contexto.residencias(unidad_id):
        raise NoEncontrado("UNIDAD_NO_ENCONTRADA", "La unidad no existe")
    if not contexto.habita(unidad_id):
        raise AccesoDenegado(
            "NO_RESIDE_EN_UNIDAD", "Solo quien vive en la unidad recibe domicilios en ella"
        )


def _texto_opcional(texto: str | None, campo: str) -> str | None:
    if texto is None or not texto.strip():
        return None
    limpio = " ".join(texto.split())
    if len(limpio) > _TEXTO_CORTO:
        raise DatosInvalidos("TEXTO_LARGO", f"«{campo}» admite máximo {_TEXTO_CORTO} caracteres")
    return limpio


def _codigo() -> str:
    return "".join(secrets.choice(_ALFABETO_CODIGO) for _ in range(_LARGO_CODIGO))


def _pista(secreto: str) -> str:
    return f"…{secreto[-_LARGO_PISTA:]}"


async def _auditar(
    uow: UnidadDeTrabajo,
    accion: str,
    entidad: str,
    entidad_id: UUID,
    usuario_id: UUID,
    conjunto_id: UUID | None = None,
    datos: dict[str, object] | None = None,
) -> None:
    await uow.auditoria.registrar(
        EventoAuditoria(
            accion=accion,
            entidad=entidad,
            entidad_id=str(entidad_id),
            usuario_id=usuario_id,
            conjunto_id=conjunto_id,
            datos=datos or {},
        )
    )


async def _app(uow: UnidadDeTrabajo, app_id: UUID) -> AppDomicilios:
    app = await uow.domicilios.app(app_id)
    if app is None:
        raise NoEncontrado("APP_NO_ENCONTRADA", "La app de domicilios no existe")
    return app


async def _guardar_secreto(secretos: AlmacenSecretos, app_nombre: str) -> tuple[str, str]:
    """Genera un secreto de firma nuevo y lo guarda; devuelve el secreto y su referencia."""
    secreto = secrets.token_urlsafe(32)
    nombre = f"domicilios/{secrets.token_hex(8)}"
    referencia = await secretos.guardar(nombre, {_CAMPO_SECRETO: secreto, "app": app_nombre})
    return secreto, referencia


# -- plataforma (SUPER_ADMIN) -------------------------------------------------------------


async def apps(uow: UnidadDeTrabajo) -> Sequence[AppDomicilios]:
    return await uow.domicilios.apps()


async def _exigir_nombre_libre(uow: UnidadDeTrabajo, nombre: str, excepto: UUID | None) -> None:
    if await uow.domicilios.nombre_en_uso(nombre, excepto):
        raise Conflicto("APP_EXISTENTE", "Ya hay una app de domicilios con ese nombre")


async def crear_app(
    uow: UnidadDeTrabajo,
    secretos: AlmacenSecretos,
    super_admin: Usuario,
    nombre: str,
    url_eventos: str,
    ahora: datetime,
) -> AppConSecreto:
    await _exigir_nombre_libre(uow, nombre, None)
    secreto, referencia = await _guardar_secreto(secretos, nombre)
    app = await uow.domicilios.crear_app(
        NuevaApp(nombre, url_eventos, referencia, _pista(secreto), super_admin.id, ahora)
    )
    await _auditar(
        uow,
        "APP_DOMICILIOS_CREADA",
        "app_domicilios",
        app.id,
        super_admin.id,
        datos={"nombre": nombre, "urlEventos": url_eventos},
    )
    return AppConSecreto(app, secreto)


async def actualizar_app(
    uow: UnidadDeTrabajo, super_admin: Usuario, app_id: UUID, nombre: str, url_eventos: str
) -> AppDomicilios:
    await _app(uow, app_id)
    await _exigir_nombre_libre(uow, nombre, app_id)
    await uow.domicilios.actualizar_app(app_id, nombre, url_eventos)
    await _auditar(
        uow,
        "APP_DOMICILIOS_ACTUALIZADA",
        "app_domicilios",
        app_id,
        super_admin.id,
        datos={"nombre": nombre, "urlEventos": url_eventos},
    )
    return await _app(uow, app_id)


async def cambiar_estado_app(
    uow: UnidadDeTrabajo, super_admin: Usuario, app_id: UUID, estado: EstadoAppDomicilios
) -> AppDomicilios:
    """Una app suspendida no puede canjear códigos ni enviar eventos, y no se le envían."""
    app = await _app(uow, app_id)
    if app.estado == estado:
        raise Conflicto("ESTADO_SIN_CAMBIO", "La app ya está en ese estado")
    await uow.domicilios.cambiar_estado_app(app_id, estado)
    await _auditar(uow, f"APP_DOMICILIOS_{estado.value}", "app_domicilios", app_id, super_admin.id)
    return await _app(uow, app_id)


async def rotar_secreto(
    uow: UnidadDeTrabajo,
    secretos: AlmacenSecretos,
    firmas: CacheSecretosFirma,
    super_admin: Usuario,
    app_id: UUID,
) -> AppConSecreto:
    """El secreto anterior deja de valer en cuanto se guarda el nuevo."""
    app = await _app(uow, app_id)
    secreto, referencia = await _guardar_secreto(secretos, app.nombre)
    await uow.domicilios.cambiar_secreto_app(app_id, referencia, _pista(secreto))
    firmas.invalidar(app.secreto_ref)
    await _auditar(uow, "APP_DOMICILIOS_SECRETO_ROTADO", "app_domicilios", app_id, super_admin.id)
    return AppConSecreto(await _app(uow, app_id), secreto)


async def eventos(uow: UnidadDeTrabajo, app_id: UUID | None) -> Sequence[EventoDomicilios]:
    return await uow.domicilios.eventos(app_id, _MAX_EVENTOS)


# -- conjunto: apps aceptadas y vinculaciones ---------------------------------------------


async def apps_del_conjunto(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto
) -> Sequence[AppEnConjunto]:
    """La administración y el consejo ven todas las activas para proponerlas (el auditor, en la
    configuración en lectura); los demás, solo las aceptadas."""
    todas = await uow.domicilios.apps_del_conjunto(contexto.conjunto_id)
    if contexto.tiene_rol(Rol.ADMIN, Rol.CONSEJO, Rol.AUDITOR):
        return todas
    return [a for a in todas if a.aceptada]


async def vinculaciones(uow: UnidadDeTrabajo, contexto: ContextoConjunto) -> Sequence[Vinculacion]:
    return await uow.domicilios.vinculaciones(contexto.usuario.id, contexto.conjunto_id)


async def vincular(
    uow: UnidadDeTrabajo,
    reloj: Reloj,
    contexto: ContextoConjunto,
    unidad_id: UUID,
    app_id: UUID,
    consentimiento: bool,
) -> VinculacionConCodigo:
    _exigir_habitante(contexto, unidad_id)
    if not consentimiento:
        raise DatosInvalidos(
            "CONSENTIMIENTO_REQUERIDO", "Debes aceptar el consentimiento para vincular la app"
        )
    if not await uow.domicilios.acepta(contexto.conjunto_id, app_id):
        raise NoEncontrado("APP_NO_ENCONTRADA", "El conjunto no tiene esa app de domicilios")
    usuario = contexto.usuario.id
    if await uow.domicilios.vinculada_vigente(usuario, unidad_id, app_id):
        raise Conflicto("YA_VINCULADA", "Ya tienes esta app vinculada para la unidad")
    ahora = reloj.ahora()
    # Un código nuevo reemplaza al anterior sin canjear.
    await uow.domicilios.descartar_codigos(usuario, unidad_id, app_id, ahora)
    for _ in range(_INTENTOS_CODIGO):
        codigo = _codigo()
        vinculacion = await uow.domicilios.crear_vinculacion(
            NuevaVinculacion(
                usuario_id=usuario,
                conjunto_id=contexto.conjunto_id,
                unidad_id=unidad_id,
                app_id=app_id,
                codigo_hash=hash_codigo(codigo),
                codigo_vence_en=ahora + timedelta(minutes=MINUTOS_CODIGO),
                consentimiento_en=ahora,
            )
        )
        if vinculacion is not None:
            await _auditar(
                uow,
                "DOMICILIOS_CONSENTIMIENTO",
                "vinculacion_domicilios",
                vinculacion.id,
                usuario,
                contexto.conjunto_id,
                {"appId": str(app_id)},
            )
            return VinculacionConCodigo(vinculacion, codigo)
    raise Conflicto("CODIGO_NO_DISPONIBLE", "No se pudo generar un código; intenta de nuevo")


async def desvincular(
    uow: UnidadDeTrabajo, reloj: Reloj, contexto: ContextoConjunto, vinculacion_id: UUID
) -> None:
    """El identificador deja de servir de inmediato."""
    vinculacion = await uow.domicilios.vinculacion(vinculacion_id)
    if (
        vinculacion is None
        or vinculacion.usuario_id != contexto.usuario.id
        or vinculacion.conjunto_id != contexto.conjunto_id
        or vinculacion.revocada_en is not None
    ):
        raise NoEncontrado("VINCULACION_NO_ENCONTRADA", "La vinculación no existe")
    ahora = reloj.ahora()
    await uow.domicilios.revocar(vinculacion_id, ahora)
    # Los domicilios que la app anunció con esta vinculación dejan la lista de portería y la app
    # no recibe más avisos de este residente, ni siquiera los que estaban por enviarse.
    cancelados = await uow.domicilios.cancelar_de_vinculacion(vinculacion_id)
    if vinculacion.identificador_entrega is not None:
        await uow.domicilios.descartar_envios_de(
            vinculacion.app_id, vinculacion.identificador_entrega, MOTIVO_DESVINCULADA, ahora
        )
    await _auditar(
        uow,
        "DOMICILIOS_DESVINCULADA",
        "vinculacion_domicilios",
        vinculacion_id,
        contexto.usuario.id,
        contexto.conjunto_id,
        {"domiciliosCancelados": cancelados},
    )


# -- domicilios esperados -----------------------------------------------------------------


def ve_documento(contexto: ContextoConjunto) -> bool:
    """El documento del domiciliario solo lo ve la portería, para compararlo con la cédula."""
    return contexto.tiene_rol(Rol.GUARD)


async def esperados(
    uow: UnidadDeTrabajo, reloj: Reloj, contexto: ContextoConjunto
) -> Sequence[DomicilioEsperado]:
    """La portería ve los vigentes cuya franja ya empezó; el residente, también los que marcó
    por adelantado, de las unidades donde vive. Los que entraron hace más de
    ``HORAS_MAXIMAS_ADENTRO`` horas ya no aparecen."""
    ahora = reloj.ahora()
    adentro_desde = ahora - timedelta(hours=HORAS_MAXIMAS_ADENTRO)
    if contexto.tiene_rol(Rol.GUARD):
        return await uow.domicilios.vigentes(
            contexto.conjunto_id,
            ahora,
            None,
            incluir_futuros=False,
            adentro_desde=adentro_desde,
        )
    unidades = sorted(contexto.unidades_habitadas)
    if not unidades:
        raise AccesoDenegado("ROL_INSUFICIENTE", "No tienes permiso para esta acción")
    return await uow.domicilios.vigentes(
        contexto.conjunto_id, ahora, unidades, incluir_futuros=True, adentro_desde=adentro_desde
    )


async def esperar(
    uow: UnidadDeTrabajo, reloj: Reloj, contexto: ContextoConjunto, datos: DatosEspera
) -> DomicilioEsperado:
    """«Espero un domicilio»: sirve con cualquier app, o sin ella."""
    _exigir_habitante(contexto, datos.unidad_id)
    ahora = reloj.ahora()
    if datos.hasta <= datos.desde:
        raise DatosInvalidos("FRANJA_INVALIDA", "La hora final debe ser posterior a la inicial")
    if datos.hasta - datos.desde > timedelta(hours=HORAS_MAXIMAS_ESPERA):
        raise DatosInvalidos(
            "FRANJA_INVALIDA", f"La franja admite máximo {HORAS_MAXIMAS_ESPERA} horas"
        )
    if datos.hasta <= ahora or datos.desde > ahora + _ANTICIPACION_MANUAL:
        raise DatosInvalidos(
            "FRANJA_INVALIDA", "La franja debe terminar en el futuro y empezar antes de un día"
        )
    creado = await uow.domicilios.crear_domicilio(
        NuevoDomicilio(
            conjunto_id=contexto.conjunto_id,
            unidad_id=datos.unidad_id,
            origen=OrigenDomicilio.MANUAL,
            app_id=None,
            vinculacion_id=None,
            referencia_pedido=None,
            aplicacion=_texto_opcional(datos.aplicacion, "aplicación"),
            comercio=_texto_opcional(datos.comercio, "comercio"),
            domiciliario_nombre=None,
            domiciliario_documento=None,
            placa=None,
            llegada_estimada=None,
            desde=datos.desde,
            vence_en=datos.hasta,
            creado_por_id=contexto.usuario.id,
            creado_en=ahora,
        )
    )
    if creado is None:
        raise Conflicto("DOMICILIO_NO_CREADO", "No se pudo registrar el domicilio")
    return creado


async def cancelar(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, domicilio_id: UUID
) -> DomicilioEsperado:
    """El residente deja de esperar el domicilio y queda en la auditoría. El contrato con las
    apps no tiene un aviso de cancelación hacia la app (solo ``domicilio.ingreso`` y
    ``domicilio.salida``), así que no se le avisa; si después llega el domiciliario, la portería
    lo atiende como un domicilio sin anunciar."""
    domicilio = await uow.domicilios.domicilio(contexto.conjunto_id, domicilio_id, bloquear=True)
    if domicilio is None or not contexto.residencias(domicilio.unidad_id):
        raise NoEncontrado("DOMICILIO_NO_ENCONTRADO", "El domicilio no existe")
    _exigir_habitante(contexto, domicilio.unidad_id)
    if domicilio.estado != EstadoDomicilio.ESPERADO:
        raise Conflicto("DOMICILIO_NO_VIGENTE", "El domicilio ya no está esperado")
    await uow.domicilios.cambiar_estado(domicilio_id, EstadoDomicilio.CANCELADO)
    await _auditar(
        uow,
        "DOMICILIO_CANCELADO",
        "domicilio_esperado",
        domicilio_id,
        contexto.usuario.id,
        contexto.conjunto_id,
        {
            "origen": domicilio.origen.value,
            "appId": str(domicilio.app_id) if domicilio.app_id else None,
        },
    )
    return await _domicilio(uow, contexto, domicilio_id)


async def _domicilio(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, domicilio_id: UUID
) -> DomicilioEsperado:
    domicilio = await uow.domicilios.domicilio(contexto.conjunto_id, domicilio_id)
    if domicilio is None:
        raise NoEncontrado("DOMICILIO_NO_ENCONTRADO", "El domicilio no existe")
    return domicilio


async def registrar_ingreso(
    uow: UnidadDeTrabajo,
    reloj: Reloj,
    notificaciones: ServicioNotificaciones,
    contexto: ContextoConjunto,
    domicilio_id: UUID,
    datos: DatosIngreso,
) -> tuple[DomicilioEsperado, RegistroAcceso]:
    """La portería verifica la cédula física y registra la entrada con un toque."""
    _exigir_guarda(contexto)
    domicilio = await uow.domicilios.domicilio(contexto.conjunto_id, domicilio_id, bloquear=True)
    if domicilio is None:
        raise NoEncontrado("DOMICILIO_NO_ENCONTRADO", "El domicilio no existe")
    ahora = reloj.ahora()
    if domicilio.estado != EstadoDomicilio.ESPERADO or domicilio.vence_en <= ahora:
        raise Conflicto("DOMICILIO_NO_VIGENTE", "El domicilio ya no está esperado")
    if domicilio.desde > ahora:
        raise Conflicto(
            "DOMICILIO_FUERA_DE_FRANJA", "La franja del domicilio todavía no ha empezado"
        )
    if not datos.documento_verificado:
        raise DatosInvalidos(
            "DOCUMENTO_NO_VERIFICADO", "Verifica la cédula física del domiciliario"
        )
    if domicilio.origen == OrigenDomicilio.INTEGRACION:
        nombre = domicilio.domiciliario_nombre or ""
        documento = domicilio.domiciliario_documento
        placa = domicilio.placa
    else:
        nombre = _texto_opcional(datos.nombre, "nombre") or ""
        if len(nombre) < _MIN_NOMBRE or not datos.documento or not datos.documento.strip():
            raise DatosInvalidos(
                "DATOS_DOMICILIARIO", "Escribe el nombre y el documento del domiciliario"
            )
        documento = normalizar_documento(datos.documento)
        placa = normalizar_placa(datos.placa) if datos.placa and datos.placa.strip() else None
    registro = await uow.accesos.crear(
        NuevoRegistroAcceso(
            conjunto_id=contexto.conjunto_id,
            unidad_id=domicilio.unidad_id,
            guarda_id=contexto.usuario.id,
            autorizacion_id=None,
            tipo=TipoAcceso.DOMICILIO,
            nombre_persona=nombre,
            documento=documento,
            placa=placa,
            metodo_validacion=MetodoValidacion.DOMICILIO_ESPERADO,
            documento_verificado=True,
            observaciones=domicilio.aplicacion,
            hora_entrada=ahora,
        )
    )
    await uow.domicilios.cambiar_estado(domicilio_id, EstadoDomicilio.INGRESO, registro.id)
    actualizado = await _domicilio(uow, contexto, domicilio_id)
    await encolar_aviso(uow, actualizado, TipoEventoDomicilios.INGRESO, ahora)
    await avisar_ingreso(uow, notificaciones, registro, "/domicilios")
    return actualizado, registro


async def registrar_salida_domicilio(
    uow: UnidadDeTrabajo, reloj: Reloj, contexto: ContextoConjunto, domicilio_id: UUID
) -> DomicilioEsperado:
    """La salida se marca sobre el registro de acceso; el aviso a la app sale desde ahí."""
    _exigir_guarda(contexto)
    domicilio = await _domicilio(uow, contexto, domicilio_id)
    if domicilio.estado != EstadoDomicilio.INGRESO or domicilio.registro_acceso_id is None:
        raise Conflicto("DOMICILIO_SIN_INGRESO", "El domicilio no está adentro")
    await registrar_salida(uow, reloj, contexto, domicilio.registro_acceso_id)
    return await _domicilio(uow, contexto, domicilio_id)


async def vencer(uow: UnidadDeTrabajo, ahora: datetime) -> int:
    """Vence los esperados cuya franja terminó y cierra, sin aviso a la app, los que entraron
    hace más de ``HORAS_MAXIMAS_ADENTRO`` horas sin salida registrada."""
    vencidos = await uow.domicilios.vencer(ahora)
    cerrados = await uow.domicilios.cerrar_adentro(ahora - timedelta(hours=HORAS_MAXIMAS_ADENTRO))
    return vencidos + cerrados


async def purgar_eventos(uow: UnidadDeTrabajo, ahora: datetime) -> int:
    """Borra los eventos cerrados con las apps (y las marcas de pedidos cancelados) de más de
    los días que fija la plataforma (se leen en cada corrida). Cada app va en su propio punto
    de guardado."""
    retencion = await uow.retencion.plataforma()
    antes_de = ahora - timedelta(days=retencion.dias_eventos_domicilios)
    total = 0
    for app in await uow.domicilios.apps():
        try:
            async with uow.punto_de_guardado():
                total += await uow.domicilios.purgar(app.id, antes_de)
        except Exception:
            _log.exception("No se pudieron purgar los eventos de la app de domicilios %s", app.id)
    return total


# -- integración: peticiones firmadas de las apps -----------------------------------------


async def _autenticar(
    uow: UnidadDeTrabajo,
    proveedor: ProveedorDomicilios,
    firmas: CacheSecretosFirma,
    app_id: UUID,
    encabezados: Mapping[str, str],
    cuerpo: bytes,
    ahora: datetime,
) -> tuple[AppDomicilios, Mapping[str, Any]]:
    # Sin firma o con la marca vencida no se consulta la base ni Secrets Manager.
    proveedor.verificar_encabezados(encabezados, ahora)
    app = await uow.domicilios.app(app_id)
    if app is None or app.estado != EstadoAppDomicilios.ACTIVO:
        raise NoAutenticado("APP_NO_AUTORIZADA", "La app no está autorizada")
    secreto = await firmas.leer(app.secreto_ref)
    return app, proveedor.autenticar(secreto, encabezados, cuerpo, ahora)


async def canjear(
    uow: UnidadDeTrabajo,
    proveedor: ProveedorDomicilios,
    firmas: CacheSecretosFirma,
    app_id: UUID,
    encabezados: Mapping[str, str],
    cuerpo: bytes,
    ahora: datetime,
) -> str:
    """La app canjea el código del residente y recibe solo el identificador opaco."""
    app, datos = await _autenticar(uow, proveedor, firmas, app_id, encabezados, cuerpo, ahora)
    codigo = proveedor.leer_codigo(datos)
    vinculacion = await uow.domicilios.canjear(
        app.id, hash_codigo(codigo), secrets.token_urlsafe(24), ahora
    )
    if vinculacion is None or not await uow.domicilios.acepta(vinculacion.conjunto_id, app.id):
        # Se revierte el canje: el código sigue siendo de un solo uso y no se filtra si existía.
        raise NoEncontrado("CODIGO_INVALIDO", "El código no existe, venció o ya se usó")
    return vinculacion.identificador_entrega or ""


async def recibir_evento(
    uow: UnidadDeTrabajo,
    proveedor: ProveedorDomicilios,
    firmas: CacheSecretosFirma,
    notificaciones: ServicioNotificaciones,
    app_id: UUID,
    encabezados: Mapping[str, str],
    cuerpo: bytes,
    ahora: datetime,
) -> ResultadoEvento:
    """Firma inválida, marca vencida o cuerpo mal formado se rechazan sin dejar rastro. Un
    evento válido se registra antes de procesarlo: si se repite, no tiene efecto."""
    app, datos = await _autenticar(uow, proveedor, firmas, app_id, encabezados, cuerpo, ahora)
    evento = proveedor.leer_evento(datos)
    registro = await uow.domicilios.registrar_entrante(app.id, evento, ahora)
    if registro is None:
        return REPETIDO
    resultado = await _procesar(uow, notificaciones, app, evento, ahora)
    estado = (
        EstadoEventoDomicilios.PROCESADO
        if resultado.motivo is None
        else EstadoEventoDomicilios.RECHAZADO
    )
    await uow.domicilios.cerrar_entrante(registro, estado, resultado.motivo, ahora)
    return resultado


def _rechazo(motivo: str) -> ResultadoEvento:
    return ResultadoEvento(EstadoEventoDomicilios.RECHAZADO.value, motivo)


async def _procesar(
    uow: UnidadDeTrabajo,
    notificaciones: ServicioNotificaciones,
    app: AppDomicilios,
    evento: EventoEntrante,
    ahora: datetime,
) -> ResultadoEvento:
    vinculacion = await uow.domicilios.por_identificador(
        app.id, evento.pedido.identificador_entrega
    )
    if vinculacion is None:
        return _rechazo("IDENTIFICADOR_DESCONOCIDO")
    if not await uow.domicilios.acepta(vinculacion.conjunto_id, app.id):
        return _rechazo("APP_NO_ACEPTADA")
    if isinstance(evento.pedido, PedidoCancelado):
        return await _cancelado(uow, app, vinculacion, evento.pedido, ahora)
    return await _en_camino(uow, notificaciones, app, vinculacion, evento.pedido, ahora)


async def _cancelado(
    uow: UnidadDeTrabajo,
    app: AppDomicilios,
    vinculacion: Vinculacion,
    pedido: PedidoCancelado,
    ahora: datetime,
) -> ResultadoEvento:
    """Cancela el domicilio esperado. Si la app aún no lo había anunciado (los eventos pueden
    llegar en desorden), se recuerda la cancelación y el ``pedido.en_camino`` posterior se
    rechaza con ``PEDIDO_CANCELADO``."""
    referencia = pedido.referencia_pedido
    existente = await uow.domicilios.domicilio_de_pedido(app.id, referencia, bloquear=True)
    if existente is not None and (
        existente.vinculacion_id != vinculacion.id
        or not await uow.domicilios.cancelar_pedido(vinculacion.id, referencia)
    ):
        return _rechazo("PEDIDO_NO_ESPERADO")
    await uow.domicilios.marcar_cancelado(app.id, referencia, vinculacion.id, ahora)
    return ResultadoEvento(EstadoEventoDomicilios.PROCESADO.value)


async def _documento_en_camino(
    uow: UnidadDeTrabajo, app: AppDomicilios, pedido: PedidoEnCamino, ahora: datetime
) -> str | ResultadoEvento:
    """Documento normalizado del domiciliario, o el rechazo del anuncio."""
    if await uow.domicilios.pedido_cancelado(app.id, pedido.referencia_pedido):
        return _rechazo("PEDIDO_CANCELADO")
    if pedido.llegada_estimada > ahora + timedelta(hours=HORAS_MAXIMAS_ESPERA):
        return _rechazo("LLEGADA_FUERA_DE_RANGO")
    try:
        return normalizar_documento(pedido.domiciliario.documento)
    except DatosInvalidos:
        return _rechazo("DOCUMENTO_INVALIDO")


async def _actualizar_pedido(
    uow: UnidadDeTrabajo,
    existente: DomicilioEsperado,
    vinculacion: Vinculacion,
    pedido: PedidoEnCamino,
    documento: str,
    vence_en: datetime,
) -> ResultadoEvento:
    """Reenviar el anuncio corrige el domiciliario, la placa o la llegada mientras el domicilio
    siga esperado; después (o desde otra vinculación) es un pedido repetido."""
    if existente.vinculacion_id != vinculacion.id or existente.estado != EstadoDomicilio.ESPERADO:
        return _rechazo("PEDIDO_REPETIDO")
    await uow.domicilios.actualizar_pedido(
        existente.id,
        ActualizacionPedido(
            comercio=pedido.comercio,
            domiciliario_nombre=pedido.domiciliario.nombre,
            domiciliario_documento=documento,
            placa=pedido.placa,
            llegada_estimada=pedido.llegada_estimada,
            vence_en=vence_en,
        ),
    )
    return ResultadoEvento(EstadoEventoDomicilios.PROCESADO.value)


async def _en_camino(
    uow: UnidadDeTrabajo,
    notificaciones: ServicioNotificaciones,
    app: AppDomicilios,
    vinculacion: Vinculacion,
    pedido: PedidoEnCamino,
    ahora: datetime,
) -> ResultadoEvento:
    habitantes = await residentes_que_habitan(uow, vinculacion.conjunto_id, vinculacion.unidad_id)
    residente = next((u for u in habitantes if u.id == vinculacion.usuario_id), None)
    if residente is None:
        return _rechazo("SIN_RESIDENCIA")
    documento = await _documento_en_camino(uow, app, pedido, ahora)
    if isinstance(documento, ResultadoEvento):
        return documento
    configuracion = await uow.domicilios.configuracion(vinculacion.conjunto_id)
    vence_en = vencimiento_integrado(pedido.llegada_estimada, ahora, configuracion.margen_minutos)
    existente = await uow.domicilios.domicilio_de_pedido(
        app.id, pedido.referencia_pedido, bloquear=True
    )
    if existente is not None:
        return await _actualizar_pedido(uow, existente, vinculacion, pedido, documento, vence_en)
    creado = await uow.domicilios.crear_domicilio(
        NuevoDomicilio(
            conjunto_id=vinculacion.conjunto_id,
            unidad_id=vinculacion.unidad_id,
            origen=OrigenDomicilio.INTEGRACION,
            app_id=app.id,
            vinculacion_id=vinculacion.id,
            referencia_pedido=pedido.referencia_pedido,
            aplicacion=None,
            comercio=pedido.comercio,
            domiciliario_nombre=pedido.domiciliario.nombre,
            domiciliario_documento=documento,
            placa=pedido.placa,
            llegada_estimada=pedido.llegada_estimada,
            desde=ahora,
            vence_en=vence_en,
            creado_por_id=None,
            creado_en=ahora,
        )
    )
    if creado is None:
        return _rechazo("PEDIDO_REPETIDO")
    await notificaciones.notificar(
        uow,
        vinculacion.conjunto_id,
        [residente],
        AvisoInmediato(
            tipo="DOMICILIO_EN_CAMINO",
            titulo=f"Tu domicilio de {app.nombre} va en camino",
            cuerpo=(
                f"{pedido.comercio or 'Tu pedido'} llega a {creado.unidad_etiqueta}. "
                "La portería ya lo tiene en la lista de domicilios esperados."
            ),
            ruta="/domicilios",
            etiqueta=f"domicilio-{creado.id}",
        ),
    )
    return ResultadoEvento(EstadoEventoDomicilios.PROCESADO.value)


# -- worker: avisos salientes -------------------------------------------------------------


async def tomar_envio(
    uow: UnidadDeTrabajo, ahora: datetime, parametros: ParametrosEnvioDomicilios
) -> EnvioPendiente | None:
    """Los avisos de una app suspendida no se envían: se cierran como FALLIDO con el motivo
    ``APP_SUSPENDIDA``."""
    await uow.domicilios.descartar_envios_suspendidas(ahora, MOTIVO_APP_SUSPENDIDA)
    return await uow.domicilios.tomar_envio(ahora, parametros.minutos_abandono)


async def enviar(
    envio: EnvioPendiente, proveedor: ProveedorDomicilios, firmas: CacheSecretosFirma
) -> ResultadoEnvio:
    try:
        secreto = await firmas.leer(envio.secreto_ref)
    except Exception:
        return ResultadoEnvio(False, "No se pudo leer el secreto de firma")
    return await proveedor.enviar(envio.url_eventos, secreto, envio.cuerpo)


async def cerrar_envio(
    uow: UnidadDeTrabajo,
    envio: EnvioPendiente,
    resultado: ResultadoEnvio,
    ahora: datetime,
    parametros: ParametrosEnvioDomicilios,
) -> None:
    if resultado.exitoso:
        await uow.domicilios.cerrar_envio(
            envio.id, EstadoEventoDomicilios.ENVIADO, None, None, ahora
        )
        return
    intentos = envio.intentos + 1
    if intentos >= parametros.max_intentos:
        await uow.domicilios.cerrar_envio(
            envio.id, EstadoEventoDomicilios.FALLIDO, resultado.error, None, ahora
        )
        return
    await uow.domicilios.cerrar_envio(
        envio.id,
        EstadoEventoDomicilios.PENDIENTE_ENVIO,
        resultado.error,
        proximo_intento(intentos, ahora, parametros.max_minutos_reintento),
        ahora,
    )
