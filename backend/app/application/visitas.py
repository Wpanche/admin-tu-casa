"""Visitas: registro previo por el residente y validación en portería (sección 6.6).

Los visitantes no tienen cuenta. El residente registra la visita y comparte el QR o el código
corto; el guarda la encuentra por QR, código, documento o unidad, verifica la cédula física y
registra el ingreso. Si no hay autorización, el guarda pide la aprobación del residente en el
momento y, si nadie responde a tiempo, sigue el protocolo del conjunto.
"""

import logging
import re
import secrets
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta, tzinfo
from uuid import UUID

from app.application.eventos_domicilios import encolar_aviso
from app.application.notificaciones import ServicioNotificaciones
from app.application.registros import normalizar_placa
from app.application.residencia import exigir_dentro_de_residencia
from app.core.errores import (
    AccesoDenegado,
    Conflicto,
    DatosInvalidos,
    DemasiadosIntentos,
    NoEncontrado,
)
from app.domain.entidades import ContextoConjunto, Unidad, Usuario
from app.domain.enums import (
    EstadoVisita,
    MetodoValidacion,
    OrigenVisita,
    Rol,
    TipoAcceso,
    TipoEventoDomicilios,
    TipoIntentoPorteria,
)
from app.domain.porteria import (
    AVISO_INGRESO_DOMICILIO,
    AVISO_INGRESO_VISITA,
    AVISO_VISITA_EN_PORTERIA,
    TIPOS_CORREO_PORTERIA,
    TOLERANCIA_LLEGADA_ANTICIPADA,
    VENTANA_INGRESO_TRAS_APROBACION,
    VENTANA_PROTOCOLO_TRAS_ESPERA,
    AutorizacionVisita,
    ConfiguracionPorteria,
    FiltroAccesos,
    NuevaAutorizacion,
    NuevoRegistroAcceso,
    RegistroAcceso,
)
from app.domain.puertos import AvisoInmediato, Reloj, UnidadDeTrabajo
from app.domain.reservas_externas import TIPOS_CORREO_RESERVA_EXTERNA

_log = logging.getLogger("tucasa.visitas")

# Sin letras ni números que se confundan (0/O, 1/I).
ALFABETO_CODIGO = "23456789ABCDEFGHJKLMNPQRSTUVWXYZ"
LARGO_CODIGO = 6
_CODIGO = re.compile(rf"^[{ALFABETO_CODIGO}]{{{LARGO_CODIGO}}}$")
_DOCUMENTO = re.compile(r"^[A-Z0-9]{3,20}$")
_TELEFONO = re.compile(r"^\+?[0-9]{7,15}$")
_INTENTOS_CREACION = 20
# Avisos de ingreso: una persona recibe a lo sumo uno de cada tipo en este lapso (una fiesta o
# varios domicilios seguidos no deben dejar una ráfaga de avisos).
VENTANA_AVISO_INGRESO = timedelta(minutes=5)
# Solicitudes de aprobación esperando respuesta a la vez para una misma unidad.
MAX_SOLICITUDES_PENDIENTES = 3
_VENTANA_INTENTOS = timedelta(minutes=1)
# Búsquedas por documento sin resultado que admite cada guarda en esa ventana. Es más holgado
# que el de códigos: un visitante sin autorización previa también da una búsqueda vacía.
MAX_DOCUMENTOS_SIN_RESULTADO_POR_MINUTO = 10
# Horizonte de las visitas "del día" que ve la portería al buscar por unidad.
_HORIZONTE_DIA = timedelta(hours=12)
# Un código corto ya usado, cancelado o vencido se reconoce (y no cuenta como intento fallido)
# si su franja terminó hace menos de esto; uno más viejo se trata como inexistente.
_VENTANA_CODIGO_RECIENTE = timedelta(hours=24)
_MAX_NOMBRE = 120
_MIN_NOMBRE = 2
_VIGENTES = frozenset({EstadoVisita.PENDIENTE, EstadoVisita.ESPERANDO_RESIDENTE})
_SIN_CODIGO = frozenset({EstadoVisita.CANCELADO, EstadoVisita.RECHAZADO, EstadoVisita.EXPIRADO})
_METODOS_CON_AUTORIZACION = frozenset(
    {
        MetodoValidacion.QR,
        MetodoValidacion.CODIGO_CORTO,
        MetodoValidacion.DOCUMENTO,
        MetodoValidacion.BUSQUEDA_UNIDAD,
    }
)


@dataclass(frozen=True, slots=True)
class DatosVisitante:
    nombre: str
    documento: str
    telefono: str | None = None
    placa: str | None = None


@dataclass(frozen=True, slots=True)
class ResultadoCodigo:
    """Resultado de buscar un QR o código corto. ``None`` si no existe en el conjunto."""

    autorizacion: AutorizacionVisita | None
    metodo: MetodoValidacion | None


def normalizar_documento(documento: str) -> str:
    limpio = re.sub(r"[\s.\-]", "", documento).upper()
    if not _DOCUMENTO.match(limpio):
        raise DatosInvalidos(
            "DOCUMENTO_INVALIDO", "El documento debe tener entre 3 y 20 letras o números"
        )
    return limpio


