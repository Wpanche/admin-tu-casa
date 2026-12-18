"""Anulación de pagos aprobados y de cuentas de cobro (README, sección 6.4).

La anula el ADMIN al instante, con un motivo; queda en la auditoría y se avisa al consejo y a la
revisoría fiscal. Anular es un reverso fechado el día de la anulación, nunca un borrado:

- El pago o la cuenta conservan su número (no se reutiliza) y quedan ANULADO / ANULADA.
- Las aplicaciones del pago (o las que recibió la cuenta) se marcan revertidas: dejan de
  contar en los saldos, el saldo a favor y la base de intereses, pero siguen en la historia.
- La contabilidad lee los reversos en el mes de la anulación; los meses ya exportados no
  cambian (los intereses de meses cerrados que cambian al anular un pago se registran como
  ajuste reconocido el día de la anulación).
- Se genera una versión nueva del PDF con la marca de anulación y se anulan los certificados
  que dejaron de ser ciertos.

Un pago por Wompi o por recaudo bancario ya está en la cuenta del conjunto: se anula solo
declarando la devolución hecha por fuera de tuCasa (fecha y soporte). tuCasa no reembolsa.
"""

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime
from uuid import UUID

from app.application.archivos import PDF_O_IMAGEN, guardar_archivo, url_de
from app.application.avisos import Avisos, pesos
from app.application.cartera import (
    _Tasas,
    aplicar_saldo_a_favor,
    exigir_admin,
    intereses_por_mes,
    publicar_cambio,
    recalcular_estado_cartera,
    recalcular_intereses,
    registrar_ajustes_interes,
)
from app.application.notificaciones import ServicioNotificaciones, extracto
from app.application.pagos_cuota import Soporte, notificar_anulaciones, obtener_pago
from app.core.errores import Conflicto, DatosInvalidos, NoEncontrado
from app.domain.cartera import (
    AplicacionPago,
    CuentaCobro,
    NuevoMovimientoFondo,
    PagoCuota,
    estado_de_cuenta,
)
from app.domain.entidades import ContextoConjunto, EventoAuditoria
from app.domain.enums import (
    CanalPagoCuota,
    EstadoPagoCuota,
    Rol,
    TipoCertificado,
    TipoDocumentoGenerado,
    TipoMovimientoFondo,
)
from app.domain.puertos import AlmacenArchivos, AvisoInmediato, Reloj, UnidadDeTrabajo

MOTIVO_MINIMO = 10
MOTIVO_MAXIMO = 500
REVERSO_PAGO = "ANULACION_PAGO"
REVERSO_CUENTA = "ANULACION_CUENTA"
# El dinero ya entró a la cuenta del conjunto: la anulación exige declarar la devolución.
CANALES_CON_DEVOLUCION = frozenset({CanalPagoCuota.WOMPI, CanalPagoCuota.RECAUDO_BANCARIO})
# Órganos de control a los que se avisa de cada anulación.
_ORGANOS = (Rol.CONSEJO, Rol.REVISOR_FISCAL)


def validar_motivo(motivo: str) -> str:
    limpio = motivo.strip()
    if len(limpio) < MOTIVO_MINIMO:
        raise DatosInvalidos(
            "MOTIVO_REQUERIDO",
            f"Explica el motivo de la anulación (mínimo {MOTIVO_MINIMO} caracteres)",
        )
    if len(limpio) > MOTIVO_MAXIMO:
        raise DatosInvalidos(
            "MOTIVO_INVALIDO", f"El motivo admite máximo {MOTIVO_MAXIMO} caracteres"
        )
    return limpio


async def _avisar_organos(
    uow: UnidadDeTrabajo,
    notificaciones: ServicioNotificaciones,
    conjunto_id: UUID,
    aviso: AvisoInmediato,
) -> None:
    """La anulación no pasa por aprobación previa: el consejo y la revisoría fiscal la conocen
    al instante (notificación y, sin push, correo)."""
    for rol in _ORGANOS:
        await notificaciones.notificar_rol(uow, conjunto_id, rol, aviso)


