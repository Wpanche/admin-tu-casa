"""Reservas de zonas comunes y celdas de visitantes para externos (README, 6.31).

Flujo: el externo pide desde la página pública una franja de una zona que el conjunto alquila
a externos o una celda de visitantes por días completos (SOLICITADA). La administración aprueba
o rechaza; aprobada, el externo paga antes del plazo (``zonas.horas_pago_externo``, sin pasar
del inicio) con el checkout de Wompi o reportando una transferencia a la llave Bre-B del
conjunto (PAGO_EN_REVISION hasta que la administración la verifica). Con el pago aprobado
queda CONFIRMADA; si el valor es cero, aprobar la confirma. La tarea ``reservasExternas``
vence las solicitudes sin resolver y las aprobadas sin pagar.

La franja de una reserva viva no la toma nadie más: la zona o la celda se bloquean al crear y
la base tiene una restricción de exclusión; las reservas de residentes también se cruzan con
las de externos. En portería, la celda reservada se ve RESERVADA durante la franja y el tiempo
de un visitante se recorta antes de la próxima reserva.

El externo no tiene cuenta: su enlace (un token del que solo se guarda el hash) le permite
consultar, pagar o cancelar mientras no haya pagado. Si la administración cancela una reserva
pagada, se anula la factura electrónica y la devolución es total. Sus datos personales se
borran con la retención de datos de visitantes del conjunto.
"""

import hashlib
import logging
import secrets
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, tzinfo
from uuid import UUID

from app.application import vitrina
from app.application.avisos import Avisos
from app.application.cobros import Pasarela, ReceptorTransaccion, cuenta_wompi
from app.application.facturacion_electronica import anular_por_origen
from app.application.notificaciones import ServicioNotificaciones
from app.application.reservas import ESTADOS_ACTIVOS as ESTADOS_RESIDENTES
from app.application.reservas import validar_franja
from app.core.errores import (
    AccesoDenegado,
    Conflicto,
    DatosInvalidos,
    DemasiadosIntentos,
    NoEncontrado,
)
from app.domain.comunidad import ZonaComun, fecha_fin
from app.domain.entidades import Conjunto, ContextoConjunto, EventoAuditoria
from app.domain.enums import EstadoReserva, OrigenFactura, Rol, TipoLlaveBreB, TipoVehiculo
from app.domain.parqueaderos import Parqueadero
from app.domain.puertos import (
    AvisoInmediato,
    EstadoTransaccion,
    Reloj,
    TransaccionWompi,
    UnidadDeTrabajo,
)
from app.domain.reservas_externas import (
    MAX_ABIERTAS_POR_CONJUNTO,
    MAX_ABIERTAS_POR_CORREO,
    MAX_ANTICIPACION_DIAS_CELDA,
    PREFIJO_REFERENCIA,
    CanceladaPor,
    EstadoPagoExterno,
    EstadoReservaExterna,
    FranjaExterna,
    MetodoPagoExterno,
    NuevaReservaExterna,
    PagoReservaExterna,
    RecursoExterno,
    ReservaExterna,
    Solicitante,
    dias_completos,
    instante,
    limite_pago,
    validar_motivo,
    validar_observaciones,
    validar_placa,
    validar_referencia_transferencia,
    validar_solicitante,
)

_log = logging.getLogger(__name__)
_CENTAVOS = 100
_DIAS_HISTORIAL = 30
_TIPO_AVISO = "RESERVA_EXTERNA"
_RUTA_ADMIN = "/reservas-externas"
_ESTADO_PAGO_POR_TRANSACCION = {
    EstadoTransaccion.DECLINED: EstadoPagoExterno.RECHAZADO,
    EstadoTransaccion.ERROR: EstadoPagoExterno.RECHAZADO,
    EstadoTransaccion.VOIDED: EstadoPagoExterno.ANULADO,
}


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _pesos(valor: int) -> str:
    return f"${valor:,.0f}".replace(",", ".")


def _exigir_admin(contexto: ContextoConjunto) -> None:
    if not contexto.tiene_rol(Rol.ADMIN):
        raise AccesoDenegado("ROL_INSUFICIENTE", "Solo la administración gestiona estas reservas")


def describir(reserva: ReservaExterna) -> str:
    """La franja en palabras, para los correos y los avisos."""
    f = reserva.franja
    if f.recurso == RecursoExterno.ZONA and f.hora_inicio and f.hora_fin:
        return (
            f"{reserva.recurso_nombre} el {f.fecha:%d/%m/%Y} de {f.hora_inicio:%H:%M} a "
            f"{f.hora_fin:%H:%M}"
        )
    dias = f.dias or 1
    plural = "día" if dias == 1 else "días"
    return f"la celda {reserva.recurso_nombre} desde el {f.fecha:%d/%m/%Y} ({dias} {plural})"


# -- oferta pública ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class LlaveBreB:
    llave: str
    tipo: TipoLlaveBreB | None
    banco: str | None
    titular: str | None
    nit_titular: str | None


@dataclass(frozen=True, slots=True)
class MediosPago:
    wompi: bool
    breb: LlaveBreB | None

    @property
    def alguno(self) -> bool:
        return self.wompi or self.breb is not None


@dataclass(frozen=True, slots=True)
class OfertaExterna:
    conjunto: Conjunto
    zonas: Sequence[ZonaComun]
    celdas: Sequence[Parqueadero]
    valor_dia_celda: int
    max_dias_celda: int
    medios: MediosPago


async def medios_pago(uow: UnidadDeTrabajo, conjunto_id: UUID) -> MediosPago:
    """Medios con que el conjunto recibe pagos de alquileres: Wompi y la llave Bre-B."""
    recaudo = await uow.configuracion_recaudo.obtener(conjunto_id)
    breb = (
        LlaveBreB(
            llave=recaudo.breb_llave,
            tipo=recaudo.breb_tipo_llave,
            banco=recaudo.breb_banco,
            titular=recaudo.breb_titular,
            nit_titular=recaudo.breb_nit_titular,
        )
        if recaudo.breb_activo and recaudo.breb_llave
        else None
    )
    return MediosPago(
        wompi=recaudo.wompi_activo and recaudo.wompi_llave_publica is not None, breb=breb
    )


