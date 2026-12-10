"""Derechos de los titulares (Ley 1581 de 2012): «Mis datos» (README, sección 6.7).

**Acceso.** El titular pide una copia de sus datos; queda una sola en preparación por persona.
La tarea ``exportacionesTitular`` (y el worker) arma un ZIP con un JSON por módulo y por
conjunto, lo sube al almacén privado y avisa al titular. La copia se descarga con una URL
firmada de pocos minutos hasta ``dias_retencion_exportacion``; luego se borra el objeto.
La copia respeta las reglas de visibilidad de cada módulo: un arrendatario no recibe la
cartera anterior a su arriendo, un familiar sin permiso no recibe la cartera, y quien tiene un
rol de control (administración, consejo, auditoría) solo recibe lo suyo, no lo del conjunto.

**Consulta y reclamos.** La solicitud recibe un radicado por conjunto y año local
(``HD-2026-0001``; las de la plataforma, ``HDP-…``) y un plazo en días hábiles con festivos de
Colombia: 10 para consultas y 15 para reclamos, prorrogables una vez (5 y 8) con motivo antes
de vencer. Las atiende la administración del conjunto (aunque la suscripción esté suspendida:
es un deber legal) o, sin conjunto, el SUPER_ADMIN. La respuesta escrita le llega al titular por
correo y por push. La tarea ``solicitudesTitularPorVencer`` avisa a quien atiende antes de
vencer y al vencer.

**Supresión y revocación.** Aprobarlas cierra el acceso (las membresías de residente terminan
como en ``dar_de_baja_residente``: con su hogar, visitas, trasteos, vehículos y emprendimientos;
la cuenta se deshabilita si no le quedan membresías) y anonimiza lo que no hay deber de
conservar. Lo obligatorio (contabilidad, actas, procesos de convivencia, auditoría) se conserva
bloqueado y el titular queda marcado como suprimido; la respuesta le explica qué se conservó.
Mientras se tramita la revocación, el titular sigue entrando.
"""

import io
import json
import logging
import re
import zipfile
from collections.abc import Awaitable, Callable, Iterable, Sequence
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from functools import partial
from ipaddress import IPv4Address, IPv6Address
from uuid import UUID

from app.application.avisos import FIRMA_CORREO, Avisos, pesos
from app.application.cartera import periodo_visible_desde, unidades_con_finanzas
from app.application.configuracion.motor import MotorConfiguracion
from app.application.cuentas import deshabilitar_si_sin_membresias
from app.application.efectos import EfectosDiferidos, efectos_diferidos
from app.application.notificaciones import ServicioNotificaciones
from app.application.terminacion import dar_de_baja_residente
from app.core.errores import AccesoDenegado, Conflicto, DatosInvalidos, NoEncontrado
from app.domain.calendario import dias_habiles_entre, sumar_dias_habiles
from app.domain.derechos_titular import (
    DOMINIO_SUPRIMIDO,
    NOMBRE_SUPRIMIDO,
    AlcanceSupresion,
    ConjuntoDelTitular,
    EstadoExportacion,
    EstadoSolicitudTitular,
    Exportacion,
    NuevaSolicitudTitular,
    SolicitudTitular,
    TipoSolicitudTitular,
)
from app.domain.entidades import ContextoConjunto, EventoAuditoria, NuevoCorreo, Usuario
from app.domain.enums import Rol
from app.domain.mensajeria import PoliticaReintentos
from app.domain.puertos import (
    AlmacenArchivos,
    AvisoInmediato,
    ProveedorIdentidad,
    UnidadDeTrabajo,
)
from app.domain.puertos_derechos_titular import ObligacionesTitular, Registro

_log = logging.getLogger(__name__)

CorreosSuperAdmin = Callable[[], Awaitable[Sequence[str]]]

_MIN_TEXTO = 10
_MAX_DESCRIPCION = 5000
_MAX_MOTIVO = 2000
_MAX_RESPUESTA = 10000
_TIPO_CONTENIDO_ZIP = "application/zip"

_NOMBRE_TIPO = {
    TipoSolicitudTitular.CONSULTA: "consulta",
    TipoSolicitudTitular.RECTIFICACION: "rectificación",
    TipoSolicitudTitular.SUPRESION: "supresión",
    TipoSolicitudTitular.REVOCACION: "revocación de la autorización",
}

# Lo que se conserva siempre al suprimir en un conjunto, y por qué.
CONSERVADO_EN_CONJUNTO = (
    "El historial de tus membresías (unidad, calidad y fechas): registro de propietarios y "
    "residentes de la copropiedad (Ley 675 de 2001).",
    "Las cuentas de cobro, los pagos, los recibos y los certificados de la unidad: soportes "
    "contables que se conservan diez años (Ley 962 de 2005, art. 28).",
    "Tus asistencias, votos y poderes en asambleas: prueba de las decisiones de la asamblea y de "
    "sus actas (Ley 675 de 2001, art. 47).",
    "Los procesos de convivencia de la unidad y las PQRS que los originaron: debido proceso "
    "(Ley 675 de 2001, arts. 59 y 60).",
    "Los registros de portería y de visitas: se anonimizan al cumplirse la retención del conjunto.",
    "El registro de auditoría y la constancia de los correos enviados (tipo, estado y fechas, "
    "sin su contenido).",
    "Esta solicitud y su respuesta: prueba de la atención de tu reclamo (Ley 1581 de 2012, "
    "art. 15).",
)
CONSERVADO_EN_PLATAFORMA = (
    "Tus aceptaciones de la política de tratamiento de datos: prueba de la autorización "
    "(Ley 1581 de 2012, art. 9).",
)


