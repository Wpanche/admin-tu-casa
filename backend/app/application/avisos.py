"""Avisos por correo. Se encolan en la misma transacción que el hecho que los origina
(patrón outbox) y un despachador los envía después."""

import logging
from collections.abc import Iterable, Sequence
from datetime import date, datetime, timedelta
from decimal import Decimal
from uuid import UUID

from app.domain.cartera import CertificadoCartera, PagoCuota, TasaReferencia
from app.domain.entidades import (
    Conjunto,
    CorreoSaliente,
    MiembroConjunto,
    NuevoCorreo,
    SolicitudCambio,
    Usuario,
)
from app.domain.enums import EstadoSolicitud, Rol
from app.domain.mensajeria import PoliticaReintentos
from app.domain.puertos import (
    Adjunto,
    AlmacenArchivos,
    EnviadorCorreo,
    Reloj,
    Transacciones,
    UnidadDeTrabajo,
    VencimientoMascota,
)
from app.domain.reservas_externas import TIPO_CORREO as TIPO_CORREO_RESERVA_EXTERNA

_log = logging.getLogger(__name__)

FIRMA_CORREO = "\n\n—\ntuCasa · Este es un mensaje automático; no respondas a este correo."

_ESTADO_LEGIBLE = {
    EstadoSolicitud.APROBADA: "aprobada y aplicada",
    EstadoSolicitud.RECHAZADA: "rechazada",
    EstadoSolicitud.CANCELADA: "cancelada",
    EstadoSolicitud.VENCIDA: "vencida sin completar las aprobaciones",
}