async def _oferta(uow: UnidadDeTrabajo, conjunto: Conjunto) -> OfertaExterna:
    medios = await medios_pago(uow, conjunto.id)
    if not medios.alguno:
        # Sin un medio de pago en línea no se ofrece nada: el externo no tendría cómo pagar.
        return OfertaExterna(conjunto, (), (), 0, 0, medios)
    zonas = [z for z in await uow.zonas.listar(conjunto.id, True) if z.datos.externos]
    parqueaderos = await uow.configuracion_parqueaderos.obtener(conjunto.id)
    celdas = (
        [
            c
            for c in await uow.parqueaderos.listar(conjunto.id)
            if c.datos.reservable_externos and c.datos.activo and not c.fuera_de_servicio
        ]
        if parqueaderos.habilitado
        else []
    )
    return OfertaExterna(
        conjunto=conjunto,
        zonas=zonas,
        celdas=celdas,
        valor_dia_celda=parqueaderos.valor_dia_externo,
        max_dias_celda=parqueaderos.max_dias_externo,
        medios=medios,
    )


async def oferta(uow: UnidadDeTrabajo, direccion_web: str) -> OfertaExterna:
    """Zonas y celdas que el conjunto alquila a externos (vacía si no hay medio de pago)."""
    conjunto, _ = await vitrina.conjunto_publicado(uow, direccion_web)
    return await _oferta(uow, conjunto)


def _zona_horaria(ahora: datetime) -> tzinfo:
    """Las franjas son horas locales del conjunto: ``ahora`` debe traer su zona horaria."""
    if ahora.tzinfo is None:
        raise ValueError("ahora debe traer la zona horaria del conjunto")
    return ahora.tzinfo


@dataclass(frozen=True, slots=True)
class FranjaOcupadaExterna:
    desde: datetime
    hasta: datetime


async def ocupacion_publica(
    uow: UnidadDeTrabajo,
    direccion_web: str,
    recurso: RecursoExterno,
    recurso_id: UUID,
    desde: date,
    hasta: date,
    ahora: datetime,
) -> Sequence[FranjaOcupadaExterna]:
    """Franjas tomadas de una zona o celda ofrecida, sin datos de nadie (para el calendario)."""
    conjunto, _ = await vitrina.conjunto_publicado(uow, direccion_web)
    if hasta < desde or (hasta - desde).days > MAX_ANTICIPACION_DIAS_CELDA:
        raise DatosInvalidos("RANGO_INVALIDO", "El rango de fechas no es válido")
    ofrecida = await _oferta(uow, conjunto)
    ids = (
        {z.id for z in ofrecida.zonas}
        if recurso == RecursoExterno.ZONA
        else {c.id for c in ofrecida.celdas}
    )
    if recurso_id not in ids:
        raise NoEncontrado("RECURSO_NO_ENCONTRADO", "Esa zona o celda no se ofrece a externos")
    zona = _zona_horaria(ahora)
    inicio = instante(desde, time(0, 0), zona)
    fin = instante(hasta + timedelta(days=1), time(0, 0), zona)
    franjas = [
        FranjaOcupadaExterna(r.franja.desde, r.franja.hasta)
        for r in await uow.reservas_externas.vivas_en(conjunto.id, inicio, fin)
        if r.franja.recurso_id == recurso_id
    ]
    if recurso == RecursoExterno.ZONA:
        franjas.extend(
            FranjaOcupadaExterna(
                instante(r.fecha, r.hora_inicio, zona),
                instante(fecha_fin(r.fecha, r.hora_inicio, r.hora_fin), r.hora_fin, zona),
            )
            for r in await uow.reservas.listar(
                conjunto.id, desde, hasta, zona_id=recurso_id, estados=ESTADOS_RESIDENTES
            )
        )
    return sorted(franjas, key=lambda f: f.desde)


@dataclass(frozen=True, slots=True)
class FranjaZonaExterna:
    """Franja de una zona tomada por un externo, como la ve el calendario de residentes."""

    fecha: date
    hora_inicio: time
    hora_fin: time
    estado: EstadoReserva


async def franjas_de_zona(
    uow: UnidadDeTrabajo,
    conjunto_id: UUID,
    zona_id: UUID,
    desde: date,
    hasta: date,
    ahora: datetime,
) -> Sequence[FranjaZonaExterna]:
    """Reservas vivas de externos en una zona, sin sus datos: confirmadas o por confirmar."""
    zona = _zona_horaria(ahora)
    inicio = instante(desde, time(0, 0), zona)
    fin = instante(hasta + timedelta(days=1), time(0, 0), zona)
    return [
        FranjaZonaExterna(
            fecha=r.franja.fecha,
            hora_inicio=r.franja.hora_inicio,
            hora_fin=r.franja.hora_fin,
            estado=EstadoReserva.CONFIRMADA
            if r.estado == EstadoReservaExterna.CONFIRMADA
            else EstadoReserva.PENDIENTE_PAGO,
        )
        for r in await uow.reservas_externas.vivas_en(conjunto_id, inicio, fin)
        if r.franja.recurso_id == zona_id
        and r.franja.hora_inicio is not None
        and r.franja.hora_fin is not None
    ]


# -- solicitud del externo --------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class SolicitudExterna:
    recurso: RecursoExterno
    recurso_id: UUID
    fecha: date
    solicitante: Solicitante
    observaciones: str | None
    acepta_reglamento: bool
    autoriza_datos: bool
    # Zona: horas y asistentes. Celda: días y placa.
    hora_inicio: time | None = None
    hora_fin: time | None = None
    asistentes: int | None = None
    dias: int | None = None
    placa: str | None = None


