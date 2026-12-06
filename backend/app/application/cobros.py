"""Cobro de parqueadero a visitantes, pagos (efectivo, Wompi, llave Bre-B), cargos a la
unidad, exoneraciones, turnos de caja y reporte de recaudo (README, sección 6.11)."""

import csv
import io
import uuid
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import UUID
from zoneinfo import ZoneInfo

from app.application.notificaciones import ServicioNotificaciones
from app.application.parqueaderos import (
    EVENTO_CELDAS,
    ROLES_CONTROL,
    celda_liberada,
    configuracion_habilitada,
    exigir_roles,
    publicar,
)
from app.application.visitas import residentes_que_habitan, restar_meses
from app.core.errores import AccesoDenegado, Conflicto, DatosInvalidos, NoEncontrado
from app.core.hojas import texto_celda
from app.domain.entidades import ContextoConjunto, EventoAuditoria
from app.domain.enums import (
    PAGOS_EFECTIVOS,
    EstadoCobro,
    EstadoPago,
    MetodoCobroParqueadero,
    MetodoPago,
    Rol,
    TipoOcupacion,
)
from app.domain.parqueaderos import (
    Cobro,
    ConfiguracionParqueaderos,
    ConfiguracionRecaudo,
    NuevoCobro,
    NuevoPago,
    Ocupacion,
    Pago,
    SecretosWompi,
    TurnoCaja,
    liquidar,
)
from app.domain.puertos import (
    AlmacenSecretos,
    AvisoInmediato,
    CuentaWompi,
    EstadoTransaccion,
    LineaRecaudo,
    PasarelaWompi,
    Reloj,
    TransaccionWompi,
    UnidadDeTrabajo,
)

EVENTO_COBRO = "COBRO_PARQUEADERO"
_CENTAVOS = 100
_CELULAR = 10
_ESTADO_POR_TRANSACCION = {
    EstadoTransaccion.APPROVED: EstadoPago.APROBADO,
    EstadoTransaccion.DECLINED: EstadoPago.RECHAZADO,
    EstadoTransaccion.ERROR: EstadoPago.RECHAZADO,
    EstadoTransaccion.VOIDED: EstadoPago.ANULADO,
}


@dataclass(frozen=True, slots=True)
class Pasarela:
    """Lo necesario para cobrar con Wompi."""

    wompi: PasarelaWompi
    secretos: AlmacenSecretos
    minutos_enlace: int


def metodos_disponibles(
    parqueaderos: ConfiguracionParqueaderos, recaudo: ConfiguracionRecaudo
) -> list[MetodoCobroParqueadero]:
    """Métodos que el conjunto permite y que además tienen su canal habilitado."""
    habilitado = {
        MetodoCobroParqueadero.EFECTIVO: True,
        MetodoCobroParqueadero.CARGO_A_UNIDAD: True,
        MetodoCobroParqueadero.WOMPI: recaudo.wompi_activo,
        MetodoCobroParqueadero.LLAVE_BRE_B: recaudo.breb_activo,
    }
    return [m for m in parqueaderos.metodos_permitidos if habilitado[m]]


async def _exigir_metodo(
    uow: UnidadDeTrabajo, conjunto_id: UUID, metodo: MetodoCobroParqueadero
) -> ConfiguracionRecaudo:
    configuracion = await uow.configuracion_parqueaderos.obtener(conjunto_id)
    recaudo = await uow.configuracion_recaudo.obtener(conjunto_id)
    if metodo not in metodos_disponibles(configuracion, recaudo):
        raise Conflicto("METODO_NO_HABILITADO", "El conjunto no tiene habilitado este método")
    return recaudo


async def cuenta_wompi(
    uow: UnidadDeTrabajo, secretos: AlmacenSecretos, conjunto_id: UUID
) -> CuentaWompi:
    recaudo = await uow.configuracion_recaudo.obtener(conjunto_id)
    if (
        not recaudo.wompi_activo
        or recaudo.wompi_llave_publica is None
        or recaudo.wompi_secreto_ref is None
    ):
        raise Conflicto("WOMPI_NO_HABILITADO", "El conjunto no tiene Wompi habilitado")
    valores = await secretos.leer(recaudo.wompi_secreto_ref)
    return CuentaWompi(
        modo=recaudo.wompi_modo,
        llave_publica=recaudo.wompi_llave_publica,
        secretos=SecretosWompi(
            llave_privada=valores["llavePrivada"],
            secreto_eventos=valores["secretoEventos"],
            secreto_integridad=valores["secretoIntegridad"],
        ),
    )


def _referencia() -> str:
    return f"tucasa-{uuid.uuid4().hex}"


# -- salida y liquidación ------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class SalidaParqueadero:
    ocupacion: Ocupacion
    cobro: Cobro | None
    pagos: Sequence[Pago]
    metodos: list[MetodoCobroParqueadero]
    # La salida quedó registrada (el visitante puede irse).
    cerrada: bool


async def _ocupacion_visitante(
    uow: UnidadDeTrabajo, conjunto_id: UUID, ocupacion_id: UUID
) -> Ocupacion:
    ocupacion = await uow.ocupaciones.por_id(conjunto_id, ocupacion_id, bloquear=True)
    if ocupacion is None or ocupacion.tipo != TipoOcupacion.VISITANTE:
        raise NoEncontrado("OCUPACION_NO_ENCONTRADA", "La ocupación no existe")
    return ocupacion


