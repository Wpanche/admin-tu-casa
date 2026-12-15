"""Pagos de cuotas de administración (README, sección 6.4).

- Comprobante y llave Bre-B: el residente registra el pago, que queda EN_REVISION y no
  descuenta saldo hasta que el ADMIN lo aprueba (idealmente contra el extracto).
- Wompi: checkout desde la app; el webhook confirma el pago, que se aprueba e imputa solo.
- Efectivo: lo registra el ADMIN y queda aprobado.
- Al aprobar, en una sola transacción: imputación (intereses → capital, cuenta más antigua
  primero), saldo a favor, estado de cartera, recibo PDF, auditoría y anulación de los
  certificados con fecha de corte igual o posterior a la fecha del pago.
"""

import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from uuid import UUID

from app.application.archivos import PDF_O_IMAGEN, guardar_archivo, url_de
from app.application.avisos import Avisos, pesos
from app.application.cartera import (
    ROLES_LECTURA,
    exigir_acceso_cartera,
    exigir_admin,
    exigir_cuenta_visible,
    exigir_finanzas_de,
    exigir_pago_visible,
    imputar_pago,
    pago_visible_desde,
    periodo_visible_desde,
    publicar_cambio,
    recalcular_estado_cartera,
    unidades_con_finanzas,
)
from app.application.cobros import Pasarela, ReceptorTransaccion, cuenta_wompi
from app.application.notificaciones import ServicioNotificaciones
from app.core.errores import Conflicto, DatosInvalidos, NoEncontrado
from app.domain.cartera import AplicacionPago, NuevoPagoCuota, PagoCuota
from app.domain.entidades import ContextoConjunto, EventoAuditoria
from app.domain.enums import (
    CanalCuotas,
    CanalPagoCuota,
    EstadoPagoCuota,
    MetodoPagoCuota,
    NaturalezaMovimiento,
    Rol,
    TipoDocumentoGenerado,
)
from app.domain.parqueaderos import ConfiguracionRecaudo
from app.domain.puertos import (
    AlmacenArchivos,
    AvisoInmediato,
    EstadoTransaccion,
    FiltroPagos,
    Reloj,
    TransaccionWompi,
    UnidadDeTrabajo,
)

PREFIJO_REFERENCIA = "cuota-"
_CENTAVOS = 100
_MAX_REFERENCIA = 60
# Tope de un pago registrado a mano: diez mil millones de pesos. Por encima es un error de
# digitación (y más allá del rango de la base daría un error del servidor).
MONTO_MAXIMO = 10_000_000_000
# Un pago manual no puede tener fecha de hace más de un año: cambiaría la mora ya liquidada.
_DIAS_ATRAS_MAXIMO = 365
# Un enlace de Wompi sin usar se reutiliza durante este tiempo si se pide otro por el mismo
# valor: cada clic en «Pagar en línea» no deja un pago pendiente nuevo (ni dos checkouts).
_MINUTOS_REUSO_ENLACE = 30
_ESTADO_POR_TRANSACCION = {
    EstadoTransaccion.DECLINED: EstadoPagoCuota.RECHAZADO,
    EstadoTransaccion.ERROR: EstadoPagoCuota.RECHAZADO,
    EstadoTransaccion.VOIDED: EstadoPagoCuota.ANULADO,
}
_METODO_WOMPI = {
    "NEQUI": MetodoPagoCuota.NEQUI,
    "PSE": MetodoPagoCuota.PSE,
    "CARD": MetodoPagoCuota.TARJETA,
    "DAVIPLATA": MetodoPagoCuota.DAVIPLATA,
    "BANCOLOMBIA_BNPL": MetodoPagoCuota.OTRO,
}


async def _exigir_canal(
    uow: UnidadDeTrabajo, conjunto_id: UUID, canal: CanalCuotas
) -> ConfiguracionRecaudo:
    recaudo = await uow.configuracion_recaudo.obtener(conjunto_id)
    if not _canal_habilitado(recaudo, canal):
        raise Conflicto("CANAL_NO_HABILITADO", "El conjunto no tiene habilitado este canal de pago")
    return recaudo


def _validar_pago(monto: int, fecha_pago: date, hoy: date) -> None:
    if monto <= 0:
        raise DatosInvalidos("MONTO_INVALIDO", "El monto debe ser mayor que cero")
    if monto > MONTO_MAXIMO:
        raise DatosInvalidos(
            "MONTO_INVALIDO", f"El monto no puede superar {pesos(MONTO_MAXIMO)}; revisa el valor"
        )
    if fecha_pago > hoy:
        raise DatosInvalidos("FECHA_FUTURA", "La fecha del pago no puede ser futura")
    if fecha_pago < hoy - timedelta(days=_DIAS_ATRAS_MAXIMO):
        raise DatosInvalidos(
            "FECHA_MUY_ANTIGUA", "La fecha del pago no puede ser de hace más de un año"
        )