@dataclass(frozen=True, slots=True)
class SolicitudCreada:
    reserva: ReservaExterna
    token: str


async def _avisar_admin(
    uow: UnidadDeTrabajo,
    notificaciones: ServicioNotificaciones,
    conjunto_id: UUID,
    titulo: str,
    cuerpo: str,
    reserva_id: UUID,
) -> None:
    administradores = [m.usuario for m in await uow.membresias.buscar(conjunto_id, rol=Rol.ADMIN)]
    await notificaciones.notificar(
        uow,
        conjunto_id,
        administradores,
        AvisoInmediato(
            tipo=_TIPO_AVISO,
            titulo=titulo,
            cuerpo=cuerpo,
            ruta=_RUTA_ADMIN,
            etiqueta=f"reserva-externa-{reserva_id}",
        ),
    )


async def _franja_zona(
    uow: UnidadDeTrabajo,
    oferta_conjunto: OfertaExterna,
    solicitud: SolicitudExterna,
    ahora: datetime,
) -> tuple[FranjaExterna, int]:
    conjunto_id = oferta_conjunto.conjunto.id
    zona = await uow.zonas.por_id(conjunto_id, solicitud.recurso_id, bloquear=True)
    if zona is None or not zona.datos.activa or not zona.datos.externos:
        raise NoEncontrado("RECURSO_NO_ENCONTRADO", "Esa zona no se alquila a externos")
    if solicitud.hora_inicio is None or solicitud.hora_fin is None or not solicitud.asistentes:
        raise DatosInvalidos("FRANJA_INVALIDA", "Indica las horas y cuántas personas asisten")
    validar_franja(
        zona,
        solicitud.fecha,
        solicitud.hora_inicio,
        solicitud.hora_fin,
        solicitud.asistentes,
        ahora,
    )
    tz = _zona_horaria(ahora)
    desde = instante(solicitud.fecha, solicitud.hora_inicio, tz)
    hasta = instante(
        fecha_fin(solicitud.fecha, solicitud.hora_inicio, solicitud.hora_fin),
        solicitud.hora_fin,
        tz,
    )
    if await uow.reservas_externas.cruza_zona(conjunto_id, zona.id, desde, hasta):
        raise Conflicto("FRANJA_OCUPADA", "La franja ya está reservada; elige otra")
    franja = FranjaExterna(
        recurso=RecursoExterno.ZONA,
        recurso_id=zona.id,
        fecha=solicitud.fecha,
        desde=desde,
        hasta=hasta,
        hora_inicio=solicitud.hora_inicio,
        hora_fin=solicitud.hora_fin,
        asistentes=solicitud.asistentes,
    )
    return franja, zona.datos.valor_externos


async def _franja_celda(
    uow: UnidadDeTrabajo,
    oferta_conjunto: OfertaExterna,
    solicitud: SolicitudExterna,
    ahora: datetime,
) -> tuple[FranjaExterna, int]:
    conjunto_id = oferta_conjunto.conjunto.id
    if solicitud.recurso_id not in {c.id for c in oferta_conjunto.celdas}:
        raise NoEncontrado("RECURSO_NO_ENCONTRADO", "Esa celda no se reserva a externos")
    celda = await uow.parqueaderos.por_id(conjunto_id, solicitud.recurso_id, bloquear=True)
    if celda is None:
        raise NoEncontrado("RECURSO_NO_ENCONTRADO", "Esa celda no se reserva a externos")
    dias = solicitud.dias or 0
    if not 1 <= dias <= oferta_conjunto.max_dias_celda:
        raise DatosInvalidos(
            "DIAS_INVALIDOS",
            f"La celda se reserva de 1 a {oferta_conjunto.max_dias_celda} días seguidos",
        )
    hoy = ahora.date()
    if solicitud.fecha <= hoy:
        raise DatosInvalidos("FECHA_PASADA", "La celda se reserva desde mañana")
    if solicitud.fecha > hoy + timedelta(days=MAX_ANTICIPACION_DIAS_CELDA):
        raise DatosInvalidos(
            "ANTICIPACION_EXCEDIDA",
            f"La celda se reserva con máximo {MAX_ANTICIPACION_DIAS_CELDA} días de anticipación",
        )
    if not solicitud.placa:
        raise DatosInvalidos("PLACA_REQUERIDA", "Indica la placa del vehículo")
    placa = validar_placa(solicitud.placa)
    desde, hasta = dias_completos(solicitud.fecha, dias, _zona_horaria(ahora))
    if await uow.reservas_externas.cruza_celda(conjunto_id, celda.id, desde, hasta):
        raise Conflicto("FRANJA_OCUPADA", "La celda ya está reservada en esas fechas")
    ocupacion = await uow.ocupaciones.abierta_de_celda(conjunto_id, celda.id)
    if ocupacion is not None and (ocupacion.fin_previsto is None or ocupacion.fin_previsto > desde):
        raise Conflicto("CELDA_OCUPADA", "La celda está ocupada en esas fechas; elige otra")
    franja = FranjaExterna(
        recurso=RecursoExterno.PARQUEADERO,
        recurso_id=celda.id,
        fecha=solicitud.fecha,
        desde=desde,
        hasta=hasta,
        dias=dias,
        tipo_vehiculo=TipoVehiculo(celda.tipo_vehiculo),
        placa=placa,
    )
    return franja, oferta_conjunto.valor_dia_celda * dias


