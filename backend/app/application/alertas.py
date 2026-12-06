"""Alertas de control (sección 6.12): se registran una sola vez por hecho y se avisan al
consejo, al propietario auditor del mes y al revisor fiscal. La administración no recibe el
aviso porque las alertas vigilan su gestión, pero puede consultarlas."""

from collections.abc import Sequence
from datetime import date, datetime, timedelta
from uuid import UUID

from app.application.notificaciones import ServicioNotificaciones
from app.core.errores import AccesoDenegado
from app.domain.entidades import ContextoConjunto, Usuario
from app.domain.enums import ROLES_DE_CONTROL, EtapaConjunto, Rol, TipoAlertaControl
from app.domain.puertos import AvisoInmediato, UnidadDeTrabajo
from app.domain.transparencia import AlertaControl, HechoControl, NuevaAlerta

ROLES_AVISADOS = (Rol.CONSEJO, Rol.AUDITOR, Rol.REVISOR_FISCAL)
# Días hacia atrás que revisa la tarea diaria (evita alertar hechos muy antiguos al activar).
VENTANA_DIAS = 90


async def vigilantes(uow: UnidadDeTrabajo, conjunto_id: UUID, hoy: date) -> list[Usuario]:
    """Consejeros, auditores y revisor fiscal con la membresía vigente hoy (el auditor solo
    durante su turno)."""
    usuarios: list[Usuario] = []
    for rol in ROLES_AVISADOS:
        usuarios.extend(
            m.usuario
            for m in await uow.membresias.buscar(conjunto_id, rol=rol)
            if m.membresia.fecha_inicio <= hoy
            and (m.membresia.fecha_fin is None or m.membresia.fecha_fin >= hoy)
        )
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
        await vigilantes(uow, nueva.conjunto_id, nueva.creada_en.date()),
        AvisoInmediato(
            tipo="ALERTA_CONTROL",
            titulo="Alerta de control",
            cuerpo=nueva.descripcion,
            ruta="/control?pestana=alertas",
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


def _pesos(valor: int | None) -> str:
    return f"${abs(valor or 0):,.0f}".replace(",", ".")


def describir(hecho: HechoControl) -> str:
    match hecho.tipo:
        case TipoAlertaControl.PAGO_SIN_RESPALDO:
            return (
                f"Pago aprobado de {hecho.referencia} por {_pesos(hecho.valor)} del "
                f"{hecho.fecha:%d/%m/%Y} sin movimiento bancario que lo respalde."
            )
        case TipoAlertaControl.EXONERACION_ALTA:
            return (
                f"Exoneración de parqueadero por {_pesos(hecho.valor)} el {hecho.fecha:%d/%m/%Y}"
                f" ({hecho.referencia})."
            )
        case TipoAlertaControl.DIFERENCIA_CAJA:
            signo = "faltante" if (hecho.valor or 0) < 0 else "sobrante"
            return (
                f"Cierre de caja de {hecho.referencia} el {hecho.fecha:%d/%m/%Y} con "
                f"{signo} de {_pesos(hecho.valor)}."
            )
        case TipoAlertaControl.CAMBIO_CONFIGURACION:
            return (
                f"Se aplicó un cambio de configuración ({hecho.referencia}) el "
                f"{hecho.fecha:%d/%m/%Y}."
            )
        case TipoAlertaControl.DEBITO_SIN_EGRESO:
            return (
                f"Débito bancario de {_pesos(hecho.valor)} del {hecho.fecha:%d/%m/%Y} "
                f"({hecho.referencia}) sin egreso registrado."
            )
        case _:
            return hecho.referencia


async def revisar_controles(
    uow: UnidadDeTrabajo, notificaciones: ServicioNotificaciones, hoy: date, ahora: datetime
) -> int:
    """Tarea diaria: registra y avisa las alertas nuevas de los conjuntos en operación."""
    nuevas = 0
    desde = hoy - timedelta(days=VENTANA_DIAS)
    for conjunto in await uow.conjuntos.activos():
        if conjunto.etapa != EtapaConjunto.EN_OPERACION:
            continue
        configuracion = await uow.auditores.configuracion(conjunto.id)
        for hecho in await uow.alertas.hechos(conjunto.id, configuracion, hoy, desde):
            alerta = await emitir(
                uow,
                notificaciones,
                NuevaAlerta(
                    conjunto_id=conjunto.id,
                    tipo=hecho.tipo,
                    entidad_id=hecho.entidad_id,
                    descripcion=describir(hecho),
                    valor=hecho.valor,
                    fecha=hecho.fecha,
                    creada_en=ahora,
                ),
            )
            nuevas += alerta is not None
    return nuevas