async def _cerrar_salida(
    uow: UnidadDeTrabajo,
    notificaciones: ServicioNotificaciones,
    contexto: ContextoConjunto,
    ocupacion: Ocupacion,
    cuando: datetime,
) -> None:
    """Cierra la ocupación y el ingreso del visitante, y libera la celda."""
    conjunto_id = ocupacion.conjunto_id
    if not await uow.ocupaciones.cerrar(conjunto_id, ocupacion.id, cuando, contexto.usuario.id):
        return
    if ocupacion.registro_acceso_id is not None:
        await uow.accesos.registrar_salida(
            conjunto_id, ocupacion.registro_acceso_id, contexto.usuario.id, cuando
        )
    celda = await uow.parqueaderos.por_id(conjunto_id, ocupacion.parqueadero_id)
    if celda is not None:
        await celda_liberada(uow, notificaciones, contexto, celda, cuando)
    asignacion = await uow.parqueaderos.asignacion_vigente(conjunto_id, ocupacion.parqueadero_id)
    unidades = {ocupacion.unidad_id} | ({asignacion.unidad_id} if asignacion else set())
    await publicar(uow, conjunto_id, EVENTO_CELDAS, unidades)


async def _liquidar(
    uow: UnidadDeTrabajo,
    contexto: ContextoConjunto,
    ocupacion: Ocupacion,
    ahora: datetime,
    zona_horaria: ZoneInfo,
    *,
    en_salida: bool,
) -> Cobro | None:
    """Crea o actualiza el cobro con la hora actual. ``None`` si la visita no paga."""
    conjunto_id = ocupacion.conjunto_id
    configuracion = await uow.configuracion_parqueaderos.obtener(conjunto_id)
    existente = await uow.cobros.por_ocupacion(conjunto_id, ocupacion.id, bloquear=True)
    if existente is not None:
        pagos = await uow.cobros.pagos_de_cobro(conjunto_id, existente.id)
        sin_pagos = all(p.estado in {EstadoPago.RECHAZADO, EstadoPago.ANULADO} for p in pagos)
        if existente.estado == EstadoCobro.PENDIENTE and sin_pagos:
            tarifas = await uow.configuracion_parqueaderos.tarifas_vigentes(conjunto_id, ahora)
            tarifa = tarifas.get(ocupacion.tipo_vehiculo)
            if tarifa is not None and tarifa.datos.activa:
                liquidacion = liquidar(
                    ocupacion.inicio,
                    ahora,
                    tarifa.datos,
                    configuracion.modo_inicio_cobro,
                    configuracion.unidad_cobro,
                    configuracion.minutos_fraccion,
                )
                estado = EstadoCobro.PAGADO if liquidacion.valor == 0 else EstadoCobro.PENDIENTE
                await uow.cobros.reliquidar(
                    conjunto_id, existente.id, ahora, liquidacion, tarifa.id, estado, ahora
                )
        if en_salida and not existente.en_salida:
            await uow.cobros.marcar_en_salida(conjunto_id, existente.id, contexto.usuario.id)
        return await uow.cobros.por_id(conjunto_id, existente.id)
    if not configuracion.cobro_activo:
        return None
    tarifas = await uow.configuracion_parqueaderos.tarifas_vigentes(conjunto_id, ahora)
    tarifa = tarifas.get(ocupacion.tipo_vehiculo)
    if tarifa is None or not tarifa.datos.activa:
        return None
    if ocupacion.placa is None:
        raise Conflicto("OCUPACION_ANONIMIZADA", "La ocupación ya no tiene datos del vehículo")
    liquidacion = liquidar(
        ocupacion.inicio,
        ahora,
        tarifa.datos,
        configuracion.modo_inicio_cobro,
        configuracion.unidad_cobro,
        configuracion.minutos_fraccion,
    )
    # Con valor cero queda PAGADO, para dejar registro (README 6.11, cálculo, paso 2).
    estado = EstadoCobro.PAGADO if liquidacion.valor == 0 else EstadoCobro.PENDIENTE
    return await uow.cobros.crear(
        NuevoCobro(
            conjunto_id=conjunto_id,
            anio=ahora.astimezone(zona_horaria).year,
            ocupacion_id=ocupacion.id,
            unidad_visitada_id=ocupacion.unidad_id,
            placa=ocupacion.placa,
            tipo_vehiculo=ocupacion.tipo_vehiculo,
            entrada=ocupacion.inicio,
            salida=ahora,
            liquidacion=liquidacion,
            tarifa_id=tarifa.id,
            modo_inicio_cobro=configuracion.modo_inicio_cobro,
            unidad_cobro=configuracion.unidad_cobro,
            minutos_fraccion=configuracion.minutos_fraccion,
            liquidado_por_id=contexto.usuario.id,
            en_salida=en_salida,
            creado_en=ahora,
        ),
        estado,
    )


async def _salida(
    uow: UnidadDeTrabajo,
    ocupacion_id: UUID,
    conjunto_id: UUID,
    cerrada: bool,
) -> SalidaParqueadero:
    ocupacion = await uow.ocupaciones.por_id(conjunto_id, ocupacion_id)
    if ocupacion is None:
        raise NoEncontrado("OCUPACION_NO_ENCONTRADA", "La ocupación no existe")
    cobro = await uow.cobros.por_ocupacion(conjunto_id, ocupacion_id)
    configuracion = await uow.configuracion_parqueaderos.obtener(conjunto_id)
    recaudo = await uow.configuracion_recaudo.obtener(conjunto_id)
    return SalidaParqueadero(
        ocupacion=ocupacion,
        cobro=cobro,
        pagos=await uow.cobros.pagos_de_cobro(conjunto_id, cobro.id) if cobro else (),
        metodos=metodos_disponibles(configuracion, recaudo),
        cerrada=cerrada,
    )