async def _exigir_no_duplicado(
    uow: UnidadDeTrabajo,
    conjunto_id: UUID,
    datos: "DatosPagoManual",
    referencia: str | None,
    *,
    misma_fecha: bool,
) -> None:
    """Un pago aprobado o en revisión de la misma unidad, por el mismo monto y con la misma
    referencia (o, en efectivo, del mismo día) es casi siempre el mismo pago registrado dos veces
    (doble clic, o dos copropietarios que reportan la misma transferencia). Se pide confirmarlo:
    anular un pago aprobado es un reverso que queda en la auditoría y se avisa a los órganos."""
    if datos.confirmar_duplicado:
        return
    previo = await uow.pagos_cuota.posible_duplicado(
        conjunto_id,
        datos.unidad_id,
        datos.monto,
        referencia,
        datos.fecha_pago if misma_fecha else None,
    )
    if previo is not None:
        estado = "aprobado" if previo.estado == EstadoPagoCuota.APROBADO else "en revisión"
        raise Conflicto(
            "PAGO_POSIBLEMENTE_DUPLICADO",
            f"Ya hay un pago {estado} de {previo.unidad_etiqueta} por {pesos(previo.monto)} del "
            f"{previo.fecha_pago:%d/%m/%Y}"
            + (f" con la referencia {previo.referencia}" if previo.referencia else "")
            + ". Si de verdad es otro pago, confírmalo para registrarlo.",
        )


def _referencia(parametro: str, valor: str | None, *, obligatoria: bool) -> str | None:
    limpia = (valor or "").strip()
    if not limpia:
        if obligatoria:
            raise DatosInvalidos("REFERENCIA_REQUERIDA", f"Indica {parametro}")
        return None
    if len(limpia) > _MAX_REFERENCIA:
        raise DatosInvalidos(
            "REFERENCIA_INVALIDA", f"{parametro}: máximo {_MAX_REFERENCIA} caracteres"
        )
    return limpia


async def _cuenta_de_unidad(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, unidad_id: UUID, cuenta_id: UUID | None
) -> UUID | None:
    """La cuenta elegida debe ser de la unidad y visible para quien paga (el arrendatario no
    elige una deuda anterior a su arriendo)."""
    if cuenta_id is None:
        return None
    cuenta = await uow.cuentas_cobro.por_id(contexto.conjunto_id, cuenta_id)
    if cuenta is None or cuenta.unidad_id != unidad_id:
        raise NoEncontrado("CUENTA_NO_ENCONTRADA", "La cuenta de cobro no existe")
    if cuenta.anulada:
        raise Conflicto("CUENTA_ANULADA", "La cuenta de cobro está anulada: no se paga")
    if not contexto.tiene_rol(Rol.ADMIN):
        await exigir_cuenta_visible(uow, contexto, cuenta)
    return cuenta_id


async def _imputar_desde(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, unidad_id: UUID
) -> str | None:
    """Primer periodo al que se imputa el pago de quien lo registra: el arrendatario y su
    familiar, desde el inicio del arriendo; los demás, sin límite. Se fija al registrar: al
    aprobar, el arriendo pudo haber terminado."""
    if contexto.tiene_rol(Rol.ADMIN):
        return None
    return await periodo_visible_desde(uow, contexto, unidad_id)


def _exigir_pagador(contexto: ContextoConjunto, unidad_id: UUID) -> None:
    """Pagan los residentes con acceso a las finanzas de la unidad, o el ADMIN."""
    if contexto.tiene_rol(Rol.ADMIN):
        return
    if unidad_id not in unidades_con_finanzas(contexto):
        raise NoEncontrado("UNIDAD_NO_ENCONTRADA", "La unidad no existe")


# -- registro por el residente --------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class DatosPagoManual:
    unidad_id: UUID
    monto: int
    fecha_pago: date
    metodo: MetodoPagoCuota
    referencia: str | None
    cuenta_cobro_id: UUID | None
    # Quien registra ya vio el aviso de posible duplicado y confirma que es otro pago.
    confirmar_duplicado: bool = False


@dataclass(frozen=True, slots=True)
class Soporte:
    nombre: str
    contenido: bytes
    max_bytes: int


@dataclass(frozen=True, slots=True)
class MediosPagoCuota:
    """Canales con que el residente paga su cuota y la llave Bre-B a la que transfiere."""

    canales: tuple[CanalCuotas, ...]
    llave: str | None
    titular: str | None
    banco: str | None