def _nombre(nombre: str) -> str:
    limpio = " ".join(nombre.split())
    if not _MIN_NOMBRE <= len(limpio) <= _MAX_NOMBRE:
        raise DatosInvalidos("NOMBRE_INVALIDO", "Escribe el nombre completo del visitante")
    return limpio


def _telefono(telefono: str | None) -> str | None:
    if telefono is None or not telefono.strip():
        return None
    limpio = re.sub(r"[\s\-()]", "", telefono)
    if not _TELEFONO.match(limpio):
        raise DatosInvalidos("TELEFONO_INVALIDO", "El celular no es válido")
    return limpio


def _limpiar(datos: DatosVisitante) -> DatosVisitante:
    return DatosVisitante(
        nombre=_nombre(datos.nombre),
        documento=normalizar_documento(datos.documento),
        telefono=_telefono(datos.telefono),
        placa=normalizar_placa(datos.placa) if datos.placa and datos.placa.strip() else None,
    )


def enmascarar_telefono(telefono: str | None) -> str | None:
    """El guarda nunca ve teléfonos completos: ``300 *** **45``."""
    if telefono is None:
        return None
    digitos = re.sub(r"\D", "", telefono)[-10:]
    if len(digitos) < 5:  # noqa: PLR2004 - un teléfono más corto no se muestra
        return "***"
    return f"{digitos[:3]} *** **{digitos[-2:]}"


def _codigo_corto() -> str:
    return "".join(secrets.choice(ALFABETO_CODIGO) for _ in range(LARGO_CODIGO))


async def _crear(uow: UnidadDeTrabajo, nueva: NuevaAutorizacion) -> AutorizacionVisita:
    for _ in range(_INTENTOS_CREACION):
        creada = await uow.visitas.crear(nueva, _codigo_corto())
        if creada is not None:
            return creada
    raise Conflicto("CODIGO_NO_DISPONIBLE", "No se pudo generar un código; intenta de nuevo")


async def _unidad_activa(uow: UnidadDeTrabajo, conjunto_id: UUID, unidad_id: UUID) -> Unidad:
    unidad = await uow.unidades.por_id(conjunto_id, unidad_id)
    if unidad is None or not unidad.activa:
        raise NoEncontrado("UNIDAD_NO_ENCONTRADA", "La unidad no existe")
    return unidad


async def residentes_que_habitan(
    uow: UnidadDeTrabajo, conjunto_id: UUID, unidad_id: UUID
) -> list[Usuario]:
    """Personas que viven en la unidad (los propietarios no residentes no reciben visitas)."""
    miembros = await uow.membresias.buscar(conjunto_id, rol=Rol.RESIDENT, unidad_id=unidad_id)
    return [m.usuario for m in miembros if m.membresia.reside_en_unidad]


def _exigir_residente(contexto: ContextoConjunto, unidad_id: UUID) -> None:
    if not contexto.residencias(unidad_id):
        raise NoEncontrado("UNIDAD_NO_ENCONTRADA", "La unidad no existe")


def _exigir_habitante(contexto: ContextoConjunto, unidad_id: UUID) -> None:
    """Solo quien vive en la unidad autoriza visitas (no el propietario no residente)."""
    _exigir_residente(contexto, unidad_id)
    if not any(m.reside_en_unidad for m in contexto.residencias(unidad_id)):
        raise AccesoDenegado(
            "NO_RESIDE_EN_UNIDAD", "Solo quien vive en la unidad puede autorizar visitas"
        )


async def _visita_de_residente(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, autorizacion_id: UUID
) -> AutorizacionVisita:
    visita = await uow.visitas.por_id(contexto.conjunto_id, autorizacion_id, bloquear=True)
    if (
        visita is None
        or not contexto.residencias(visita.unidad_id)
        or not contexto.ve_historial(visita.unidad_id, visita.creada_en)
    ):
        raise NoEncontrado("VISITA_NO_ENCONTRADA", "La visita no existe")
    _exigir_habitante(contexto, visita.unidad_id)
    return visita


# -- residente ---------------------------------------------------------------------------