async def _anular_certificados(
    uow: UnidadDeTrabajo,
    conjunto_id: UUID,
    unidad_id: UUID,
    desde: date,
    tipo: TipoCertificado | None,
    motivo: str,
    datos: dict[str, object],
    ahora: datetime,
) -> int:
    """Anula los certificados emitidos con corte desde ``desde`` que la anulación vuelve falsos."""
    afectados = await uow.certificados.emitidos_desde(conjunto_id, unidad_id, desde, tipo)
    for certificado in afectados:
        await uow.certificados.anular(conjunto_id, certificado.id, motivo, ahora)
        await uow.auditoria.registrar(
            EventoAuditoria(
                accion="ANULAR_CERTIFICADO",
                entidad="certificado_cartera",
                entidad_id=str(certificado.id),
                usuario_id=None,
                conjunto_id=conjunto_id,
                datos={"motivo": motivo, **datos},
            )
        )
    return len(afectados)


async def _recalcular_con_ajustes(
    uow: UnidadDeTrabajo,
    cuenta: CuentaCobro,
    desde: date,
    hoy: date,
    ahora: datetime,
    tasas: _Tasas,
    pago_id: UUID,
) -> None:
    """Recalcula los intereses de la cuenta desde ``desde`` (la fecha del abono revertido) y
    registra la diferencia de cada mes anterior al actual como ajuste reconocido hoy: el libro
    contable de un mes cerrado (quizá ya exportado) no cambia."""
    antes = await intereses_por_mes(uow, cuenta.id)
    await recalcular_intereses(uow, cuenta, hoy, hoy, ahora, tasas, reabrir_desde=desde)
    await registrar_ajustes_interes(uow, cuenta.id, antes, hoy, ahora, pago_id)


def _por_cuenta(aplicaciones: list[AplicacionPago]) -> dict[UUID, list[AplicacionPago]]:
    agrupadas: dict[UUID, list[AplicacionPago]] = defaultdict(list)
    for aplicacion in aplicaciones:
        agrupadas[aplicacion.cuenta_cobro_id].append(aplicacion)
    return agrupadas


# -- pagos -------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class DatosAnulacionPago:
    motivo: str
    devolucion_fecha: date | None
    soporte: Soporte | None


