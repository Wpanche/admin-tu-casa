"""Reservas de zonas comunes (sección 6.5).

Reservan el propietario que reside, el arrendatario y los familiares del hogar (nunca el
propietario no residente). El servidor valida el horario de la zona, la duración máxima, la
anticipación, que la franja no se cruce con otra reserva activa (con la zona bloqueada para
evitar carreras y una restricción de exclusión en la base como respaldo) y, si la zona lo exige,
que la unidad no tenga saldo vencido. Una zona no esencial tampoco se reserva para un día en que
la unidad cumple una sanción de convivencia en firme que restringe su uso (Art. 59 num. 3). Si
la zona requiere aprobación o tiene valor de alquiler, la reserva espera a la administración;
si no se confirma dentro de las horas que fija el conjunto (o antes de que empiece la franja),
la tarea periódica ``reservasVencidas`` la vence. Cada unidad tiene un tope de reservas activas
por zona.

Recaudo y devolución: al confirmar una reserva con alquiler queda fija la fecha del recaudo
(``pagada_en``). Si después se cancela, la política de devolución del conjunto (tramos por horas
de anticipación respecto al inicio de la franja) fija el valor a devolver: con 0 % queda
constancia sin devolución; si no, la devolución queda PENDIENTE hasta que la administración la
marca PAGADA con medio, fecha, referencia y soporte. Si cancela la administración, la
cancelación no es imputable al residente y se devuelve todo. La exportación contable lleva el
ingreso al mes del recaudo y la devolución al día en que se marca pagada, así cancelar no borra
un ingreso de un mes ya exportado y la parte retenida sigue siendo ingreso.

Historial: el propietario ve todas las reservas de su unidad; el arrendatario y el familiar, las
creadas desde el inicio de su membresía.
"""

import logging
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from decimal import ROUND_DOWN, Decimal
from uuid import UUID

from app.application.archivos import PDF_O_IMAGEN, guardar_archivo, url_de
from app.application.facturacion_electronica import anular_por_origen
from app.application.notificaciones import AvisosDiferidos, Notificador, ServicioNotificaciones
from app.application.residencia import exigir_dentro_de_residencia
from app.core.errores import AccesoDenegado, Conflicto, DatosInvalidos, NoEncontrado
from app.domain.comunidad import (
    CalculoDevolucion,
    NuevaDevolucion,
    NuevaReserva,
    PagoDevolucion,
    Reserva,
    TramoDevolucion,
    ZonaComun,
    calcular_devolucion,
    dentro_del_horario,
    duracion_minutos,
    pasa_medianoche,
)
from app.domain.entidades import ContextoConjunto, EventoAuditoria, Membresia
from app.domain.enums import (
    EstadoDevolucion,
    EstadoReserva,
    MedioPagoEgreso,
    OrigenFactura,
    Rol,
    TipoResidente,
)
from app.domain.puertos import AlmacenArchivos, AvisoInmediato, UnidadDeTrabajo
from app.domain.reservas_externas import validar_referencia_transferencia

_log = logging.getLogger(__name__)
_MAX_TEXTO = 1000
_MAX_REFERENCIA = 200
# Cancelación de la administración: no es imputable al residente, se devuelve todo.
_DEVOLUCION_COMPLETA = (TramoDevolucion(horas_minimas=0, porcentaje=100),)
_MAX_RANGO_DIAS = 62
ESTADOS_ACTIVOS = frozenset(
    {EstadoReserva.PENDIENTE_PAGO, EstadoReserva.APROBADA, EstadoReserva.CONFIRMADA}
)
MENSAJE_MORA = "Tu unidad presenta saldo vencido; ponte al día para reservar"


@dataclass(frozen=True, slots=True)
class DatosPagoDevolucion:
    medio: MedioPagoEgreso
    fecha_pago: date
    referencia: str | None


def puede_reservar(membresia: Membresia) -> bool:
    return membresia.tipo_residente != TipoResidente.PROPIETARIO or membresia.reside_en_unidad


def _pesos(valor: int) -> str:
    return f"${valor:,.0f}".replace(",", ".")


def _texto(valor: str | None) -> str | None:
    if valor is None or not valor.strip():
        return None
    limpio = valor.strip()
    if len(limpio) > _MAX_TEXTO:
        raise DatosInvalidos("TEXTO_MUY_LARGO", f"El texto admite máximo {_MAX_TEXTO} caracteres")
    return limpio


def validar_franja(
    zona: ZonaComun,
    fecha: date,
    hora_inicio: time,
    hora_fin: time,
    asistentes: int,
    ahora: datetime,
) -> None:
    """Horario, duración, anticipación y capacidad de la zona (residentes y externos). Una hora
    final menor que la inicial termina al día siguiente (de 22:00 a 2:00)."""
    d = zona.datos
    hoy = ahora.date()
    if hora_fin == hora_inicio:
        raise DatosInvalidos("FRANJA_INVALIDA", "La hora final debe ser distinta de la inicial")
    if fecha < hoy or (fecha == hoy and hora_inicio <= ahora.time()):
        raise DatosInvalidos("FECHA_PASADA", "La franja elegida ya pasó")
    if fecha > hoy + timedelta(days=d.anticipacion_dias):
        raise DatosInvalidos(
            "ANTICIPACION_EXCEDIDA",
            f"{d.nombre} se reserva con máximo {d.anticipacion_dias} días de anticipación",
        )
    if not dentro_del_horario(d.horario_apertura, d.horario_cierre, hora_inicio, hora_fin):
        siguiente = (
            " del día siguiente" if pasa_medianoche(d.horario_apertura, d.horario_cierre) else ""
        )
        raise DatosInvalidos(
            "FUERA_DE_HORARIO",
            f"{d.nombre} se puede reservar entre {d.horario_apertura:%H:%M} y "
            f"{d.horario_cierre:%H:%M}{siguiente}",
        )
    if duracion_minutos(hora_inicio, hora_fin) > d.max_horas * 60:
        raise DatosInvalidos(
            "DURACION_EXCEDIDA", f"{d.nombre} se reserva por máximo {d.max_horas} horas"
        )
    if asistentes < 1 or asistentes > d.capacidad:
        raise DatosInvalidos(
            "CAPACIDAD_EXCEDIDA", f"{d.nombre} admite máximo {d.capacidad} personas"
        )