def pesos(valor: int) -> str:
    """Valor en pesos con separador de miles colombiano: $1.234.567 (o -$1.234.567)."""
    signo = "-" if valor < 0 else ""
    return f"{signo}${abs(valor):,}".replace(",", ".")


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
                    cuerpo=cuerpo + FIRMA_CORREO,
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
        resolucion = solicitud.motivo_resolucion
        cuerpo = (
            f"La solicitud de cambio de configuración de {conjunto.nombre} quedó "
            f"{_ESTADO_LEGIBLE[estado]}.\n\nMotivo: {solicitud.motivo}"
            + (f"\n\nNo se aplicó: {resolucion}" if resolucion else "")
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

    async def residencia_por_confirmar(
        self,
        uow: UnidadDeTrabajo,
        conjunto: Conjunto,
        unidad_id: UUID,
        unidad_etiqueta: str,
        propietarios: Sequence[str],
    ) -> None:
        """Terminó el arriendo que pasó a no residentes a esos propietarios: la administración
        confirma si vuelven a vivir en la unidad."""
        cuerpo = (
            f"Terminó el arriendo de la unidad {unidad_etiqueta} de {conjunto.nombre}.\n\n"
            "Por ese arriendo dejaron de figurar como residentes: "
            f"{', '.join(propietarios)}.\n\n"
            "La residencia no cambia sola: confirma si vuelven a vivir en la unidad con "
            f"«Cambiar residencia» en {self._url}/unidades/{unidad_id}"
        )
        await self._encolar(
            uow,
            conjunto.id,
            "RESIDENCIA_POR_CONFIRMAR",
            await self._correos_de_rol(uow, conjunto.id, Rol.ADMIN),
            f"[{conjunto.nombre}] Confirma la residencia de la unidad {unidad_etiqueta}",
            cuerpo,
        )

    async def consejero_retirado(
        self, uow: UnidadDeTrabajo, conjunto: Conjunto, consejero: Usuario
    ) -> None:
        """El consejero dejó de ser propietario del conjunto y salió del consejo."""
        cuerpo = (
            f"{consejero.nombre_completo} dejó de ser propietario en {conjunto.nombre} y, por "
            "eso, ya no hace parte del consejo de administración. Sus votos pendientes en "
            "solicitudes de cambio de configuración dejan de contarse.\n\n"
            f"Consulta los órganos del conjunto en {self._url}"
        )
        await self._encolar(
            uow,
            conjunto.id,
            "CONSEJERO_RETIRADO",
            [
                consejero.email,
                *await self._correos_de_rol(uow, conjunto.id, Rol.ADMIN),
                *await self._correos_de_rol(uow, conjunto.id, Rol.CONSEJO),
            ],
            f"[{conjunto.nombre}] Cambio en el consejo de administración",
            cuerpo,
        )

    async def cambio_consejo_propuesto(
        self,
        uow: UnidadDeTrabajo,
        conjunto: Conjunto,
        destinatarios: Sequence[str],
        lo_revisa_el_consejo: bool,
        fecha_asamblea: date,
        entrantes: Sequence[str],
        salientes: Sequence[str],
        votos_necesarios: int,
    ) -> None:
        """Al consejo vigente (vota) o a tuCasa (valida el primer consejo)."""
        personas = (
            f"Entran: {', '.join(entrantes) or 'nadie'}\nSalen: {', '.join(salientes) or 'nadie'}\n"
        )
        if lo_revisa_el_consejo:
            cuerpo = (
                f"La administración de {conjunto.nombre} registró el cambio de consejo que "
                f"eligió la asamblea del {_fecha(fecha_asamblea)}.\n\n{personas}\n"
                f"Revisa el acta y vota en {self._url}/consejo-administracion\n\n"
                f"Se aplica con {votos_necesarios} votos a favor (la mayoría del consejo actual)."
            )
            asunto = f"[{conjunto.nombre}] Cambio de consejo por aprobar"
        else:
            cuerpo = (
                f"{conjunto.nombre} registró su primer consejo de administración, elegido en la "
                f"asamblea del {_fecha(fecha_asamblea)}.\n\n{personas}\n"
                f"Valídalo contra el acta en {self._url}/plataforma/cambios-consejo"
            )
            asunto = f"[{conjunto.nombre}] Primer consejo por validar"
        await self._encolar(
            uow, conjunto.id, "CAMBIO_CONSEJO_PROPUESTO", destinatarios, asunto, cuerpo
        )

    async def cambio_consejo_resuelto(
        self,
        uow: UnidadDeTrabajo,
        conjunto: Conjunto,
        destinatarios: Sequence[str],
        aprobado: bool,
        entrantes: Sequence[str],
        salientes: Sequence[str],
        periodo_hasta: date,
        motivo: str | None,
    ) -> None:
        if aprobado:
            cuerpo = (
                f"Se aprobó el cambio del consejo de administración de {conjunto.nombre}.\n\n"
                f"Entran: {', '.join(entrantes) or 'nadie'}\n"
                f"Salen: {', '.join(salientes) or 'nadie'}\n"
                f"Periodo hasta: {_fecha(periodo_hasta)}\n\n"
                f"Consulta el consejo en {self._url}/consejo-administracion"
            )
            asunto = f"[{conjunto.nombre}] Nuevo consejo de administración"
        else:
            cuerpo = (
                f"No se aprobó el cambio del consejo de administración de {conjunto.nombre}."
                f"\n\nMotivo: {motivo or '—'}\n\n"
                f"La administración puede corregirlo y registrarlo de nuevo en "
                f"{self._url}/consejo-administracion"
            )
            asunto = f"[{conjunto.nombre}] Cambio de consejo rechazado"
        await self._encolar(
            uow, conjunto.id, "CAMBIO_CONSEJO_RESUELTO", destinatarios, asunto, cuerpo
        )

    async def periodo_consejo_vencido(
        self,
        uow: UnidadDeTrabajo,
        conjunto: Conjunto,
        destinatarios: Sequence[str],
        periodo_hasta: date,
    ) -> None:
        cuerpo = (
            f"El periodo del consejo de administración de {conjunto.nombre} venció el "
            f"{_fecha(periodo_hasta)}. El consejo actual sigue hasta que se registre el nuevo.\n\n"
            "Cuando la asamblea elija el consejo, registra el cambio con el acta en "
            f"{self._url}/consejo-administracion"
        )
        await self._encolar(
            uow,
            conjunto.id,
            "PERIODO_CONSEJO_VENCIDO",
            destinatarios,
            f"[{conjunto.nombre}] Venció el periodo del consejo",
            cuerpo,
        )

    async def arriendo_por_vencer(
        self,
        uow: UnidadDeTrabajo,
        conjunto: Conjunto,
        arrendatario: MiembroConjunto,
        destinatarios: Sequence[str],
    ) -> None:
        fin = arrendatario.membresia.fecha_fin
        if fin is None:
            return
        cuerpo = (
            f"El arriendo de {arrendatario.usuario.nombre_completo} en la unidad "
            f"{arrendatario.unidad_etiqueta} termina el {_fecha(fin)}. Desde el día siguiente, "
            "el arrendatario y su hogar ya no tendrán acceso a tuCasa en esta unidad.\n\n"
            "Si el contrato se renovó, el propietario o la administración pueden prorrogarlo "
            f"(«Prorrogar arriendo») en {self._url}/unidades/{arrendatario.membresia.unidad_id}"
        )
        await self._encolar(
            uow,
            conjunto.id,
            "ARRIENDO_POR_VENCER",
            destinatarios,
            f"[{conjunto.nombre}] El arriendo de la unidad {arrendatario.unidad_etiqueta} "
            f"termina el {_fecha(fin)}",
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

    # -- cartera (Fase 5) ---------------------------------------------------------------------

    async def tasa_mora_sobre_tope(
        self,
        uow: UnidadDeTrabajo,
        conjunto: Conjunto,
        tasa_conjunto: Decimal,
        referencia: TasaReferencia,
    ) -> None:
        cuerpo = (
            f"La Superintendencia Financiera certificó la tasa del periodo "
            f"{_fecha(referencia.vigente_desde)} a {_fecha(referencia.vigente_hasta)}. "
            f"El tope de mora en propiedad horizontal queda en {referencia.tope_mensual_ph} % "
            f"mensual, por debajo de la tasa de {conjunto.nombre} ({tasa_conjunto} % mensual).\n\n"
            "Mientras tanto los intereses se liquidan con el tope. Ajusta la tasa de mora en la "
            f"configuración del conjunto: {self._url}/admin/configuracion"
        )
        destinatarios = await self._correos_de_rol(uow, conjunto.id, Rol.ADMIN)
        destinatarios += await self._correos_de_rol(uow, conjunto.id, Rol.CONSEJO)
        await self._encolar(
            uow,
            conjunto.id,
            "TASA_MORA_SOBRE_TOPE",
            destinatarios,
            f"[{conjunto.nombre}] La tasa de mora supera el tope legal",
            cuerpo,
        )

    async def falta_tasa_referencia(
        self, uow: UnidadDeTrabajo, destinatarios: Sequence[str], hoy: date
    ) -> None:
        """Un aviso al día como máximo."""
        tipo = "FALTA_TASA_REFERENCIA"
        if not destinatarios or await uow.correos.encolado_desde(tipo, hoy):
            return
        cuerpo = (
            f"No hay tasa de referencia registrada para el {_fecha(hoy)} y no se pudo leer de la "
            "fuente oficial. Sin ella no se liquidan intereses de mora este mes.\n\n"
            "Regístrala con la resolución de la Superintendencia Financiera en "
            f"{self._url}/plataforma/tasas-referencia"
        )
        await self._encolar(
            uow, None, tipo, destinatarios, "[tuCasa] Falta la tasa de referencia del mes", cuerpo
        )

    async def pago_rechazado(
        self, uow: UnidadDeTrabajo, conjunto: Conjunto, pago: PagoCuota, destinatario: str
    ) -> None:
        cuerpo = (
            f"La administración de {conjunto.nombre} rechazó el pago de "
            f"{pesos(pago.monto)} de la unidad {pago.unidad_etiqueta} registrado el "
            f"{_fecha(pago.creado_en)}.\n\nMotivo: {pago.observacion_admin}\n\n"
            f"Consulta tus pagos en {self._url}/cartera"
        )
        await self._encolar(
            uow,
            conjunto.id,
            "PAGO_RECHAZADO",
            [destinatario],
            f"[{conjunto.nombre}] Pago rechazado",
            cuerpo,
        )

    async def certificado_anulado(
        self,
        uow: UnidadDeTrabajo,
        conjunto: Conjunto,
        certificado: CertificadoCartera,
        destinatario: str,
    ) -> None:
        cuerpo = (
            f"El certificado de la unidad {certificado.unidad_etiqueta} de {conjunto.nombre} "
            f"(código {certificado.codigo_verificacion}) fue anulado: "
            f"{certificado.motivo_anulacion or 'cambió la cartera a la fecha de corte'}.\n\n"
            f"Puedes solicitar uno nuevo en {self._url}/cartera"
        )
        await self._encolar(
            uow,
            conjunto.id,
            "CERTIFICADO_ANULADO",
            [destinatario],
            f"[{conjunto.nombre}] Certificado anulado",
            cuerpo,
        )

    async def enlace_radicacion(
        self,
        uow: UnidadDeTrabajo,
        conjunto: Conjunto,
        proveedor: str,
        correo: str,
        token: str,
        vence: datetime,
    ) -> None:
        cuerpo = (
            f"Hola, {proveedor}.\n\n"
            f"La administración de {conjunto.nombre} te habilitó un enlace para radicar tus "
            "facturas electrónicas y cuentas de cobro:\n\n"
            f"{self.enlace_de_radicacion(token)}\n\n"
            "Para una factura electrónica sube el ZIP que te entrega tu facturador (con el XML y "
            "el PDF). Para una cuenta de cobro, sube el PDF y escribe sus datos. Ahí mismo "
            "puedes ver el estado de lo que radicaste.\n\n"
            f"El enlace vence el {_fecha(vence)}. No lo compartas: quien lo tenga puede radicar "
            "documentos a tu nombre."
        )
        await self._encolar(
            uow,
            conjunto.id,
            "ENLACE_RADICACION",
            [correo],
            f"Radica tus facturas a {conjunto.nombre}",
            cuerpo,
        )

    def enlace_de_radicacion(self, token: str) -> str:
        return f"{self._url}/radicar/{token}"

    async def radicado_devuelto(
        self,
        uow: UnidadDeTrabajo,
        conjunto: Conjunto,
        correo: str,
        documento: str,
        motivo: str,
    ) -> None:
        cuerpo = (
            f"La administración de {conjunto.nombre} devolvió el documento {documento} que "
            f"radicaste.\n\nMotivo: {motivo}\n\n"
            "Si corresponde, corrígelo y vuelve a radicarlo con tu enlace."
        )
        await self._encolar(
            uow,
            conjunto.id,
            "RADICADO_DEVUELTO",
            [correo],
            f"{conjunto.nombre} devolvió el documento {documento}",
            cuerpo,
        )

    async def invitacion_licitacion(
        self,
        uow: UnidadDeTrabajo,
        conjunto: Conjunto,
        proveedor: str,
        correo: str,
        token: str,
        titulo: str,
        cierre: str,
    ) -> None:
        cuerpo = (
            f"Hola, {proveedor}.\n\n"
            f"{conjunto.nombre} te invita a presentar una propuesta para: {titulo}.\n\n"
            f"Revisa los detalles y envía tu propuesta aquí:\n\n{self.enlace_de_licitacion(token)}"
            f"\n\nRecibimos propuestas hasta el {cierre}. Puedes reemplazar la tuya mientras "
            "la licitación siga abierta. Nadie ve los valores antes del cierre.\n\n"
            "No compartas este enlace: quien lo tenga puede enviar propuestas a tu nombre."
        )
        await self._encolar(
            uow,
            conjunto.id,
            "INVITACION_LICITACION",
            [correo],
            f"Invitación a cotizar: {titulo}",
            cuerpo,
        )

    def enlace_de_licitacion(self, token: str) -> str:
        return f"{self._url}/licitacion/{token}"

    async def registro_proveedor_resuelto(
        self,
        uow: UnidadDeTrabajo,
        conjunto: Conjunto,
        proveedor: str,
        correo: str,
        aprobado: bool,
        motivo: str | None,
    ) -> None:
        if aprobado:
            cuerpo = (
                f"Hola, {proveedor}.\n\n"
                f"La administración de {conjunto.nombre} aprobó tu registro como proveedor. "
                "Te escribiremos a este correo cuando te invitemos a cotizar."
            )
            asunto = f"Tu registro como proveedor de {conjunto.nombre} fue aprobado"
        else:
            cuerpo = (
                f"Hola, {proveedor}.\n\n"
                f"La administración de {conjunto.nombre} no aprobó tu registro como "
                f"proveedor.\n\nMotivo: {motivo}"
            )
            asunto = f"Tu registro como proveedor de {conjunto.nombre}"
        await self._encolar(uow, conjunto.id, "REGISTRO_PROVEEDOR", [correo], asunto, cuerpo)

    async def reserva_externa(
        self,
        uow: UnidadDeTrabajo,
        conjunto: Conjunto,
        correo: str,
        nombre: str,
        asunto: str,
        mensaje: str,
        token: str | None = None,
    ) -> None:
        """Correo a quien reservó sin vivir en el conjunto (README, 6.31). El enlace solo va
        en el primer correo: el sistema guarda su hash, no el enlace."""
        cuerpo = f"Hola, {nombre}.\n\n{mensaje}"
        if token is not None:
            cuerpo += (
                "\n\nConsulta, paga o cancela tu reserva aquí:\n\n"
                f"{self.enlace_de_reserva_externa(token)}\n\n"
                "Guarda este correo y no compartas el enlace: quien lo tenga puede pagar o "
                "cancelar la reserva."
            )
        else:
            cuerpo += "\n\nPara consultarla usa el enlace del primer correo que te enviamos."
        await self._encolar(uow, conjunto.id, TIPO_CORREO_RESERVA_EXTERNA, [correo], asunto, cuerpo)

    def enlace_de_reserva_externa(self, token: str) -> str:
        return f"{self._url}/reserva-externa/{token}"


async def despachar_correos(
    transacciones: Transacciones,
    enviador: EnviadorCorreo,
    almacen: AlmacenArchivos,
    reloj: Reloj,
    limite: int,
    politica: PoliticaReintentos,
    minutos_abandono: int,
) -> int:
    """Envía hasta ``limite`` correos en cola. Devuelve cuántos se enviaron.

    Toma el lote en una transacción corta (quedan ENVIANDO) y la confirma; envía cada correo sin
    transacción abierta (SES puede tardar) y guarda su resultado en su propia transacción. Un
    fallo programa el siguiente intento con espera exponencial; al agotar los intentos el correo
    queda FALLIDO. Si el proceso se cae a mitad, los ENVIANDO se retoman pasados
    ``minutos_abandono`` minutos."""
    ahora = reloj.ahora()

    async def tomar(uow: UnidadDeTrabajo) -> Sequence[CorreoSaliente]:
        return await uow.correos.tomar_pendientes(
            limite, ahora, ahora - timedelta(minutes=minutos_abandono)
        )

    enviados = 0
    for correo in await transacciones(tomar):
        mensaje_id: str | None = None
        error: str | None = None
        try:
            adjuntos: list[Adjunto] = []
            if correo.adjunto_llave is not None and correo.adjunto_nombre is not None:
                contenido = await almacen.leer(correo.adjunto_llave)
                adjuntos.append(Adjunto(correo.adjunto_nombre, contenido, "application/pdf"))
            mensaje_id = await enviador.enviar(
                correo.destinatario, correo.asunto, correo.cuerpo, adjuntos
            )
        except Exception as excepcion:
            error = str(excepcion) or type(excepcion).__name__

        async def cerrar(
            uow: UnidadDeTrabajo,
            correo: CorreoSaliente = correo,
            mensaje_id: str | None = mensaje_id,
            error: str | None = error,
        ) -> None:
            cuando = reloj.ahora()
            if mensaje_id is not None:
                await uow.correos.marcar_enviado(correo.id, mensaje_id, cuando)
                return
            intentos = correo.intentos + 1
            siguiente = (
                None if politica.agotado(intentos) else politica.proximo_intento(intentos, cuando)
            )
            await uow.correos.marcar_fallo(correo.id, error or "", siguiente, cuando)

        try:
            await transacciones(cerrar)
        except Exception:
            # Queda ENVIANDO y se retoma cuando se dé por abandonado.
            _log.exception("No se pudo guardar el resultado del correo %s", correo.id)
            continue
        enviados += 1 if mensaje_id is not None else 0
    return enviados


async def depurar_correos(uow: UnidadDeTrabajo, ahora: datetime) -> int:
    """Tarea periódica de retención: vacía el asunto y el cuerpo de los correos ya despachados
    hace más de los días que fija la plataforma (se leen en cada corrida), de todos los tipos
    (se conservan el estado, el destinatario, el tipo y las fechas)."""
    retencion = await uow.retencion.plataforma()
    return await uow.correos.depurar(ahora - timedelta(days=retencion.dias_cuerpo_correos), ahora)


async def descartar_correos_inactivos(uow: UnidadDeTrabajo, ahora: datetime) -> int:
    """Tarea periódica: cierra como DESCARTADO lo que sigue en cola de conjuntos inactivos."""
    return await uow.correos.descartar_de_inactivos(ahora)