async def solicitar(
    uow: UnidadDeTrabajo,
    avisos: Avisos,
    notificaciones: ServicioNotificaciones,
    direccion_web: str,
    solicitud: SolicitudExterna,
    ahora: datetime,
) -> SolicitudCreada:
    """Solicitud pública de un externo. ``ahora`` va en la zona horaria del conjunto."""
    conjunto, _ = await vitrina.conjunto_publicado(uow, direccion_web)
    ofrecida = await _oferta(uow, conjunto)
    if not ofrecida.medios.alguno:
        raise NoEncontrado("SIN_RESERVAS_EXTERNAS", "Este conjunto no recibe reservas de externos")
    if not solicitud.acepta_reglamento or not solicitud.autoriza_datos:
        raise DatosInvalidos(
            "CONSENTIMIENTO_REQUERIDO",
            "Acepta el reglamento y autoriza el tratamiento de tus datos para reservar",
        )
    solicitante = validar_solicitante(solicitud.solicitante)
    observaciones = validar_observaciones(solicitud.observaciones)
    if await uow.reservas_externas.abiertas(conjunto.id, solicitante.correo) >= (
        MAX_ABIERTAS_POR_CORREO
    ):
        raise DemasiadosIntentos(
            "DEMASIADAS_SOLICITUDES",
            "Ya tienes solicitudes sin pagar en este conjunto; espera su respuesta o cancélalas",
        )
    if await uow.reservas_externas.abiertas(conjunto.id) >= MAX_ABIERTAS_POR_CONJUNTO:
        raise DemasiadosIntentos(
            "DEMASIADAS_SOLICITUDES",
            "El conjunto tiene muchas solicitudes por revisar; intenta más tarde",
        )
    if solicitud.recurso == RecursoExterno.ZONA:
        franja, valor = await _franja_zona(uow, ofrecida, solicitud, ahora)
    else:
        franja, valor = await _franja_celda(uow, ofrecida, solicitud, ahora)
    token = secrets.token_urlsafe(32)
    reserva_id = await uow.reservas_externas.crear(
        NuevaReservaExterna(
            conjunto_id=conjunto.id,
            franja=franja,
            solicitante=solicitante,
            observaciones=observaciones,
            valor=valor,
            token_hash=_hash(token),
        ),
        ahora,
    )
    reserva = await uow.reservas_externas.reserva(conjunto.id, reserva_id)
    if reserva is None:
        raise LookupError("No se encontró la reserva recién creada")
    texto = describir(reserva)
    await avisos.reserva_externa(
        uow,
        conjunto,
        solicitante.correo,
        solicitante.nombre,
        f"Recibimos tu solicitud de reserva en {conjunto.nombre}",
        f"Recibimos tu solicitud para {texto}. La administración la revisará y te "
        "escribiremos con su respuesta." + (f" Valor: {_pesos(valor)}." if valor else ""),
        token,
    )
    await _avisar_admin(
        uow,
        notificaciones,
        conjunto.id,
        "Nueva solicitud de reserva de un externo",
        f"{solicitante.nombre} pide {texto}.",
        reserva.id,
    )
    return SolicitudCreada(reserva=reserva, token=token)


# -- consulta, pago y cancelación con el enlace -----------------------------------------------


@dataclass(frozen=True, slots=True)
class ConsultaReservaExterna:
    conjunto: Conjunto
    reserva: ReservaExterna
    pagos: Sequence[PagoReservaExterna]
    medios: MediosPago
    puede_pagar: bool
    puede_cancelar: bool


async def _por_token(uow: UnidadDeTrabajo, token: str, *, bloquear: bool = False) -> ReservaExterna:
    reserva = await uow.reservas_externas.por_token(_hash(token), bloquear=bloquear)
    if reserva is None or reserva.solicitante is None:
        raise NoEncontrado("RESERVA_NO_ENCONTRADA", "La reserva no existe o el enlace venció")
    return reserva


async def _conjunto(uow: UnidadDeTrabajo, conjunto_id: UUID) -> Conjunto:
    conjunto = await uow.conjuntos.por_id(conjunto_id)
    if conjunto is None:
        raise NoEncontrado("CONJUNTO_NO_ENCONTRADO", "El conjunto no existe")
    return conjunto


async def consultar(uow: UnidadDeTrabajo, token: str, ahora: datetime) -> ConsultaReservaExterna:
    reserva = await _por_token(uow, token)
    medios = await medios_pago(uow, reserva.conjunto_id)
    return ConsultaReservaExterna(
        conjunto=await _conjunto(uow, reserva.conjunto_id),
        reserva=reserva,
        pagos=await uow.reservas_externas.pagos(reserva.conjunto_id, reserva.id),
        medios=medios,
        puede_pagar=reserva.pagable(ahora) and medios.alguno,
        puede_cancelar=reserva.cancelable_por_externo(ahora),
    )


@dataclass(frozen=True, slots=True)
class EnlacePagoExterno:
    url: str
    expira: datetime


async def pagar_con_wompi(
    uow: UnidadDeTrabajo,
    pasarela: Pasarela,
    token: str,
    url_retorno: str,
    ahora: datetime,
) -> EnlacePagoExterno:
    """Checkout de Wompi por el valor de la reserva aprobada."""
    reserva = await _por_token(uow, token, bloquear=True)
    if not reserva.pagable(ahora) or reserva.pagar_antes is None:
        raise Conflicto("NO_PAGABLE", "Esta reserva no tiene un pago pendiente")
    cuenta = await cuenta_wompi(uow, pasarela.secretos, reserva.conjunto_id)
    referencia = f"{PREFIJO_REFERENCIA}{uuid.uuid4().hex}"
    await uow.reservas_externas.crear_pago(
        reserva.conjunto_id,
        reserva.id,
        MetodoPagoExterno.WOMPI,
        reserva.valor,
        referencia,
        EstadoPagoExterno.PENDIENTE,
        None,
        cuenta.modo,
        ahora,
    )
    expira = min(ahora + timedelta(minutes=pasarela.minutos_enlace), reserva.pagar_antes)
    url = pasarela.wompi.url_checkout(
        cuenta,
        referencia,
        reserva.valor * _CENTAVOS,
        enlace_reserva(url_retorno, token),
        expira,
    )
    return EnlacePagoExterno(url=url, expira=expira)


def enlace_reserva(url_app: str, token: str) -> str:
    return f"{url_app.rstrip('/')}/reserva-externa/{token}"