def _validar_franja(zona: ZonaComun, nueva: NuevaReserva, ahora: datetime) -> None:
    validar_franja(zona, nueva.fecha, nueva.hora_inicio, nueva.hora_fin, nueva.asistentes, ahora)


async def unidad_en_mora(
    uow: UnidadDeTrabajo, conjunto_id: UUID, unidad_id: UUID, hoy: date
) -> bool:
    cuentas = await uow.cuentas_cobro.con_saldo_de_unidad(conjunto_id, unidad_id)
    return any(c.saldo_pendiente > 0 and c.fecha_vencimiento < hoy for c in cuentas)


async def _avisar_admin(
    uow: UnidadDeTrabajo,
    notificaciones: Notificador,
    conjunto_id: UUID,
    aviso: AvisoInmediato,
) -> None:
    miembros = await uow.membresias.buscar(conjunto_id, rol=Rol.ADMIN)
    await notificaciones.notificar(uow, conjunto_id, [m.usuario for m in miembros], aviso)


async def _avisar_solicitante(
    uow: UnidadDeTrabajo,
    notificaciones: Notificador,
    reserva: Reserva,
    aviso: AvisoInmediato,
) -> None:
    usuario = await uow.usuarios.por_id(reserva.solicitante_id)
    if usuario is not None:
        await notificaciones.notificar(uow, reserva.conjunto_id, [usuario], aviso)


async def _exigir_sin_restriccion(
    uow: UnidadDeTrabajo, conjunto_id: UUID, unidad_id: UUID, fecha: date
) -> None:
    for proceso in await uow.convivencia.restricciones_vigentes(
        conjunto_id, frozenset({unidad_id}), fecha
    ):
        if proceso.restringe(fecha) and proceso.restriccion_hasta is not None:
            raise Conflicto(
                "UNIDAD_RESTRINGIDA",
                "La unidad no puede reservar zonas comunes no esenciales hasta el "
                f"{proceso.restriccion_hasta:%d/%m/%Y} por la sanción {proceso.radicado}",
            )


async def _exigir_uso_permitido(
    uow: UnidadDeTrabajo, zona: ZonaComun, unidad_id: UUID, fecha: date, hoy: date
) -> None:
    """Mora (si la zona la bloquea) y restricción por sanción (si la zona no es esencial)."""
    if zona.datos.bloquear_si_en_mora and await unidad_en_mora(
        uow, zona.conjunto_id, unidad_id, hoy
    ):
        raise Conflicto("UNIDAD_EN_MORA", MENSAJE_MORA)
    if not zona.datos.esencial:
        await _exigir_sin_restriccion(uow, zona.conjunto_id, unidad_id, fecha)


async def zonas_disponibles(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto
) -> Sequence[ZonaComun]:
    """Zonas activas; la administración y el consejo ven también las inactivas."""
    solo_activas = not contexto.tiene_rol(Rol.ADMIN, Rol.CONSEJO)
    return await uow.zonas.listar(contexto.conjunto_id, solo_activas)


async def reservar(
    uow: UnidadDeTrabajo,
    notificaciones: ServicioNotificaciones,
    contexto: ContextoConjunto,
    nueva: NuevaReserva,
    acepto_reglamento: bool,
    ahora: datetime,
) -> Reserva:
    """``ahora`` va en la zona horaria del conjunto (las franjas son horas locales)."""
    # Nadie reserva para después de su último día en la unidad (el arriendo que termina).
    exigir_dentro_de_residencia(contexto, nueva.unidad_id, nueva.fecha)
    if not any(puede_reservar(m) for m in contexto.residencias(nueva.unidad_id)):
        raise AccesoDenegado(
            "SOLO_QUIEN_RESIDE",
            "Solo quienes residen en la unidad pueden reservar zonas comunes",
        )
    if not acepto_reglamento:
        raise DatosInvalidos(
            "REGLAMENTO_REQUERIDO", "Debes aceptar el reglamento de uso de la zona"
        )
    conjunto_id = contexto.conjunto_id
    zona = await uow.zonas.por_id(conjunto_id, nueva.zona_id, bloquear=True)
    if zona is None or not zona.datos.activa:
        raise NoEncontrado("ZONA_NO_ENCONTRADA", "La zona común no existe o no está disponible")
    nueva = NuevaReserva(
        conjunto_id=conjunto_id,
        zona_id=zona.id,
        unidad_id=nueva.unidad_id,
        solicitante_id=contexto.usuario.id,
        fecha=nueva.fecha,
        hora_inicio=nueva.hora_inicio,
        hora_fin=nueva.hora_fin,
        asistentes=nueva.asistentes,
        observaciones=_texto(nueva.observaciones),
        valor=zona.datos.valor_alquiler,
        estado=zona.estado_inicial,
    )
    _validar_franja(zona, nueva, ahora)
    await _exigir_uso_permitido(uow, zona, nueva.unidad_id, nueva.fecha, ahora.date())
    # La zona está bloqueada: dos reservas simultáneas de la unidad no superan el tope.
    configuracion = await uow.zonas.configuracion(conjunto_id)
    activas = await uow.reservas.activas_de_unidad(
        conjunto_id, zona.id, nueva.unidad_id, ahora.date()
    )
    if activas >= configuracion.max_reservas_activas:
        raise Conflicto(
            "TOPE_RESERVAS",
            f"Tu unidad ya tiene {activas} reserva(s) activa(s) de {zona.nombre}; el máximo es "
            f"{configuracion.max_reservas_activas}",
        )
    if await uow.reservas.cruces(nueva):
        raise Conflicto("FRANJA_OCUPADA", f"{zona.nombre} ya está reservada en parte de esa franja")
    reserva = await uow.reservas.crear(nueva)
    await uow.auditoria.registrar(
        EventoAuditoria(
            accion="RESERVA_CREADA",
            entidad="reserva_zona",
            entidad_id=str(reserva.id),
            usuario_id=contexto.usuario.id,
            conjunto_id=conjunto_id,
            datos={"zona": zona.nombre, "fecha": nueva.fecha.isoformat(), "estado": nueva.estado},
        )
    )
    if reserva.estado == EstadoReserva.PENDIENTE_PAGO:
        await _avisar_admin(
            uow,
            notificaciones,
            conjunto_id,
            AvisoInmediato(
                tipo="RESERVA_POR_APROBAR",
                titulo=f"Reserva por aprobar: {zona.nombre}",
                cuerpo=f"{reserva.unidad_etiqueta} el {reserva.fecha:%d/%m/%Y} de "
                f"{reserva.hora_inicio:%H:%M} a {reserva.hora_fin:%H:%M}.",
                ruta="/zonas-comunes",
                etiqueta=f"reserva-{reserva.id}",
            ),
        )
    return reserva