async def registrar_salida(
    uow: UnidadDeTrabajo,
    reloj: Reloj,
    notificaciones: ServicioNotificaciones,
    contexto: ContextoConjunto,
    ocupacion_id: UUID,
    zona_horaria: ZoneInfo,
) -> SalidaParqueadero:
    """El visitante llega a la salida: se liquida y, si no debe nada, sale."""
    exigir_roles(contexto, Rol.GUARD)
    conjunto_id = contexto.conjunto_id
    await configuracion_habilitada(uow, conjunto_id)
    ocupacion = await _ocupacion_visitante(uow, conjunto_id, ocupacion_id)
    if ocupacion.fin is not None:
        return await _salida(uow, ocupacion.id, conjunto_id, cerrada=True)
    ahora = reloj.ahora()
    cobro = await _liquidar(uow, contexto, ocupacion, ahora, zona_horaria, en_salida=True)
    cerrada = cobro is None or cobro.estado != EstadoCobro.PENDIENTE
    if cerrada:
        await _cerrar_salida(uow, notificaciones, contexto, ocupacion, ahora)
    elif cobro is not None:
        await publicar(
            uow, conjunto_id, EVENTO_COBRO, {ocupacion.unidad_id}, {"cobroId": str(cobro.id)}
        )
    return await _salida(uow, ocupacion.id, conjunto_id, cerrada=cerrada)


async def salida(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, ocupacion_id: UUID
) -> SalidaParqueadero:
    exigir_roles(contexto, Rol.GUARD, Rol.ADMIN)
    ocupacion = await uow.ocupaciones.por_id(contexto.conjunto_id, ocupacion_id)
    if ocupacion is None or ocupacion.tipo != TipoOcupacion.VISITANTE:
        raise NoEncontrado("OCUPACION_NO_ENCONTRADA", "La ocupación no existe")
    return await _salida(uow, ocupacion.id, contexto.conjunto_id, cerrada=ocupacion.fin is not None)


async def _cobro_pendiente(uow: UnidadDeTrabajo, conjunto_id: UUID, cobro_id: UUID) -> Cobro:
    cobro = await uow.cobros.por_id(conjunto_id, cobro_id, bloquear=True)
    if cobro is None:
        raise NoEncontrado("COBRO_NO_ENCONTRADO", "El cobro no existe")
    if cobro.estado != EstadoCobro.PENDIENTE:
        raise Conflicto("COBRO_RESUELTO", "El cobro ya está saldado")
    return cobro


async def _saldar(
    uow: UnidadDeTrabajo,
    notificaciones: ServicioNotificaciones,
    contexto: ContextoConjunto,
    cobro: Cobro,
    estado: EstadoCobro,
    valor_final: int,
    motivo: str | None,
    cuando: datetime,
) -> SalidaParqueadero:
    conjunto_id = cobro.conjunto_id
    await uow.cobros.resolver(
        conjunto_id, cobro.id, estado, valor_final, motivo, contexto.usuario.id, cuando
    )
    ocupacion = await _ocupacion_visitante(uow, conjunto_id, cobro.ocupacion_id)
    cerrada = ocupacion.fin is not None
    if cobro.en_salida and not cerrada:
        await _cerrar_salida(uow, notificaciones, contexto, ocupacion, cuando)
        cerrada = True
    await publicar(
        uow, conjunto_id, EVENTO_COBRO, {cobro.unidad_visitada_id}, {"cobroId": str(cobro.id)}
    )
    return await _salida(uow, ocupacion.id, conjunto_id, cerrada=cerrada)


async def confirmar_salida(
    uow: UnidadDeTrabajo,
    reloj: Reloj,
    notificaciones: ServicioNotificaciones,
    contexto: ContextoConjunto,
    ocupacion_id: UUID,
    zona_horaria: ZoneInfo,
) -> SalidaParqueadero:
    """Cierra la salida de un visitante con el cobro ya saldado."""
    exigir_roles(contexto, Rol.GUARD)
    ocupacion = await _ocupacion_visitante(uow, contexto.conjunto_id, ocupacion_id)
    cobro = await uow.cobros.por_ocupacion(contexto.conjunto_id, ocupacion.id)
    if cobro is not None and cobro.estado == EstadoCobro.PENDIENTE:
        raise Conflicto("SALDO_PENDIENTE", "El cobro tiene saldo pendiente")
    if cobro is None and ocupacion.fin is None:
        return await registrar_salida(
            uow, reloj, notificaciones, contexto, ocupacion_id, zona_horaria
        )
    if ocupacion.fin is None:
        await _cerrar_salida(uow, notificaciones, contexto, ocupacion, reloj.ahora())
    return await _salida(uow, ocupacion.id, contexto.conjunto_id, cerrada=True)


# -- formas de pago en portería ------------------------------------------------------------


async def _turno_abierto(uow: UnidadDeTrabajo, contexto: ContextoConjunto) -> TurnoCaja:
    turno = await uow.turnos_caja.abierto(contexto.conjunto_id, contexto.usuario.id)
    if turno is None:
        raise Conflicto("TURNO_CERRADO", "Abre tu turno de caja para recibir efectivo")
    return turno