@dataclass(frozen=True, slots=True)
class DetalleSolicitud:
    solicitud: SolicitudTitular
    # Solo para supresiones y revocaciones abiertas: lo que obliga a conservar y lo que arrastra.
    alcance: AlcanceSupresion | None
    dias_habiles_restantes: int
    # Abierta y dentro de los días de aviso de la configuración (o ya vencida).
    por_vencer: bool


@dataclass(frozen=True, slots=True)
class MisDatos:
    ambitos: Sequence[ConjuntoDelTitular]
    exportaciones: Sequence[Exportacion]
    solicitudes: Sequence[SolicitudTitular]
    dias_retencion: int


def _texto(valor: str, codigo: str, nombre: str, maximo: int) -> str:
    limpio = valor.strip()
    if not _MIN_TEXTO <= len(limpio) <= maximo:
        raise DatosInvalidos(codigo, f"{nombre} debe tener de {_MIN_TEXTO} a {maximo} caracteres")
    return limpio


def _fecha(valor: date) -> str:
    return valor.strftime("%d/%m/%Y")


def _ambito(solicitud: SolicitudTitular) -> str:
    return solicitud.conjunto_nombre or "la plataforma tuCasa"


async def _auditar(
    uow: UnidadDeTrabajo,
    accion: str,
    solicitud: SolicitudTitular,
    usuario_id: UUID | None,
    datos: dict[str, object] | None = None,
) -> None:
    await uow.auditoria.registrar(
        EventoAuditoria(
            accion=accion,
            entidad="solicitud_titular",
            entidad_id=str(solicitud.id),
            usuario_id=usuario_id,
            conjunto_id=solicitud.conjunto_id,
            datos={
                "radicado": solicitud.radicado,
                "tipo": str(solicitud.tipo),
                "titularId": str(solicitud.titular_id),
                **(datos or {}),
            },
        )
    )


async def _correo_titular(
    uow: UnidadDeTrabajo,
    solicitud: SolicitudTitular,
    destinatario: str,
    tipo: str,
    asunto: str,
    cuerpo: str,
) -> None:
    await uow.correos.encolar(
        NuevoCorreo(
            conjunto_id=solicitud.conjunto_id,
            tipo=tipo,
            destinatario=destinatario,
            asunto=asunto,
            cuerpo=cuerpo + FIRMA_CORREO,
        )
    )


async def _atendientes(
    uow: UnidadDeTrabajo, conjunto_id: UUID | None, correos_super_admin: CorreosSuperAdmin
) -> list[Usuario]:
    """Quien atiende las solicitudes: la administración del conjunto o el SUPER_ADMIN."""
    if conjunto_id is not None:
        return [m.usuario for m in await uow.membresias.buscar(conjunto_id, rol=Rol.ADMIN)]
    usuarios = []
    for correo in await correos_super_admin():
        usuario = await uow.usuarios.por_email(correo)
        if usuario is not None:
            usuarios.append(usuario)
    return usuarios


def ruta_atencion(conjunto_id: UUID | None, solicitud_id: UUID) -> str:
    if conjunto_id is None:
        return f"/plataforma/solicitudes-titular/{solicitud_id}"
    return f"/solicitudes-titular/{solicitud_id}"


# -- titular ---------------------------------------------------------------------------------


async def mis_datos(uow: UnidadDeTrabajo, usuario: Usuario) -> MisDatos:
    repo = uow.derechos_titular
    return MisDatos(
        ambitos=await repo.conjuntos_del_titular(usuario.id),
        exportaciones=await repo.exportaciones_de(usuario.id),
        solicitudes=await repo.de_titular(usuario.id),
        dias_retencion=(await repo.configuracion()).dias_retencion_exportacion,
    )


async def solicitar_copia(uow: UnidadDeTrabajo, usuario: Usuario, ahora: datetime) -> Exportacion:
    repo = uow.derechos_titular
    if await repo.exportacion_en_curso(usuario.id):
        raise Conflicto(
            "COPIA_EN_PREPARACION",
            "Ya estamos preparando una copia de tus datos; espera a que esté",
        )
    exportacion = await repo.crear_exportacion(usuario.id, ahora)
    await uow.auditoria.registrar(
        EventoAuditoria(
            accion="COPIA_DATOS_SOLICITADA",
            entidad="exportacion_titular",
            entidad_id=str(exportacion.id),
            usuario_id=usuario.id,
        )
    )
    return exportacion