async def registrar_visita(
    uow: UnidadDeTrabajo,
    reloj: Reloj,
    contexto: ContextoConjunto,
    unidad_id: UUID,
    visitante: DatosVisitante,
    fecha_inicio: datetime,
    fecha_fin: datetime,
    zona: tzinfo = UTC,
) -> AutorizacionVisita:
    """``zona``: la del conjunto, para comparar la franja con el último día del residente."""
    _exigir_habitante(contexto, unidad_id)
    await _unidad_activa(uow, contexto.conjunto_id, unidad_id)
    if fecha_fin <= fecha_inicio:
        raise DatosInvalidos("FRANJA_INVALIDA", "La hora final debe ser posterior a la inicial")
    # Pasado su último día en la unidad, quien autoriza ya no está para responder por la visita.
    exigir_dentro_de_residencia(contexto, unidad_id, fecha_fin.astimezone(zona).date())
    ahora = reloj.ahora()
    if fecha_fin <= ahora:
        raise DatosInvalidos("FRANJA_VENCIDA", "La franja de la visita ya pasó")
    configuracion = await uow.configuracion_porteria.obtener(contexto.conjunto_id)
    if fecha_fin - fecha_inicio > timedelta(hours=configuracion.horas_max_duracion_visita):
        raise DatosInvalidos(
            "FRANJA_MUY_LARGA",
            f"Una visita dura máximo {configuracion.horas_max_duracion_visita} horas",
        )
    if fecha_inicio > ahora + timedelta(days=configuracion.dias_max_antelacion_visita):
        raise DatosInvalidos(
            "ANTELACION_EXCEDIDA",
            "Las visitas se registran con máximo "
            f"{configuracion.dias_max_antelacion_visita} días de antelación",
        )
    datos = _limpiar(visitante)
    return await _crear(
        uow,
        NuevaAutorizacion(
            conjunto_id=contexto.conjunto_id,
            unidad_id=unidad_id,
            creado_por_id=contexto.usuario.id,
            nombre_visitante=datos.nombre,
            documento_visitante=datos.documento,
            telefono_visitante=datos.telefono,
            placa_vehiculo=datos.placa,
            fecha_inicio=fecha_inicio,
            fecha_fin=fecha_fin,
            origen=OrigenVisita.PREVIA,
            estado=EstadoVisita.PENDIENTE,
        ),
    )


async def historial(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, unidad_id: UUID
) -> Sequence[AutorizacionVisita]:
    """Las visitas de la unidad desde que el residente ve su historial: el arrendatario nuevo no
    ve los visitantes (con documento y teléfono) del ocupante anterior (Ley 1581)."""
    _exigir_habitante(contexto, unidad_id)
    unidades = frozenset({unidad_id})
    return await uow.visitas.de_unidades(
        contexto.conjunto_id, unidades, historial=contexto.historial_de(unidades)
    )


async def visita_de_residente(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, autorizacion_id: UUID
) -> AutorizacionVisita:
    visita = await uow.visitas.por_id(contexto.conjunto_id, autorizacion_id)
    if (
        visita is None
        or not contexto.residencias(visita.unidad_id)
        or not contexto.ve_historial(visita.unidad_id, visita.creada_en)
    ):
        raise NoEncontrado("VISITA_NO_ENCONTRADA", "La visita no existe")
    _exigir_habitante(contexto, visita.unidad_id)
    return visita


def codigos_visibles(visita: AutorizacionVisita, ahora: datetime) -> bool:
    """Si el residente puede ver el QR y el código corto: solo mientras sirvan para entrar.

    De una visita cancelada, rechazada, expirada o cuya franja ya pasó no se devuelven: no
    hay nada que compartir y no deben circular códigos viejos."""
    return visita.estado not in _SIN_CODIGO and visita.fecha_fin >= ahora


async def en_porteria(
    uow: UnidadDeTrabajo, reloj: Reloj, contexto: ContextoConjunto
) -> Sequence[AutorizacionVisita]:
    """Visitantes que esperan en portería la respuesta del residente."""
    # Solo quien vive en la unidad responde a la portería.
    unidades_ids = frozenset(
        m.unidad_id
        for m in contexto.membresias
        if m.rol == Rol.RESIDENT and m.reside_en_unidad and m.unidad_id is not None
    )
    if not unidades_ids:
        return []
    ahora = reloj.ahora()
    return await uow.visitas.de_unidades(
        contexto.conjunto_id,
        unidades_ids,
        desde=ahora,
        hasta=ahora,
        estados=frozenset({EstadoVisita.ESPERANDO_RESIDENTE}),
    )


async def cancelar_visita(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, autorizacion_id: UUID
) -> None:
    visita = await _visita_de_residente(uow, contexto, autorizacion_id)
    if visita.estado not in _VIGENTES:
        raise Conflicto("VISITA_NO_CANCELABLE", "La visita ya no se puede cancelar")
    await uow.visitas.cambiar_estado(contexto.conjunto_id, visita.id, EstadoVisita.CANCELADO)


async def responder_visita(
    uow: UnidadDeTrabajo,
    reloj: Reloj,
    contexto: ContextoConjunto,
    autorizacion_id: UUID,
    aprobar: bool,
) -> AutorizacionVisita:
    """El residente aprueba o rechaza al visitante que espera en portería."""
    visita = await _visita_de_residente(uow, contexto, autorizacion_id)
    ahora = reloj.ahora()
    if visita.estado != EstadoVisita.ESPERANDO_RESIDENTE:
        raise Conflicto("VISITA_YA_RESPONDIDA", "Esta visita ya fue respondida")
    if ahora > visita.fecha_fin:
        raise Conflicto(
            "VISITA_VENCIDA", "Se agotó el tiempo de respuesta; la portería sigue el protocolo"
        )
    await uow.visitas.cambiar_estado(
        contexto.conjunto_id,
        visita.id,
        EstadoVisita.PENDIENTE if aprobar else EstadoVisita.RECHAZADO,
        respondida_por_id=contexto.usuario.id,
        cuando=ahora,
        # Al aprobar, ``fecha_fin`` pasa a ser la ventana para registrar el ingreso; no limita
        # la estadía del visitante (ver ``VENTANA_INGRESO_TRAS_APROBACION``).
        fecha_fin=ahora + VENTANA_INGRESO_TRAS_APROBACION if aprobar else None,
    )
    return await visita_de_residente(uow, contexto, visita.id)