async def pagar_en_efectivo(
    uow: UnidadDeTrabajo,
    reloj: Reloj,
    notificaciones: ServicioNotificaciones,
    contexto: ContextoConjunto,
    cobro_id: UUID,
) -> SalidaParqueadero:
    exigir_roles(contexto, Rol.GUARD)
    conjunto_id = contexto.conjunto_id
    await _exigir_metodo(uow, conjunto_id, MetodoCobroParqueadero.EFECTIVO)
    cobro = await _cobro_pendiente(uow, conjunto_id, cobro_id)
    turno = await _turno_abierto(uow, contexto)
    ahora = reloj.ahora()
    await uow.cobros.crear_pago(
        NuevoPago(
            conjunto_id=conjunto_id,
            cobro_id=cobro.id,
            metodo=MetodoPago.EFECTIVO,
            monto=cobro.valor_final,
            referencia=_referencia(),
            wompi_modo=None,
            referencia_transferencia=None,
            estado=EstadoPago.APROBADO,
            recibido_por_id=contexto.usuario.id,
            pagado_por_id=None,
            turno_caja_id=turno.id,
            creado_en=ahora,
        )
    )
    return await _saldar(
        uow, notificaciones, contexto, cobro, EstadoCobro.PAGADO, cobro.valor_final, None, ahora
    )


async def pagar_con_llave(
    uow: UnidadDeTrabajo,
    reloj: Reloj,
    notificaciones: ServicioNotificaciones,
    contexto: ContextoConjunto,
    cobro_id: UUID,
    referencia_transferencia: str,
) -> SalidaParqueadero:
    """Transferencia a la llave Bre-B del conjunto: queda POR_CONCILIAR con el extracto."""
    exigir_roles(contexto, Rol.GUARD)
    conjunto_id = contexto.conjunto_id
    await _exigir_metodo(uow, conjunto_id, MetodoCobroParqueadero.LLAVE_BRE_B)
    referencia = referencia_transferencia.strip()
    if not referencia or len(referencia) > 100:  # noqa: PLR2004
        raise DatosInvalidos("REFERENCIA_REQUERIDA", "Registra la referencia de la transferencia")
    cobro = await _cobro_pendiente(uow, conjunto_id, cobro_id)
    ahora = reloj.ahora()
    await uow.cobros.crear_pago(
        NuevoPago(
            conjunto_id=conjunto_id,
            cobro_id=cobro.id,
            metodo=MetodoPago.LLAVE_BRE_B,
            monto=cobro.valor_final,
            referencia=_referencia(),
            wompi_modo=None,
            referencia_transferencia=referencia,
            estado=EstadoPago.POR_CONCILIAR,
            recibido_por_id=contexto.usuario.id,
            pagado_por_id=None,
            turno_caja_id=None,
            creado_en=ahora,
        )
    )
    return await _saldar(
        uow, notificaciones, contexto, cobro, EstadoCobro.PAGADO, cobro.valor_final, None, ahora
    )


async def cargar_a_unidad(
    uow: UnidadDeTrabajo,
    reloj: Reloj,
    notificaciones: ServicioNotificaciones,
    contexto: ContextoConjunto,
    cobro_id: UUID,
) -> SalidaParqueadero:
    """El valor se suma a la siguiente cuenta de cobro de la unidad visitada (Fase 5)."""
    exigir_roles(contexto, Rol.GUARD, Rol.ADMIN)
    conjunto_id = contexto.conjunto_id
    await _exigir_metodo(uow, conjunto_id, MetodoCobroParqueadero.CARGO_A_UNIDAD)
    cobro = await _cobro_pendiente(uow, conjunto_id, cobro_id)
    ahora = reloj.ahora()
    resultado = await _saldar(
        uow,
        notificaciones,
        contexto,
        cobro,
        EstadoCobro.CARGADO_A_UNIDAD,
        cobro.valor_final,
        None,
        ahora,
    )
    await uow.auditoria.registrar(
        EventoAuditoria(
            accion="CARGO_PARQUEADERO_A_UNIDAD",
            entidad="cobro_parqueadero",
            entidad_id=str(cobro.id),
            usuario_id=contexto.usuario.id,
            conjunto_id=conjunto_id,
            datos={"valor": cobro.valor_final, "unidadId": str(cobro.unidad_visitada_id)},
        )
    )
    await notificaciones.notificar(
        uow,
        conjunto_id,
        await residentes_que_habitan(uow, conjunto_id, cobro.unidad_visitada_id),
        AvisoInmediato(
            tipo="CARGO_PARQUEADERO",
            titulo="Cargo de parqueadero de tu visitante",
            cuerpo=f"Se agregarán ${cobro.valor_final:,} a la próxima cuenta de cobro "
            f"(vehículo {cobro.placa or ''}).".replace(",", "."),
            ruta="/parqueadero",
            etiqueta=f"cobro-{cobro.id}",
        ),
    )
    return resultado


async def exonerar(
    uow: UnidadDeTrabajo,
    reloj: Reloj,
    notificaciones: ServicioNotificaciones,
    contexto: ContextoConjunto,
    cobro_id: UUID,
    motivo: str,
) -> SalidaParqueadero:
    """Solo el ADMIN, o el guarda si el conjunto lo autoriza, con motivo obligatorio."""
    conjunto_id = contexto.conjunto_id
    if not contexto.tiene_rol(Rol.ADMIN):
        exigir_roles(contexto, Rol.GUARD)
        porteria = await uow.configuracion_porteria.obtener(conjunto_id)
        if not porteria.guarda_puede_exonerar:
            raise AccesoDenegado(
                "EXONERACION_NO_AUTORIZADA", "Solo la administración puede exonerar cobros"
            )
    motivo = motivo.strip()
    if not motivo:
        raise DatosInvalidos("MOTIVO_REQUERIDO", "Indica el motivo de la exoneración")
    cobro = await _cobro_pendiente(uow, conjunto_id, cobro_id)
    ahora = reloj.ahora()
    resultado = await _saldar(
        uow, notificaciones, contexto, cobro, EstadoCobro.EXONERADO, 0, motivo, ahora
    )
    await uow.auditoria.registrar(
        EventoAuditoria(
            accion="EXONERAR_COBRO_PARQUEADERO",
            entidad="cobro_parqueadero",
            entidad_id=str(cobro.id),
            usuario_id=contexto.usuario.id,
            conjunto_id=conjunto_id,
            datos={"valor": cobro.valor_final, "motivo": motivo, "placa": cobro.placa},
        )
    )
    return resultado