async def reportar_transferencia(
    uow: UnidadDeTrabajo,
    notificaciones: ServicioNotificaciones,
    token: str,
    referencia: str,
    ahora: datetime,
) -> ReservaExterna:
    """El externo informa la transferencia a la llave Bre-B; la administración la verifica."""
    reserva = await _por_token(uow, token, bloquear=True)
    if not reserva.pagable(ahora):
        raise Conflicto("NO_PAGABLE", "Esta reserva no tiene un pago pendiente")
    if (await medios_pago(uow, reserva.conjunto_id)).breb is None:
        raise Conflicto("BREB_NO_HABILITADO", "El conjunto no recibe pagos con llave Bre-B")
    limpia = validar_referencia_transferencia(referencia)
    # La misma transferencia no paga además un cobro de parqueadero del conjunto.
    if await uow.cobros.referencia_llave_usada(reserva.conjunto_id, limpia):
        raise Conflicto("REFERENCIA_REPETIDA", "Esa transferencia ya se reportó")
    pago = await uow.reservas_externas.crear_pago(
        reserva.conjunto_id,
        reserva.id,
        MetodoPagoExterno.LLAVE_BRE_B,
        reserva.valor,
        f"{PREFIJO_REFERENCIA}{uuid.uuid4().hex}",
        EstadoPagoExterno.EN_REVISION,
        limpia,
        None,
        ahora,
    )
    if pago is None:
        raise Conflicto("REFERENCIA_REPETIDA", "Esa transferencia ya se reportó")
    await uow.reservas_externas.cambiar_estado(
        reserva.conjunto_id, reserva.id, EstadoReservaExterna.PAGO_EN_REVISION, ahora
    )
    await uow.reservas_externas.anular_pagos_pendientes(reserva.conjunto_id, reserva.id, ahora)
    await _avisar_admin(
        uow,
        notificaciones,
        reserva.conjunto_id,
        "Transferencia por verificar",
        f"Pago con llave Bre-B de {_pesos(reserva.valor)} por {describir(reserva)} "
        f"(referencia {limpia}).",
        reserva.id,
    )
    return await _por_token(uow, token)


async def cancelar_por_externo(
    uow: UnidadDeTrabajo,
    notificaciones: ServicioNotificaciones,
    token: str,
    ahora: datetime,
) -> ReservaExterna:
    reserva = await _por_token(uow, token, bloquear=True)
    if not reserva.cancelable_por_externo(ahora):
        raise Conflicto(
            "NO_CANCELABLE",
            "La reserva ya no se puede cancelar desde aquí; escribe a la administración",
        )
    await uow.reservas_externas.cancelar(
        reserva.conjunto_id, reserva.id, CanceladaPor.EXTERNO, None, ahora
    )
    await uow.reservas_externas.anular_pagos_pendientes(reserva.conjunto_id, reserva.id, ahora)
    await _avisar_admin(
        uow,
        notificaciones,
        reserva.conjunto_id,
        "Un externo canceló su reserva",
        f"Se liberó {describir(reserva)}.",
        reserva.id,
    )
    return await _por_token(uow, token)


# -- Wompi ------------------------------------------------------------------------------------


async def _franja_sigue_libre(uow: UnidadDeTrabajo, reserva: ReservaExterna) -> bool:
    """Si la franja de una reserva vencida se puede recuperar. Bloquea la zona o la celda, como
    al crear una reserva, para que nadie la tome mientras se decide."""
    f, c = reserva.franja, reserva.conjunto_id
    if f.recurso == RecursoExterno.ZONA:
        await uow.zonas.por_id(c, f.recurso_id, bloquear=True)
        return not await uow.reservas_externas.cruza_zona(c, f.recurso_id, f.desde, f.hasta)
    await uow.parqueaderos.por_id(c, f.recurso_id, bloquear=True)
    if await uow.reservas_externas.cruza_celda(c, f.recurso_id, f.desde, f.hasta):
        return False
    ocupacion = await uow.ocupaciones.abierta_de_celda(c, f.recurso_id)
    return ocupacion is None or (
        ocupacion.fin_previsto is not None and ocupacion.fin_previsto <= f.desde
    )


async def _confirmar(
    uow: UnidadDeTrabajo,
    avisos: Avisos,
    notificaciones: ServicioNotificaciones,
    reserva: ReservaExterna,
    ahora: datetime,
) -> None:
    """Confirma la reserva cuyo pago se aprobó. Si mientras tanto venció o se canceló y la
    franja sigue libre, la recupera; si ya la tomó otro, avisa a la administración para que
    devuelva el dinero."""
    conjunto = await _conjunto(uow, reserva.conjunto_id)
    if reserva.estado not in (
        EstadoReservaExterna.APROBADA,
        EstadoReservaExterna.PAGO_EN_REVISION,
    ):
        libre = (
            reserva.estado == EstadoReservaExterna.VENCIDA
            and reserva.franja.desde > ahora
            and await _franja_sigue_libre(uow, reserva)
        )
        if not libre:
            await _avisar_admin(
                uow,
                notificaciones,
                reserva.conjunto_id,
                "Pago recibido de una reserva no vigente",
                f"Se aprobó un pago de {_pesos(reserva.valor)} por {describir(reserva)}, que ya "
                "no está vigente. Devuelve el dinero al externo.",
                reserva.id,
            )
            return
    await uow.reservas_externas.confirmar_pago(reserva.conjunto_id, reserva.id, ahora)
    if reserva.solicitante is not None:
        await avisos.reserva_externa(
            uow,
            conjunto,
            reserva.solicitante.correo,
            reserva.solicitante.nombre,
            f"Tu reserva en {conjunto.nombre} está confirmada",
            f"Recibimos tu pago de {_pesos(reserva.valor)}. Tu reserva de {describir(reserva)} "
            "está confirmada. Presenta tu documento en portería.",
        )
    await _avisar_admin(
        uow,
        notificaciones,
        reserva.conjunto_id,
        "Reserva de externo pagada",
        f"Quedó confirmada {describir(reserva)}.",
        reserva.id,
    )