# -- portería ----------------------------------------------------------------------------


def _exigir_guarda(contexto: ContextoConjunto) -> None:
    if not contexto.tiene_rol(Rol.GUARD):
        raise AccesoDenegado("ROL_INSUFICIENTE", "Acción reservada a la portería")


async def buscar_por_codigo(
    uow: UnidadDeTrabajo,
    reloj: Reloj,
    contexto: ContextoConjunto,
    valor: str,
    intentos_por_minuto: int,
) -> ResultadoCodigo:
    """Busca por QR (lo escribe la cámara o el lector físico) o por código corto.

    QR y código corto se comportan igual: si la visita existe se devuelve con su estado (usada,
    cancelada, vencida) aunque ya no sirva, y eso no cuenta como intento fallido. Solo los
    códigos inexistentes se registran como fallidos y se limitan por guarda en una ventana
    deslizante de un minuto (frena adivinar códigos cortos). El QR no se puede adivinar, así
    que se resuelve aun con el límite alcanzado. El resultado vacío se devuelve en lugar de un
    error para que el intento quede guardado.
    """
    _exigir_guarda(contexto)
    ahora = reloj.ahora()
    texto = valor.strip()
    try:
        codigo_qr: UUID | None = UUID(texto)
    except ValueError:
        codigo_qr = None
    if codigo_qr is None and await uow.accesos.intentos_fallidos(
        contexto.usuario.id, ahora - _VENTANA_INTENTOS
    ) >= (intentos_por_minuto):
        raise DemasiadosIntentos(
            "DEMASIADOS_INTENTOS",
            "Demasiados códigos no válidos seguidos; espera un minuto o escanea el QR",
        )
    autorizacion: AutorizacionVisita | None = None
    metodo: MetodoValidacion | None = None
    if codigo_qr is None:
        codigo = texto.upper().replace(" ", "").replace("-", "")
        if _CODIGO.match(codigo):
            autorizacion = await uow.visitas.por_codigo_corto(
                contexto.conjunto_id, codigo, ahora - _VENTANA_CODIGO_RECIENTE
            )
            metodo = MetodoValidacion.CODIGO_CORTO
    else:
        autorizacion = await uow.visitas.por_codigo_qr(contexto.conjunto_id, codigo_qr)
        metodo = MetodoValidacion.QR
    if autorizacion is None:
        await uow.accesos.registrar_intento_fallido(
            contexto.conjunto_id, contexto.usuario.id, ahora
        )
        return ResultadoCodigo(None, None)
    return ResultadoCodigo(autorizacion, metodo)


async def buscar_por_documento(
    uow: UnidadDeTrabajo, reloj: Reloj, contexto: ContextoConjunto, documento: str
) -> Sequence[AutorizacionVisita]:
    """Visitas vigentes del documento. Como con los códigos cortos, las búsquedas sin
    resultado se registran como intentos fallidos y se limitan por guarda en una ventana
    deslizante de un minuto (frena recorrer documentos para saber quién visita el conjunto);
    las que encuentran visitas no cuentan. Con el límite alcanzado no se busca."""
    _exigir_guarda(contexto)
    ahora = reloj.ahora()
    if (
        await uow.accesos.intentos_fallidos(
            contexto.usuario.id, ahora - _VENTANA_INTENTOS, TipoIntentoPorteria.DOCUMENTO
        )
        >= MAX_DOCUMENTOS_SIN_RESULTADO_POR_MINUTO
    ):
        raise DemasiadosIntentos(
            "DEMASIADOS_INTENTOS",
            "Demasiadas búsquedas por documento sin resultado seguidas; espera un minuto "
            "o busca por código o unidad",
        )
    encontradas = await uow.visitas.vigentes_por_documento(
        contexto.conjunto_id, normalizar_documento(documento), ahora
    )
    if not encontradas:
        await uow.accesos.registrar_intento_fallido(
            contexto.conjunto_id, contexto.usuario.id, ahora, TipoIntentoPorteria.DOCUMENTO
        )
    return encontradas


async def visitas_del_dia(
    uow: UnidadDeTrabajo, reloj: Reloj, contexto: ContextoConjunto, unidad_id: UUID
) -> Sequence[AutorizacionVisita]:
    _exigir_guarda(contexto)
    ahora = reloj.ahora()
    return await uow.visitas.de_unidades(
        contexto.conjunto_id,
        frozenset({unidad_id}),
        desde=ahora,
        hasta=ahora + _HORIZONTE_DIA,
        estados=_VIGENTES,
    )


async def visita_en_porteria(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, autorizacion_id: UUID
) -> AutorizacionVisita:
    _exigir_guarda(contexto)
    visita = await uow.visitas.por_id(contexto.conjunto_id, autorizacion_id)
    if visita is None:
        raise NoEncontrado("VISITA_NO_ENCONTRADA", "La visita no existe")
    return visita


