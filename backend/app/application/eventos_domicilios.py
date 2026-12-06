"""Avisos salientes a las apps de domicilios (``domicilio.ingreso`` y ``domicilio.salida``).

Se encolan en la misma transacción que el registro de portería y el worker los envía con
reintentos. Solo llevan el identificador opaco y la referencia del pedido.
"""

import uuid
from datetime import datetime

from app.domain.domicilios import DomicilioEsperado, EventoSaliente
from app.domain.enums import OrigenDomicilio, TipoEventoDomicilios
from app.domain.puertos import UnidadDeTrabajo


async def encolar_aviso(
    uow: UnidadDeTrabajo, domicilio: DomicilioEsperado, tipo: TipoEventoDomicilios, ahora: datetime
) -> bool:
    """Encola el aviso si el domicilio lo anunció una app. Falso si no hay a quién avisar."""
    if (
        domicilio.origen != OrigenDomicilio.INTEGRACION
        or domicilio.app_id is None
        or domicilio.vinculacion_id is None
        or domicilio.referencia_pedido is None
    ):
        return False
    vinculacion = await uow.domicilios.vinculacion(domicilio.vinculacion_id)
    # Desvinculada la app, no recibe nada más de ese residente (ni de lo que ya estaba adentro).
    if (
        vinculacion is None
        or vinculacion.identificador_entrega is None
        or vinculacion.revocada_en is not None
    ):
        return False
    await uow.domicilios.encolar(
        domicilio.app_id,
        EventoSaliente(
            evento_id=str(uuid.uuid4()),
            tipo=tipo,
            ocurrido_en=ahora,
            identificador_entrega=vinculacion.identificador_entrega,
            referencia_pedido=domicilio.referencia_pedido,
        ),
        ahora,
    )
    return True