async def _aplicar_transaccion(
    uow: UnidadDeTrabajo,
    avisos: Avisos,
    notificaciones: ServicioNotificaciones,
    pago: PagoReservaExterna,
    transaccion: TransaccionWompi,
    ahora: datetime,
) -> None:
    if transaccion.referencia != pago.referencia or (
        transaccion.monto_centavos != pago.monto * _CENTAVOS
    ):
        raise Conflicto("TRANSACCION_NO_COINCIDE", "La transacción no coincide con el pago")
    aprobada = transaccion.estado == EstadoTransaccion.APPROVED
    # Un pago anulado porque la reserva venció o se canceló puede aprobarse después (el banco
    # confirma tarde): el dinero entró, así que se registra y la reserva se recupera o se avisa
    # a la administración para devolverlo.
    if pago.estado != EstadoPagoExterno.PENDIENTE and not (
        aprobada and pago.estado == EstadoPagoExterno.ANULADO
    ):
        return
    if pago.wompi_transaccion_id != transaccion.id:
        await uow.reservas_externas.registrar_transaccion(
            pago.conjunto_id, pago.id, transaccion.id, ahora
        )
    if aprobada:
        await uow.reservas_externas.resolver_pago(
            pago.conjunto_id, pago.id, EstadoPagoExterno.APROBADO, None, None, ahora
        )
        reserva = await uow.reservas_externas.reserva(
            pago.conjunto_id, pago.reserva_id, bloquear=True
        )
        if reserva is not None:
            await _confirmar(uow, avisos, notificaciones, reserva, ahora)
        return
    nuevo = _ESTADO_PAGO_POR_TRANSACCION.get(transaccion.estado)
    if nuevo is not None:
        await uow.reservas_externas.resolver_pago(
            pago.conjunto_id, pago.id, nuevo, None, f"Wompi: {transaccion.estado.value}", ahora
        )


def receptor(
    reloj: Reloj, avisos: Avisos, notificaciones: ServicioNotificaciones
) -> ReceptorTransaccion:
    """Recibe del webhook de Wompi las transacciones de reservas de externos (``externa-…``)."""

    async def recibir(
        uow: UnidadDeTrabajo, conjunto_id: UUID, transaccion: TransaccionWompi
    ) -> bool:
        if not transaccion.referencia.startswith(PREFIJO_REFERENCIA):
            return False
        pago = await uow.reservas_externas.pago_por_referencia(
            transaccion.referencia, bloquear=True
        )
        if pago is None or pago.conjunto_id != conjunto_id:
            return False
        await _aplicar_transaccion(uow, avisos, notificaciones, pago, transaccion, reloj.ahora())
        return True

    return recibir


async def _consultar_en_wompi(
    uow: UnidadDeTrabajo,
    pasarela: Pasarela,
    avisos: Avisos,
    notificaciones: ServicioNotificaciones,
    pago: PagoReservaExterna,
    ahora: datetime,
) -> None:
    cuenta = await cuenta_wompi(uow, pasarela.secretos, pago.conjunto_id)
    transaccion = (
        await pasarela.wompi.consultar(cuenta, pago.wompi_transaccion_id)
        if pago.wompi_transaccion_id is not None
        else await pasarela.wompi.transaccion_por_referencia(cuenta, pago.referencia)
    )
    if transaccion is not None:
        await _aplicar_transaccion(uow, avisos, notificaciones, pago, transaccion, ahora)


async def verificar_pago(
    uow: UnidadDeTrabajo,
    pasarela: Pasarela,
    avisos: Avisos,
    notificaciones: ServicioNotificaciones,
    token: str,
    ahora: datetime,
) -> ConsultaReservaExterna:
    """Al volver del checkout, consulta en Wompi los pagos pendientes si el webhook no llega."""
    reserva = await _por_token(uow, token)
    for pago in await uow.reservas_externas.pagos(reserva.conjunto_id, reserva.id):
        if pago.metodo != MetodoPagoExterno.WOMPI or pago.estado != EstadoPagoExterno.PENDIENTE:
            continue
        bloqueado = await uow.reservas_externas.pago(reserva.conjunto_id, pago.id, bloquear=True)
        if bloqueado is not None and bloqueado.estado == EstadoPagoExterno.PENDIENTE:
            await _consultar_en_wompi(uow, pasarela, avisos, notificaciones, bloqueado, ahora)
    return await consultar(uow, token, ahora)


async def conciliar_pagos_wompi(
    uow: UnidadDeTrabajo,
    pasarela: Pasarela,
    avisos: Avisos,
    notificaciones: ServicioNotificaciones,
    ahora: datetime,
) -> int:
    """Tarea periódica: consulta en Wompi los pagos pendientes y anula los enlaces vencidos
    que nunca se usaron."""
    limite = ahora - timedelta(minutes=pasarela.minutos_enlace)
    revisados = 0
    for pago in await uow.reservas_externas.pagos_pendientes_wompi(ahora - timedelta(minutes=5)):
        try:
            async with uow.punto_de_guardado():
                bloqueado = await uow.reservas_externas.pago(
                    pago.conjunto_id, pago.id, bloquear=True
                )
                if bloqueado is None or bloqueado.estado != EstadoPagoExterno.PENDIENTE:
                    continue
                await _consultar_en_wompi(uow, pasarela, avisos, notificaciones, bloqueado, ahora)
                actual = await uow.reservas_externas.pago(pago.conjunto_id, pago.id)
                if (
                    actual is not None
                    and actual.estado == EstadoPagoExterno.PENDIENTE
                    and actual.wompi_transaccion_id is None
                    and pago.creado_en < limite
                ):
                    await uow.reservas_externas.resolver_pago(
                        pago.conjunto_id,
                        pago.id,
                        EstadoPagoExterno.ANULADO,
                        None,
                        "Enlace vencido",
                        ahora,
                    )
        except Exception:
            _log.exception("No se pudo conciliar el pago de reserva externa %s", pago.id)
            continue
        revisados += 1
    return revisados