def _rango(desde: date, hasta: date) -> None:
    if hasta < desde:
        raise DatosInvalidos("RANGO_INVALIDO", "La fecha final debe ser posterior a la inicial")
    if (hasta - desde).days > _MAX_RANGO_DIAS:
        raise DatosInvalidos("RANGO_MUY_AMPLIO", f"Consulta máximo {_MAX_RANGO_DIAS} días a la vez")


async def ocupacion(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, zona_id: UUID, desde: date, hasta: date
) -> Sequence[Reserva]:
    """Franjas ocupadas de una zona para el calendario (cualquier miembro del conjunto).
    El router solo expone las horas y si la reserva es de las unidades de quien consulta."""
    _rango(desde, hasta)
    if await uow.zonas.por_id(contexto.conjunto_id, zona_id) is None:
        raise NoEncontrado("ZONA_NO_ENCONTRADA", "La zona común no existe")
    return await uow.reservas.listar(
        contexto.conjunto_id, desde, hasta, zona_id=zona_id, estados=ESTADOS_ACTIVOS
    )


async def listar(
    uow: UnidadDeTrabajo,
    contexto: ContextoConjunto,
    desde: date,
    hasta: date,
    zona_id: UUID | None,
    estado: EstadoReserva | None,
) -> Sequence[Reserva]:
    _rango(desde, hasta)
    estados = frozenset({estado}) if estado else None
    if contexto.tiene_rol(Rol.ADMIN, Rol.CONSEJO):
        historial = None
    elif contexto.unidad_ids:
        historial = contexto.historial_por_unidad
    else:
        raise AccesoDenegado("ROL_INSUFICIENTE", "No tienes permiso para esta acción")
    return await uow.reservas.listar(
        contexto.conjunto_id, desde, hasta, zona_id=zona_id, estados=estados, historial=historial
    )


_DIAS_ALQUILERES = 366


async def alquileres_de_mis_unidades(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, hoy: date
) -> list[Reserva]:
    """Reservas con alquiler de las unidades del usuario (para «Mis pagos»): las del último año
    y las próximas, con el historial que el usuario puede ver de cada unidad."""
    if not contexto.unidad_ids:
        return []
    reservas = await uow.reservas.listar(
        contexto.conjunto_id,
        hoy - timedelta(days=_DIAS_ALQUILERES),
        hoy + timedelta(days=_DIAS_ALQUILERES),
        historial=contexto.historial_por_unidad,
    )
    return sorted(
        (r for r in reservas if r.valor > 0), key=lambda r: (r.fecha, r.hora_inicio), reverse=True
    )


async def del_dia(uow: UnidadDeTrabajo, contexto: ContextoConjunto, hoy: date) -> Sequence[Reserva]:
    """Portería ve las reservas confirmadas de hoy para permitir el uso de la zona."""
    if not contexto.tiene_rol(Rol.GUARD, Rol.ADMIN):
        raise AccesoDenegado("ROL_INSUFICIENTE", "No tienes permiso para esta acción")
    return await uow.reservas.listar(
        contexto.conjunto_id, hoy, hoy, estados=frozenset({EstadoReserva.CONFIRMADA})
    )


async def _reserva(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, reserva_id: UUID, *, bloquear: bool = True
) -> Reserva:
    reserva = await uow.reservas.por_id(contexto.conjunto_id, reserva_id, bloquear=bloquear)
    visible = reserva is not None and (
        contexto.tiene_rol(Rol.ADMIN, Rol.CONSEJO)
        or (
            reserva.unidad_id in contexto.unidad_ids
            and contexto.ve_historial(reserva.unidad_id, reserva.creada_en)
        )
    )
    if reserva is None or not visible:
        raise NoEncontrado("RESERVA_NO_ENCONTRADA", "La reserva no existe")
    return reserva


async def obtener(uow: UnidadDeTrabajo, contexto: ContextoConjunto, reserva_id: UUID) -> Reserva:
    return await _reserva(uow, contexto, reserva_id)


