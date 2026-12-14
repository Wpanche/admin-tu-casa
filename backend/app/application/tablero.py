"""Indicadores del tablero de inicio para la administración y los órganos de control.

Todos se calculan en el momento con los datos del conjunto; ninguno se guarda ni se estima.
"""

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from app.application.mantenimientos import exigir_lectura
from app.domain.cartera import periodo_de
from app.domain.comunidad import Poliza
from app.domain.entidades import ContextoConjunto
from app.domain.enums import EstadoSancion
from app.domain.puertos import UnidadDeTrabajo

_DIAS_POLIZA = 30
# Un visitante sin salida registrada deja de contar como «dentro» pasado un día: portería no
# cierra sola las salidas olvidadas y el indicador no debe crecer para siempre.
_HORAS_VISITA_ABIERTA = 24
_CONVIVENCIA_ACTIVOS = frozenset(
    {
        EstadoSancion.ABIERTO,
        EstadoSancion.CITADO_A_DESCARGOS,
        EstadoSancion.EN_DECISION,
        EstadoSancion.SANCIONADO,
        EstadoSancion.EN_RECURSO,
        EstadoSancion.PENDIENTE_INSTANCIA,
    }
)


@dataclass(frozen=True, slots=True)
class Tablero:
    pqrs_abiertas: int
    pqrs_horas_promedio_respuesta: float | None
    accesos_hoy: int
    reservas_pendientes: int
    procesos_convivencia_activos: int
    polizas_vencidas: int
    polizas_por_vencer: int
    contratos_por_vencer: int
    mantenimientos_vencidos: int
    # Porcentaje recaudado del capital facturado en las cuentas de cobro del mes (0 a 100, la
    # misma base que los indicadores de cartera); None si en el mes no se han emitido cuentas.
    recaudo_mes_porcentaje: float | None = None
    visitantes_activos_ahora: int = 0
    # Reservas confirmadas de zonas comunes para hoy (las que portería espera).
    reservas_hoy: int = 0


def porcentaje_recaudo(cuentas: int, facturado: int, recaudado: int) -> float | None:
    """Sin cuentas emitidas no hay porcentaje; cuentas en cero (todo exonerado) cuentan como
    recaudadas."""
    if cuentas == 0:
        return None
    if facturado <= 0:
        return 100.0
    return round(min(100.0, max(0.0, recaudado * 100 / facturado)), 1)


def _vigentes(polizas: list[Poliza]) -> list[Poliza]:
    """Las pólizas que nadie ha renovado: la misma regla que usan las alertas de vencimiento
    (una póliza deja de contar cuando otra la reemplaza explícitamente). Un conjunto puede
    tener varias pólizas del mismo tipo: cada una vence por su cuenta."""
    return [p for p in polizas if not p.renovada]


async def indicadores(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, ahora_local: datetime
) -> Tablero:
    exigir_lectura(contexto)
    conjunto_id = contexto.conjunto_id
    hoy: date = ahora_local.date()
    inicio_dia = datetime.combine(hoy, time.min, tzinfo=ahora_local.tzinfo)
    pqrs = await uow.pqrs.resumen(conjunto_id)
    polizas = _vigentes(list(await uow.polizas.listar(conjunto_id)))
    contratos = [
        c
        for c in await uow.contratos.listar(conjunto_id)
        if c.terminado_en is None
        and c.datos.fin - timedelta(days=c.datos.dias_alerta) <= hoy <= c.datos.fin
    ]
    planes = [
        p
        for p in await uow.mantenimiento.planes(conjunto_id)
        if p.datos.activo and p.datos.proxima_fecha < hoy
    ]
    recaudo = await uow.cuentas_cobro.recaudo_periodo(conjunto_id, periodo_de(hoy))
    return Tablero(
        pqrs_abiertas=pqrs.abiertas + pqrs.en_proceso,
        pqrs_horas_promedio_respuesta=pqrs.horas_promedio_respuesta,
        accesos_hoy=await uow.accesos.contar(
            conjunto_id, inicio_dia, inicio_dia + timedelta(days=1)
        ),
        reservas_pendientes=await uow.reservas.pendientes(conjunto_id),
        procesos_convivencia_activos=len(
            await uow.convivencia.procesos(conjunto_id, None, _CONVIVENCIA_ACTIVOS)
        ),
        polizas_vencidas=sum(1 for p in polizas if p.datos.vence < hoy),
        polizas_por_vencer=sum(
            1 for p in polizas if hoy <= p.datos.vence <= hoy + timedelta(days=_DIAS_POLIZA)
        ),
        contratos_por_vencer=len(contratos),
        mantenimientos_vencidos=len(planes),
        recaudo_mes_porcentaje=porcentaje_recaudo(
            recaudo.cuentas, recaudo.facturado, recaudo.recaudado
        ),
        visitantes_activos_ahora=await uow.accesos.visitantes_dentro(
            conjunto_id, ahora_local - timedelta(hours=_HORAS_VISITA_ABIERTA)
        ),
        reservas_hoy=await uow.reservas.del_dia(conjunto_id, hoy),
    )