def _canal_habilitado(recaudo: ConfiguracionRecaudo, canal: CanalCuotas) -> bool:
    return canal in recaudo.canales_cuotas and (
        (canal != CanalCuotas.WOMPI or recaudo.wompi_activo)
        and (canal != CanalCuotas.LLAVE_BRE_B or recaudo.breb_activo)
    )


async def medios_de_pago(uow: UnidadDeTrabajo, conjunto_id: UUID) -> MediosPagoCuota:
    recaudo = await uow.configuracion_recaudo.obtener(conjunto_id)
    canales = tuple(c for c in CanalCuotas if _canal_habilitado(recaudo, c))
    con_llave = CanalCuotas.LLAVE_BRE_B in canales
    return MediosPagoCuota(
        canales=canales,
        llave=recaudo.breb_llave if con_llave else None,
        titular=recaudo.breb_titular if con_llave else None,
        banco=recaudo.breb_banco if con_llave else None,
    )


async def _avisar_revision(
    uow: UnidadDeTrabajo,
    notificaciones: ServicioNotificaciones,
    contexto: ContextoConjunto,
    pago: PagoCuota,
) -> None:
    """El pago queda en revisión: la administración debe verificarlo contra el banco."""
    await notificaciones.notificar_rol(
        uow,
        contexto.conjunto_id,
        Rol.ADMIN,
        AvisoInmediato(
            tipo="PAGO_POR_REVISAR",
            titulo=f"Pago por revisar de {pago.unidad_etiqueta}",
            cuerpo=f"{pesos(pago.monto)} · {contexto.usuario.nombre_completo}",
            ruta="/admin/cartera?pestana=pagos",
            etiqueta=f"pago-{pago.id}",
        ),
    )


async def registrar_comprobante(
    uow: UnidadDeTrabajo,
    almacen: AlmacenArchivos,
    notificaciones: ServicioNotificaciones,
    reloj: Reloj,
    hoy: date,
    contexto: ContextoConjunto,
    datos: DatosPagoManual,
    soporte: Soporte,
) -> PagoCuota:
    """Transferencia o consignación tradicional con su soporte: queda en revisión."""
    conjunto_id = contexto.conjunto_id
    _exigir_pagador(contexto, datos.unidad_id)
    await _exigir_canal(uow, conjunto_id, CanalCuotas.COMPROBANTE)
    _validar_pago(datos.monto, datos.fecha_pago, hoy)
    if datos.metodo not in {
        MetodoPagoCuota.TRANSFERENCIA,
        MetodoPagoCuota.CONSIGNACION,
        MetodoPagoCuota.PSE,
        MetodoPagoCuota.OTRO,
    }:
        raise DatosInvalidos("METODO_INVALIDO", "Método no válido para un comprobante")
    referencia = _referencia("la referencia", datos.referencia, obligatoria=False)
    cuenta_id = await _cuenta_de_unidad(uow, contexto, datos.unidad_id, datos.cuenta_cobro_id)
    await _exigir_no_duplicado(uow, conjunto_id, datos, referencia, misma_fecha=False)
    archivo = await guardar_archivo(
        uow,
        almacen,
        conjunto_id,
        contexto.usuario.id,
        "comprobantes",
        soporte.nombre,
        soporte.contenido,
        PDF_O_IMAGEN,
        soporte.max_bytes,
        # Comprobante de pago (soporte contable): se guarda tal como se recibió.
        conservar_original=True,
    )
    pago = await uow.pagos_cuota.crear(
        NuevoPagoCuota(
            conjunto_id=conjunto_id,
            unidad_id=datos.unidad_id,
            cuenta_cobro_id=cuenta_id,
            registrado_por_id=contexto.usuario.id,
            monto=datos.monto,
            canal=CanalPagoCuota.COMPROBANTE,
            metodo=datos.metodo,
            referencia=referencia,
            comprobante_archivo_id=archivo.id,
            estado=EstadoPagoCuota.EN_REVISION,
            fecha_pago=datos.fecha_pago,
            creado_en=reloj.ahora(),
            imputar_desde_periodo=await _imputar_desde(uow, contexto, datos.unidad_id),
        )
    )
    await _avisar_revision(uow, notificaciones, contexto, pago)
    await publicar_cambio(uow, conjunto_id, {datos.unidad_id})
    return pago


