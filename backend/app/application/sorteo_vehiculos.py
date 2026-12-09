"""Quién entra al sorteo de parqueaderos por vehículo (README, 6.33).

La unidad inscribe sus vehículos («solicita parqueadero») sin pasar del cupo de cada tipo que
fijaron la administración y el consejo. Al publicar el compromiso del sorteo, el sistema arma la
lista sin intervención manual: entra cada vehículo inscrito que está aprobado y tiene sus
documentos vigentes, dentro del cupo y, si el consejo activó la regla, de una unidad sin saldo
vencido. Los demás quedan fuera con su motivo, a la vista de la administración.
"""

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from uuid import UUID

from app.application.configuracion.coeficientes import etiqueta_unidad
from app.application.registros import faltantes
from app.domain.entidades import RequisitoVehiculo, Vehiculo
from app.domain.enums import EstadoVehiculo, MotivoFueraSorteo, TipoUnidad, TipoVehiculo
from app.domain.parqueaderos import ConfiguracionParqueaderos, VehiculoSorteo
from app.domain.puertos import UnidadDeTrabajo


@dataclass(frozen=True, slots=True)
class Inscrito:
    vehiculo: Vehiculo
    unidad_etiqueta: str
    # None: entra al sorteo.
    motivo: MotivoFueraSorteo | None
    # Documentos que faltan o están vencidos, cuando ese es el motivo.
    detalle: str | None = None

    @property
    def participa(self) -> bool:
        return self.motivo is None

    def para_sorteo(self) -> VehiculoSorteo:
        return VehiculoSorteo(self.vehiculo.id, self.vehiculo.unidad_id, self.vehiculo.tipo)


async def inscritos_sorteo(
    uow: UnidadDeTrabajo,
    conjunto_id: UUID,
    configuracion: ConfiguracionParqueaderos,
    hoy: date,
) -> list[Inscrito]:
    """Los vehículos inscritos de unidades activas, cada uno con su motivo si queda fuera."""
    unidades = {
        u.id: u
        for u in await uow.unidades.listar(conjunto_id)
        if u.activa and u.tipo != TipoUnidad.PARQUEADERO
    }
    morosos = (
        {m.unidad_id for m in await uow.cuentas_cobro.morosos(conjunto_id, hoy)}
        if configuracion.excluir_morosos_sorteo
        else set()
    )
    requisitos: dict[TipoVehiculo, Sequence[RequisitoVehiculo]] = {}
    contados: Counter[tuple[UUID, TipoVehiculo]] = Counter()
    inscritos: list[Inscrito] = []
    # Vienen por unidad, tipo y antigüedad: si el consejo bajó el cupo, quedan dentro los
    # vehículos inscritos primero.
    for vehiculo in await uow.vehiculos.solicitantes(conjunto_id):
        unidad = unidades.get(vehiculo.unidad_id)
        if unidad is None:
            continue
        contados[(unidad.id, vehiculo.tipo)] += 1
        motivo: MotivoFueraSorteo | None = None
        detalle: str | None = None
        if contados[(unidad.id, vehiculo.tipo)] > configuracion.cupo_sorteo(vehiculo.tipo):
            motivo = MotivoFueraSorteo.SUPERA_CUPO
        elif vehiculo.estado == EstadoVehiculo.PENDIENTE:
            motivo = MotivoFueraSorteo.POR_REVISAR
        elif vehiculo.estado == EstadoVehiculo.RECHAZADO:
            motivo = MotivoFueraSorteo.RECHAZADO
        else:
            if vehiculo.tipo not in requisitos:
                requisitos[vehiculo.tipo] = await uow.requisitos_vehiculo.listar(
                    conjunto_id, vehiculo.tipo
                )
            documentos = await uow.vehiculos.documentos(conjunto_id, vehiculo.id)
            if faltan := faltantes(requisitos[vehiculo.tipo], documentos, hoy):
                motivo = MotivoFueraSorteo.DOCUMENTOS_INCOMPLETOS
                detalle = ", ".join(faltan)
            elif unidad.id in morosos:
                motivo = MotivoFueraSorteo.SALDO_VENCIDO
        inscritos.append(
            Inscrito(
                vehiculo=vehiculo,
                unidad_etiqueta=etiqueta_unidad(unidad.torre_bloque, unidad.numero),
                motivo=motivo,
                detalle=detalle,
            )
        )
    return inscritos