async def anular_pago(
    uow: UnidadDeTrabajo,
    almacen: AlmacenArchivos,
    notificaciones: ServicioNotificaciones,
    avisos: Avisos,
    reloj: Reloj,
    hoy: date,
    contexto: ContextoConjunto,
    pago_id: UUID,
    datos: DatosAnulacionPago,
) -> PagoCuota:
    """Anula un pago aprobado: las cuentas que pagó vuelven a deber desde la fecha del pago (con
    sus intereses), su saldo a favor desaparece y el movimiento del extracto queda sin
    conciliar. El saldo a favor de otros pagos de la unidad se aplica a la deuda que reaparece."""
    exigir_admin(contexto)
    conjunto_id = contexto.conjunto_id
    motivo = validar_motivo(datos.motivo)
    pago = await uow.pagos_cuota.por_id(conjunto_id, pago_id, bloquear=True)
    if pago is None:
        raise NoEncontrado("PAGO_NO_ENCONTRADO", "El pago no existe")
    _exigir_anulable(pago, datos, hoy)
    ahora = reloj.ahora()
    soporte_id = None
    if datos.soporte is not None:
        archivo = await guardar_archivo(
            uow,
            almacen,
            conjunto_id,
            contexto.usuario.id,
            "anulaciones",
            datos.soporte.nombre,
            datos.soporte.contenido,
            PDF_O_IMAGEN,
            datos.soporte.max_bytes,
            # Soporte contable de la devolución: se guarda tal como se recibió.
            conservar_original=True,
        )
        soporte_id = archivo.id
    activas = await _revertir_pago(uow, pago, hoy, ahora)
    if pago.movimiento_bancario_id is not None:
        await uow.extractos.desmarcar_conciliado(conjunto_id, pago.movimiento_bancario_id)
    await uow.pagos_cuota.anular(
        conjunto_id,
        pago.id,
        contexto.usuario.id,
        motivo,
        datos.devolucion_fecha,
        soporte_id,
        ahora,
    )
    reaplicado = await aplicar_saldo_a_favor(uow, conjunto_id, pago.unidad_id, hoy, ahora)
    await recalcular_estado_cartera(uow, conjunto_id, pago.unidad_id, hoy)
    recibo = f"{pago.anio_recibo}-{pago.numero_recibo or 0:06d}"
    # Sin el pago, la unidad debe más: ni el paz y salvo ni el certificado de deuda emitidos
    # desde la fecha del pago son ciertos.
    certificados = await _anular_certificados(
        uow,
        conjunto_id,
        pago.unidad_id,
        pago.fecha_pago,
        None,
        f"se anuló el pago del {pago.fecha_pago:%d/%m/%Y} (recibo {recibo})",
        {"pagoId": str(pago.id)},
        ahora,
    )
    await uow.documentos_generados.encolar_trabajo(
        conjunto_id, TipoDocumentoGenerado.RECIBO_PAGO, pago.id, True, ahora
    )
    await uow.auditoria.registrar(
        EventoAuditoria(
            accion="ANULAR_PAGO_CUOTA",
            entidad="pago_cuota",
            entidad_id=str(pago.id),
            usuario_id=contexto.usuario.id,
            conjunto_id=conjunto_id,
            datos={
                "unidadId": str(pago.unidad_id),
                "monto": pago.monto,
                "canal": str(pago.canal),
                "fechaPago": pago.fecha_pago.isoformat(),
                "recibo": recibo,
                "motivo": motivo,
                "devolucionFecha": (
                    datos.devolucion_fecha.isoformat() if datos.devolucion_fecha else None
                ),
                "soporteArchivoId": str(soporte_id) if soporte_id else None,
                "aplicacionesRevertidas": sum(a.monto for a in activas),
                "saldoAFavorReaplicado": reaplicado,
                "movimientoBancarioId": (
                    str(pago.movimiento_bancario_id) if pago.movimiento_bancario_id else None
                ),
                "certificadosAnulados": certificados,
            },
        )
    )
    await _avisar_organos(
        uow,
        notificaciones,
        conjunto_id,
        AvisoInmediato(
            tipo="PAGO_ANULADO",
            titulo=f"Pago anulado de {pago.unidad_etiqueta}",
            cuerpo=(
                f"{contexto.usuario.nombre_completo} anuló el recibo {recibo} por "
                f"{pesos(pago.monto)}. Motivo: {extracto(motivo)}"
            ),
            ruta="/admin/cartera?pestana=cuentas",
            etiqueta=f"pago-anulado-{pago.id}",
        ),
    )
    await notificar_anulaciones(uow, avisos, conjunto_id, ahora)
    await publicar_cambio(uow, conjunto_id, {pago.unidad_id})
    anulado = await uow.pagos_cuota.por_id(conjunto_id, pago.id)
    if anulado is None:
        raise NoEncontrado("PAGO_NO_ENCONTRADO", "El pago no existe")
    return anulado