async def registrar_pago_llave(
    uow: UnidadDeTrabajo,
    almacen: AlmacenArchivos,
    notificaciones: ServicioNotificaciones,
    reloj: Reloj,
    hoy: date,
    contexto: ContextoConjunto,
    datos: DatosPagoManual,
    soporte: Soporte | None,
) -> PagoCuota:
    """Transferencia a la llave Bre-B del conjunto con la referencia de la unidad: queda en
    revisión hasta conciliarse contra el extracto."""
    conjunto_id = contexto.conjunto_id
    _exigir_pagador(contexto, datos.unidad_id)
    await _exigir_canal(uow, conjunto_id, CanalCuotas.LLAVE_BRE_B)
    _validar_pago(datos.monto, datos.fecha_pago, hoy)
    referencia = _referencia(
        "la referencia de la transferencia", datos.referencia, obligatoria=True
    )
    cuenta_id = await _cuenta_de_unidad(uow, contexto, datos.unidad_id, datos.cuenta_cobro_id)
    await _exigir_no_duplicado(uow, conjunto_id, datos, referencia, misma_fecha=False)
    archivo_id = None
    if soporte is not None:
        archivo = await guardar_archivo(
            uow,
            almacen,
            conjunto_id,
            contexto.usuario.id,
            "comprobantes",
            soporte.nombre,
            soporte.contenido,
            PDF_O_IMAGEN,
            soporte.max_bytes,
            conservar_original=True,
        )
        archivo_id = archivo.id
    pago = await uow.pagos_cuota.crear(
        NuevoPagoCuota(
            conjunto_id=conjunto_id,
            unidad_id=datos.unidad_id,
            cuenta_cobro_id=cuenta_id,
            registrado_por_id=contexto.usuario.id,
            monto=datos.monto,
            canal=CanalPagoCuota.LLAVE_BRE_B,
            metodo=MetodoPagoCuota.BRE_B,
            referencia=referencia,
            comprobante_archivo_id=archivo_id,
            estado=EstadoPagoCuota.EN_REVISION,
            fecha_pago=datos.fecha_pago,
            creado_en=reloj.ahora(),
            imputar_desde_periodo=await _imputar_desde(uow, contexto, datos.unidad_id),
        )
    )
    await _avisar_revision(uow, notificaciones, contexto, pago)
    await publicar_cambio(uow, conjunto_id, {datos.unidad_id})
    return pago


async def registrar_efectivo(
    uow: UnidadDeTrabajo,
    reloj: Reloj,
    hoy: date,
    contexto: ContextoConjunto,
    datos: DatosPagoManual,
) -> PagoCuota:
    """Pago en efectivo recibido en la administración: lo registra el ADMIN y queda aprobado."""
    exigir_admin(contexto)
    conjunto_id = contexto.conjunto_id
    _validar_pago(datos.monto, datos.fecha_pago, hoy)
    if await uow.unidades.por_id(conjunto_id, datos.unidad_id) is None:
        raise NoEncontrado("UNIDAD_NO_ENCONTRADA", "La unidad no existe")
    cuenta_id = await _cuenta_de_unidad(uow, contexto, datos.unidad_id, datos.cuenta_cobro_id)
    referencia = _referencia("la referencia", datos.referencia, obligatoria=False)
    await _exigir_no_duplicado(uow, conjunto_id, datos, referencia, misma_fecha=True)
    ahora = reloj.ahora()
    pago = await uow.pagos_cuota.crear(
        NuevoPagoCuota(
            conjunto_id=conjunto_id,
            unidad_id=datos.unidad_id,
            cuenta_cobro_id=cuenta_id,
            registrado_por_id=contexto.usuario.id,
            monto=datos.monto,
            canal=CanalPagoCuota.EFECTIVO,
            metodo=MetodoPagoCuota.EFECTIVO,
            referencia=referencia,
            comprobante_archivo_id=None,
            estado=EstadoPagoCuota.EN_REVISION,
            fecha_pago=datos.fecha_pago,
            creado_en=ahora,
        )
    )
    return await aprobar(uow, pago, hoy, ahora, contexto.usuario.id)


# -- aprobación e imputación ------------------------------------------------------------------


