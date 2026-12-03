"""Alertas de control (sección 6.12): se registran una sola vez por hecho y se avisan al
consejo, al propietario auditor del mes y al revisor fiscal. La administración no recibe el
aviso porque las alertas vigilan su gestión, pero puede consultarlas."""

from collections.abc import Sequence
from datetime import date

from app.application.notificaciones import ServicioNotificaciones
from app.core.errores import AccesoDenegado
from app.domain.entidades import ContextoConjunto, Usuario
from app.domain.enums import ROLES_DE_CONTROL, Rol, TipoAlertaControl
from app.domain.puertos import AvisoInmediato, UnidadDeTrabajo
from app.domain.transparencia import AlertaControl, NuevaAlerta

ROLES_AVISADOS = (Rol.CONSEJO, Rol.AUDITOR, Rol.REVISOR_FISCAL)


async def vigilantes(uow: UnidadDeTrabajo, nueva: NuevaAlerta) -> list[Usuario]:
    usuarios: list[Usuario] = []
    for rol in ROLES_AVISADOS:
        usuarios.extend(m.usuario for m in await uow.membresias.buscar(nueva.conjunto_id, rol=rol))
    return usuarios


async def emitir(
    uow: UnidadDeTrabajo, notificaciones: ServicioNotificaciones, nueva: NuevaAlerta
) -> AlertaControl | None:
    """Registra la alerta y la avisa. Devuelve None si ya estaba registrada."""
    alerta = await uow.alertas.registrar(nueva)
    if alerta is None:
        return None
    await notificaciones.notificar(
        uow,
        nueva.conjunto_id,
        await vigilantes(uow, nueva),
        AvisoInmediato(
            tipo="ALERTA_CONTROL",
            titulo="Alerta de control",
            cuerpo=nueva.descripcion,
            ruta="/transparencia/alertas",
            etiqueta=f"alerta-{alerta.id}",
        ),
    )
    return alerta


async def listar(
    uow: UnidadDeTrabajo,
    contexto: ContextoConjunto,
    tipo: TipoAlertaControl | None,
    desde: date | None,
    hasta: date | None,
) -> Sequence[AlertaControl]:
    if not contexto.tiene_rol(*ROLES_DE_CONTROL):
        raise AccesoDenegado("ROL_INSUFICIENTE", "No tienes permiso para ver las alertas")
    return await uow.alertas.listar(contexto.conjunto_id, tipo=tipo, desde=desde, hasta=hasta)