async def url_copia(
    uow: UnidadDeTrabajo,
    almacen: AlmacenArchivos,
    usuario: Usuario,
    exportacion_id: UUID,
    ahora: datetime,
) -> str:
    repo = uow.derechos_titular
    exportacion = await repo.exportacion(usuario.id, exportacion_id)
    if exportacion is None:
        raise NoEncontrado("COPIA_NO_ENCONTRADA", "La copia no existe")
    if (
        exportacion.estado != EstadoExportacion.LISTA
        or exportacion.llave is None
        or (exportacion.expira_en is not None and exportacion.expira_en <= ahora)
    ):
        raise Conflicto("COPIA_NO_DISPONIBLE", "La copia ya no está disponible; pide una nueva")
    minutos = (await repo.configuracion()).minutos_enlace_exportacion
    await uow.auditoria.registrar(
        EventoAuditoria(
            accion="COPIA_DATOS_DESCARGADA",
            entidad="exportacion_titular",
            entidad_id=str(exportacion.id),
            usuario_id=usuario.id,
        )
    )
    nombre = f"mis-datos-tucasa-{exportacion.solicitada_en:%Y%m%d}.zip"
    return await almacen.url_descarga(exportacion.llave, nombre, minutos * 60)


async def radicar(
    uow: UnidadDeTrabajo,
    notificaciones: ServicioNotificaciones,
    correos_super_admin: CorreosSuperAdmin,
    usuario: Usuario,
    conjunto_id: UUID | None,
    tipo: TipoSolicitudTitular,
    descripcion: str,
    ahora: datetime,
    hoy: date,
) -> SolicitudTitular:
    """Radica la solicitud. ``hoy`` es la fecha local: de ella salen el año del radicado y el
    plazo."""
    texto = _texto(descripcion, "DESCRIPCION_INVALIDA", "La descripción", _MAX_DESCRIPCION)
    repo = uow.derechos_titular
    if conjunto_id is not None and not any(
        c.conjunto_id == conjunto_id for c in await repo.conjuntos_del_titular(usuario.id)
    ):
        raise NoEncontrado("CONJUNTO_NO_ENCONTRADO", "No tienes datos en ese conjunto")
    if tipo.suprime and await repo.supresion_abierta(usuario.id, conjunto_id):
        raise Conflicto(
            "SUPRESION_EN_TRAMITE", "Ya tienes una solicitud de supresión o revocación en trámite"
        )
    configuracion = await repo.configuracion()
    solicitud = await repo.crear(
        NuevaSolicitudTitular(
            conjunto_id=conjunto_id,
            titular_id=usuario.id,
            anio=hoy.year,
            tipo=tipo,
            descripcion=texto,
            radicada_en=ahora,
            vence_el=sumar_dias_habiles(hoy, configuracion.plazo(tipo)),
        )
    )
    await _auditar(
        uow,
        "AUTORIZACION_DATOS_REVOCADA"
        if tipo == TipoSolicitudTitular.REVOCACION
        else "SOLICITUD_TITULAR_RADICADA",
        solicitud,
        usuario.id,
        {"venceEl": solicitud.vence_el.isoformat()},
    )
    await _correo_titular(
        uow,
        solicitud,
        usuario.email,
        "SOLICITUD_TITULAR_RADICADA",
        f"Radicamos tu solicitud {solicitud.radicado}",
        (
            f"Recibimos tu solicitud de {_NOMBRE_TIPO[tipo]} ante {_ambito(solicitud)} con el "
            f"radicado {solicitud.radicado}.\n\nTe responderemos por escrito a más tardar el "
            f"{_fecha(solicitud.vence_el)} ({configuracion.plazo(tipo)} días hábiles, "
            "Ley 1581 de 2012). Puedes seguirla en «Mi perfil › Mis datos»."
            + ("\n\nMientras se tramita puedes seguir usando tuCasa." if tipo.suprime else "")
        ),
    )
    await notificaciones.notificar(
        uow,
        conjunto_id,
        await _atendientes(uow, conjunto_id, correos_super_admin),
        AvisoInmediato(
            tipo="SOLICITUD_TITULAR_RADICADA",
            titulo=f"Solicitud de datos personales {solicitud.radicado}",
            cuerpo=(
                f"{usuario.nombre_completo} radicó una {_NOMBRE_TIPO[tipo]}. Vence el "
                f"{_fecha(solicitud.vence_el)}."
            ),
            ruta=ruta_atencion(conjunto_id, solicitud.id),
            etiqueta=f"solicitud-titular-{solicitud.id}",
        ),
    )
    return solicitud


async def mi_solicitud(
    uow: UnidadDeTrabajo, usuario: Usuario, solicitud_id: UUID
) -> SolicitudTitular:
    solicitud = await uow.derechos_titular.del_titular(usuario.id, solicitud_id)
    if solicitud is None:
        raise NoEncontrado("SOLICITUD_NO_ENCONTRADA", "La solicitud no existe")
    return solicitud


# -- atención (administración del conjunto o SUPER_ADMIN) ------------------------------------


def exigir_admin(contexto: ContextoConjunto) -> None:
    """La administración atiende las solicitudes aunque la suscripción esté suspendida."""
    if not contexto.tiene_rol(Rol.ADMIN):
        raise AccesoDenegado("ROL_INSUFICIENTE", "No tienes permiso para esta acción")


async def listar(
    uow: UnidadDeTrabajo, conjunto_id: UUID | None, estado: EstadoSolicitudTitular | None, hoy: date
) -> Sequence[DetalleSolicitud]:
    """Solicitudes del conjunto (o de la plataforma) con los días hábiles que les quedan."""
    aviso = (await uow.derechos_titular.configuracion()).dias_habiles_aviso_vencimiento
    return [
        _con_plazo(s, None, hoy, aviso)
        for s in await uow.derechos_titular.listar(conjunto_id, {estado} if estado else None)
    ]