async def _exigir_autorizante_vigente(uow: UnidadDeTrabajo, visita: AutorizacionVisita) -> None:
    """Quien autorizó (el residente que registró la visita o el que la aprobó en portería)
    debe seguir viviendo en la unidad: al terminar su membresía, su autorización no vale."""
    autorizante = (
        visita.respondida_por_id
        if visita.origen == OrigenVisita.EN_PORTERIA
        else visita.creado_por_id
    )
    if autorizante is None:
        return
    membresias = await uow.membresias.activas_en_conjunto(autorizante, visita.conjunto_id)
    if not any(
        m.rol == Rol.RESIDENT and m.unidad_id == visita.unidad_id and m.reside_en_unidad
        for m in membresias
    ):
        raise Conflicto(
            "AUTORIZANTE_SIN_MEMBRESIA",
            "Quien autorizó la visita ya no vive en la unidad; pide una nueva autorización",
        )


def _exigir_documento(documento_verificado: bool) -> None:
    if not documento_verificado:
        raise DatosInvalidos(
            "DOCUMENTO_NO_VERIFICADO",
            "Confirma que la cédula física coincide con los datos autorizados",
        )


def _observaciones(texto: str | None) -> str | None:
    return " ".join(texto.split()) if texto and texto.strip() else None


def _minutos(ventana: timedelta) -> int:
    return int(ventana.total_seconds() // 60)


def _exigir_ingreso_posible(visita: AutorizacionVisita, ahora: datetime) -> None:
    """Explica por qué la autorización no sirve para entrar ahora (o no hace nada si sirve)."""
    if visita.estado == EstadoVisita.USADO:
        raise Conflicto("VISITA_USADA", "Esta autorización ya se usó")
    if visita.vigente(ahora):
        return
    if visita.aprobada_en_porteria:
        raise Conflicto(
            "APROBACION_VENCIDA",
            "La aprobación del residente venció: el ingreso se registra dentro de los "
            f"{_minutos(VENTANA_INGRESO_TRAS_APROBACION)} minutos siguientes. "
            "Pide una nueva aprobación",
        )
    motivo = {
        EstadoVisita.CANCELADO: "El residente canceló esta visita",
        EstadoVisita.RECHAZADO: "El residente rechazó esta visita",
        EstadoVisita.ESPERANDO_RESIDENTE: "El residente aún no ha respondido",
    }.get(visita.estado)
    if motivo is None and visita.origen == OrigenVisita.EN_PORTERIA:
        motivo = "Nadie respondió a tiempo; sigue el protocolo del conjunto"
    elif motivo is None and ahora < visita.fecha_inicio - TOLERANCIA_LLEGADA_ANTICIPADA:
        motivo = (
            "La franja de la visita aún no empieza; el visitante puede entrar desde "
            f"{_minutos(TOLERANCIA_LLEGADA_ANTICIPADA)} minutos antes"
        )
    elif motivo is None:
        motivo = "La franja de la visita ya terminó"
    raise Conflicto("VISITA_NO_VIGENTE", motivo)


_QUE_INGRESO = {
    TipoAcceso.VISITANTE: "Tu visita",
    TipoAcceso.DOMICILIO: "El domicilio",
    TipoAcceso.PROVEEDOR: "El proveedor",
}


async def avisar_ingreso(
    uow: UnidadDeTrabajo,
    notificaciones: ServicioNotificaciones,
    registro: RegistroAcceso,
    ruta: str,
) -> None:
    """Avisa a quienes viven en la unidad que alguien entró por portería: así detectan un
    ingreso que nadie esperaba. Agrupa con ``VENTANA_AVISO_INGRESO``."""
    domicilio = registro.tipo == TipoAcceso.DOMICILIO
    nombre = (registro.nombre_persona or "").strip()
    await notificaciones.notificar(
        uow,
        registro.conjunto_id,
        await residentes_que_habitan(uow, registro.conjunto_id, registro.unidad_id),
        AvisoInmediato(
            tipo=AVISO_INGRESO_DOMICILIO if domicilio else AVISO_INGRESO_VISITA,
            titulo=f"{_QUE_INGRESO[registro.tipo]} entró al conjunto",
            cuerpo=(f"{nombre} ingresó" if nombre else "Ingresó")
            + " por portería. Si no lo esperabas, avisa en portería.",
            ruta=ruta,
            etiqueta=f"ingreso-{registro.unidad_id}",
            respaldo_correo=False,
        ),
        ventana=VENTANA_AVISO_INGRESO,
    )


async def registrar_ingreso(
    uow: UnidadDeTrabajo,
    reloj: Reloj,
    notificaciones: ServicioNotificaciones,
    contexto: ContextoConjunto,
    autorizacion_id: UUID,
    metodo: MetodoValidacion,
    documento_verificado: bool,
    observaciones: str | None,
) -> RegistroAcceso:
    """Valida la autorización y registra el ingreso en la misma transacción."""
    _exigir_guarda(contexto)
    _exigir_documento(documento_verificado)
    visita = await uow.visitas.por_id(contexto.conjunto_id, autorizacion_id, bloquear=True)
    if visita is None:
        raise NoEncontrado("VISITA_NO_ENCONTRADA", "La visita no existe")
    ahora = reloj.ahora()
    _exigir_ingreso_posible(visita, ahora)
    if visita.origen == OrigenVisita.EN_PORTERIA:
        metodo = MetodoValidacion.APROBACION_RESIDENTE
    elif metodo not in _METODOS_CON_AUTORIZACION:
        raise DatosInvalidos("METODO_INVALIDO", "Método de validación no válido")
    await _exigir_autorizante_vigente(uow, visita)
    await uow.visitas.cambiar_estado(contexto.conjunto_id, visita.id, EstadoVisita.USADO)
    registro = await uow.accesos.crear(
        NuevoRegistroAcceso(
            conjunto_id=contexto.conjunto_id,
            unidad_id=visita.unidad_id,
            guarda_id=contexto.usuario.id,
            autorizacion_id=visita.id,
            tipo=TipoAcceso.VISITANTE,
            nombre_persona=visita.nombre_visitante or "",
            documento=visita.documento_visitante,
            placa=visita.placa_vehiculo,
            metodo_validacion=metodo,
            documento_verificado=True,
            observaciones=_observaciones(observaciones),
            hora_entrada=ahora,
        )
    )
    # Si el residente acaba de aprobarla en portería, ya sabe que entra.
    if visita.origen != OrigenVisita.EN_PORTERIA:
        await avisar_ingreso(uow, notificaciones, registro, "/visitas")
    return registro


async def solicitar_aprobacion(
    uow: UnidadDeTrabajo,
    reloj: Reloj,
    notificaciones: ServicioNotificaciones,
    contexto: ContextoConjunto,
    unidad_id: UUID,
    visitante: DatosVisitante,
) -> AutorizacionVisita:
    """El visitante llegó sin autorización: se pide al residente que apruebe o rechace."""
    _exigir_guarda(contexto)
    await _unidad_activa(uow, contexto.conjunto_id, unidad_id)
    residentes = await residentes_que_habitan(uow, contexto.conjunto_id, unidad_id)
    if not residentes:
        raise Conflicto(
            "UNIDAD_SIN_RESIDENTES",
            "Nadie que viva en la unidad usa tuCasa; sigue el protocolo del conjunto y registra "
            "el ingreso indicando quién lo autorizó",
        )
    datos = _limpiar(visitante)
    configuracion = await uow.configuracion_porteria.obtener(contexto.conjunto_id)
    ahora = reloj.ahora()
    pendientes = [
        v
        for v in await uow.visitas.de_unidades(
            contexto.conjunto_id,
            frozenset({unidad_id}),
            desde=ahora,
            estados=frozenset({EstadoVisita.ESPERANDO_RESIDENTE}),
        )
        if v.origen == OrigenVisita.EN_PORTERIA and v.fecha_fin > ahora
    ]
    # Pedirla otra vez para el mismo visitante no repite el aviso: sigue la misma solicitud.
    repetida = next((v for v in pendientes if _mismo_visitante(v, datos)), None)
    if repetida is not None:
        return repetida
    if len(pendientes) >= MAX_SOLICITUDES_PENDIENTES:
        raise Conflicto(
            "SOLICITUDES_PENDIENTES",
            f"La unidad ya tiene {len(pendientes)} visitantes esperando respuesta; espera a "
            "que responda o sigue el protocolo del conjunto",
        )
    visita = await _crear(
        uow,
        NuevaAutorizacion(
            conjunto_id=contexto.conjunto_id,
            unidad_id=unidad_id,
            creado_por_id=contexto.usuario.id,
            nombre_visitante=datos.nombre,
            documento_visitante=datos.documento,
            telefono_visitante=datos.telefono,
            placa_vehiculo=datos.placa,
            fecha_inicio=ahora,
            fecha_fin=ahora + timedelta(minutes=configuracion.minutos_espera_aprobacion),
            origen=OrigenVisita.EN_PORTERIA,
            estado=EstadoVisita.ESPERANDO_RESIDENTE,
        ),
    )
    await notificaciones.notificar(
        uow,
        contexto.conjunto_id,
        residentes,
        AvisoInmediato(
            tipo=AVISO_VISITA_EN_PORTERIA,
            titulo=f"{datos.nombre} está en portería",
            cuerpo="¿Autorizas su ingreso?",
            ruta=f"/visitas/{visita.id}",
            etiqueta=f"visita-{visita.id}",
            acciones=(("aprobar", "Aprobar"), ("rechazar", "Rechazar")),
            # La espera dura pocos minutos: un correo llegaría tarde y dejaría en la bandeja
            # el nombre del visitante más allá de la retención.
            respaldo_correo=False,
        ),
    )
    return visita


def _mismo_visitante(visita: AutorizacionVisita, datos: DatosVisitante) -> bool:
    if datos.documento and visita.documento_visitante:
        return datos.documento == visita.documento_visitante
    return (visita.nombre_visitante or "").casefold() == datos.nombre.casefold()


async def aplicar_protocolo(
    uow: UnidadDeTrabajo,
    reloj: Reloj,
    notificaciones: ServicioNotificaciones,
    contexto: ContextoConjunto,
    autorizacion_id: UUID,
    documento_verificado: bool,
    observaciones: str,
) -> RegistroAcceso:
    """Nadie respondió a tiempo: el guarda siguió el protocolo del conjunto y deja constancia."""
    _exigir_guarda(contexto)
    _exigir_documento(documento_verificado)
    detalle = _observaciones(observaciones)
    if detalle is None:
        raise DatosInvalidos(
            "OBSERVACIONES_REQUERIDAS", "Describe cómo se autorizó el ingreso según el protocolo"
        )
    visita = await uow.visitas.por_id(contexto.conjunto_id, autorizacion_id, bloquear=True)
    if visita is None or visita.origen != OrigenVisita.EN_PORTERIA:
        raise NoEncontrado("VISITA_NO_ENCONTRADA", "La visita no existe")
    ahora = reloj.ahora()
    if visita.estado == EstadoVisita.USADO:
        raise Conflicto("VISITA_USADA", "Esta visita ya tiene el ingreso registrado")
    if visita.estado == EstadoVisita.RECHAZADO:
        raise Conflicto("VISITA_RECHAZADA", "El residente rechazó esta visita")
    if visita.aprobada_en_porteria:
        if visita.vigente(ahora):
            raise Conflicto(
                "VISITA_YA_RESPONDIDA", "El residente aprobó la visita; registra el ingreso"
            )
        raise Conflicto(
            "APROBACION_VENCIDA",
            "La aprobación del residente venció; pide una nueva aprobación",
        )
    if visita.estado not in {EstadoVisita.ESPERANDO_RESIDENTE, EstadoVisita.EXPIRADO}:
        raise Conflicto("VISITA_YA_RESPONDIDA", "El residente ya respondió esta visita")
    if ahora < visita.fecha_fin:
        raise Conflicto(
            "ESPERA_EN_CURSO", "Aún corre el tiempo de espera de la respuesta del residente"
        )
    if ahora > visita.fecha_fin + VENTANA_PROTOCOLO_TRAS_ESPERA:
        raise Conflicto(
            "ESPERA_VENCIDA",
            f"Esta solicitud venció hace más de {_minutos(VENTANA_PROTOCOLO_TRAS_ESPERA)} "
            "minutos; pide una nueva aprobación al residente",
        )
    await uow.visitas.cambiar_estado(contexto.conjunto_id, visita.id, EstadoVisita.USADO)
    registro = await uow.accesos.crear(
        NuevoRegistroAcceso(
            conjunto_id=contexto.conjunto_id,
            unidad_id=visita.unidad_id,
            guarda_id=contexto.usuario.id,
            autorizacion_id=visita.id,
            tipo=TipoAcceso.VISITANTE,
            nombre_persona=visita.nombre_visitante or "",
            documento=visita.documento_visitante,
            placa=visita.placa_vehiculo,
            metodo_validacion=MetodoValidacion.PROTOCOLO_CONJUNTO,
            documento_verificado=True,
            observaciones=detalle,
            hora_entrada=ahora,
        )
    )
    # Nadie respondió: el hogar se entera de que la visita entró por protocolo.
    await avisar_ingreso(uow, notificaciones, registro, "/visitas")
    return registro


async def registrar_manual(
    uow: UnidadDeTrabajo,
    reloj: Reloj,
    notificaciones: ServicioNotificaciones,
    contexto: ContextoConjunto,
    unidad_id: UUID,
    tipo: TipoAcceso,
    nombre: str,
    documento: str | None,
    placa: str | None,
    documento_verificado: bool,
    observaciones: str | None,
) -> RegistroAcceso:
    """Domicilios y proveedores sin autorización previa, según el protocolo del conjunto.

    Un visitante solo entra así si nadie que viva en la unidad usa tuCasa (no hay a quién
    pedirle la aprobación en la app): se exige la cédula verificada y la constancia de quién
    autorizó el ingreso (por ejemplo, «autorizó por citófono: nombre»)."""
    _exigir_guarda(contexto)
    await _unidad_activa(uow, contexto.conjunto_id, unidad_id)
    if tipo == TipoAcceso.VISITANTE:
        if await residentes_que_habitan(uow, contexto.conjunto_id, unidad_id):
            raise DatosInvalidos(
                "VISITANTE_REQUIERE_AUTORIZACION",
                "Los visitantes entran con autorización o con la aprobación del residente",
            )
        if not documento or not documento.strip():
            raise DatosInvalidos("DOCUMENTO_REQUERIDO", "Escribe el documento del visitante")
        _exigir_documento(documento_verificado)
        if _observaciones(observaciones) is None:
            raise DatosInvalidos(
                "AUTORIZANTE_REQUERIDO",
                "Indica quién autorizó el ingreso (por ejemplo, «autorizó por citófono: nombre»)",
            )
    registro = await uow.accesos.crear(
        NuevoRegistroAcceso(
            conjunto_id=contexto.conjunto_id,
            unidad_id=unidad_id,
            guarda_id=contexto.usuario.id,
            autorizacion_id=None,
            tipo=tipo,
            nombre_persona=_nombre(nombre),
            documento=normalizar_documento(documento) if documento and documento.strip() else None,
            placa=normalizar_placa(placa) if placa and placa.strip() else None,
            metodo_validacion=MetodoValidacion.PROTOCOLO_CONJUNTO,
            documento_verificado=documento_verificado,
            observaciones=_observaciones(observaciones),
            hora_entrada=reloj.ahora(),
        )
    )
    await avisar_ingreso(
        uow,
        notificaciones,
        registro,
        "/domicilios" if tipo == TipoAcceso.DOMICILIO else "/visitas",
    )
    return registro


async def registrar_salida(
    uow: UnidadDeTrabajo, reloj: Reloj, contexto: ContextoConjunto, registro_id: UUID
) -> RegistroAcceso:
    _exigir_guarda(contexto)
    registro = await uow.accesos.por_id(contexto.conjunto_id, registro_id)
    if registro is None:
        raise NoEncontrado("REGISTRO_NO_ENCONTRADO", "El registro no existe")
    if await uow.ocupaciones.abierta_de_acceso(contexto.conjunto_id, registro_id) is not None:
        # La salida del vehículo se registra desde el mapa, donde se liquida el parqueadero.
        raise Conflicto(
            "PARQUEADERO_OCUPADO", "Registra la salida del vehículo desde el mapa de parqueaderos"
        )
    ahora = reloj.ahora()
    if not await uow.accesos.registrar_salida(
        contexto.conjunto_id, registro_id, contexto.usuario.id, ahora
    ):
        raise Conflicto("SALIDA_YA_REGISTRADA", "La salida ya estaba registrada")
    # Si entró como domicilio esperado, se cierra y se avisa a la app (Fase 18).
    domicilio = await uow.domicilios.salida_de_acceso(contexto.conjunto_id, registro_id)
    if domicilio is not None:
        await encolar_aviso(uow, domicilio, TipoEventoDomicilios.SALIDA, ahora)
    actualizado = await uow.accesos.por_id(contexto.conjunto_id, registro_id)
    if actualizado is None:
        raise NoEncontrado("REGISTRO_NO_ENCONTRADO", "El registro no existe")
    return actualizado


async def accesos(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, filtro: FiltroAccesos
) -> Sequence[RegistroAcceso]:
    if not contexto.tiene_rol(Rol.GUARD, Rol.ADMIN):
        raise AccesoDenegado("ROL_INSUFICIENTE", "No tienes permiso para esta acción")
    return await uow.accesos.listar(contexto.conjunto_id, filtro)


# -- tareas periódicas -------------------------------------------------------------------


def restar_meses(fecha: datetime, meses: int) -> datetime:
    """Misma fecha ``meses`` atrás; si ese día no existe en el mes, el último del mes."""
    total = fecha.year * 12 + fecha.month - 1 - meses
    anio, mes = divmod(total, 12)
    for dia in range(fecha.day, 0, -1):
        try:
            return fecha.replace(year=anio, month=mes + 1, day=dia)
        except ValueError:
            continue
    raise ValueError("Fecha inválida")


async def vencer_visitas(uow: UnidadDeTrabajo, ahora: datetime) -> int:
    return await uow.visitas.vencer(ahora)


async def _anonimizar_conjunto(
    uow: UnidadDeTrabajo, configuracion: ConfiguracionPorteria, ahora: datetime
) -> int:
    limite = restar_meses(ahora, configuracion.meses_retencion_visitantes)
    conjunto = configuracion.conjunto_id
    total = await uow.visitas.anonimizar(conjunto, limite, ahora)
    total += await uow.accesos.anonimizar(conjunto, limite, ahora)
    total += await uow.trasteos.anonimizar(conjunto, limite.date(), ahora)
    total += await uow.domicilios.anonimizar(conjunto, limite, ahora)
    total += await uow.correspondencia.anonimizar(conjunto, limite, ahora)
    total += await uow.reservas_externas.anonimizar(conjunto, limite, ahora)
    # Los correos de respaldo de estos avisos repiten nombres de visitantes y de quien recibió
    # la correspondencia: se purgan con la misma retención.
    await uow.correos.purgar(conjunto, TIPOS_CORREO_PORTERIA, limite)
    await uow.correos.purgar(conjunto, TIPOS_CORREO_RESERVA_EXTERNA, limite)
    return total


async def anonimizar_visitantes(uow: UnidadDeTrabajo, ahora: datetime) -> int:
    """Borra los datos personales de visitantes, domiciliarios, personal de trasteos y quienes
    reciben correspondencia fuera de la retención.

    Cada conjunto va en su propio punto de guardado: si uno falla, se registra y los demás
    conservan lo hecho."""
    total = 0
    for configuracion in await uow.configuracion_porteria.todas():
        try:
            async with uow.punto_de_guardado():
                anonimizados = await _anonimizar_conjunto(uow, configuracion, ahora)
        except Exception:
            _log.exception(
                "No se pudieron anonimizar los visitantes del conjunto %s",
                configuracion.conjunto_id,
            )
            continue
        total += anonimizados
    return total