def _exigir_anulable(pago: PagoCuota, datos: DatosAnulacionPago, hoy: date) -> None:
    if pago.anulado_tras_aprobar:
        raise Conflicto("YA_ANULADO", "El pago ya fue anulado")
    if pago.estado != EstadoPagoCuota.APROBADO:
        raise Conflicto(
            "PAGO_NO_ANULABLE",
            "Solo se anula un pago aprobado; un pago en revisión se rechaza",
        )
    if pago.canal in CANALES_CON_DEVOLUCION and (
        datos.devolucion_fecha is None or datos.soporte is None
    ):
        raise DatosInvalidos(
            "DEVOLUCION_REQUERIDA",
            "Este pago ya llegó a la cuenta del conjunto: para anularlo, devuelve el dinero por "
            "fuera de tuCasa e indica la fecha de la devolución con su soporte",
        )
    if datos.devolucion_fecha is not None:
        if datos.devolucion_fecha > hoy:
            raise DatosInvalidos("FECHA_FUTURA", "La fecha de la devolución no puede ser futura")
        if datos.devolucion_fecha < pago.fecha_pago:
            raise DatosInvalidos(
                "DEVOLUCION_INVALIDA", "La devolución no puede ser anterior al pago"
            )


async def _revertir_pago(
    uow: UnidadDeTrabajo, pago: PagoCuota, hoy: date, ahora: datetime
) -> list[AplicacionPago]:
    """Revierte las aplicaciones vigentes del pago: cada cuenta recupera lo que el pago le
    abonó y sus intereses se recalculan desde la fecha del abono. Devuelve lo revertido."""
    conjunto_id = pago.conjunto_id
    # Bloquea la cartera de la unidad mientras se revierte y se reimputa.
    await uow.cuentas_cobro.con_saldo_de_unidad(conjunto_id, pago.unidad_id, bloquear=True)
    activas = [a for a in await uow.pagos_cuota.aplicaciones(pago.id) if a.revertida_en is None]
    await uow.pagos_cuota.revertir_aplicaciones([a.id for a in activas], REVERSO_PAGO, ahora)
    tasas = _Tasas(uow, conjunto_id)
    for cuenta_id, aplicaciones in _por_cuenta(activas).items():
        cuenta = await uow.cuentas_cobro.por_id(conjunto_id, cuenta_id, bloquear=True)
        if cuenta is None or cuenta.anulada:
            continue
        capital = cuenta.capital_pagado - sum(a.monto_capital for a in aplicaciones)
        interes = cuenta.interes_pagado - sum(a.monto_interes for a in aplicaciones)
        saldo = cuenta.valor_capital - capital + cuenta.valor_interes_mora - interes
        await uow.cuentas_cobro.actualizar_saldos(
            conjunto_id,
            cuenta.id,
            cuenta.valor_interes_mora,
            capital,
            interes,
            estado_de_cuenta(saldo, capital + interes, cuenta.fecha_vencimiento, hoy),
        )
        revertida = await uow.cuentas_cobro.por_id(conjunto_id, cuenta.id)
        if revertida is not None:
            await _recalcular_con_ajustes(
                uow, revertida, min(a.fecha for a in aplicaciones), hoy, ahora, tasas, pago.id
            )
    return activas


# -- cuentas de cobro ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class VistaPreviaAnulacionCuenta:
    """Lo que la anulación le hace al fondo de imprevistos: reversa el aporte de la cuenta
    aunque el fondo quede en negativo, y la administración lo ve antes de confirmar."""

    aporte_fondo: int
    saldo_fondo: int

    @property
    def saldo_fondo_resultante(self) -> int:
        return self.saldo_fondo - self.aporte_fondo

    @property
    def fondo_queda_negativo(self) -> bool:
        return self.aporte_fondo > 0 and self.saldo_fondo_resultante < 0


async def _efecto_en_fondo(
    uow: UnidadDeTrabajo, conjunto_id: UUID, cuenta_id: UUID
) -> VistaPreviaAnulacionCuenta:
    aporte = await uow.fondo.aporte_de_cuenta(cuenta_id)
    return VistaPreviaAnulacionCuenta(
        aporte_fondo=aporte.valor if aporte else 0, saldo_fondo=await uow.fondo.saldo(conjunto_id)
    )