def _con_plazo(
    solicitud: SolicitudTitular, alcance: AlcanceSupresion | None, hoy: date, aviso: int
) -> DetalleSolicitud:
    restantes = dias_habiles_entre(hoy, solicitud.vence_el)
    return DetalleSolicitud(
        solicitud=solicitud,
        alcance=alcance,
        dias_habiles_restantes=restantes,
        por_vencer=solicitud.abierta and restantes <= aviso,
    )


async def _solicitud(
    uow: UnidadDeTrabajo, conjunto_id: UUID | None, solicitud_id: UUID, *, bloquear: bool = False
) -> SolicitudTitular:
    solicitud = await uow.derechos_titular.por_id(conjunto_id, solicitud_id, bloquear=bloquear)
    if solicitud is None:
        raise NoEncontrado("SOLICITUD_NO_ENCONTRADA", "La solicitud no existe")
    return solicitud


def _abierta(solicitud: SolicitudTitular) -> None:
    if not solicitud.abierta:
        raise Conflicto("SOLICITUD_CERRADA", "La solicitud ya fue respondida")


async def _conjuntos_de_supresion(uow: UnidadDeTrabajo, solicitud: SolicitudTitular) -> list[UUID]:
    if solicitud.conjunto_id is not None:
        return [solicitud.conjunto_id]
    return [
        c.conjunto_id
        for c in await uow.derechos_titular.conjuntos_del_titular(solicitud.titular_id)
    ]


async def alcance_supresion(
    uow: UnidadDeTrabajo, solicitud: SolicitudTitular, hoy: date
) -> AlcanceSupresion:
    obligaciones: list[str] = []
    familiares: list[str] = []
    roles: list[str] = []
    for conjunto_id in await _conjuntos_de_supresion(uow, solicitud):
        obligaciones.extend(
            _textos_obligaciones(
                await uow.derechos_titular.obligaciones(conjunto_id, solicitud.titular_id, hoy)
            )
        )
        for membresia in await uow.membresias.activas_en_conjunto(
            solicitud.titular_id, conjunto_id
        ):
            if membresia.rol != Rol.RESIDENT:
                roles.append(str(membresia.rol))
                continue
            familiares.extend(
                m.usuario.nombre_completo
                for m in await uow.membresias.buscar(
                    conjunto_id, hogar_de_id=membresia.id, incluir_fuera_de_vigencia=True
                )
                if m.membresia.id != membresia.id
            )
    return AlcanceSupresion(
        obligaciones=tuple(obligaciones),
        familiares=tuple(sorted(set(familiares))),
        roles_vigentes=tuple(sorted(set(roles))),
    )


async def detalle(
    uow: UnidadDeTrabajo, conjunto_id: UUID | None, solicitud_id: UUID, hoy: date
) -> DetalleSolicitud:
    solicitud = await _solicitud(uow, conjunto_id, solicitud_id)
    alcance = (
        await alcance_supresion(uow, solicitud, hoy)
        if solicitud.tipo.suprime and solicitud.abierta
        else None
    )
    aviso = (await uow.derechos_titular.configuracion()).dias_habiles_aviso_vencimiento
    return _con_plazo(solicitud, alcance, hoy, aviso)


async def tramitar(
    uow: UnidadDeTrabajo, actor: Usuario, conjunto_id: UUID | None, solicitud_id: UUID
) -> SolicitudTitular:
    solicitud = await _solicitud(uow, conjunto_id, solicitud_id, bloquear=True)
    _abierta(solicitud)
    if solicitud.estado == EstadoSolicitudTitular.RADICADA:
        await uow.derechos_titular.tramitar(solicitud.id)
        await _auditar(uow, "SOLICITUD_TITULAR_EN_TRAMITE", solicitud, actor.id)
    return await _solicitud(uow, conjunto_id, solicitud_id)