# -- Wompi -----------------------------------------------------------------------------------


async def _nuevo_pago_wompi(
    uow: UnidadDeTrabajo,
    cobro: Cobro,
    metodo: MetodoPago,
    cuenta: CuentaWompi,
    contexto: ContextoConjunto,
    ahora: datetime,
) -> Pago:
    es_guarda = contexto.tiene_rol(Rol.GUARD)
    return await uow.cobros.crear_pago(
        NuevoPago(
            conjunto_id=cobro.conjunto_id,
            cobro_id=cobro.id,
            metodo=metodo,
            monto=cobro.valor_final,
            referencia=_referencia(),
            wompi_modo=cuenta.modo,
            referencia_transferencia=None,
            estado=EstadoPago.PENDIENTE,
            recibido_por_id=contexto.usuario.id if es_guarda else None,
            pagado_por_id=None if es_guarda else contexto.usuario.id,
            turno_caja_id=None,
            creado_en=ahora,
        )
    )


async def cobrar_nequi(
    uow: UnidadDeTrabajo,
    reloj: Reloj,
    notificaciones: ServicioNotificaciones,
    pasarela: Pasarela,
    contexto: ContextoConjunto,
    cobro_id: UUID,
    celular: str,
) -> Pago:
    """El visitante recibe la solicitud de pago en su app Nequi y la aprueba."""
    exigir_roles(contexto, Rol.GUARD)
    conjunto_id = contexto.conjunto_id
    await _exigir_metodo(uow, conjunto_id, MetodoCobroParqueadero.WOMPI)
    numero = "".join(c for c in celular if c.isdigit())
    if len(numero) != _CELULAR or not numero.startswith("3"):
        raise DatosInvalidos("CELULAR_INVALIDO", "El celular debe tener 10 dígitos y empezar por 3")
    conjunto = await uow.conjuntos.por_id(conjunto_id)
    if conjunto is None or not conjunto.email_administracion:
        raise Conflicto(
            "EMAIL_ADMINISTRACION_REQUERIDO",
            "Wompi exige un correo: registra el correo de la administración del conjunto",
        )
    cobro = await _cobro_pendiente(uow, conjunto_id, cobro_id)
    cuenta = await cuenta_wompi(uow, pasarela.secretos, conjunto_id)
    ahora = reloj.ahora()
    pago = await _nuevo_pago_wompi(uow, cobro, MetodoPago.WOMPI_NEQUI, cuenta, contexto, ahora)
    transaccion = await pasarela.wompi.cobrar_nequi(
        cuenta,
        pago.referencia,
        cobro.valor_final * _CENTAVOS,
        numero,
        conjunto.email_administracion,
    )
    await uow.cobros.actualizar_pago(conjunto_id, pago.id, pago.estado, transaccion.id, ahora)
    return await _aplicar_transaccion(uow, reloj, notificaciones, pago, transaccion)


@dataclass(frozen=True, slots=True)
class EnlacePago:
    pago: Pago
    url: str
    expira: datetime


async def enlace_de_pago(
    uow: UnidadDeTrabajo,
    reloj: Reloj,
    pasarela: Pasarela,
    contexto: ContextoConjunto,
    cobro_id: UUID,
    url_retorno: str,
) -> EnlacePago:
    """Enlace del checkout de Wompi (para el QR de la tablet o el pago del anfitrión)."""
    conjunto_id = contexto.conjunto_id
    await _exigir_metodo(uow, conjunto_id, MetodoCobroParqueadero.WOMPI)
    cobro = await _cobro_pendiente(uow, conjunto_id, cobro_id)
    if not contexto.tiene_rol(Rol.GUARD):
        _exigir_anfitrion(contexto, cobro.unidad_visitada_id)
    cuenta = await cuenta_wompi(uow, pasarela.secretos, conjunto_id)
    ahora = reloj.ahora()
    pago = await _nuevo_pago_wompi(uow, cobro, MetodoPago.WOMPI_OTRO, cuenta, contexto, ahora)
    expira = ahora + timedelta(minutes=pasarela.minutos_enlace)
    url = pasarela.wompi.url_checkout(
        cuenta,
        pago.referencia,
        cobro.valor_final * _CENTAVOS,
        f"{url_retorno.rstrip('/')}/comprobante/{cobro.token_comprobante}",
        expira,
    )
    return EnlacePago(pago=pago, url=url, expira=expira)


def _exigir_anfitrion(contexto: ContextoConjunto, unidad_id: UUID) -> None:
    if not any(m.reside_en_unidad for m in contexto.residencias(unidad_id)):
        raise NoEncontrado("COBRO_NO_ENCONTRADO", "El cobro no existe")