# -- administración ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class PanelReservasExternas:
    reservas: Sequence[ReservaExterna]
    pagos: Sequence[PagoReservaExterna]


async def panel(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, ahora: datetime
) -> PanelReservasExternas:
    """Reservas vigentes, abiertas y de los últimos días, con sus pagos."""
    _exigir_admin(contexto)
    reservas = await uow.reservas_externas.listar(
        contexto.conjunto_id, ahora - timedelta(days=_DIAS_HISTORIAL)
    )
    pagos: list[PagoReservaExterna] = []
    for reserva in reservas:
        pagos.extend(await uow.reservas_externas.pagos(contexto.conjunto_id, reserva.id))
    return PanelReservasExternas(reservas=reservas, pagos=pagos)


async def _reserva_admin(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, reserva_id: UUID
) -> ReservaExterna:
    _exigir_admin(contexto)
    reserva = await uow.reservas_externas.reserva(contexto.conjunto_id, reserva_id, bloquear=True)
    if reserva is None:
        raise NoEncontrado("RESERVA_NO_ENCONTRADA", "La reserva no existe")
    return reserva


async def _auditar(
    uow: UnidadDeTrabajo,
    contexto: ContextoConjunto,
    accion: str,
    entidad_id: UUID,
    datos: dict[str, object],
) -> None:
    await uow.auditoria.registrar(
        EventoAuditoria(
            accion=accion,
            entidad="reserva_externa",
            entidad_id=str(entidad_id),
            usuario_id=contexto.usuario.id,
            conjunto_id=contexto.conjunto_id,
            datos=datos,
        )
    )


async def _escribir(
    uow: UnidadDeTrabajo, avisos: Avisos, reserva: ReservaExterna, asunto: str, mensaje: str
) -> None:
    if reserva.solicitante is None:
        return
    conjunto = await _conjunto(uow, reserva.conjunto_id)
    await avisos.reserva_externa(
        uow,
        conjunto,
        reserva.solicitante.correo,
        reserva.solicitante.nombre,
        asunto.format(conjunto=conjunto.nombre),
        mensaje,
    )


async def aprobar(
    uow: UnidadDeTrabajo,
    avisos: Avisos,
    contexto: ContextoConjunto,
    reserva_id: UUID,
    ahora: datetime,
) -> ReservaExterna:
    reserva = await _reserva_admin(uow, contexto, reserva_id)
    if reserva.estado != EstadoReservaExterna.SOLICITADA:
        raise Conflicto("YA_RESUELTA", "La reserva ya fue resuelta")
    if reserva.franja.desde <= ahora:
        raise Conflicto("FRANJA_PASADA", "La franja ya empezó; recházala")
    texto = describir(reserva)
    if reserva.valor == 0:
        await uow.reservas_externas.resolver(
            contexto.conjunto_id,
            reserva.id,
            EstadoReservaExterna.CONFIRMADA,
            contexto.usuario.id,
            None,
            None,
            ahora,
        )
        mensaje = (
            f"La administración aprobó tu reserva de {texto}. Está confirmada y no tiene "
            "costo. Presenta tu documento en portería."
        )
    else:
        configuracion = await uow.zonas.configuracion(contexto.conjunto_id)
        plazo = limite_pago(ahora, configuracion.horas_pago_externo, reserva.franja.desde)
        await uow.reservas_externas.resolver(
            contexto.conjunto_id,
            reserva.id,
            EstadoReservaExterna.APROBADA,
            contexto.usuario.id,
            plazo,
            None,
            ahora,
        )
        hora = plazo.astimezone(_zona_horaria(ahora))
        mensaje = (
            f"La administración aprobó tu reserva de {texto}. Paga {_pesos(reserva.valor)} "
            f"antes del {hora:%d/%m/%Y a las %H:%M} para confirmarla; si no, se libera."
        )
    await _auditar(uow, contexto, "RESERVA_EXTERNA_APROBADA", reserva.id, {"valor": reserva.valor})
    await _escribir(uow, avisos, reserva, "Tu reserva en {conjunto} fue aprobada", mensaje)
    return await _reserva_admin(uow, contexto, reserva.id)


async def rechazar(
    uow: UnidadDeTrabajo,
    avisos: Avisos,
    contexto: ContextoConjunto,
    reserva_id: UUID,
    motivo: str,
    ahora: datetime,
) -> ReservaExterna:
    reserva = await _reserva_admin(uow, contexto, reserva_id)
    if reserva.estado != EstadoReservaExterna.SOLICITADA:
        raise Conflicto("YA_RESUELTA", "La reserva ya fue resuelta")
    texto = validar_motivo(motivo)
    await uow.reservas_externas.resolver(
        contexto.conjunto_id,
        reserva.id,
        EstadoReservaExterna.RECHAZADA,
        contexto.usuario.id,
        None,
        texto,
        ahora,
    )
    await _auditar(uow, contexto, "RESERVA_EXTERNA_RECHAZADA", reserva.id, {"motivo": texto})
    await _escribir(
        uow,
        avisos,
        reserva,
        "Tu solicitud de reserva en {conjunto}",
        f"La administración no aprobó tu solicitud de {describir(reserva)}.\n\nMotivo: {texto}",
    )
    return await _reserva_admin(uow, contexto, reserva.id)


