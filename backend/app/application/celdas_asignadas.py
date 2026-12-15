"""Cierre de asignaciones de celdas y avisos en tiempo real de parqueaderos.

Vive aparte de ``parqueaderos`` para que lo usen los módulos que dan de baja vehículos
(``registros`` y ``terminacion``) sin un import circular: ``parqueaderos`` ya depende de
``registros``.
"""

from collections.abc import Iterable, Sequence
from datetime import datetime
from uuid import UUID

from app.domain.entidades import EventoAuditoria
from app.domain.enums import EstadoAvisoLlegada, EstadoPrestamo, OrigenAsignacion, Rol
from app.domain.parqueaderos import Asignacion
from app.domain.puertos import EventoTiempoReal, UnidadDeTrabajo

ROLES_PORTERIA = frozenset({Rol.GUARD, Rol.ADMIN})
# Evento de tiempo real del mapa de celdas.
EVENTO_CELDAS = "PARQUEADEROS"


async def publicar(
    uow: UnidadDeTrabajo,
    conjunto_id: UUID,
    tipo: str,
    unidad_ids: Iterable[UUID] = (),
    datos: dict[str, str] | None = None,
) -> None:
    """Avisa a portería, a la administración y a las unidades afectadas que algo cambió."""
    await uow.eventos.publicar(
        EventoTiempoReal(
            conjunto_id=conjunto_id,
            tipo=tipo,
            roles=ROLES_PORTERIA,
            unidad_ids=frozenset(unidad_ids),
            datos=datos,
        )
    )


async def terminar_asignacion(
    uow: UnidadDeTrabajo, conjunto_id: UUID, asignacion: Asignacion, cuando: datetime
) -> None:
    """Cierra la asignación con su préstamo y su aviso de llegada vigentes."""
    await uow.parqueaderos.terminar_asignacion(conjunto_id, asignacion.id, cuando)
    prestamo = await uow.ocupaciones.prestamo_activo(conjunto_id, asignacion.parqueadero_id)
    if prestamo is not None:
        await uow.ocupaciones.terminar_prestamo(
            conjunto_id, prestamo.id, EstadoPrestamo.CANCELADA, cuando
        )
    aviso = await uow.ocupaciones.aviso_vigente(conjunto_id, asignacion.parqueadero_id, cuando)
    if aviso is not None:
        await uow.ocupaciones.cambiar_estado_aviso(
            conjunto_id, aviso.id, EstadoAvisoLlegada.CANCELADO, None, cuando
        )


async def liberar_celdas_de_vehiculos_retirados(
    uow: UnidadDeTrabajo,
    actor_id: UUID | None,
    conjunto_id: UUID,
    vehiculo_ids: Sequence[UUID],
    motivo: str,
    ahora: datetime,
) -> list[UUID]:
    """Cierra las asignaciones vigentes (por sorteo o de la administración) de vehículos que
    se dieron de baja: la celda queda libre para reasignarla. La asignación cerrada sigue en
    el historial. Una celda privada asignada por propiedad es de la unidad: no se libera.
    Devuelve los ids de las celdas liberadas."""
    if not vehiculo_ids:
        return []
    liberadas: list[UUID] = []
    unidades: set[UUID] = set()
    for asignacion in await uow.parqueaderos.asignaciones_de_vehiculos(conjunto_id, vehiculo_ids):
        if asignacion.origen == OrigenAsignacion.PROPIEDAD:
            continue
        await terminar_asignacion(uow, conjunto_id, asignacion, ahora)
        await uow.auditoria.registrar(
            EventoAuditoria(
                accion="LIBERAR_PARQUEADERO",
                entidad="parqueadero",
                entidad_id=str(asignacion.parqueadero_id),
                usuario_id=actor_id,
                conjunto_id=conjunto_id,
                datos={
                    "unidadId": str(asignacion.unidad_id),
                    "vehiculoId": str(asignacion.vehiculo_id),
                    "origen": asignacion.origen.value,
                    "motivo": motivo,
                },
            )
        )
        liberadas.append(asignacion.parqueadero_id)
        unidades.add(asignacion.unidad_id)
    if liberadas:
        await publicar(uow, conjunto_id, EVENTO_CELDAS, unidades)
    return liberadas