async def aprobar(
    uow: UnidadDeTrabajo, pago: PagoCuota, hoy: date, ahora: datetime, usuario_id: UUID | None
) -> PagoCuota:
    """Aprueba e imputa el pago en la transacción en curso."""
    conjunto_id = pago.conjunto_id
    sobrante = await imputar_pago(uow, pago, pago.monto, pago.fecha_pago, hoy, ahora)
    numero = await uow.pagos_cuota.aprobar(conjunto_id, pago.id, usuario_id, hoy.year, ahora)
    await recalcular_estado_cartera(uow, conjunto_id, pago.unidad_id, hoy)
    await _anular_certificados_afectados(uow, pago, ahora)
    await uow.documentos_generados.encolar_trabajo(
        conjunto_id, TipoDocumentoGenerado.RECIBO_PAGO, pago.id, True, ahora
    )
    await uow.auditoria.registrar(
        EventoAuditoria(
            accion="APROBAR_PAGO_CUOTA",
            entidad="pago_cuota",
            entidad_id=str(pago.id),
            usuario_id=usuario_id,
            conjunto_id=conjunto_id,
            datos={
                "unidadId": str(pago.unidad_id),
                "monto": pago.monto,
                "canal": str(pago.canal),
                "fechaPago": pago.fecha_pago.isoformat(),
                "saldoAFavor": sobrante,
                "recibo": f"{hoy.year}-{numero}",
            },
        )
    )
    await publicar_cambio(uow, conjunto_id, {pago.unidad_id})
    actualizado = await uow.pagos_cuota.por_id(conjunto_id, pago.id)
    if actualizado is None:
        raise NoEncontrado("PAGO_NO_ENCONTRADO", "El pago no existe")
    return actualizado


async def _anular_certificados_afectados(
    uow: UnidadDeTrabajo, pago: PagoCuota, ahora: datetime
) -> None:
    """Un pago con fecha igual o anterior al corte cambia lo certificado: se anula y se avisa."""
    afectados = await uow.certificados.emitidos_desde(
        pago.conjunto_id, pago.unidad_id, pago.fecha_pago
    )
    for certificado in afectados:
        motivo = f"se aprobó un pago del {pago.fecha_pago:%d/%m/%Y}, anterior a la fecha de corte"
        await uow.certificados.anular(pago.conjunto_id, certificado.id, motivo, ahora)
        await uow.auditoria.registrar(
            EventoAuditoria(
                accion="ANULAR_CERTIFICADO",
                entidad="certificado_cartera",
                entidad_id=str(certificado.id),
                usuario_id=None,
                conjunto_id=pago.conjunto_id,
                datos={"motivo": motivo, "pagoId": str(pago.id)},
            )
        )


async def notificar_anulaciones(
    uow: UnidadDeTrabajo, avisos: Avisos, conjunto_id: UUID, desde: datetime
) -> None:
    """Avisa a quien pidió cada certificado anulado desde ``desde``."""
    conjunto = await uow.conjuntos.por_id(conjunto_id)
    if conjunto is None:
        return
    for certificado in await uow.certificados.listar(conjunto_id):
        if certificado.anulado_en is None or certificado.anulado_en < desde:
            continue
        usuario = await uow.usuarios.por_id(certificado.solicitado_por_id)
        if usuario is not None:
            await avisos.certificado_anulado(uow, conjunto, certificado, usuario.email)


async def _pago_en_revision(uow: UnidadDeTrabajo, conjunto_id: UUID, pago_id: UUID) -> PagoCuota:
    pago = await uow.pagos_cuota.por_id(conjunto_id, pago_id, bloquear=True)
    if pago is None:
        raise NoEncontrado("PAGO_NO_ENCONTRADO", "El pago no existe")
    if pago.estado != EstadoPagoCuota.EN_REVISION:
        raise Conflicto("PAGO_YA_RESUELTO", "El pago ya fue resuelto")
    return pago


async def aprobar_pago(
    uow: UnidadDeTrabajo,
    reloj: Reloj,
    avisos: Avisos,
    hoy: date,
    contexto: ContextoConjunto,
    pago_id: UUID,
    movimiento_id: UUID | None,
) -> PagoCuota:
    """El ADMIN aprueba un pago en revisión, opcionalmente ligado a su movimiento bancario."""
    exigir_admin(contexto)
    conjunto_id = contexto.conjunto_id
    pago = await _pago_en_revision(uow, conjunto_id, pago_id)
    ahora = reloj.ahora()
    if movimiento_id is not None:
        movimiento = await uow.extractos.por_id(conjunto_id, movimiento_id, bloquear=True)
        if movimiento is None:
            raise NoEncontrado("MOVIMIENTO_NO_ENCONTRADO", "El movimiento bancario no existe")
        if movimiento.naturaleza != NaturalezaMovimiento.CREDITO:
            raise Conflicto("MOVIMIENTO_DEBITO", "Un pago solo se liga a un crédito del extracto")
        if movimiento.conciliado:
            raise Conflicto(
                "MOVIMIENTO_CONCILIADO", "El movimiento ya está conciliado con otro pago"
            )
        if movimiento.valor != pago.monto:
            raise Conflicto("VALOR_NO_COINCIDE", "El valor del movimiento no coincide con el pago")
        await uow.pagos_cuota.vincular_movimiento(conjunto_id, pago.id, movimiento_id)
        await uow.extractos.marcar_conciliado(conjunto_id, movimiento_id)
    aprobado = await aprobar(uow, pago, hoy, ahora, contexto.usuario.id)
    await notificar_anulaciones(uow, avisos, conjunto_id, ahora)
    return aprobado


