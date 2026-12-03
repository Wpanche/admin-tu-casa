"""Indicadores del tablero de inicio para la administración y los órganos de control.

Todos se calculan en el momento con los datos del conjunto; ninguno se guarda ni se estima.
"""

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from app.application.mantenimientos import exigir_lectura
from app.domain.comunidad import Poliza
from app.domain.entidades import ContextoConjunto
from app.domain.enums import EstadoSancion
from app.domain.puertos import UnidadDeTrabajo

_DIAS_POLIZA = 30
_CONVIVENCIA_ACTIVOS = frozenset(
    {
        EstadoSancion.ABIERTO,
        EstadoSancion.CITADO_A_DESCARGOS,
        EstadoSancion.EN_DECISION,
        EstadoSancion.SANCIONADO,
        EstadoSancion.EN_RECURSO,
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


def _vigentes(polizas: list[Poliza]) -> list[Poliza]:
    """La vigencia más reciente de cada póliza (tipo y número); las anteriores ya se renovaron.

    Un conjunto puede tener varias pólizas del mismo tipo con números distintos: cada una vence
    por su cuenta.
    """
    ultimas: dict[tuple[str, str], Poliza] = {}
    for poliza in polizas:
        clave = (poliza.datos.tipo, poliza.datos.numero)
        actual = ultimas.get(clave)
        if actual is None or poliza.datos.vence > actual.datos.vence:
            ultimas[clave] = poliza
    return list(ultimas.values())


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
    )