async def cancelar(
    uow: UnidadDeTrabajo,
    avisos: Avisos,
    contexto: ContextoConjunto,
    reserva_id: UUID,
    motivo: str,
    ahora: datetime,
) -> ReservaExterna:
    """La administración cancela una reserva viva que no ha terminado. Si estaba pagada, anula
    la factura y la devolución es total (la cancelación no es imputable al externo)."""
    reserva = await _reserva_admin(uow, contexto, reserva_id)
    if not reserva.viva or reserva.franja.hasta <= ahora:
        raise Conflicto("NO_CANCELABLE", "La reserva ya no está vigente")
    texto = validar_motivo(motivo)
    # Una transferencia reportada puede haber llegado: se revisa antes (si entró, la reserva
    # queda pagada y la cancelación avisa la devolución).
    if any(
        p.estado == EstadoPagoExterno.EN_REVISION
        for p in await uow.reservas_externas.pagos(contexto.conjunto_id, reserva.id)
    ):
        raise Conflicto(
            "PAGO_EN_REVISION", "Revisa primero la transferencia que reportó el externo"
        )
    await uow.reservas_externas.cancelar(
        contexto.conjunto_id, reserva.id, CanceladaPor.ADMINISTRACION, texto, ahora
    )
    await uow.reservas_externas.anular_pagos_pendientes(contexto.conjunto_id, reserva.id, ahora)
    pagada = reserva.pagada_en is not None
    if pagada:
        await anular_por_origen(
            uow,
            contexto.conjunto_id,
            OrigenFactura.RESERVA_EXTERNA,
            reserva.id,
            f"Reserva cancelada por la administración: {texto}",
            ahora,
        )
    await _auditar(
        uow, contexto, "RESERVA_EXTERNA_CANCELADA", reserva.id, {"motivo": texto, "pagada": pagada}
    )
    devolucion = (
        f" La administración te devolverá los {_pesos(reserva.valor)} que pagaste."
        if pagada
        else ""
    )
    await _escribir(
        uow,
        avisos,
        reserva,
        "Tu reserva en {conjunto} fue cancelada",
        f"La administración canceló tu reserva de {describir(reserva)}.\n\nMotivo: {texto}."
        f"{devolucion}",
    )
    return await _reserva_admin(uow, contexto, reserva.id)


async def revisar_transferencia(
    uow: UnidadDeTrabajo,
    avisos: Avisos,
    notificaciones: ServicioNotificaciones,
    contexto: ContextoConjunto,
    pago_id: UUID,
    aprobado: bool,
    motivo: str | None,
    ahora: datetime,
) -> ReservaExterna:
    """Verifica la transferencia Bre-B reportada: la aprueba (confirma la reserva) o la
    rechaza (la reserva vuelve a esperar el pago si aún hay plazo, o vence)."""
    _exigir_admin(contexto)
    pago = await uow.reservas_externas.pago(contexto.conjunto_id, pago_id, bloquear=True)
    if pago is None or pago.metodo != MetodoPagoExterno.LLAVE_BRE_B:
        raise NoEncontrado("PAGO_NO_ENCONTRADO", "El pago no existe")
    if pago.estado != EstadoPagoExterno.EN_REVISION:
        raise Conflicto("PAGO_YA_REVISADO", "El pago ya fue revisado")
    reserva = await _reserva_admin(uow, contexto, pago.reserva_id)
    if aprobado:
        await uow.reservas_externas.resolver_pago(
            contexto.conjunto_id,
            pago.id,
            EstadoPagoExterno.APROBADO,
            contexto.usuario.id,
            None,
            ahora,
        )
        await _confirmar(uow, avisos, notificaciones, reserva, ahora)
        await _auditar(uow, contexto, "TRANSFERENCIA_EXTERNA_APROBADA", reserva.id, {})
        return await _reserva_admin(uow, contexto, reserva.id)
    texto = validar_motivo(motivo or "")
    await uow.reservas_externas.resolver_pago(
        contexto.conjunto_id,
        pago.id,
        EstadoPagoExterno.RECHAZADO,
        contexto.usuario.id,
        texto,
        ahora,
    )
    if reserva.estado == EstadoReservaExterna.PAGO_EN_REVISION:
        sigue = (
            reserva.pagar_antes is not None
            and ahora < reserva.pagar_antes
            and ahora < reserva.franja.desde
        )
        await uow.reservas_externas.cambiar_estado(
            contexto.conjunto_id,
            reserva.id,
            EstadoReservaExterna.APROBADA if sigue else EstadoReservaExterna.VENCIDA,
            ahora,
        )
    await _auditar(uow, contexto, "TRANSFERENCIA_EXTERNA_RECHAZADA", reserva.id, {"motivo": texto})
    await _escribir(
        uow,
        avisos,
        reserva,
        "No pudimos verificar tu pago en {conjunto}",
        f"La administración no pudo verificar la transferencia que reportaste para "
        f"{describir(reserva)}.\n\nMotivo: {texto}",
    )
    return await _reserva_admin(uow, contexto, reserva.id)


# -- portería y tareas ------------------------------------------------------------------------


async def del_dia(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, ahora: datetime
) -> Sequence[ReservaExterna]:
    """Portería ve las reservas confirmadas de externos que se cruzan con hoy."""
    if not contexto.tiene_rol(Rol.GUARD, Rol.ADMIN):
        raise AccesoDenegado("ROL_INSUFICIENTE", "No tienes permiso para esta acción")
    zona = _zona_horaria(ahora)
    inicio = instante(ahora.date(), time(0, 0), zona)
    return [
        r
        for r in await uow.reservas_externas.vivas_en(
            contexto.conjunto_id, inicio, inicio + timedelta(days=1)
        )
        if r.estado == EstadoReservaExterna.CONFIRMADA
    ]


async def vencer(uow: UnidadDeTrabajo, avisos: Avisos, ahora: datetime) -> int:
    """Tarea periódica: vence las solicitudes sin resolver y las aprobadas sin pagar."""
    vencidas = await uow.reservas_externas.vencer(ahora)
    for reserva in vencidas:
        await uow.reservas_externas.anular_pagos_pendientes(reserva.conjunto_id, reserva.id, ahora)
        await _escribir(
            uow,
            avisos,
            reserva,
            "Tu reserva en {conjunto} venció",
            f"Tu reserva de {describir(reserva)} venció"
            + (
                " porque no se pagó a tiempo."
                if reserva.resuelta_en is not None
                else " porque no se alcanzó a revisar a tiempo."
            )
            + " Si aún te interesa, haz una nueva solicitud.",
        )
    return len(vencidas)