async def resolver(
    uow: UnidadDeTrabajo,
    notificaciones: ServicioNotificaciones,
    contexto: ContextoConjunto,
    reserva_id: UUID,
    aprobar: bool,
    motivo: str | None,
    ahora: datetime,
) -> Reserva:
    """La administración decide en dos momentos, o rechaza con motivo en cualquiera:

    - Por aprobar (``PENDIENTE_PAGO``): aprueba el uso. Con alquiler queda APROBADA y se habilita
      el pago; sin alquiler queda confirmada.
    - Aprobada: confirma solo cuando verificó el comprobante que reportó quien reservó (el dinero
      entró a las cuentas del conjunto). No hay confirmación sin pago: no se recibe efectivo.

    ``ahora`` va en la zona horaria del conjunto. Una franja que ya empezó no se aprueba ni se
    confirma, y se vuelven a validar la mora y la restricción por sanción (pudieron cambiar).
    """
    if not contexto.tiene_rol(Rol.ADMIN):
        raise AccesoDenegado("ROL_INSUFICIENTE", "Acción reservada a la administración")
    reserva = await _reserva(uow, contexto, reserva_id)
    if reserva.estado not in {EstadoReserva.PENDIENTE_PAGO, EstadoReserva.APROBADA}:
        raise Conflicto("RESERVA_YA_RESUELTA", "La reserva ya fue resuelta")
    detalle = _texto(motivo)
    if not aprobar and detalle is None:
        raise DatosInvalidos("MOTIVO_REQUERIDO", "Indica el motivo del rechazo")
    confirma_pago = aprobar and reserva.estado == EstadoReserva.APROBADA
    if confirma_pago and reserva.pago_reportado_en is None:
        raise Conflicto(
            "PAGO_SIN_VERIFICAR",
            "La reserva se confirma cuando quien reservó envíe el comprobante y verifiques el pago",
        )
    if aprobar:
        inicio = datetime.combine(reserva.fecha, reserva.hora_inicio, tzinfo=ahora.tzinfo)
        if inicio <= ahora:
            raise Conflicto("FRANJA_PASADA", "La franja de la reserva ya empezó o pasó")
        zona = await uow.zonas.por_id(contexto.conjunto_id, reserva.zona_id)
        if zona is None:
            raise NoEncontrado("ZONA_NO_ENCONTRADA", "La zona común no existe")
        await _exigir_uso_permitido(uow, zona, reserva.unidad_id, reserva.fecha, ahora.date())
    if not aprobar:
        estado = EstadoReserva.RECHAZADA
    elif reserva.estado == EstadoReserva.PENDIENTE_PAGO and reserva.valor > 0:
        estado = EstadoReserva.APROBADA
    else:
        estado = EstadoReserva.CONFIRMADA
    pagada_en = ahora if confirma_pago else None
    await uow.reservas.resolver(
        contexto.conjunto_id,
        reserva.id,
        estado,
        contexto.usuario.id,
        detalle,
        ahora,
        pagada_en,
        aprobada_en=ahora if estado == EstadoReserva.APROBADA else None,
    )
    calculo = None
    if estado == EstadoReserva.RECHAZADA and _tiene_pago(reserva):
        # Rechazada con el pago ya reportado: el dinero entró (o pudo entrar) a las cuentas del
        # conjunto y debe quedar la devolución. Si la transferencia no llegó, la administración
        # usa antes «Devolver pago».
        calculo = await _registrar_devolucion(
            uow, reserva, detalle or "Reserva rechazada", contexto.usuario.id, True, ahora
        )
        await _avisar_devolucion_pendiente(uow, notificaciones, reserva, calculo, "Se rechazó")
    datos: dict[str, object] = {"motivo": detalle} if detalle else {}
    if pagada_en is not None:
        datos["valorRecaudado"] = reserva.valor
        datos["comprobante"] = str(reserva.pago_comprobante_id)
    accion = {
        EstadoReserva.APROBADA: "RESERVA_APROBADA",
        EstadoReserva.CONFIRMADA: "RESERVA_CONFIRMADA",
        EstadoReserva.RECHAZADA: "RESERVA_RECHAZADA",
    }[estado]
    await uow.auditoria.registrar(
        EventoAuditoria(
            accion=accion,
            entidad="reserva_zona",
            entidad_id=str(reserva.id),
            usuario_id=contexto.usuario.id,
            conjunto_id=contexto.conjunto_id,
            datos=datos,
        )
    )
    franja = (
        f"{reserva.zona_nombre} el {reserva.fecha:%d/%m/%Y} de {reserva.hora_inicio:%H:%M} a "
        f"{reserva.hora_fin:%H:%M}"
    )
    titulo, cuerpo = {
        EstadoReserva.APROBADA: (
            "Reserva aprobada: ya puedes pagar",
            f"{franja}. Paga {_pesos(reserva.valor)} y envía el comprobante para confirmarla.",
        ),
        EstadoReserva.CONFIRMADA: ("Reserva confirmada", franja),
        EstadoReserva.RECHAZADA: (
            "Reserva rechazada",
            f"{franja}. Motivo: {detalle}"
            + (f". {_texto_devolucion(calculo)}" if calculo is not None else ""),
        ),
    }[estado]
    await _avisar_solicitante(
        uow,
        notificaciones,
        reserva,
        AvisoInmediato(
            tipo="RESERVA_RESUELTA",
            titulo=titulo,
            cuerpo=cuerpo,
            ruta="/zonas-comunes",
            etiqueta=f"reserva-{reserva.id}",
        ),
    )
    return await _reserva(uow, contexto, reserva.id)


