"""Bandeja de pagos duplicados de parqueadero.

Un pago de parqueadero que Wompi aprueba cuando su cobro ya estaba saldado (o cuyo valor ya no
coincide) no salda nada: el dinero llegó y hay que resolverlo por fuera. Esos pagos entran a
esta bandeja. La administración la ve (los órganos de control, en solo lectura) y cierra cada
pago registrando qué hizo con él: lo devolvió, lo abonó a otra obligación de la unidad u otra
resolución, siempre con motivo y fecha. El cierre queda en la auditoría con el antes y el
después, y es definitivo: no se reabre ni se cierra dos veces.
"""

from collections.abc import Sequence
from datetime import date, datetime
from uuid import UUID

from app.application.parqueaderos import exigir_roles
from app.core.errores import Conflicto, DatosInvalidos, NoEncontrado
from app.domain.entidades import ContextoConjunto, EventoAuditoria
from app.domain.enums import (
    ROLES_DE_CONTROL,
    EstadoPagoDuplicado,
    ResolucionPagoDuplicado,
    Rol,
)
from app.domain.parqueaderos import CierrePagoDuplicado, PagoDuplicado
from app.domain.puertos import UnidadDeTrabajo

_MAX_MOTIVO = 1000


async def listar(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, estado: EstadoPagoDuplicado | None
) -> Sequence[PagoDuplicado]:
    exigir_roles(contexto, *ROLES_DE_CONTROL)
    return await uow.cobros.duplicados(contexto.conjunto_id, estado)


def _datos(duplicado: PagoDuplicado) -> dict[str, object]:
    return {
        "estado": str(duplicado.estado),
        "resolucion": str(duplicado.resolucion) if duplicado.resolucion else None,
        "motivo": duplicado.motivo,
        "fechaResolucion": (
            duplicado.fecha_resolucion.isoformat() if duplicado.fecha_resolucion else None
        ),
    }


async def cerrar(
    uow: UnidadDeTrabajo,
    contexto: ContextoConjunto,
    duplicado_id: UUID,
    resolucion: ResolucionPagoDuplicado,
    motivo: str,
    fecha_resolucion: date,
    hoy: date,
    ahora: datetime,
) -> PagoDuplicado:
    exigir_roles(contexto, Rol.ADMIN)
    motivo = motivo.strip()
    if not motivo or len(motivo) > _MAX_MOTIVO:
        raise DatosInvalidos(
            "MOTIVO_REQUERIDO", f"Indica el motivo del cierre (máximo {_MAX_MOTIVO} caracteres)"
        )
    if fecha_resolucion > hoy:
        raise DatosInvalidos("FECHA_FUTURA", "La fecha de la resolución no puede ser futura")
    conjunto_id = contexto.conjunto_id
    anterior = await uow.cobros.duplicado(conjunto_id, duplicado_id, bloquear=True)
    if anterior is None:
        raise NoEncontrado("DUPLICADO_NO_ENCONTRADO", "El pago duplicado no existe")
    cierre = CierrePagoDuplicado(
        resolucion=resolucion,
        motivo=motivo,
        fecha_resolucion=fecha_resolucion,
        cerrado_por_id=contexto.usuario.id,
        cerrado_en=ahora,
    )
    if anterior.estado == EstadoPagoDuplicado.CERRADO or not await uow.cobros.cerrar_duplicado(
        conjunto_id, anterior.id, cierre
    ):
        raise Conflicto("DUPLICADO_CERRADO", "El pago duplicado ya está cerrado")
    cerrado = await uow.cobros.duplicado(conjunto_id, anterior.id)
    if cerrado is None:
        raise NoEncontrado("DUPLICADO_NO_ENCONTRADO", "El pago duplicado no existe")
    await uow.auditoria.registrar(
        EventoAuditoria(
            accion="CERRAR_PAGO_DUPLICADO_PARQUEADERO",
            entidad="pago_parqueadero_duplicado",
            entidad_id=str(cerrado.id),
            usuario_id=contexto.usuario.id,
            conjunto_id=conjunto_id,
            datos={
                "pagoId": str(cerrado.pago_id),
                "cobro": cerrado.cobro_consecutivo,
                "monto": cerrado.monto,
                "antes": _datos(anterior),
                "despues": _datos(cerrado),
            },
        )
    )
    return cerrado