async def prorrogar(
    uow: UnidadDeTrabajo,
    notificaciones: ServicioNotificaciones,
    actor: Usuario,
    conjunto_id: UUID | None,
    solicitud_id: UUID,
    motivo: str,
    hoy: date,
    ahora: datetime,
) -> SolicitudTitular:
    """Prórroga única, antes de vencer el plazo, informando el motivo al titular."""
    texto = _texto(motivo, "MOTIVO_INVALIDO", "El motivo", _MAX_MOTIVO)
    repo = uow.derechos_titular
    solicitud = await _solicitud(uow, conjunto_id, solicitud_id, bloquear=True)
    _abierta(solicitud)
    if solicitud.prorrogada_en is not None:
        raise Conflicto("YA_PRORROGADA", "El plazo de la solicitud ya se prorrogó una vez")
    if hoy > solicitud.vence_el:
        raise Conflicto("PLAZO_VENCIDO", "El plazo ya venció: solo se prorroga antes de vencer")
    configuracion = await repo.configuracion()
    nuevo = sumar_dias_habiles(solicitud.vence_el, configuracion.prorroga(solicitud.tipo))
    await repo.prorrogar(solicitud.id, nuevo, texto, ahora)
    if solicitud.estado == EstadoSolicitudTitular.RADICADA:
        await repo.tramitar(solicitud.id)
    await _auditar(
        uow,
        "SOLICITUD_TITULAR_PRORROGADA",
        solicitud,
        actor.id,
        {"venceEl": nuevo.isoformat(), "anterior": solicitud.vence_el.isoformat()},
    )
    titular = await uow.usuarios.por_id(solicitud.titular_id)
    if titular is not None:
        await _correo_titular(
            uow,
            solicitud,
            titular.email,
            "SOLICITUD_TITULAR_PRORROGADA",
            f"Prórroga de tu solicitud {solicitud.radicado}",
            (
                f"{_ambito(solicitud)} necesita más tiempo para responder tu solicitud "
                f"{solicitud.radicado}.\n\nMotivo: {texto}\n\nLa respuesta llegará a más tardar "
                f"el {_fecha(nuevo)}."
            ),
        )
        await notificaciones.notificar(
            uow,
            solicitud.conjunto_id,
            [titular],
            AvisoInmediato(
                tipo="SOLICITUD_TITULAR_PRORROGADA",
                titulo=f"Prórroga de tu solicitud {solicitud.radicado}",
                cuerpo=f"La respuesta llegará a más tardar el {_fecha(nuevo)}.",
                ruta="/cuenta/mis-datos",
                etiqueta=f"solicitud-titular-{solicitud.id}",
                respaldo_correo=False,
            ),
        )
    return await _solicitud(uow, conjunto_id, solicitud_id)


@dataclass(frozen=True, slots=True)
class ServiciosSupresion:
    """Lo que necesita aplicar una supresión (cierre del acceso y borrado de archivos)."""

    identidad: ProveedorIdentidad
    motor: MotorConfiguracion
    avisos: Avisos
    almacen: AlmacenArchivos


async def responder(
    uow: UnidadDeTrabajo,
    notificaciones: ServicioNotificaciones,
    servicios: ServiciosSupresion,
    actor: Usuario,
    conjunto_id: UUID | None,
    solicitud_id: UUID,
    procede: bool,
    respuesta: str,
    hoy: date,
    ahora: datetime,
) -> SolicitudTitular:
    """Respuesta escrita al titular. Una supresión o revocación que procede se aplica aquí."""
    texto = _texto(respuesta, "RESPUESTA_INVALIDA", "La respuesta", _MAX_RESPUESTA)
    solicitud = await _solicitud(uow, conjunto_id, solicitud_id, bloquear=True)
    _abierta(solicitud)
    titular = await uow.usuarios.por_id(solicitud.titular_id)
    if titular is None:
        raise NoEncontrado("SOLICITUD_NO_ENCONTRADA", "La solicitud no existe")
    conservado: list[str] = []
    suprimir = procede and solicitud.tipo.suprime
    if suprimir:
        conservado = await _suprimir(uow, servicios, actor, solicitud, titular, hoy, ahora)
    estado = EstadoSolicitudTitular.RESUELTA if procede else EstadoSolicitudTitular.RECHAZADA
    await uow.derechos_titular.resolver(
        solicitud.id, estado, texto, actor.id, ahora, conservado, suprimir
    )
    await _auditar(
        uow,
        "SOLICITUD_TITULAR_RESUELTA" if procede else "SOLICITUD_TITULAR_RECHAZADA",
        solicitud,
        actor.id,
        {"supresionAplicada": suprimir, "conservado": len(conservado)},
    )
    detalle_conservado = (
        "\n\nLo que se conserva y por qué:\n" + "\n".join(f"- {c}" for c in conservado)
        if conservado
        else ""
    )
    # El correo va a la dirección con que radicó, aunque la cuenta ya esté anonimizada.
    await _correo_titular(
        uow,
        solicitud,
        titular.email,
        "SOLICITUD_TITULAR_RESPONDIDA",
        f"Respuesta a tu solicitud {solicitud.radicado}",
        (
            f"{_ambito(solicitud)} "
            f"{'atendió' if procede else 'no aceptó'} tu solicitud de "
            f"{_NOMBRE_TIPO[solicitud.tipo]} {solicitud.radicado}.\n\nRespuesta:\n{texto}"
            f"{detalle_conservado}\n\nSi no estás de acuerdo puedes acudir a la Superintendencia "
            "de Industria y Comercio (Ley 1581 de 2012, art. 16)."
        ),
    )
    await notificaciones.notificar(
        uow,
        solicitud.conjunto_id,
        [titular],
        AvisoInmediato(
            tipo="SOLICITUD_TITULAR_RESPONDIDA",
            titulo=f"Respuesta a tu solicitud {solicitud.radicado}",
            cuerpo="Ya puedes leer la respuesta en «Mis datos».",
            ruta="/cuenta/mis-datos",
            etiqueta=f"solicitud-titular-{solicitud.id}",
            respaldo_correo=False,
        ),
    )
    return await _solicitud(uow, conjunto_id, solicitud_id)


# -- supresión -------------------------------------------------------------------------------