async def reportar_pago(
    uow: UnidadDeTrabajo,
    almacen: AlmacenArchivos,
    notificaciones: ServicioNotificaciones,
    contexto: ContextoConjunto,
    reserva_id: UUID,
    referencia: str | None,
    comprobante: tuple[str, bytes],
    max_bytes: int,
    ahora: datetime,
) -> Reserva:
    """Quien reservó reporta que pagó el alquiler (transferencia a la llave Bre-B del conjunto
    u otro medio) con el comprobante. La reserva sigue pendiente hasta que la administración lo
    verifica y la confirma; mientras tanto no vence por la espera, solo si la franja empieza.
    ``ahora`` va en la zona horaria del conjunto."""
    reserva = await _reserva(uow, contexto, reserva_id)
    if reserva.unidad_id not in contexto.unidad_ids:
        raise AccesoDenegado("NO_ES_TU_RESERVA", "Solo la unidad que reservó reporta el pago")
    if reserva.estado == EstadoReserva.PENDIENTE_PAGO:
        raise Conflicto(
            "RESERVA_SIN_APROBAR", "Podrás pagar cuando la administración apruebe la reserva"
        )
    if reserva.estado != EstadoReserva.APROBADA or reserva.valor <= 0:
        raise Conflicto("SIN_PAGO_PENDIENTE", "Esta reserva no tiene un pago pendiente")
    inicio = datetime.combine(reserva.fecha, reserva.hora_inicio, tzinfo=ahora.tzinfo)
    if inicio <= ahora:
        raise Conflicto("FRANJA_PASADA", "La franja de la reserva ya empezó o pasó")
    limpia = (
        validar_referencia_transferencia(referencia) if referencia and referencia.strip() else None
    )
    nombre, contenido = comprobante
    archivo = await guardar_archivo(
        uow,
        almacen,
        contexto.conjunto_id,
        contexto.usuario.id,
        "comprobantes",
        nombre,
        contenido,
        PDF_O_IMAGEN,
        max_bytes,
        # Comprobante de pago (soporte contable): se guarda tal como se recibió.
        conservar_original=True,
    )
    await uow.reservas.reportar_pago(contexto.conjunto_id, reserva.id, limpia, archivo.id, ahora)
    await uow.auditoria.registrar(
        EventoAuditoria(
            accion="RESERVA_PAGO_REPORTADO",
            entidad="reserva_zona",
            entidad_id=str(reserva.id),
            usuario_id=contexto.usuario.id,
            conjunto_id=contexto.conjunto_id,
            datos={"valor": reserva.valor, "referencia": limpia, "comprobante": str(archivo.id)},
        )
    )
    await _avisar_admin(
        uow,
        notificaciones,
        contexto.conjunto_id,
        AvisoInmediato(
            tipo="RESERVA_PAGO_REPORTADO",
            titulo=f"Pago de reserva por verificar: {reserva.zona_nombre}",
            cuerpo=f"{reserva.unidad_etiqueta} reportó el pago de {_pesos(reserva.valor)} por la "
            f"reserva del {reserva.fecha:%d/%m/%Y} de {reserva.hora_inicio:%H:%M} a "
            f"{reserva.hora_fin:%H:%M}.",
            ruta="/zonas-comunes",
            etiqueta=f"reserva-{reserva.id}",
        ),
    )
    return await _reserva(uow, contexto, reserva.id)


async def devolver_pago(
    uow: UnidadDeTrabajo,
    notificaciones: ServicioNotificaciones,
    contexto: ContextoConjunto,
    reserva_id: UUID,
    motivo: str,
) -> Reserva:
    """La administración no pudo verificar el comprobante (no llegó la transferencia, el
    valor no coincide): la reserva sigue pendiente y quien reservó puede reportarlo de nuevo."""
    if not contexto.tiene_rol(Rol.ADMIN):
        raise AccesoDenegado("ROL_INSUFICIENTE", "Acción reservada a la administración")
    reserva = await _reserva(uow, contexto, reserva_id)
    if reserva.estado != EstadoReserva.APROBADA or reserva.pago_reportado_en is None:
        raise Conflicto("SIN_PAGO_REPORTADO", "La reserva no tiene un pago por verificar")
    detalle = _texto(motivo)
    if detalle is None:
        raise DatosInvalidos("MOTIVO_REQUERIDO", "Indica por qué no se pudo verificar el pago")
    await uow.reservas.devolver_pago(contexto.conjunto_id, reserva.id, detalle)
    await uow.auditoria.registrar(
        EventoAuditoria(
            accion="RESERVA_PAGO_DEVUELTO",
            entidad="reserva_zona",
            entidad_id=str(reserva.id),
            usuario_id=contexto.usuario.id,
            conjunto_id=contexto.conjunto_id,
            datos={"motivo": detalle, "comprobante": str(reserva.pago_comprobante_id)},
        )
    )
    await _avisar_solicitante(
        uow,
        notificaciones,
        reserva,
        AvisoInmediato(
            tipo="RESERVA_PAGO_DEVUELTO",
            titulo=f"Revisa el pago de tu reserva: {reserva.zona_nombre}",
            cuerpo=f"La administración no pudo verificar el pago de la reserva del "
            f"{reserva.fecha:%d/%m/%Y}. Motivo: {detalle}",
            ruta="/zonas-comunes",
            etiqueta=f"reserva-{reserva.id}",
        ),
    )
    return await _reserva(uow, contexto, reserva.id)


async def comprobante_pago(
    uow: UnidadDeTrabajo, almacen: AlmacenArchivos, contexto: ContextoConjunto, reserva_id: UUID
) -> str:
    reserva = await _reserva(uow, contexto, reserva_id, bloquear=False)
    if reserva.pago_comprobante_id is None:
        raise NoEncontrado("ARCHIVO_NO_ENCONTRADO", "La reserva no tiene comprobante de pago")
    return await url_de(
        almacen, await uow.archivos.por_id(contexto.conjunto_id, reserva.pago_comprobante_id)
    )