async def rechazar_pago(
    uow: UnidadDeTrabajo,
    reloj: Reloj,
    avisos: Avisos,
    contexto: ContextoConjunto,
    pago_id: UUID,
    observacion: str,
) -> PagoCuota:
    exigir_admin(contexto)
    conjunto_id = contexto.conjunto_id
    motivo = observacion.strip()
    if not motivo:
        raise DatosInvalidos("OBSERVACION_REQUERIDA", "Indica el motivo del rechazo")
    pago = await _pago_en_revision(uow, conjunto_id, pago_id)
    ahora = reloj.ahora()
    await uow.pagos_cuota.resolver(
        conjunto_id, pago.id, EstadoPagoCuota.RECHAZADO, contexto.usuario.id, motivo, ahora
    )
    await uow.auditoria.registrar(
        EventoAuditoria(
            accion="RECHAZAR_PAGO_CUOTA",
            entidad="pago_cuota",
            entidad_id=str(pago.id),
            usuario_id=contexto.usuario.id,
            conjunto_id=conjunto_id,
            datos={"monto": pago.monto, "motivo": motivo},
        )
    )
    rechazado = await uow.pagos_cuota.por_id(conjunto_id, pago.id)
    if rechazado is None:
        raise NoEncontrado("PAGO_NO_ENCONTRADO", "El pago no existe")
    conjunto = await uow.conjuntos.por_id(conjunto_id)
    if conjunto is not None and pago.registrado_por_id is not None:
        usuario = await uow.usuarios.por_id(pago.registrado_por_id)
        if usuario is not None:
            await avisos.pago_rechazado(uow, conjunto, rechazado, usuario.email)
    await publicar_cambio(uow, conjunto_id, {pago.unidad_id})
    return rechazado


# -- Wompi ------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class EnlacePagoCuota:
    pago: PagoCuota
    url: str
    expira: datetime


async def iniciar_pago_wompi(
    uow: UnidadDeTrabajo,
    reloj: Reloj,
    pasarela: Pasarela,
    hoy: date,
    contexto: ContextoConjunto,
    unidad_id: UUID,
    cuenta_id: UUID | None,
    url_retorno: str,
) -> EnlacePagoCuota:
    """Checkout de Wompi por el saldo de una cuenta o por todo el saldo de la unidad."""
    conjunto_id = contexto.conjunto_id
    _exigir_pagador(contexto, unidad_id)
    await _exigir_canal(uow, conjunto_id, CanalCuotas.WOMPI)
    cuentas = await uow.cuentas_cobro.con_saldo_de_unidad(conjunto_id, unidad_id)
    if cuenta_id is not None:
        cuentas = [c for c in cuentas if c.id == cuenta_id]
        if not cuentas:
            raise NoEncontrado("CUENTA_NO_ENCONTRADA", "La cuenta no existe o ya está pagada")
    imputar_desde = await _imputar_desde(uow, contexto, unidad_id)
    if imputar_desde is not None:
        # El arrendatario paga en línea solo lo que ve: las cuentas desde su arriendo.
        cuentas = [c for c in cuentas if c.periodo >= imputar_desde]
    monto = sum(c.saldo_pendiente for c in cuentas)
    if monto <= 0:
        raise Conflicto("SIN_SALDO", "No hay saldo pendiente por pagar")
    cuenta = await cuenta_wompi(uow, pasarela.secretos, conjunto_id)
    ahora = reloj.ahora()
    vigencia = timedelta(minutes=min(_MINUTOS_REUSO_ENLACE, pasarela.minutos_enlace))
    previo = await uow.pagos_cuota.pendiente_pasarela_reciente(
        conjunto_id, unidad_id, monto, ahora - vigencia
    )
    if previo is not None and previo.referencia_pasarela is not None:
        if previo.id_externo is not None:
            # Ya hay una transacción en curso con ese enlace (un PSE que el banco no confirma):
            # abrir otro checkout podría cobrar dos veces.
            raise Conflicto(
                "PAGO_EN_PROCESO",
                "Ya tienes un pago en línea en proceso por este valor; espera la confirmación "
                "del banco antes de intentarlo de nuevo",
            )
        expira = (previo.creado_en + timedelta(minutes=pasarela.minutos_enlace)).astimezone(
            ahora.tzinfo
        )
        url = pasarela.wompi.url_checkout(
            cuenta,
            previo.referencia_pasarela,
            monto * _CENTAVOS,
            f"{url_retorno.rstrip('/')}/cartera/pagos/{previo.id}",
            expira,
        )
        return EnlacePagoCuota(pago=previo, url=url, expira=expira)
    referencia = f"{PREFIJO_REFERENCIA}{uuid.uuid4().hex}"
    pago = await uow.pagos_cuota.crear(
        NuevoPagoCuota(
            conjunto_id=conjunto_id,
            unidad_id=unidad_id,
            cuenta_cobro_id=cuenta_id,
            registrado_por_id=contexto.usuario.id,
            monto=monto,
            canal=CanalPagoCuota.WOMPI,
            metodo=MetodoPagoCuota.OTRO,
            referencia=None,
            comprobante_archivo_id=None,
            estado=EstadoPagoCuota.PENDIENTE_PASARELA,
            fecha_pago=hoy,
            creado_en=ahora,
            referencia_pasarela=referencia,
            wompi_modo=cuenta.modo,
            imputar_desde_periodo=imputar_desde,
        )
    )
    expira = ahora + timedelta(minutes=pasarela.minutos_enlace)
    url = pasarela.wompi.url_checkout(
        cuenta,
        referencia,
        monto * _CENTAVOS,
        f"{url_retorno.rstrip('/')}/cartera/pagos/{pago.id}",
        expira,
    )
    return EnlacePagoCuota(pago=pago, url=url, expira=expira)