async def liquidar_como_anfitrion(
    uow: UnidadDeTrabajo,
    reloj: Reloj,
    contexto: ContextoConjunto,
    ocupacion_id: UUID,
    zona_horaria: ZoneInfo,
) -> Cobro | None:
    """El anfitrión paga desde su app antes de que su visitante salga."""
    exigir_roles(contexto, Rol.RESIDENT)
    conjunto_id = contexto.conjunto_id
    await _exigir_metodo(uow, conjunto_id, MetodoCobroParqueadero.WOMPI)
    ocupacion = await _ocupacion_visitante(uow, conjunto_id, ocupacion_id)
    _exigir_anfitrion(contexto, ocupacion.unidad_id)
    if ocupacion.fin is not None:
        raise Conflicto("VISITANTE_SALIO", "El visitante ya salió")
    return await _liquidar(uow, contexto, ocupacion, reloj.ahora(), zona_horaria, en_salida=False)


async def _aplicar_transaccion(
    uow: UnidadDeTrabajo,
    reloj: Reloj,
    notificaciones: ServicioNotificaciones,
    pago: Pago,
    transaccion: TransaccionWompi,
) -> Pago:
    """Aplica el estado confirmado por Wompi al pago y, si se aprobó, salda el cobro."""
    conjunto_id = pago.conjunto_id
    nuevo = _ESTADO_POR_TRANSACCION.get(transaccion.estado)
    if transaccion.monto_centavos != pago.monto * _CENTAVOS or transaccion.referencia != (
        pago.referencia
    ):
        raise Conflicto("TRANSACCION_NO_COINCIDE", "La transacción no coincide con el pago")
    if nuevo is None or pago.estado != EstadoPago.PENDIENTE:
        actualizado = await uow.cobros.pago_por_id(conjunto_id, pago.id)
        return actualizado or pago
    ahora = reloj.ahora()
    await uow.cobros.actualizar_pago(conjunto_id, pago.id, nuevo, transaccion.id, ahora)
    cobro = await uow.cobros.por_id(conjunto_id, pago.cobro_id, bloquear=True)
    if nuevo == EstadoPago.APROBADO and cobro is not None and cobro.estado == EstadoCobro.PENDIENTE:
        contexto = await _contexto_sistema(uow, cobro)
        await _saldar(
            uow,
            notificaciones,
            contexto,
            cobro,
            EstadoCobro.PAGADO,
            cobro.valor_final,
            None,
            ahora,
        )
    elif cobro is not None:
        await publicar(
            uow, conjunto_id, EVENTO_COBRO, {cobro.unidad_visitada_id}, {"cobroId": str(cobro.id)}
        )
    actualizado = await uow.cobros.pago_por_id(conjunto_id, pago.id)
    return actualizado or pago


async def _contexto_sistema(uow: UnidadDeTrabajo, cobro: Cobro) -> ContextoConjunto:
    """Cuando Wompi confirma un pago, la salida la cierra quien liquidó el cobro."""
    usuario = await uow.usuarios.por_id(cobro.liquidado_por_id)
    if usuario is None:
        raise NoEncontrado("USUARIO_NO_ENCONTRADO", "El usuario no existe")
    return ContextoConjunto(
        usuario=usuario, conjunto_id=cobro.conjunto_id, roles=frozenset(), unidad_ids=frozenset()
    )


async def consultar_pago(
    uow: UnidadDeTrabajo,
    reloj: Reloj,
    notificaciones: ServicioNotificaciones,
    pasarela: Pasarela,
    contexto: ContextoConjunto,
    pago_id: UUID,
) -> Pago:
    """Si el aviso de Wompi se demora, la tablet consulta el estado directamente."""
    conjunto_id = contexto.conjunto_id
    pago = await uow.cobros.pago_por_id(conjunto_id, pago_id, bloquear=True)
    if pago is None:
        raise NoEncontrado("PAGO_NO_ENCONTRADO", "El pago no existe")
    if not contexto.tiene_rol(Rol.GUARD, Rol.ADMIN):
        cobro = await uow.cobros.por_id(conjunto_id, pago.cobro_id)
        if cobro is None:
            raise NoEncontrado("PAGO_NO_ENCONTRADO", "El pago no existe")
        _exigir_anfitrion(contexto, cobro.unidad_visitada_id)
    if pago.estado != EstadoPago.PENDIENTE or pago.wompi_modo is None:
        return pago
    return await _consultar_en_wompi(uow, reloj, notificaciones, pasarela, pago)


async def _consultar_en_wompi(
    uow: UnidadDeTrabajo,
    reloj: Reloj,
    notificaciones: ServicioNotificaciones,
    pasarela: Pasarela,
    pago: Pago,
) -> Pago:
    cuenta = await cuenta_wompi(uow, pasarela.secretos, pago.conjunto_id)
    if pago.wompi_transaccion_id is not None:
        transaccion: TransaccionWompi | None = await pasarela.wompi.consultar(
            cuenta, pago.wompi_transaccion_id
        )
    else:
        transaccion = await pasarela.wompi.transaccion_por_referencia(cuenta, pago.referencia)
    if transaccion is None:
        return pago
    return await _aplicar_transaccion(uow, reloj, notificaciones, pago, transaccion)


@dataclass(frozen=True, slots=True)
class ResultadoWebhook:
    procesado: bool
    motivo: str


# Aplica una transacción confirmada por Wompi si su referencia le pertenece; si no, devuelve
# falso para que la reciba otro módulo (parqueadero, cuotas de administración…).
ReceptorTransaccion = Callable[[UnidadDeTrabajo, UUID, TransaccionWompi], Awaitable[bool]]