def _detalle_calculo(
    calculo: CalculoDevolucion,
    tramos: Sequence[TramoDevolucion],
    inicio: datetime,
    ahora: datetime,
    por_administracion: bool,
) -> dict[str, object]:
    """Lo que se guarda del cálculo para explicarlo después (la política puede cambiar)."""
    return {
        "inicioReserva": inicio.isoformat(),
        "canceladaEn": ahora.isoformat(),
        "horasAnticipacion": str(calculo.horas_anticipacion),
        "tramo": {
            "horasMinimas": calculo.tramo.horas_minimas,
            "porcentaje": calculo.tramo.porcentaje,
        },
        "politica": [{"horasMinimas": t.horas_minimas, "porcentaje": t.porcentaje} for t in tramos],
        "canceladaPor": "ADMINISTRACION" if por_administracion else "RESIDENTE",
    }


def _texto_devolucion(calculo: CalculoDevolucion) -> str:
    if calculo.valor == 0:
        return (
            f"Según la política de devolución del conjunto ({calculo.tramo.porcentaje} % al "
            f"cancelar con {calculo.horas_anticipacion} horas de anticipación), no hay "
            "devolución del alquiler."
        )
    return (
        f"Se te devolverán {_pesos(calculo.valor)} ({calculo.tramo.porcentaje} % de "
        f"{_pesos(calculo.valor_pagado)}); la administración te avisará cuando la pague."
    )


def _tiene_pago(reserva: Reserva) -> bool:
    """Hay dinero de quien reservó en el conjunto: el pago se confirmó o se reportó con su
    comprobante y la administración no lo ha devuelto por no poder verificarlo."""
    return reserva.pagada or reserva.pago_reportado_en is not None


def _devolucion_completa(valor: int, inicio: datetime, ahora: datetime) -> CalculoDevolucion:
    """Todo lo pagado, aunque la franja ya haya empezado (una reserva que vence porque nadie
    confirmó el pago reportado)."""
    horas = (Decimal(int((inicio - ahora).total_seconds())) / 3600).quantize(
        Decimal("0.01"), ROUND_DOWN
    )
    return CalculoDevolucion(valor, max(horas, Decimal(0)), _DEVOLUCION_COMPLETA[0], valor)


async def _registrar_devolucion(
    uow: UnidadDeTrabajo,
    reserva: Reserva,
    motivo: str,
    usuario_id: UUID | None,
    por_administracion: bool,
    ahora: datetime,
) -> CalculoDevolucion:
    """Calcula y registra la devolución del alquiler. La política del conjunto solo aplica si
    cancela quien reservó una reserva confirmada; si la cancela, rechaza o vence la
    administración (o la tarea), o el pago reportado nunca se confirmó, se devuelve todo."""
    inicio = datetime.combine(reserva.fecha, reserva.hora_inicio, tzinfo=ahora.tzinfo)
    completa = por_administracion or not reserva.pagada
    if completa:
        tramos: Sequence[TramoDevolucion] = _DEVOLUCION_COMPLETA
        calculo = _devolucion_completa(reserva.valor, inicio, ahora)
    else:
        tramos = (await uow.zonas.configuracion(reserva.conjunto_id)).tramos_devolucion
        calculo = calcular_devolucion(reserva.valor, tramos, inicio, ahora)
    await uow.reservas.registrar_devolucion(
        NuevaDevolucion(
            conjunto_id=reserva.conjunto_id,
            reserva_id=reserva.id,
            calculo=calculo,
            motivo=motivo,
            detalle=_detalle_calculo(calculo, tramos, inicio, ahora, por_administracion),
            creada_por_id=usuario_id,
            creada_en=ahora,
        )
    )
    await uow.auditoria.registrar(
        EventoAuditoria(
            accion="RESERVA_DEVOLUCION_CALCULADA",
            entidad="reserva_zona",
            entidad_id=str(reserva.id),
            usuario_id=usuario_id,
            conjunto_id=reserva.conjunto_id,
            datos={
                "valorPagado": calculo.valor_pagado,
                "porcentaje": calculo.tramo.porcentaje,
                "horasAnticipacion": str(calculo.horas_anticipacion),
                "valor": calculo.valor,
                "estado": calculo.estado,
                "motivo": motivo,
                "pagoConfirmado": reserva.pagada,
            },
        )
    )
    return calculo


async def _avisar_devolucion_pendiente(
    uow: UnidadDeTrabajo,
    notificaciones: Notificador,
    reserva: Reserva,
    calculo: CalculoDevolucion,
    que_paso: str,
) -> None:
    if calculo.valor <= 0:
        return
    await _avisar_admin(
        uow,
        notificaciones,
        reserva.conjunto_id,
        AvisoInmediato(
            tipo="RESERVA_REEMBOLSO",
            titulo=f"Devolución pendiente: {reserva.zona_nombre}",
            cuerpo=f"{que_paso} la reserva de {reserva.unidad_etiqueta} del "
            f"{reserva.fecha:%d/%m/%Y}; devuelve {_pesos(calculo.valor)} y márcala pagada.",
            ruta="/zonas-comunes",
            etiqueta=f"reserva-{reserva.id}",
        ),
    )