def _textos_obligaciones(obligaciones: ObligacionesTitular) -> list[str]:
    textos = [
        f"Eres propietario de {unidad}: tu nombre y tu documento siguen en el registro de "
        "propietarios mientras lo seas (Ley 675 de 2001)."
        for unidad in obligaciones.propiedades
    ]
    textos.extend(
        f"Saldo pendiente de {pesos(s.saldo)} en {s.unidad}: se conservan tus datos de "
        "identificación y contacto para el cobro hasta que se pague."
        for s in obligaciones.saldos
    )
    textos.extend(
        f"Proceso de convivencia {p.radicado} abierto en {p.unidad}: se conserva hasta su cierre."
        for p in obligaciones.procesos
    )
    return textos


async def _suprimir_en_conjunto(
    uow: UnidadDeTrabajo,
    servicios: ServiciosSupresion,
    efectos: EfectosDiferidos,
    actor: Usuario,
    solicitud: SolicitudTitular,
    titular: Usuario,
    conjunto_id: UUID,
    hoy: date,
    ahora: datetime,
) -> ObligacionesTitular:
    repo = uow.derechos_titular
    obligaciones = await repo.obligaciones(conjunto_id, titular.id, hoy)
    for membresia in await uow.membresias.activas_en_conjunto(titular.id, conjunto_id):
        # Una membresía pudo terminar ya con la de su titular de hogar.
        miembro = await uow.membresias.miembro(conjunto_id, membresia.id)
        if miembro is None or not miembro.membresia.activo:
            continue
        await dar_de_baja_residente(
            uow,
            servicios.identidad,
            efectos,
            servicios.motor,
            servicios.avisos,
            actor.id,
            miembro,
            hoy,
            ahora,
            terminar=True,
        )
    resultado = await repo.anonimizar_en_conjunto(conjunto_id, titular.id, titular.email, ahora)
    for llave in await uow.archivos.eliminar(conjunto_id, resultado.archivos):
        efectos.al_confirmar(partial(servicios.almacen.eliminar, llave))
    await repo.marcar_suprimido(titular.id, conjunto_id, solicitud.id, obligaciones.hay, ahora)
    await uow.auditoria.registrar(
        EventoAuditoria(
            accion="TITULAR_SUPRIMIDO",
            entidad="usuario",
            entidad_id=str(titular.id),
            usuario_id=actor.id,
            conjunto_id=conjunto_id,
            datos={
                "radicado": solicitud.radicado,
                "parcial": obligaciones.hay,
                "emprendimientos": resultado.emprendimientos,
                "anuncios": resultado.anuncios,
                "pqrs": resultado.pqrs,
                "mensajesPqrs": resultado.mensajes_pqrs,
                "reservas": resultado.reservas,
                "correos": resultado.correos,
                "avisosPush": resultado.avisos_push,
                "notificaciones": resultado.notificaciones,
                "archivos": len(resultado.archivos),
            },
        )
    )
    return obligaciones


async def _suprimir(
    uow: UnidadDeTrabajo,
    servicios: ServiciosSupresion,
    actor: Usuario,
    solicitud: SolicitudTitular,
    titular: Usuario,
    hoy: date,
    ahora: datetime,
) -> list[str]:
    """Aplica la supresión y devuelve lo que se conservó (y por qué)."""
    conjuntos = await _conjuntos_de_supresion(uow, solicitud)
    roles = sorted(
        {
            f"{m.rol}"
            for conjunto_id in conjuntos
            for m in await uow.membresias.activas_en_conjunto(titular.id, conjunto_id)
            if m.rol != Rol.RESIDENT
        }
    )
    if roles:
        raise Conflicto(
            "TITULAR_CON_ROLES",
            f"El titular tiene roles vigentes ({', '.join(roles)}): retíralos primero desde "
            "Configuración (requiere la aprobación del consejo).",
        )
    obligaciones: list[str] = []
    async with efectos_diferidos() as efectos:
        for conjunto_id in conjuntos:
            obligaciones.extend(
                _textos_obligaciones(
                    await _suprimir_en_conjunto(
                        uow, servicios, efectos, actor, solicitud, titular, conjunto_id, hoy, ahora
                    )
                )
            )
        # En un conjunto, ``dar_de_baja_residente`` ya deshabilitó la cuenta si no le quedan
        # membresías; en la plataforma, además, se anonimiza la cuenta.
        if solicitud.conjunto_id is None:
            obligaciones.extend(
                await _suprimir_cuenta(
                    uow, servicios, efectos, actor, solicitud, titular, bool(obligaciones), ahora
                )
            )
    base = CONSERVADO_EN_CONJUNTO if conjuntos else ()
    extra = CONSERVADO_EN_PLATAFORMA if solicitud.conjunto_id is None else ()
    return [*obligaciones, *base, *extra]