async def vista_previa_anulacion_cuenta(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, cuenta_id: UUID
) -> VistaPreviaAnulacionCuenta:
    exigir_admin(contexto)
    cuenta = await uow.cuentas_cobro.por_id(contexto.conjunto_id, cuenta_id)
    if cuenta is None:
        raise NoEncontrado("CUENTA_NO_ENCONTRADA", "La cuenta de cobro no existe")
    if cuenta.anulada:
        raise Conflicto("YA_ANULADA", "La cuenta de cobro ya fue anulada")
    return await _efecto_en_fondo(uow, contexto.conjunto_id, cuenta.id)


async def anular_cuenta(
    uow: UnidadDeTrabajo,
    notificaciones: ServicioNotificaciones,
    avisos: Avisos,
    reloj: Reloj,
    hoy: date,
    contexto: ContextoConjunto,
    cuenta_id: UUID,
    motivo: str,
) -> CuentaCobro:
    """Anula una cuenta de cobro: deja de cobrarse, lo que le abonaron vuelve a ser saldo a
    favor de esos pagos y se aplica a las otras deudas de la unidad (o espera la próxima
    cuenta), sus multas y cargos de parqueadero vuelven a quedar por facturar y su aporte al
    fondo de imprevistos se reversa."""
    exigir_admin(contexto)
    conjunto_id = contexto.conjunto_id
    motivo_limpio = validar_motivo(motivo)
    # Bloquea el conjunto: la facturación y la refacturación no ven la cuenta a medio anular.
    await uow.conjuntos.bloquear(conjunto_id)
    cuenta = await uow.cuentas_cobro.por_id(conjunto_id, cuenta_id, bloquear=True)
    if cuenta is None:
        raise NoEncontrado("CUENTA_NO_ENCONTRADA", "La cuenta de cobro no existe")
    if cuenta.anulada:
        raise Conflicto("YA_ANULADA", "La cuenta de cobro ya fue anulada")
    ahora = reloj.ahora()
    numero = f"{cuenta.anio}-{cuenta.numero:06d}"
    await uow.cuentas_cobro.con_saldo_de_unidad(conjunto_id, cuenta.unidad_id, bloquear=True)
    activas = [
        a for a in await uow.pagos_cuota.aplicaciones_de_cuenta(cuenta.id) if a.revertida_en is None
    ]
    await uow.pagos_cuota.revertir_aplicaciones([a.id for a in activas], REVERSO_CUENTA, ahora)
    await uow.cuentas_cobro.anular(
        conjunto_id, cuenta.id, contexto.usuario.id, motivo_limpio, ahora
    )
    cargos = await uow.cuentas_cobro.liberar_cargos(conjunto_id, cuenta.id)
    multas = await uow.convivencia.liberar_multas(conjunto_id, cuenta.id)
    fondo = await _efecto_en_fondo(uow, conjunto_id, cuenta.id)
    if fondo.aporte_fondo > 0:
        # El reverso del aporte se registra aunque deje el fondo bajo (o negativo): el aporte
        # nunca se debió y el saldo del fondo debe reflejarlo. El diálogo lo advierte antes y,
        # si queda en negativo, se avisa al consejo.
        await uow.fondo.crear(
            NuevoMovimientoFondo(
                conjunto_id=conjunto_id,
                tipo=TipoMovimientoFondo.AJUSTE,
                valor=-fondo.aporte_fondo,
                fecha=hoy,
                descripcion=f"Reverso del aporte de la cuenta {numero} ({cuenta.periodo}), anulada",
                cuenta_cobro_id=cuenta.id,
                soporte_archivo_id=None,
                acta_documento_id=None,
                registrado_por_id=contexto.usuario.id,
                registrado_en=ahora,
            )
        )
    reaplicado = await aplicar_saldo_a_favor(uow, conjunto_id, cuenta.unidad_id, hoy, ahora)
    await recalcular_estado_cartera(uow, conjunto_id, cuenta.unidad_id, hoy)
    # La unidad debe menos: un certificado de deuda emitido desde la cuenta ya no es cierto.
    certificados = await _anular_certificados(
        uow,
        conjunto_id,
        cuenta.unidad_id,
        cuenta.fecha_emision,
        TipoCertificado.CERTIFICADO_DEUDA,
        f"se anuló la cuenta de cobro {numero} ({cuenta.periodo})",
        {"cuentaCobroId": str(cuenta.id)},
        ahora,
    )
    await uow.documentos_generados.encolar_trabajo(
        conjunto_id, TipoDocumentoGenerado.CUENTA_COBRO, cuenta.id, True, ahora
    )
    await uow.auditoria.registrar(
        EventoAuditoria(
            accion="ANULAR_CUENTA_COBRO",
            entidad="cuenta_cobro",
            entidad_id=str(cuenta.id),
            usuario_id=contexto.usuario.id,
            conjunto_id=conjunto_id,
            datos={
                "unidadId": str(cuenta.unidad_id),
                "cuenta": numero,
                "periodo": cuenta.periodo,
                "valorCapital": cuenta.valor_capital,
                "valorInteresMora": cuenta.valor_interes_mora,
                "motivo": motivo_limpio,
                "liberadoASaldoAFavor": sum(a.monto for a in activas),
                "saldoAFavorReaplicado": reaplicado,
                "cargosParqueaderoLiberados": cargos,
                "multasLiberadas": multas,
                "aporteFondoReversado": fondo.aporte_fondo,
                "saldoFondoResultante": fondo.saldo_fondo_resultante,
                "certificadosAnulados": certificados,
            },
        )
    )
    await _avisar_organos(
        uow,
        notificaciones,
        conjunto_id,
        AvisoInmediato(
            tipo="CUENTA_COBRO_ANULADA",
            titulo=f"Cuenta de cobro anulada de {cuenta.unidad_etiqueta}",
            cuerpo=(
                f"{contexto.usuario.nombre_completo} anuló la cuenta {numero} ({cuenta.periodo}) "
                f"por {pesos(cuenta.valor_total)}. Motivo: {extracto(motivo_limpio)}"
            ),
            ruta="/admin/cartera?pestana=cuentas",
            etiqueta=f"cuenta-anulada-{cuenta.id}",
        ),
    )
    if fondo.fondo_queda_negativo:
        await notificaciones.notificar_rol(
            uow,
            conjunto_id,
            Rol.CONSEJO,
            AvisoInmediato(
                tipo="FONDO_IMPREVISTOS_NEGATIVO",
                titulo="El fondo de imprevistos quedó en negativo",
                cuerpo=(
                    f"Al anular la cuenta {numero} de {cuenta.unidad_etiqueta} se reversó su "
                    f"aporte de {pesos(fondo.aporte_fondo)}. El fondo pasó de "
                    f"{pesos(fondo.saldo_fondo)} a {pesos(fondo.saldo_fondo_resultante)}."
                ),
                ruta="/admin/cartera?pestana=fondo",
                etiqueta=f"fondo-negativo-{cuenta.id}",
            ),
        )
    await notificar_anulaciones(uow, avisos, conjunto_id, ahora)
    await publicar_cambio(uow, conjunto_id, {cuenta.unidad_id})
    anulada = await uow.cuentas_cobro.por_id(conjunto_id, cuenta.id)
    if anulada is None:
        raise NoEncontrado("CUENTA_NO_ENCONTRADA", "La cuenta de cobro no existe")
    return anulada


async def url_soporte(
    uow: UnidadDeTrabajo, almacen: AlmacenArchivos, contexto: ContextoConjunto, pago_id: UUID
) -> str:
    """Soporte de la anulación (la devolución): lo ve quien ve el pago."""
    pago = await obtener_pago(uow, contexto, pago_id)
    if pago.soporte_anulacion_archivo_id is None:
        raise NoEncontrado("SIN_SOPORTE", "La anulación del pago no tiene soporte")
    return await url_de(
        almacen, await uow.archivos.por_id(contexto.conjunto_id, pago.soporte_anulacion_archivo_id)
    )