async def cancelar(
    uow: UnidadDeTrabajo,
    notificaciones: ServicioNotificaciones,
    contexto: ContextoConjunto,
    reserva_id: UUID,
    motivo: str | None,
    ahora: datetime,
) -> Reserva:
    """Quien reside en la unidad cancela antes de la hora de inicio; la administración
    puede cancelar con motivo (por ejemplo, un cierre de la zona por mantenimiento).

    ``ahora`` va en la zona horaria del conjunto. Si el alquiler ya se había recaudado, se
    calcula la devolución con la política del conjunto (o completa, si cancela la
    administración), se avisa a quien reservó con el valor y, si hay algo que devolver, a la
    administración para que la pague. Si el pago estaba reportado pero aún sin confirmar, se
    devuelve todo: la reserva nunca quedó en firme."""
    reserva = await _reserva(uow, contexto, reserva_id)
    es_admin = contexto.tiene_rol(Rol.ADMIN)
    if not es_admin and not any(puede_reservar(m) for m in contexto.residencias(reserva.unidad_id)):
        raise AccesoDenegado("ROL_INSUFICIENTE", "No puedes cancelar esta reserva")
    if reserva.estado not in ESTADOS_ACTIVOS:
        raise Conflicto("RESERVA_NO_ACTIVA", "La reserva ya no está activa")
    inicio = datetime.combine(reserva.fecha, reserva.hora_inicio, tzinfo=ahora.tzinfo)
    if inicio <= ahora:
        raise Conflicto("RESERVA_INICIADA", "La reserva ya empezó o terminó")
    detalle = _texto(motivo)
    if es_admin and detalle is None:
        raise DatosInvalidos("MOTIVO_REQUERIDO", "Indica el motivo de la cancelación")
    detalle = detalle or "Cancelada por quien reservó"
    await uow.reservas.resolver(
        contexto.conjunto_id,
        reserva.id,
        EstadoReserva.CANCELADA,
        contexto.usuario.id,
        detalle,
        ahora,
    )
    await uow.auditoria.registrar(
        EventoAuditoria(
            accion="RESERVA_CANCELADA",
            entidad="reserva_zona",
            entidad_id=str(reserva.id),
            usuario_id=contexto.usuario.id,
            conjunto_id=contexto.conjunto_id,
            datos={"motivo": detalle},
        )
    )
    calculo = (
        await _registrar_devolucion(uow, reserva, detalle, contexto.usuario.id, es_admin, ahora)
        if _tiene_pago(reserva)
        else None
    )
    if calculo is not None:
        await _avisar_devolucion_pendiente(uow, notificaciones, reserva, calculo, "Se canceló")
    # Si el alquiler ya se facturó electrónicamente y se devuelve todo, la factura se anula
    # (README, 6.22). Si el conjunto retiene una parte, esa parte sigue siendo ingreso y la
    # factura no se anula.
    if calculo is None or calculo.valor == reserva.valor:
        await anular_por_origen(
            uow,
            contexto.conjunto_id,
            OrigenFactura.RESERVA_ZONA,
            reserva.id,
            f"Reserva cancelada: {detalle}",
            ahora,
        )
    otro_cancelo = es_admin and reserva.solicitante_id != contexto.usuario.id
    if otro_cancelo or calculo is not None:
        cuerpo = f"La reserva del {reserva.fecha:%d/%m/%Y} fue cancelada."
        if otro_cancelo:
            cuerpo = f"{cuerpo} Motivo: {detalle}."
        if calculo is not None:
            cuerpo = f"{cuerpo} {_texto_devolucion(calculo)}"
        await _avisar_solicitante(
            uow,
            notificaciones,
            reserva,
            AvisoInmediato(
                tipo="RESERVA_CANCELADA",
                titulo=f"Reserva cancelada: {reserva.zona_nombre}",
                cuerpo=cuerpo,
                ruta="/zonas-comunes",
                etiqueta=f"reserva-{reserva.id}",
            ),
        )
    return await _reserva(uow, contexto, reserva.id)


async def politica_devolucion(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto
) -> Sequence[TramoDevolucion]:
    """Tramos vigentes: quien reserva los consulta antes de cancelar."""
    return (await uow.zonas.configuracion(contexto.conjunto_id)).tramos_devolucion


async def devoluciones(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, estado: EstadoDevolucion | None
) -> Sequence[Reserva]:
    """Reservas canceladas con devolución: la administración las paga y el consejo consulta."""
    if not contexto.tiene_rol(Rol.ADMIN, Rol.CONSEJO):
        raise AccesoDenegado("ROL_INSUFICIENTE", "No tienes permiso para esta acción")
    return await uow.reservas.con_devolucion(contexto.conjunto_id, estado)