async def _suprimir_cuenta(
    uow: UnidadDeTrabajo,
    servicios: ServiciosSupresion,
    efectos: EfectosDiferidos,
    actor: Usuario,
    solicitud: SolicitudTitular,
    titular: Usuario,
    con_obligaciones: bool,
    ahora: datetime,
) -> list[str]:
    """Supresión en la plataforma: la cuenta. Sin obligaciones pendientes se reemplazan el
    nombre y el correo, se borran teléfono y documento y se elimina la cuenta de acceso; con
    obligaciones se conservan nombre, correo y documento y la cuenta solo se deshabilita."""
    repo = uow.derechos_titular
    for llave in await repo.eliminar_exportaciones(titular.id):
        efectos.al_confirmar(partial(servicios.almacen.eliminar, llave))
    await deshabilitar_si_sin_membresias(uow, servicios.identidad, efectos, titular)
    await uow.suscripciones_push.eliminar_de_usuario(titular.id)
    await repo.anonimizar_cuenta(
        titular.id,
        NOMBRE_SUPRIMIDO,
        f"titular-{titular.id.hex}@{DOMINIO_SUPRIMIDO}",
        conservar_identidad=con_obligaciones,
    )
    if not con_obligaciones:
        efectos.al_confirmar(partial(servicios.identidad.eliminar, titular.cognito_sub))
    await repo.marcar_suprimido(titular.id, None, solicitud.id, con_obligaciones, ahora)
    await uow.auditoria.registrar(
        EventoAuditoria(
            accion="CUENTA_TITULAR_SUPRIMIDA",
            entidad="usuario",
            entidad_id=str(titular.id),
            usuario_id=actor.id,
            datos={"radicado": solicitud.radicado, "parcial": con_obligaciones},
        )
    )
    if con_obligaciones:
        return [
            "Por las obligaciones pendientes se conservan tu nombre, tu correo y tu documento; "
            "se borró tu teléfono y tu cuenta quedó deshabilitada."
        ]
    return []


# -- alertas de vencimiento ------------------------------------------------------------------


async def alertar_vencimientos(
    uow: UnidadDeTrabajo,
    notificaciones: ServicioNotificaciones,
    correos_super_admin: CorreosSuperAdmin,
    hoy: date,
    ahora: datetime,
) -> int:
    """Tarea periódica: avisa a quien atiende cuando una solicitud está por vencer (una vez) y
    cuando venció (una vez). Cada solicitud va en su propio punto de guardado."""
    repo = uow.derechos_titular
    configuracion = await repo.configuracion()
    hasta = sumar_dias_habiles(hoy, configuracion.dias_habiles_aviso_vencimiento)
    avisadas = 0
    for solicitud in await repo.por_vencer(hasta):
        vencida = solicitud.vence_el < hoy
        if not vencida and solicitud.avisada_por_vencer:
            continue
        try:
            async with uow.punto_de_guardado():
                await notificaciones.notificar(
                    uow,
                    solicitud.conjunto_id,
                    await _atendientes(uow, solicitud.conjunto_id, correos_super_admin),
                    AvisoInmediato(
                        tipo="SOLICITUD_TITULAR_VENCIDA"
                        if vencida
                        else "SOLICITUD_TITULAR_POR_VENCER",
                        titulo=(
                            f"Venció el plazo de {solicitud.radicado}"
                            if vencida
                            else f"{solicitud.radicado} vence el {_fecha(solicitud.vence_el)}"
                        ),
                        cuerpo=(
                            "La solicitud de datos personales sigue sin respuesta."
                            if vencida
                            else "Responde la solicitud de datos personales antes del plazo legal."
                        ),
                        ruta=ruta_atencion(solicitud.conjunto_id, solicitud.id),
                        etiqueta=f"solicitud-titular-{solicitud.id}",
                    ),
                )
                await repo.marcar_aviso(solicitud.id, vencida, ahora)
                avisadas += 1
        except Exception:
            _log.exception("No se pudo avisar el vencimiento de la solicitud %s", solicitud.id)
    return avisadas


# -- copias de los datos ---------------------------------------------------------------------


def _json(valor: object) -> object:
    if isinstance(valor, datetime | date | time):
        return valor.isoformat()
    if isinstance(valor, Decimal | UUID | IPv4Address | IPv6Address):
        return str(valor)
    raise TypeError(f"No se puede exportar {type(valor).__name__}")


def _carpeta(nombre: str, conjunto_id: UUID) -> str:
    limpio = re.sub(r"[^a-z0-9]+", "-", nombre.lower()).strip("-") or "conjunto"
    return f"conjuntos/{limpio[:60]}-{str(conjunto_id)[:8]}"


def _leeme(usuario: Usuario, generado: datetime, archivos: Iterable[str]) -> str:
    lista = "\n".join(f"- {a}" for a in archivos)
    return (
        "Copia de tus datos personales en tuCasa (Ley 1581 de 2012, derecho de acceso)\n\n"
        f"Titular: {usuario.nombre_completo}\nGenerada: {generado.isoformat()}\n\n"
        "Cada archivo JSON reúne lo que guardamos de ti en un módulo; los de cada conjunto están "
        "en su carpeta. La cartera de la unidad sigue las mismas reglas que ves en la app (un "
        "arrendatario recibe la de su arriendo). Los correos ya depurados por retención solo "
        "conservan el tipo, el estado y las fechas.\n\n"
        f"Archivos:\n{lista}\n"
    )


async def _datos_en_conjunto(
    uow: UnidadDeTrabajo, usuario: Usuario, conjunto: ConjuntoDelTitular
) -> dict[str, Sequence[Registro]]:
    """Solo con su calidad de residente (no con sus roles de control): lo suyo, no lo del
    conjunto."""
    residencias = tuple(
        m
        for m in await uow.membresias.activas_en_conjunto(usuario.id, conjunto.conjunto_id)
        if m.rol == Rol.RESIDENT
    )
    contexto = ContextoConjunto(
        usuario=usuario,
        conjunto_id=conjunto.conjunto_id,
        roles=frozenset({Rol.RESIDENT}) if residencias else frozenset(),
        unidad_ids=frozenset(m.unidad_id for m in residencias if m.unidad_id is not None),
        membresias=residencias,
    )
    finanzas = {
        unidad_id: await periodo_visible_desde(uow, contexto, unidad_id)
        for unidad_id in unidades_con_finanzas(contexto)
    }
    return dict(
        await uow.derechos_titular.datos_en_conjunto(
            usuario.id, conjunto.conjunto_id, finanzas, contexto.historial_por_unidad
        )
    )


