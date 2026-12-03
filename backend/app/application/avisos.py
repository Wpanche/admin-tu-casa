"""Avisos por correo. Se encolan en la misma transacción que el hecho que los origina
(patrón outbox) y un despachador los envía después."""

from collections.abc import Iterable, Sequence
from datetime import date, datetime
from uuid import UUID

from app.domain.entidades import Conjunto, MiembroConjunto, NuevoCorreo, SolicitudCambio
from app.domain.enums import EstadoSolicitud, Rol
from app.domain.puertos import EnviadorCorreo, Reloj, UnidadDeTrabajo, VencimientoMascota

_FIRMA = "\n\n—\ntuCasa · Este es un mensaje automático; no respondas a este correo."

_ESTADO_LEGIBLE = {
    EstadoSolicitud.APROBADA: "aprobada y aplicada",
    EstadoSolicitud.RECHAZADA: "rechazada",
    EstadoSolicitud.CANCELADA: "cancelada",
    EstadoSolicitud.VENCIDA: "vencida sin completar las aprobaciones",
}


def _fecha(valor: datetime | date) -> str:
    return valor.strftime("%d/%m/%Y")


class Avisos:
    """Redacta y encola los correos del sistema. ``url_app`` es la URL pública del frontend."""

    def __init__(self, url_app: str) -> None:
        self._url = url_app.rstrip("/")

    @property
    def url_app(self) -> str:
        return self._url

    async def _encolar(
        self,
        uow: UnidadDeTrabajo,
        conjunto_id: UUID | None,
        tipo: str,
        destinatarios: Iterable[str],
        asunto: str,
        cuerpo: str,
    ) -> None:
        for destinatario in sorted(set(destinatarios)):
            await uow.correos.encolar(
                NuevoCorreo(
                    conjunto_id=conjunto_id,
                    tipo=tipo,
                    destinatario=destinatario,
                    asunto=asunto,
                    cuerpo=cuerpo + _FIRMA,
                )
            )

    async def _correos_de_rol(self, uow: UnidadDeTrabajo, conjunto_id: UUID, rol: Rol) -> list[str]:
        return [m.usuario.email for m in await uow.membresias.buscar(conjunto_id, rol=rol)]

    async def solicitud_creada(
        self,
        uow: UnidadDeTrabajo,
        conjunto: Conjunto,
        solicitud: SolicitudCambio,
        consejeros: Sequence[MiembroConjunto],
    ) -> None:
        cuerpo = (
            f"La administración de {conjunto.nombre} envió una solicitud de cambio de "
            f"configuración que requiere tu aprobación.\n\n"
            f"Motivo: {solicitud.motivo}\n"
            f"Cambios: {len(solicitud.cambios)}\n"
            f"Vence: {_fecha(solicitud.expira_en) if solicitud.expira_en else '—'}\n\n"
            f"Revísala en {self._url}/consejo/solicitudes/{solicitud.id}\n\n"
            "Se aplica solo con la aprobación de todos los consejeros; un rechazo la rechaza."
        )
        await self._encolar(
            uow,
            conjunto.id,
            "SOLICITUD_CREADA",
            (c.usuario.email for c in consejeros),
            f"[{conjunto.nombre}] Solicitud de cambio por aprobar",
            cuerpo,
        )

    async def recordatorio_solicitud(
        self,
        uow: UnidadDeTrabajo,
        conjunto: Conjunto,
        solicitud: SolicitudCambio,
        destinatarios: Sequence[str],
    ) -> None:
        cuerpo = (
            f"Tienes pendiente tu voto en una solicitud de cambio de configuración de "
            f"{conjunto.nombre}.\n\nMotivo: {solicitud.motivo}\n"
            f"Vence: {_fecha(solicitud.expira_en) if solicitud.expira_en else '—'}\n\n"
            f"Revísala en {self._url}/consejo/solicitudes/{solicitud.id}"
        )
        await self._encolar(
            uow,
            conjunto.id,
            "SOLICITUD_RECORDATORIO",
            destinatarios,
            f"[{conjunto.nombre}] Recordatorio: solicitud por aprobar",
            cuerpo,
        )

    async def solicitud_resuelta(
        self,
        uow: UnidadDeTrabajo,
        conjunto: Conjunto,
        solicitud: SolicitudCambio,
        estado: EstadoSolicitud,
    ) -> None:
        destinatarios = [
            *await self._correos_de_rol(uow, conjunto.id, Rol.ADMIN),
            *await self._correos_de_rol(uow, conjunto.id, Rol.CONSEJO),
        ]
        rechazos = [a for a in solicitud.aprobadores if a.comentario]
        detalle = "".join(f"\n- {a.nombre}: {a.comentario}" for a in rechazos)
        cuerpo = (
            f"La solicitud de cambio de configuración de {conjunto.nombre} quedó "
            f"{_ESTADO_LEGIBLE[estado]}.\n\nMotivo: {solicitud.motivo}"
            + (f"\n\nComentarios:{detalle}" if detalle else "")
            + f"\n\nDetalle: {self._url}/admin/configuracion/historial/{solicitud.id}"
        )
        await self._encolar(
            uow,
            conjunto.id,
            "SOLICITUD_RESUELTA",
            destinatarios,
            f"[{conjunto.nombre}] Solicitud {_ESTADO_LEGIBLE[estado]}",
            cuerpo,
        )

    async def cambio_de_ocupantes(
        self, uow: UnidadDeTrabajo, conjunto: Conjunto, descripcion: str
    ) -> None:
        cuerpo = (
            f"Hubo un cambio en los ocupantes de una unidad de {conjunto.nombre}:\n\n"
            f"{descripcion}\n\nConsulta los usuarios en {self._url}/admin/usuarios"
        )
        await self._encolar(
            uow,
            conjunto.id,
            "CAMBIO_OCUPANTES",
            await self._correos_de_rol(uow, conjunto.id, Rol.ADMIN),
            f"[{conjunto.nombre}] Cambio de ocupantes",
            cuerpo,
        )

    async def vencimiento_mascota(
        self,
        uow: UnidadDeTrabajo,
        conjunto: Conjunto,
        vencimiento: VencimientoMascota,
        destinatarios: Sequence[str],
        hoy: date,
    ) -> None:
        que = (
            "las vacunas" if vencimiento.tipo == "VACUNAS" else "la póliza de responsabilidad civil"
        )
        tiempo = "vencieron" if vencimiento.vence < hoy else "vencen"
        cuerpo = (
            f"Te recordamos que {que} de {vencimiento.nombre} {tiempo} el "
            f"{_fecha(vencimiento.vence)}.\n\nActualiza la información en "
            f"{self._url}/unidades/{vencimiento.unidad_id}"
        )
        await self._encolar(
            uow,
            conjunto.id,
            f"VENCIMIENTO_{vencimiento.tipo}",
            destinatarios,
            f"[{conjunto.nombre}] Vencimiento de {que} de {vencimiento.nombre}",
            cuerpo,
        )


async def despachar_correos(
    uow: UnidadDeTrabajo,
    enviador: EnviadorCorreo,
    reloj: Reloj,
    limite: int,
    max_intentos: int,
) -> int:
    """Envía hasta ``limite`` correos en cola. Devuelve cuántos se enviaron."""
    enviados = 0
    for correo in await uow.correos.tomar_pendientes(limite):
        try:
            mensaje_id = await enviador.enviar(correo.destinatario, correo.asunto, correo.cuerpo)
        except Exception as error:
            await uow.correos.marcar_fallo(
                correo.id, str(error), definitivo=correo.intentos + 1 >= max_intentos
            )
            continue
        await uow.correos.marcar_enviado(correo.id, mensaje_id, reloj.ahora())
        enviados += 1
    return enviados