async def marcar_devolucion_pagada(
    uow: UnidadDeTrabajo,
    almacen: AlmacenArchivos,
    notificaciones: ServicioNotificaciones,
    contexto: ContextoConjunto,
    reserva_id: UUID,
    pago: DatosPagoDevolucion,
    soporte: tuple[str, bytes] | None,
    max_bytes: int,
    ahora: datetime,
) -> Reserva:
    """La administración registra que devolvió el alquiler: medio, fecha (no futura ni
    anterior a la cancelación), referencia (salvo en efectivo, que no tiene) y, si lo hay, el
    soporte (un soporte contable: se guarda tal como se recibió). ``ahora`` va en la zona
    horaria del conjunto."""
    if not contexto.tiene_rol(Rol.ADMIN):
        raise AccesoDenegado("ROL_INSUFICIENTE", "Acción reservada a la administración")
    reserva = await _reserva(uow, contexto, reserva_id)
    devolucion = reserva.devolucion
    if devolucion is None or devolucion.estado != EstadoDevolucion.PENDIENTE:
        raise Conflicto("DEVOLUCION_NO_PENDIENTE", "La reserva no tiene una devolución pendiente")
    if pago.fecha_pago > ahora.date():
        raise DatosInvalidos("FECHA_FUTURA", "La fecha del pago no puede ser futura")
    if pago.fecha_pago < devolucion.creada_en.astimezone(ahora.tzinfo).date():
        raise DatosInvalidos(
            "FECHA_ANTERIOR_A_CANCELACION",
            "La fecha del pago no puede ser anterior a la cancelación de la reserva",
        )
    referencia = (pago.referencia or "").strip() or None
    if referencia is None and pago.medio != MedioPagoEgreso.EFECTIVO:
        raise DatosInvalidos(
            "REFERENCIA_REQUERIDA", "Indica la referencia del pago (salvo en efectivo)"
        )
    if referencia is not None and len(referencia) > _MAX_REFERENCIA:
        raise DatosInvalidos(
            "REFERENCIA_INVALIDA", f"La referencia admite máximo {_MAX_REFERENCIA} caracteres"
        )
    soporte_id = None
    if soporte is not None:
        nombre, contenido = soporte
        archivo = await guardar_archivo(
            uow,
            almacen,
            contexto.conjunto_id,
            contexto.usuario.id,
            "devoluciones",
            nombre,
            contenido,
            PDF_O_IMAGEN,
            max_bytes,
            # Soporte contable de la devolución: se guarda tal como se recibió.
            conservar_original=True,
        )
        soporte_id = archivo.id
    await uow.reservas.pagar_devolucion(
        contexto.conjunto_id,
        reserva.id,
        PagoDevolucion(
            medio=pago.medio,
            fecha_pago=pago.fecha_pago,
            referencia=referencia,
            soporte_archivo_id=soporte_id,
            pagada_por_id=contexto.usuario.id,
            pagada_en=ahora,
        ),
    )
    await uow.auditoria.registrar(
        EventoAuditoria(
            accion="RESERVA_DEVOLUCION_PAGADA",
            entidad="reserva_zona",
            entidad_id=str(reserva.id),
            usuario_id=contexto.usuario.id,
            conjunto_id=contexto.conjunto_id,
            datos={
                "antes": {"estado": devolucion.estado},
                "despues": {
                    "estado": EstadoDevolucion.PAGADA,
                    "valor": devolucion.valor,
                    "medio": pago.medio,
                    "fechaPago": pago.fecha_pago.isoformat(),
                    "referencia": referencia,
                    "soporte": str(soporte_id) if soporte_id else None,
                },
            },
        )
    )
    await _avisar_solicitante(
        uow,
        notificaciones,
        reserva,
        AvisoInmediato(
            tipo="RESERVA_DEVOLUCION_PAGADA",
            titulo=f"Devolución pagada: {reserva.zona_nombre}",
            cuerpo=f"La administración te devolvió {_pesos(devolucion.valor)} de la reserva del "
            f"{reserva.fecha:%d/%m/%Y} el {pago.fecha_pago:%d/%m/%Y}"
            + (f" (referencia {referencia})." if referencia else " en efectivo."),
            ruta="/zonas-comunes",
            etiqueta=f"reserva-{reserva.id}",
        ),
    )
    return await _reserva(uow, contexto, reserva.id)


async def soporte_devolucion(
    uow: UnidadDeTrabajo, almacen: AlmacenArchivos, contexto: ContextoConjunto, reserva_id: UUID
) -> str:
    reserva = await _reserva(uow, contexto, reserva_id, bloquear=False)
    devolucion = reserva.devolucion
    if devolucion is None or devolucion.soporte_archivo_id is None:
        raise NoEncontrado("ARCHIVO_NO_ENCONTRADO", "La devolución no tiene soporte")
    return await url_de(
        almacen, await uow.archivos.por_id(contexto.conjunto_id, devolucion.soporte_archivo_id)
    )


async def _vencer(
    uow: UnidadDeTrabajo, notificaciones: Notificador, reserva: Reserva, ahora_local: datetime
) -> None:
    inicio = datetime.combine(reserva.fecha, reserva.hora_inicio, tzinfo=ahora_local.tzinfo)
    motivo = (
        "Venció: la franja empezó sin que la administración confirmara la reserva"
        if inicio <= ahora_local
        else "Venció el plazo para confirmar el pago o la aprobación"
    )
    await uow.reservas.resolver(
        reserva.conjunto_id, reserva.id, EstadoReserva.CANCELADA, None, motivo, ahora_local
    )
    await uow.auditoria.registrar(
        EventoAuditoria(
            accion="RESERVA_VENCIDA",
            entidad="reserva_zona",
            entidad_id=str(reserva.id),
            usuario_id=None,
            conjunto_id=reserva.conjunto_id,
            datos={"motivo": motivo},
        )
    )
    devolucion = ""
    if _tiene_pago(reserva):
        # Venció con el pago reportado sin confirmar: no es imputable a quien pagó.
        calculo = await _registrar_devolucion(uow, reserva, motivo, None, True, ahora_local)
        await _avisar_devolucion_pendiente(uow, notificaciones, reserva, calculo, "Venció")
        devolucion = f" {_texto_devolucion(calculo)}"
    await _avisar_solicitante(
        uow,
        notificaciones,
        reserva,
        AvisoInmediato(
            tipo="RESERVA_VENCIDA",
            titulo=f"Reserva vencida: {reserva.zona_nombre}",
            cuerpo=f"La reserva del {reserva.fecha:%d/%m/%Y} de {reserva.hora_inicio:%H:%M} a "
            f"{reserva.hora_fin:%H:%M} se liberó. {motivo}.{devolucion}",
            ruta="/zonas-comunes",
            etiqueta=f"reserva-{reserva.id}",
        ),
    )


async def vencer_pendientes(
    uow: UnidadDeTrabajo, notificaciones: Notificador, ahora_local: datetime
) -> int:
    """Tarea periódica: libera las reservas pendientes que superaron las horas de espera del
    conjunto o cuya franja ya empezó. Cada una va en su punto de guardado y sus avisos salen
    solo si se guardó. Devuelve cuántas venció."""
    vencidas = 0
    for reserva in await uow.reservas.pendientes_vencidas(ahora_local):
        avisos = AvisosDiferidos()
        try:
            async with uow.punto_de_guardado():
                await _vencer(uow, avisos, reserva, ahora_local)
        except Exception:
            _log.exception("No se pudo vencer la reserva %s", reserva.id)
            continue
        vencidas += 1
        await avisos.entregar(uow, notificaciones)
    return vencidas