async def armar_copia(uow: UnidadDeTrabajo, usuario: Usuario, generado: datetime) -> bytes:
    """ZIP con un JSON por módulo: los de la plataforma en la raíz y los de cada conjunto en
    su carpeta, más un LEEME."""
    repo = uow.derechos_titular
    archivos: dict[str, Sequence[Registro]] = {
        f"{nombre}.json": registros
        for nombre, registros in (await repo.datos_de_plataforma(usuario.id)).items()
    }
    for conjunto in await repo.conjuntos_del_titular(usuario.id):
        carpeta = _carpeta(conjunto.nombre, conjunto.conjunto_id)
        for nombre, registros in (await _datos_en_conjunto(uow, usuario, conjunto)).items():
            archivos[f"{carpeta}/{nombre}.json"] = registros
    salida = io.BytesIO()
    with zipfile.ZipFile(salida, "w", zipfile.ZIP_DEFLATED) as zip_:
        zip_.writestr("LEEME.txt", _leeme(usuario, generado, archivos))
        for ruta, registros in archivos.items():
            zip_.writestr(
                ruta, json.dumps(list(registros), ensure_ascii=False, indent=2, default=_json)
            )
    return salida.getvalue()


async def _preparar(
    uow: UnidadDeTrabajo,
    almacen: AlmacenArchivos,
    notificaciones: ServicioNotificaciones,
    exportacion: Exportacion,
    dias_retencion: int,
    ahora: datetime,
) -> None:
    usuario = await uow.usuarios.por_id(exportacion.usuario_id)
    if usuario is None:
        raise NoEncontrado("USUARIO_NO_ENCONTRADO", "El titular ya no existe")
    contenido = await armar_copia(uow, usuario, ahora)
    llave = f"titulares/{usuario.id}/{exportacion.id}.zip"
    await almacen.guardar(llave, contenido, _TIPO_CONTENIDO_ZIP)
    uow.al_revertir(partial(almacen.eliminar, llave))
    expira = ahora + timedelta(days=dias_retencion)
    await uow.derechos_titular.marcar_lista(exportacion.id, llave, len(contenido), ahora, expira)
    await uow.auditoria.registrar(
        EventoAuditoria(
            accion="COPIA_DATOS_GENERADA",
            entidad="exportacion_titular",
            entidad_id=str(exportacion.id),
            usuario_id=None,
            datos={"titularId": str(usuario.id), "bytes": len(contenido)},
        )
    )
    await notificaciones.notificar(
        uow,
        None,
        [usuario],
        AvisoInmediato(
            tipo="COPIA_DATOS_LISTA",
            titulo="La copia de tus datos está lista",
            cuerpo=f"Descárgala en «Mis datos» antes del {_fecha(expira.date())}.",
            ruta="/cuenta/mis-datos",
            etiqueta=f"copia-datos-{exportacion.id}",
        ),
    )


async def procesar_copias(
    uow: UnidadDeTrabajo,
    almacen: AlmacenArchivos,
    notificaciones: ServicioNotificaciones,
    reintentos: PoliticaReintentos,
    ahora: datetime,
    lote: int,
) -> int:
    """Prepara las copias pendientes, cada una en su punto de guardado: si una falla se suma un
    intento (con espera exponencial) y las demás siguen; al agotarlos queda FALLIDA."""
    repo = uow.derechos_titular
    dias = (await repo.configuracion()).dias_retencion_exportacion
    listas = 0
    for exportacion in await repo.tomar_pendientes(ahora, lote):
        try:
            async with uow.punto_de_guardado():
                await _preparar(uow, almacen, notificaciones, exportacion, dias, ahora)
                listas += 1
        except Exception as error:
            _log.exception("No se pudo preparar la copia de datos %s", exportacion.id)
            intentos = exportacion.intentos + 1
            siguiente = (
                None
                if reintentos.agotado(intentos)
                else reintentos.proximo_intento(intentos, ahora)
            )
            await repo.marcar_fallo(exportacion.id, str(error) or type(error).__name__, siguiente)
    return listas


async def expirar_copias(
    uow: UnidadDeTrabajo, almacen: AlmacenArchivos, ahora: datetime, lote: int
) -> int:
    """Tarea periódica: borra del almacén las copias cuyo plazo de descarga pasó."""
    repo = uow.derechos_titular
    expiradas = 0
    for exportacion in await repo.vencidas(ahora, lote):
        try:
            async with uow.punto_de_guardado():
                if exportacion.llave:
                    await almacen.eliminar(exportacion.llave)
                await repo.marcar_expirada(exportacion.id)
                expiradas += 1
        except Exception:
            _log.exception("No se pudo borrar la copia de datos %s", exportacion.id)
    return expiradas
