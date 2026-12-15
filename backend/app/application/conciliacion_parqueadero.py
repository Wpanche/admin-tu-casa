"""Conciliación de los pagos de parqueadero por llave Bre-B contra el extracto bancario.

El guarda registra la transferencia del visitante con la referencia que muestra su celular y
el pago queda ``POR_CONCILIAR`` (Fase 4). El ADMIN importa el extracto (Fase 5) y liga cada
pago a su movimiento: mismo valor, fecha cercana y la referencia en la descripción. Con la
coincidencia, el pago pasa a ``APROBADO`` y el movimiento queda conciliado. Si la
transferencia nunca llegó, el ADMIN rechaza el pago con motivo y el cobro vuelve a quedar
pendiente (para cobrarlo, cargarlo a la unidad o exonerarlo).
"""

from dataclasses import dataclass
from uuid import UUID
from zoneinfo import ZoneInfo

from app.application.cartera import exigir_admin
from app.application.celdas_asignadas import publicar
from app.application.cobros import EVENTO_COBRO, bloquear_pago
from app.application.extractos import TOLERANCIA_DIAS
from app.core.errores import Conflicto, DatosInvalidos, NoEncontrado
from app.domain.cartera import MovimientoBancario, coincide_llave
from app.domain.entidades import ContextoConjunto, EventoAuditoria
from app.domain.enums import EstadoPago, MetodoPago, NaturalezaMovimiento
from app.domain.parqueaderos import Pago
from app.domain.puertos import LineaRecaudo, Reloj, UnidadDeTrabajo


@dataclass(frozen=True, slots=True)
class PagoLlaveConSugerencias:
    linea: LineaRecaudo
    sugeridos: tuple[MovimientoBancario, ...]


async def bandeja(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, zona_horaria: ZoneInfo
) -> list[PagoLlaveConSugerencias]:
    """Pagos por llave Bre-B pendientes, cada uno con los movimientos que coinciden."""
    exigir_admin(contexto)
    conjunto_id = contexto.conjunto_id
    lineas = await uow.cobros.pagos_por_conciliar(conjunto_id)
    if not lineas:
        return []
    movimientos = await uow.extractos.listar(
        conjunto_id, solo_pendientes=True, naturaleza=NaturalezaMovimiento.CREDITO
    )
    resultado = []
    for linea in lineas:
        pago = linea.pago
        if pago is None:
            continue
        fecha = pago.creado_en.astimezone(zona_horaria).date()
        sugeridos = tuple(m for m in movimientos if coincide_llave(pago, fecha, m, TOLERANCIA_DIAS))
        resultado.append(PagoLlaveConSugerencias(linea=linea, sugeridos=sugeridos))
    return resultado


async def conciliar(
    uow: UnidadDeTrabajo,
    reloj: Reloj,
    contexto: ContextoConjunto,
    pago_id: UUID,
    movimiento_id: UUID,
) -> Pago:
    """Liga el pago a su movimiento del extracto; el pago queda APROBADO."""
    exigir_admin(contexto)
    conjunto_id = contexto.conjunto_id
    pago = await uow.cobros.pago_por_id(conjunto_id, pago_id, bloquear=True)
    if pago is None or pago.metodo != MetodoPago.LLAVE_BRE_B:
        raise NoEncontrado("PAGO_NO_ENCONTRADO", "El pago por llave Bre-B no existe")
    if pago.estado != EstadoPago.POR_CONCILIAR:
        raise Conflicto("PAGO_YA_CONCILIADO", "El pago ya no está por conciliar")
    movimiento = await uow.extractos.por_id(conjunto_id, movimiento_id, bloquear=True)
    if movimiento is None:
        raise NoEncontrado("MOVIMIENTO_NO_ENCONTRADO", "El movimiento bancario no existe")
    if movimiento.naturaleza != NaturalezaMovimiento.CREDITO:
        raise Conflicto("MOVIMIENTO_DEBITO", "Un pago solo se liga a un crédito del extracto")
    if movimiento.conciliado:
        raise Conflicto("MOVIMIENTO_CONCILIADO", "El movimiento ya está conciliado con otro pago")
    if movimiento.valor != pago.monto:
        raise Conflicto("VALOR_NO_COINCIDE", "El valor del movimiento no coincide con el pago")
    ahora = reloj.ahora()
    await uow.cobros.conciliar_pago(conjunto_id, pago.id, movimiento.id, contexto.usuario.id, ahora)
    await uow.extractos.marcar_conciliado(conjunto_id, movimiento.id)
    await uow.auditoria.registrar(
        EventoAuditoria(
            accion="CONCILIAR_PAGO_PARQUEADERO",
            entidad="pago_parqueadero",
            entidad_id=str(pago.id),
            usuario_id=contexto.usuario.id,
            conjunto_id=conjunto_id,
            datos={
                "monto": pago.monto,
                "movimientoId": str(movimiento.id),
                "referencia": pago.referencia_transferencia,
            },
        )
    )
    conciliado = await uow.cobros.pago_por_id(conjunto_id, pago.id)
    if conciliado is None:
        raise NoEncontrado("PAGO_NO_ENCONTRADO", "El pago por llave Bre-B no existe")
    return conciliado


async def rechazar(
    uow: UnidadDeTrabajo,
    reloj: Reloj,
    contexto: ContextoConjunto,
    pago_id: UUID,
    motivo: str,
) -> Pago:
    """La transferencia no aparece en el extracto: el pago se rechaza y el cobro se reabre."""
    exigir_admin(contexto)
    conjunto_id = contexto.conjunto_id
    motivo = motivo.strip()
    if not motivo:
        raise DatosInvalidos("MOTIVO_REQUERIDO", "Indica el motivo del rechazo")
    previo = await uow.cobros.pago_por_id(conjunto_id, pago_id)
    if previo is None or previo.metodo != MetodoPago.LLAVE_BRE_B:
        raise NoEncontrado("PAGO_NO_ENCONTRADO", "El pago por llave Bre-B no existe")
    # Orden de bloqueo del módulo: ocupación → cobro → pago.
    pago, cobro = await bloquear_pago(uow, previo)
    if pago.estado != EstadoPago.POR_CONCILIAR:
        raise Conflicto("PAGO_YA_CONCILIADO", "El pago ya no está por conciliar")
    ahora = reloj.ahora()
    await uow.cobros.actualizar_pago(
        conjunto_id, pago.id, EstadoPago.RECHAZADO, None, ahora, desde=EstadoPago.POR_CONCILIAR
    )
    reabierto = await uow.cobros.reabrir(conjunto_id, cobro.id)
    await uow.auditoria.registrar(
        EventoAuditoria(
            accion="RECHAZAR_PAGO_PARQUEADERO",
            entidad="pago_parqueadero",
            entidad_id=str(pago.id),
            usuario_id=contexto.usuario.id,
            conjunto_id=conjunto_id,
            datos={
                "monto": pago.monto,
                "motivo": motivo,
                "referencia": pago.referencia_transferencia,
                "cobro": cobro.consecutivo,
                "cobroReabierto": reabierto,
            },
        )
    )
    await publicar(
        uow, conjunto_id, EVENTO_COBRO, {cobro.unidad_visitada_id}, {"cobroId": str(cobro.id)}
    )
    rechazado = await uow.cobros.pago_por_id(conjunto_id, pago.id)
    if rechazado is None:
        raise NoEncontrado("PAGO_NO_ENCONTRADO", "El pago por llave Bre-B no existe")
    return rechazado