async def _aplicar_transaccion(
    uow: UnidadDeTrabajo, reloj: Reloj, hoy: date, pago: PagoCuota, transaccion: TransaccionWompi
) -> PagoCuota:
    if transaccion.referencia != pago.referencia_pasarela or (
        transaccion.monto_centavos != pago.monto * _CENTAVOS
    ):
        raise Conflicto("TRANSACCION_NO_COINCIDE", "La transacción no coincide con el pago")
    if pago.estado != EstadoPagoCuota.PENDIENTE_PASARELA:
        return pago
    ahora = reloj.ahora()
    if transaccion.estado == EstadoTransaccion.APPROVED:
        await uow.pagos_cuota.registrar_transaccion(pago.conjunto_id, pago.id, transaccion.id)
        actualizado = await uow.pagos_cuota.por_id(pago.conjunto_id, pago.id)
        return await aprobar(uow, actualizado or pago, hoy, ahora, None)
    nuevo = _ESTADO_POR_TRANSACCION.get(transaccion.estado)
    if nuevo is None:
        # En curso (por ejemplo, un PSE que el banco no ha confirmado): se guarda la transacción
        # para que el enlace vencido no anule un pago que Wompi todavía puede aprobar.
        if pago.id_externo != transaccion.id:
            await uow.pagos_cuota.registrar_transaccion(pago.conjunto_id, pago.id, transaccion.id)
            return await uow.pagos_cuota.por_id(pago.conjunto_id, pago.id) or pago
        return pago
    await uow.pagos_cuota.registrar_transaccion(pago.conjunto_id, pago.id, transaccion.id)
    await uow.pagos_cuota.resolver(
        pago.conjunto_id, pago.id, nuevo, None, f"Wompi: {transaccion.estado.value}", ahora
    )
    await publicar_cambio(uow, pago.conjunto_id, {pago.unidad_id})
    return await uow.pagos_cuota.por_id(pago.conjunto_id, pago.id) or pago


def receptor_cuotas(reloj: Reloj, hoy: Callable[[], date]) -> ReceptorTransaccion:
    """Recibe del webhook de Wompi las transacciones de cuotas (referencia ``cuota-…``)."""

    async def recibir(
        uow: UnidadDeTrabajo, conjunto_id: UUID, transaccion: TransaccionWompi
    ) -> bool:
        if not transaccion.referencia.startswith(PREFIJO_REFERENCIA):
            return False
        pago = await uow.pagos_cuota.por_referencia_pasarela(transaccion.referencia, bloquear=True)
        if pago is None or pago.conjunto_id != conjunto_id:
            return False
        await _aplicar_transaccion(uow, reloj, hoy(), pago, transaccion)
        return True

    return recibir


async def consultar_pago_wompi(
    uow: UnidadDeTrabajo,
    reloj: Reloj,
    pasarela: Pasarela,
    hoy: date,
    contexto: ContextoConjunto,
    pago_id: UUID,
) -> PagoCuota:
    """Al volver del checkout, la app consulta el estado si el webhook aún no llega."""
    pago = await obtener_pago(uow, contexto, pago_id)
    if pago.estado != EstadoPagoCuota.PENDIENTE_PASARELA:
        return pago
    bloqueado = await uow.pagos_cuota.por_id(contexto.conjunto_id, pago_id, bloquear=True)
    return await _consultar_en_wompi(uow, reloj, pasarela, hoy, bloqueado or pago)