def receptor_parqueadero(
    reloj: Reloj, notificaciones: ServicioNotificaciones
) -> ReceptorTransaccion:
    async def recibir(
        uow: UnidadDeTrabajo, conjunto_id: UUID, transaccion: TransaccionWompi
    ) -> bool:
        pago = await uow.cobros.pago_por_referencia(transaccion.referencia, bloquear=True)
        if pago is None or pago.conjunto_id != conjunto_id:
            return False
        await _aplicar_transaccion(uow, reloj, notificaciones, pago, transaccion)
        return True

    return recibir


async def procesar_evento_wompi(
    uow: UnidadDeTrabajo,
    reloj: Reloj,
    pasarela: Pasarela,
    conjunto_id: UUID,
    cuerpo: dict[str, object],
    receptores: Sequence[ReceptorTransaccion],
) -> ResultadoWebhook:
    """Webhook de Wompi: verifica la firma, descarta repetidos y confirma con la API."""
    cuenta = await cuenta_wompi(uow, pasarela.secretos, conjunto_id)
    evento = pasarela.wompi.leer_evento(cuenta, cuerpo)
    if evento is None:
        raise AccesoDenegado("FIRMA_INVALIDA", "La firma del evento no es válida")
    ahora = reloj.ahora()
    nuevo = await uow.cobros.registrar_evento_wompi(
        conjunto_id, evento.transaccion_id, evento.estado, evento.referencia, evento.checksum, ahora
    )
    if not nuevo:
        return ResultadoWebhook(procesado=False, motivo="EVENTO_REPETIDO")
    # El evento firmado solo dice qué consultar: el estado se confirma con la API de Wompi.
    transaccion = await pasarela.wompi.consultar(cuenta, evento.transaccion_id)
    for receptor in receptores:
        if await receptor(uow, conjunto_id, transaccion):
            return ResultadoWebhook(procesado=True, motivo="APLICADO")
    return ResultadoWebhook(procesado=False, motivo="REFERENCIA_DESCONOCIDA")


async def conciliar_pagos_wompi(
    uow: UnidadDeTrabajo,
    reloj: Reloj,
    notificaciones: ServicioNotificaciones,
    pasarela: Pasarela,
    ahora: datetime,
) -> int:
    """Tarea periódica: consulta los pagos pendientes de Wompi que ya debieron resolverse.

    Los enlaces vencidos sin transacción se anulan.
    """
    limite = ahora - timedelta(minutes=pasarela.minutos_enlace)
    revisados = 0
    for pago in await uow.cobros.pagos_wompi_pendientes(ahora - timedelta(minutes=5)):
        actualizado = await _consultar_en_wompi(uow, reloj, notificaciones, pasarela, pago)
        if (
            actualizado.estado == EstadoPago.PENDIENTE
            and pago.creado_en < limite
            and (actualizado.wompi_transaccion_id is None)
        ):
            await uow.cobros.actualizar_pago(
                pago.conjunto_id, pago.id, EstadoPago.ANULADO, None, ahora
            )
        revisados += 1
    return revisados


# -- comprobante público ---------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Comprobante:
    conjunto_nombre: str
    conjunto_nit: str
    cobro: Cobro
    pagos: Sequence[Pago]


async def comprobante(uow: UnidadDeTrabajo, token: UUID) -> Comprobante:
    """Comprobante del visitante (enlace del QR): sin datos personales de residentes."""
    cobro = await uow.cobros.por_token(token)
    if cobro is None:
        raise NoEncontrado("COMPROBANTE_NO_ENCONTRADO", "El comprobante no existe")
    conjunto = await uow.conjuntos.por_id(cobro.conjunto_id)
    if conjunto is None:
        raise NoEncontrado("COMPROBANTE_NO_ENCONTRADO", "El comprobante no existe")
    pagos = [
        p
        for p in await uow.cobros.pagos_de_cobro(cobro.conjunto_id, cobro.id)
        if p.estado in PAGOS_EFECTIVOS
    ]
    return Comprobante(
        conjunto_nombre=conjunto.nombre, conjunto_nit=conjunto.nit, cobro=cobro, pagos=pagos
    )


# -- turnos de caja ---------------------------------------------------------------------------


async def mi_turno(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto
) -> tuple[TurnoCaja | None, int]:
    exigir_roles(contexto, Rol.GUARD)
    turno = await uow.turnos_caja.abierto(contexto.conjunto_id, contexto.usuario.id)
    if turno is None:
        return None, 0
    return turno, await uow.cobros.efectivo_de_turno(contexto.conjunto_id, turno.id)


async def abrir_turno(uow: UnidadDeTrabajo, reloj: Reloj, contexto: ContextoConjunto) -> TurnoCaja:
    exigir_roles(contexto, Rol.GUARD)
    if await uow.turnos_caja.abierto(contexto.conjunto_id, contexto.usuario.id) is not None:
        raise Conflicto("TURNO_ABIERTO", "Ya tienes un turno de caja abierto")
    return await uow.turnos_caja.abrir(contexto.conjunto_id, contexto.usuario.id, reloj.ahora())


