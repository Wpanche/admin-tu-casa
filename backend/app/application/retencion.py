"""Plazos de retención de la plataforma (SUPER_ADMIN).

tuCasa fija para todos los conjuntos cuántos días se conservan los eventos cerrados con las
apps de domicilios, el asunto y el cuerpo de los correos ya despachados y los avisos push
cerrados. Los valores por defecto los pone la migración 0036; cada cambio queda en la
auditoría con el antes y el después, y las tareas periódicas leen el valor vigente en cada
corrida. Los plazos que decide cada conjunto van en su configuración (sección RETENCION).
"""

from app.domain.entidades import EventoAuditoria, Usuario
from app.domain.puertos import Reloj, UnidadDeTrabajo
from app.domain.retencion import RetencionPlataforma


async def retencion_plataforma(uow: UnidadDeTrabajo) -> RetencionPlataforma:
    return await uow.retencion.plataforma()


def _campos(retencion: RetencionPlataforma) -> dict[str, int]:
    return {
        "diasEventosDomicilios": retencion.dias_eventos_domicilios,
        "diasCuerpoCorreos": retencion.dias_cuerpo_correos,
        "diasAvisosPush": retencion.dias_avisos_push,
    }


async def guardar_retencion_plataforma(
    uow: UnidadDeTrabajo, reloj: Reloj, super_admin: Usuario, nueva: RetencionPlataforma
) -> RetencionPlataforma:
    """Guarda los plazos (los rangos los valida el esquema de entrada y la base) y deja el
    antes y el después en la auditoría. Sin cambios no escribe nada."""
    anterior = await uow.retencion.plataforma(bloquear=True)
    antes = _campos(anterior)
    despues = _campos(nueva)
    cambios = sorted(c for c, v in despues.items() if antes[c] != v)
    if not cambios:
        return anterior
    guardada = await uow.retencion.guardar_plataforma(nueva, super_admin.id, reloj.ahora())
    await uow.auditoria.registrar(
        EventoAuditoria(
            accion="RETENCION_PLATAFORMA_ACTUALIZADA",
            entidad="retencion_plataforma",
            entidad_id=None,
            usuario_id=super_admin.id,
            datos={"antes": antes, "despues": despues, "cambios": cambios},
        )
    )
    return guardada