async def _consultar_en_wompi(
    uow: UnidadDeTrabajo, reloj: Reloj, pasarela: Pasarela, hoy: date, pago: PagoCuota
) -> PagoCuota:
    if pago.referencia_pasarela is None:
        return pago
    cuenta = await cuenta_wompi(uow, pasarela.secretos, pago.conjunto_id)
    if pago.id_externo is not None:
        transaccion: TransaccionWompi | None = await pasarela.wompi.consultar(
            cuenta, pago.id_externo
        )
    else:
        transaccion = await pasarela.wompi.transaccion_por_referencia(
            cuenta, pago.referencia_pasarela
        )
    if transaccion is None:
        return pago
    return await _aplicar_transaccion(uow, reloj, hoy, pago, transaccion)


async def conciliar_pagos_cuota_wompi(
    uow: UnidadDeTrabajo, reloj: Reloj, pasarela: Pasarela, hoy: date, ahora: datetime
) -> int:
    """Tarea periódica: consulta en Wompi los pagos de cuotas pendientes y anula los enlaces
    vencidos que nunca se usaron."""
    limite = ahora - timedelta(minutes=pasarela.minutos_enlace)
    revisados = 0
    for pago in await uow.pagos_cuota.pendientes_pasarela(ahora - timedelta(minutes=5)):
        bloqueado = await uow.pagos_cuota.por_id(pago.conjunto_id, pago.id, bloquear=True)
        if bloqueado is None or bloqueado.estado != EstadoPagoCuota.PENDIENTE_PASARELA:
            continue
        actualizado = await _consultar_en_wompi(uow, reloj, pasarela, hoy, bloqueado)
        if (
            actualizado.estado == EstadoPagoCuota.PENDIENTE_PASARELA
            and actualizado.id_externo is None
            and pago.creado_en < limite
        ):
            await uow.pagos_cuota.resolver(
                pago.conjunto_id, pago.id, EstadoPagoCuota.ANULADO, None, "Enlace vencido", ahora
            )
        revisados += 1
    return revisados


# -- consultas --------------------------------------------------------------------------------


async def obtener_pago(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, pago_id: UUID
) -> PagoCuota:
    """El pago (y su comprobante, recibo y aplicaciones) lo ven la administración, los órganos
    de control y quien ve las finanzas de la unidad; el arrendatario y su familiar, solo los
    pagos desde su arriendo o los que registraron ellos (404 en los demás)."""
    pago = await uow.pagos_cuota.por_id(contexto.conjunto_id, pago_id)
    if pago is None:
        raise NoEncontrado("PAGO_NO_ENCONTRADO", "El pago no existe")
    await exigir_pago_visible(uow, contexto, pago)
    return pago


async def listar_pagos(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, filtro: FiltroPagos
) -> list[PagoCuota]:
    exigir_acceso_cartera(contexto)
    if filtro.unidad_id is not None:
        exigir_finanzas_de(contexto, filtro.unidad_id)
    elif not contexto.tiene_rol(*ROLES_LECTURA):
        raise NoEncontrado("UNIDAD_NO_ENCONTRADA", "Indica la unidad")
    pagos = list(await uow.pagos_cuota.listar(contexto.conjunto_id, filtro))
    if filtro.unidad_id is None:
        return pagos
    desde = await periodo_visible_desde(uow, contexto, filtro.unidad_id)
    return [p for p in pagos if pago_visible_desde(p, desde, contexto.usuario.id)]


async def aplicaciones(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, pago_id: UUID
) -> list[AplicacionPago]:
    """Aplicaciones del pago; el arrendatario no ve las que fueron a cuentas anteriores a su
    arriendo (un pago del propietario pudo cubrir deudas viejas)."""
    pago = await obtener_pago(uow, contexto, pago_id)
    desde = await periodo_visible_desde(uow, contexto, pago.unidad_id)
    return [
        a
        for a in await uow.pagos_cuota.aplicaciones(pago.id)
        if desde is None or a.periodo >= desde
    ]


async def url_comprobante(
    uow: UnidadDeTrabajo, almacen: AlmacenArchivos, contexto: ContextoConjunto, pago_id: UUID
) -> str:
    pago = await obtener_pago(uow, contexto, pago_id)
    if pago.comprobante_archivo_id is None:
        raise NoEncontrado("SIN_COMPROBANTE", "El pago no tiene comprobante")
    return await url_de(
        almacen, await uow.archivos.por_id(contexto.conjunto_id, pago.comprobante_archivo_id)
    )