async def cerrar_turno(
    uow: UnidadDeTrabajo,
    reloj: Reloj,
    contexto: ContextoConjunto,
    efectivo_entregado: int,
    observaciones: str | None,
) -> TurnoCaja:
    exigir_roles(contexto, Rol.GUARD)
    if efectivo_entregado < 0:
        raise DatosInvalidos("VALOR_INVALIDO", "El efectivo entregado no puede ser negativo")
    turno = await _turno_abierto(uow, contexto)
    esperado = await uow.cobros.efectivo_de_turno(contexto.conjunto_id, turno.id)
    observaciones = (observaciones or "").strip() or None
    if esperado != efectivo_entregado and observaciones is None:
        raise DatosInvalidos(
            "OBSERVACION_REQUERIDA", "Explica la diferencia entre lo esperado y lo entregado"
        )
    await uow.turnos_caja.cerrar(
        contexto.conjunto_id, turno.id, reloj.ahora(), esperado, efectivo_entregado, observaciones
    )
    cerrado = await uow.turnos_caja.por_id(contexto.conjunto_id, turno.id)
    if cerrado is None:
        raise NoEncontrado("TURNO_NO_ENCONTRADO", "El turno no existe")
    if cerrado.diferencia:
        await uow.auditoria.registrar(
            EventoAuditoria(
                accion="DIFERENCIA_TURNO_CAJA",
                entidad="turno_caja",
                entidad_id=str(turno.id),
                usuario_id=contexto.usuario.id,
                conjunto_id=contexto.conjunto_id,
                datos={
                    "esperado": esperado,
                    "entregado": efectivo_entregado,
                    "diferencia": cerrado.diferencia,
                },
            )
        )
    return cerrado


async def recibir_turno(
    uow: UnidadDeTrabajo, reloj: Reloj, contexto: ContextoConjunto, turno_id: UUID
) -> TurnoCaja:
    """Quien recibe el efectivo (la administración u otro guarda) confirma la entrega."""
    exigir_roles(contexto, Rol.ADMIN, Rol.GUARD)
    turno = await uow.turnos_caja.por_id(contexto.conjunto_id, turno_id, bloquear=True)
    if turno is None:
        raise NoEncontrado("TURNO_NO_ENCONTRADO", "El turno no existe")
    if turno.cierre is None:
        raise Conflicto("TURNO_ABIERTO", "El turno sigue abierto")
    if turno.recibido_por_id is not None:
        raise Conflicto("TURNO_RECIBIDO", "El turno ya se recibió")
    if turno.guarda_id == contexto.usuario.id:
        raise Conflicto("MISMO_GUARDA", "Otra persona debe recibir el efectivo")
    await uow.turnos_caja.recibir(
        contexto.conjunto_id, turno.id, contexto.usuario.id, reloj.ahora()
    )
    recibido = await uow.turnos_caja.por_id(contexto.conjunto_id, turno.id)
    if recibido is None:
        raise NoEncontrado("TURNO_NO_ENCONTRADO", "El turno no existe")
    return recibido


async def turnos(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, desde: datetime | None
) -> Sequence[TurnoCaja]:
    if contexto.tiene_rol(*ROLES_CONTROL):
        return await uow.turnos_caja.listar(contexto.conjunto_id, desde, None)
    exigir_roles(contexto, Rol.GUARD)
    # Un guarda ve sus turnos y los cerrados pendientes de recibir de sus compañeros.
    todos = await uow.turnos_caja.listar(contexto.conjunto_id, desde, None)
    return [
        t
        for t in todos
        if t.guarda_id == contexto.usuario.id
        or (t.cierre is not None and t.recibido_por_id is None)
    ]


# -- reporte de recaudo -----------------------------------------------------------------------


async def recaudo(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, desde: datetime, hasta: datetime
) -> Sequence[LineaRecaudo]:
    exigir_roles(contexto, *ROLES_CONTROL)
    if hasta <= desde:
        raise DatosInvalidos("RANGO_INVALIDO", "El fin del periodo debe ser posterior al inicio")
    if hasta - desde > timedelta(days=366):
        raise DatosInvalidos("RANGO_INVALIDO", "El periodo máximo es de un año")
    return await uow.cobros.recaudo(contexto.conjunto_id, desde, hasta)


def recaudo_csv(lineas: Sequence[LineaRecaudo], zona_horaria: ZoneInfo) -> str:
    salida = io.StringIO()
    escritor = csv.writer(salida)
    escritor.writerow(
        [
            "Consecutivo",
            "Fecha salida",
            "Celda",
            "Unidad visitada",
            "Placa",
            "Vehículo",
            "Minutos",
            "Minutos cobrados",
            "Valor calculado",
            "Valor final",
            "Estado",
            "Método",
            "Estado del pago",
            "Referencia",
            "Guarda",
            "Motivo de exoneración",
        ]
    )
    for linea in lineas:
        cobro, pago = linea.cobro, linea.pago
        escritor.writerow(
            [
                cobro.consecutivo,
                cobro.salida.astimezone(zona_horaria).strftime("%Y-%m-%d %H:%M"),
                texto_celda(cobro.parqueadero_codigo),
                texto_celda(cobro.unidad_etiqueta),
                texto_celda(cobro.placa),
                cobro.tipo_vehiculo.value,
                cobro.liquidacion.minutos_totales,
                cobro.liquidacion.minutos_cobrados,
                cobro.liquidacion.valor,
                cobro.valor_final,
                cobro.estado.value,
                pago.metodo.value if pago else "",
                pago.estado.value if pago else "",
                texto_celda(pago.wompi_transaccion_id or pago.referencia_transferencia)
                if pago
                else "",
                texto_celda(linea.guarda_nombre),
                texto_celda(cobro.motivo_exoneracion),
            ]
        )
    return salida.getvalue()


async def anonimizar_cobros(uow: UnidadDeTrabajo, ahora: datetime) -> int:
    """Las placas de los visitantes se borran con el mismo plazo de portería (Ley 1581)."""
    total = 0
    for configuracion in await uow.configuracion_porteria.todas():
        limite = restar_meses(ahora, configuracion.meses_retencion_visitantes)
        total += await uow.ocupaciones.anonimizar(configuracion.conjunto_id, limite, ahora)
        total += await uow.cobros.anonimizar(configuracion.conjunto_id, limite, ahora)
    return total
