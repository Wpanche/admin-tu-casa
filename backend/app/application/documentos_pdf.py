"""Documentos PDF de cartera y de convivencia (README, secciones 6.4 y 6.8).

Las transacciones de negocio solo encolan un trabajo en ``trabajos_documento`` (outbox). Un
relevo lo publica en SQS y el worker lo procesa: arma los datos, genera el PDF, lo guarda
en S3 con su hash, crea la versión en ``documentos_generados`` (inmutable) y encola los
correos con el adjunto. Sin cola configurada, el relevo procesa los trabajos en línea.
"""

import asyncio
import hashlib
import logging
import secrets
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import date, timedelta
from enum import StrEnum
from uuid import UUID

from app.application import logo_conjunto
from app.application.archivos import SOLO_PDF, guardar_archivo, url_de
from app.application.avisos import FIRMA_CORREO, pesos
from app.application.cartera import (
    calcular_indicadores,
    exigir_admin,
    exigir_certificado_visible,
    exigir_cuenta_visible,
    exigir_lectura,
    exigir_pago_visible,
)
from app.core.errores import AccesoDenegado, NoEncontrado
from app.domain.cartera import (
    CertificadoCartera,
    DocumentoGenerado,
    EnvioDocumento,
    TrabajoDocumento,
    fin_de_mes,
    inicio_periodo,
    periodo_de,
)
from app.domain.comunidad import ProcesoSancion
from app.domain.entidades import Conjunto, ContextoConjunto, NuevoCorreo
from app.domain.enums import (
    CanalCuotas,
    EstadoSancion,
    EtapaConjunto,
    OrganoDecisor,
    Periodicidad,
    Rol,
    TipoActuacion,
    TipoDocumentoGenerado,
    TipoResidente,
)
from app.domain.mensajeria import PoliticaReintentos
from app.domain.puertos import (
    AlmacenArchivos,
    ColaTrabajos,
    GeneradorPdf,
    Reloj,
    UnidadDeTrabajo,
)
from app.domain.transparencia import ve_informes

_log = logging.getLogger("tucasa.documentos")

_PLANTILLA = {
    TipoDocumentoGenerado.CUENTA_COBRO: "cuenta_cobro.html",
    TipoDocumentoGenerado.RECIBO_PAGO: "recibo_pago.html",
    TipoDocumentoGenerado.PAZ_Y_SALVO: "certificado.html",
    TipoDocumentoGenerado.CERTIFICADO_DEUDA: "certificado.html",
    TipoDocumentoGenerado.INFORME_RECAUDO: "informe_recaudo.html",
    TipoDocumentoGenerado.INFORME_TRANSPARENCIA: "informe_transparencia.html",
    TipoDocumentoGenerado.CITACION_DESCARGOS: "citacion_descargos.html",
    TipoDocumentoGenerado.DECISION_SANCION: "decision_sancion.html",
    TipoDocumentoGenerado.FACTURA_SUSCRIPCION: "factura_suscripcion.html",
}
_DOCUMENTOS_CONVIVENCIA = frozenset(
    {TipoDocumentoGenerado.CITACION_DESCARGOS, TipoDocumentoGenerado.DECISION_SANCION}
)
_ORGANO = {
    OrganoDecisor.CONSEJO: "el consejo de administración",
    OrganoDecisor.ASAMBLEA: "la asamblea general",
}
_ACTUACION = {
    TipoActuacion.APERTURA: "Apertura",
    TipoActuacion.CITACION: "Citación",
    TipoActuacion.DESCARGOS: "Descargos",
    TipoActuacion.PRUEBA: "Prueba",
    TipoActuacion.DECISION: "Decisión",
    TipoActuacion.RECURSO: "Recurso",
    TipoActuacion.DECISION_RECURSO: "Decisión del recurso",
    TipoActuacion.ARCHIVO: "Archivo",
    TipoActuacion.FIRMEZA: "Firmeza",
    TipoActuacion.IMPEDIMENTO: "Impedimento",
    TipoActuacion.SIN_INSTANCIA: "Pendiente de instancia",
    TipoActuacion.REAPERTURA: "Reapertura de la votación",
    TipoActuacion.REMISION_ASAMBLEA: "Remisión a la asamblea",
}
_RESULTADO = {
    EstadoSancion.SANCIONADO: "Sanción impuesta",
    EstadoSancion.EN_FIRME: "Sanción en firme",
    EstadoSancion.ARCHIVADO: "Proceso archivado",
    EstadoSancion.EN_RECURSO: "Sanción recurrida",
}
# Tamaño máximo de un PDF generado (protege el almacenamiento ante un error de plantilla).
_MAX_PDF = 20_000_000


@dataclass(frozen=True, slots=True)
class Contenido:
    """Lo que se renderiza y a quién se envía."""

    nombre_archivo: str
    datos: dict[str, object]
    destinatarios: tuple[str, ...]
    asunto: str
    cuerpo: str
    unidad_id: UUID | None = None
    extra: dict[str, object] = field(default_factory=dict)


def _conjunto_datos(conjunto: Conjunto, logo: str | None = None) -> dict[str, object]:
    return {
        "logo": logo,
        "nombre": conjunto.nombre,
        "nit": conjunto.nit,
        "direccion": conjunto.direccion,
        "ciudad": conjunto.ciudad,
        "telefono": conjunto.telefono,
        "email": conjunto.email_administracion,
    }


async def correos_con_finanzas(
    uow: UnidadDeTrabajo, conjunto_id: UUID, unidad_id: UUID
) -> tuple[str, ...]:
    """Correos de propietarios y arrendatarios de la unidad, y de los familiares a quienes
    el titular permite ver las finanzas. Solo membresías vigentes hoy (ya empezaron y no han
    terminado) y cuentas habilitadas: quien ya entregó el inmueble no recibe la cuenta."""
    correos = {
        m.usuario.email
        for m in await uow.membresias.buscar(conjunto_id, rol=Rol.RESIDENT, unidad_id=unidad_id)
        if m.usuario.activo
        and (m.membresia.tipo_residente != TipoResidente.FAMILIAR or m.membresia.ve_finanzas)
    }
    return tuple(sorted(correos))


async def periodo_arriendo_vigente(
    uow: UnidadDeTrabajo, conjunto_id: UUID, unidad_id: UUID
) -> str | None:
    """Primer periodo del arriendo vigente de la unidad (``None`` si no hay arrendatario).

    Es el mismo corte que ``cartera.periodo_visible_desde`` aplica al arrendatario y a su
    hogar en la app (README, sección 9): el documento les llega a ellos, así que no muestra
    deudas de antes de su arriendo."""
    inicios = [
        m.membresia.fecha_inicio
        for m in await uow.membresias.buscar(
            conjunto_id,
            rol=Rol.RESIDENT,
            unidad_id=unidad_id,
            tipo_residente=TipoResidente.ARRENDATARIO,
        )
    ]
    return periodo_de(min(inicios)) if inicios else None


class ServicioDocumentos:
    def __init__(
        self,
        generador: GeneradorPdf,
        almacen: AlmacenArchivos,
        reloj: Reloj,
        url_app: str,
    ) -> None:
        self._generador = generador
        self._almacen = almacen
        self._reloj = reloj
        self._url = url_app.rstrip("/")

    @property
    def url_app(self) -> str:
        return self._url

    def url_verificacion(self, codigo: str) -> str:
        return f"{self._url}/verificar/{codigo}"

    async def procesar(
        self, uow: UnidadDeTrabajo, trabajo: TrabajoDocumento
    ) -> DocumentoGenerado | None:
        conjunto = await uow.conjuntos.por_id(trabajo.conjunto_id)
        if conjunto is None:
            return None
        # Un conjunto inactivo (suscripción cancelada) no genera ni envía documentos, salvo
        # las facturas de suscripción que tuCasa aún le cobra.
        if not conjunto.activo and trabajo.tipo != TipoDocumentoGenerado.FACTURA_SUSCRIPCION:
            _log.info("Trabajo %s omitido: el conjunto %s está inactivo", trabajo.id, conjunto.id)
            return None
        contenido = await self._contenido(uow, conjunto, trabajo.tipo, trabajo.entidad_id)
        if contenido is None:
            _log.warning("Trabajo %s sin entidad: %s", trabajo.id, trabajo.entidad_id)
            return None
        return await self.generar(
            uow, conjunto, trabajo.tipo, trabajo.entidad_id, contenido, trabajo.enviar_correo
        )

    async def generar(
        self,
        uow: UnidadDeTrabajo,
        conjunto: Conjunto,
        tipo: TipoDocumentoGenerado,
        entidad_id: UUID,
        contenido: Contenido,
        enviar_correo: bool,
    ) -> DocumentoGenerado:
        logo = await logo_conjunto.leer(uow, self._almacen, conjunto.id)
        datos = {
            "conjunto": _conjunto_datos(conjunto, logo.data_uri() if logo else None),
            **contenido.datos,
        }
        pdf = await asyncio.to_thread(self._generador.generar, _PLANTILLA[tipo], datos)
        archivo = await guardar_archivo(
            uow,
            self._almacen,
            conjunto.id,
            None,
            f"documentos/{tipo.value.lower()}",
            contenido.nombre_archivo,
            pdf,
            SOLO_PDF,
            _MAX_PDF,
        )
        documento = await uow.documentos_generados.crear(
            conjunto.id,
            tipo,
            entidad_id,
            archivo.id,
            hashlib.sha256(pdf).hexdigest(),
            self._reloj.ahora(),
        )
        if enviar_correo:
            for destinatario in contenido.destinatarios:
                await uow.correos.encolar(
                    NuevoCorreo(
                        conjunto_id=conjunto.id,
                        tipo=tipo.value,
                        destinatario=destinatario,
                        asunto=f"[{conjunto.nombre}] {contenido.asunto}",
                        cuerpo=contenido.cuerpo + FIRMA_CORREO,
                        documento_id=documento.id,
                        adjunto_llave=archivo.llave,
                        adjunto_nombre=archivo.nombre,
                    )
                )
        return documento

    async def _contenido(
        self,
        uow: UnidadDeTrabajo,
        conjunto: Conjunto,
        tipo: TipoDocumentoGenerado,
        entidad_id: UUID,
    ) -> Contenido | None:
        if tipo == TipoDocumentoGenerado.CUENTA_COBRO:
            return await self._cuenta_cobro(uow, conjunto, entidad_id)
        if tipo == TipoDocumentoGenerado.RECIBO_PAGO:
            return await self._recibo(uow, conjunto, entidad_id)
        if tipo in {TipoDocumentoGenerado.PAZ_Y_SALVO, TipoDocumentoGenerado.CERTIFICADO_DEUDA}:
            certificado = await uow.certificados.por_id(conjunto.id, entidad_id)
            emitido = certificado is not None and certificado.codigo_verificacion is not None
            return await self._certificado(uow, certificado) if emitido and certificado else None
        if tipo in _DOCUMENTOS_CONVIVENCIA:
            return await self._convivencia(uow, conjunto.id, tipo, entidad_id)
        if tipo == TipoDocumentoGenerado.FACTURA_SUSCRIPCION:
            return await self._factura_suscripcion(uow, conjunto, entidad_id)
        return None

    async def _factura_suscripcion(
        self, uow: UnidadDeTrabajo, conjunto: Conjunto, factura_id: UUID
    ) -> Contenido | None:
        """La factura va al correo de la administración del conjunto o, si no lo tiene, a sus
        administradores. Los datos de tuCasa salen de la foto guardada al emitir (aunque el PDF
        se regenere después de cambiarlos); solo una factura sin foto usa los actuales."""
        factura = await uow.suscripciones.factura(factura_id)
        emisor = (
            factura.emisor
            if factura is not None and factura.emisor is not None
            else await uow.suscripciones.datos_facturacion()
        )
        if factura is None or factura.conjunto_id != conjunto.id or emisor is None:
            return None
        if conjunto.email_administracion:
            destinatarios: tuple[str, ...] = (conjunto.email_administracion,)
        else:
            destinatarios = tuple(
                sorted(
                    {
                        m.usuario.email
                        for m in await uow.membresias.buscar(conjunto.id, rol=Rol.ADMIN)
                    }
                )
            )
        periodicidad = "anual" if factura.periodicidad == Periodicidad.ANUAL else "mensual"
        return Contenido(
            nombre_archivo=f"factura-suscripcion-{factura.numero}.pdf",
            datos={
                "emisor": {
                    "razon_social": emisor.razon_social,
                    "nit": emisor.nit,
                    "direccion": emisor.direccion,
                    "ciudad": emisor.ciudad,
                    "telefono": emisor.telefono,
                    "email": emisor.email,
                    "instrucciones_pago": emisor.instrucciones_pago,
                },
                "factura": {
                    "numero": factura.numero,
                    "emision": factura.fecha_emision,
                    "vencimiento": factura.fecha_vencimiento,
                    "periodicidad": periodicidad,
                    "desde": factura.periodo_desde,
                    "hasta": factura.periodo_hasta,
                    "viviendas": factura.cantidad_viviendas,
                    "total": factura.valor_total,
                },
                "pasos": [
                    {"concepto": p.concepto, "valor": p.valor, "negociado": p.negociado}
                    for p in factura.pasos
                ],
            },
            destinatarios=destinatarios,
            asunto=f"Factura de suscripción a tuCasa N.º {factura.numero}",
            cuerpo=(
                f"Adjuntamos la factura N.º {factura.numero} de la suscripción {periodicidad} a "
                f"tuCasa, del {factura.periodo_desde:%d/%m/%Y} al "
                f"{factura.periodo_hasta:%d/%m/%Y}.\n\n"
                f"Valor: {pesos(factura.valor_total)}\n"
                f"Fecha límite de pago: {factura.fecha_vencimiento:%d/%m/%Y}\n\n"
                f"Forma de pago:\n{emisor.instrucciones_pago}\n\n"
                f"Consulta tus facturas en {self._url}/suscripcion"
            ),
        )

    async def _convivencia(
        self,
        uow: UnidadDeTrabajo,
        conjunto_id: UUID,
        tipo: TipoDocumentoGenerado,
        proceso_id: UUID,
    ) -> Contenido | None:
        proceso = await uow.convivencia.proceso(conjunto_id, proceso_id)
        if proceso is None:
            return None
        if tipo == TipoDocumentoGenerado.CITACION_DESCARGOS:
            return await self._citacion(uow, proceso)
        return await self._decision(uow, proceso)

    def _proceso_datos(self, proceso: ProcesoSancion) -> dict[str, object]:
        return {
            "radicado": proceso.radicado,
            "unidad": proceso.unidad_etiqueta,
            "conducta": proceso.conducta,
            "articulo": proceso.articulo,
            "organo": _ORGANO[proceso.organo_decisor],
            "hechos": proceso.hechos,
            "plazo_descargos": proceso.plazo_descargos,
            "plazo_recurso": (
                proceso.plazo_recurso if proceso.estado == EstadoSancion.SANCIONADO else None
            ),
            "valor_multa": proceso.valor_multa if proceso.estado != EstadoSancion.ARCHIVADO else 0,
            "dias_restriccion": (
                proceso.dias_restriccion if proceso.estado != EstadoSancion.ARCHIVADO else 0
            ),
            "restriccion_desde": proceso.restriccion_desde,
            "restriccion_hasta": proceso.restriccion_hasta,
        }

    async def _correos_unidad(
        self, uow: UnidadDeTrabajo, proceso: ProcesoSancion
    ) -> tuple[str, ...]:
        miembros = await uow.membresias.buscar(
            proceso.conjunto_id, rol=Rol.RESIDENT, unidad_id=proceso.unidad_id
        )
        return tuple(sorted({m.usuario.email for m in miembros}))

    async def _citacion(self, uow: UnidadDeTrabajo, proceso: ProcesoSancion) -> Contenido | None:
        citaciones = [
            a
            for a in await uow.convivencia.actuaciones(proceso.conjunto_id, proceso.id)
            if a.tipo == TipoActuacion.CITACION
        ]
        if not citaciones or proceso.plazo_descargos is None:
            return None
        citacion = citaciones[-1]
        url = f"{self._url}/convivencia/{proceso.id}"
        return Contenido(
            nombre_archivo=f"citacion-{proceso.radicado}.pdf",
            datos={
                "proceso": self._proceso_datos(proceso),
                "citacion": {"fecha": citacion.fecha, "texto": citacion.texto},
                "url_expediente": url,
            },
            destinatarios=await self._correos_unidad(uow, proceso),
            asunto=f"Citación a descargos {proceso.radicado} · {proceso.unidad_etiqueta}",
            cuerpo=(
                f"Adjuntamos la citación a descargos del proceso {proceso.radicado} "
                f"({proceso.conducta}). Puedes presentar tus descargos hasta el "
                f"{proceso.plazo_descargos:%d/%m/%Y} en {url}"
            ),
            unidad_id=proceso.unidad_id,
        )

    async def _decision(self, uow: UnidadDeTrabajo, proceso: ProcesoSancion) -> Contenido | None:
        actuaciones = list(await uow.convivencia.actuaciones(proceso.conjunto_id, proceso.id))
        decisiones = [
            a
            for a in actuaciones
            if a.tipo in {TipoActuacion.DECISION, TipoActuacion.DECISION_RECURSO}
        ]
        if not decisiones:
            return None
        decision = decisiones[-1]
        acta = (
            await uow.documentos.por_id(proceso.conjunto_id, decision.acta_documento_id)
            if decision.acta_documento_id
            else None
        )
        resultado = _RESULTADO.get(proceso.estado, proceso.estado.value)
        titulo = (
            "Decisión del recurso"
            if decision.tipo == TipoActuacion.DECISION_RECURSO
            else "Decisión del proceso"
        )
        url = f"{self._url}/convivencia/{proceso.id}"
        return Contenido(
            nombre_archivo=f"decision-{proceso.radicado}.pdf",
            datos={
                "titulo": titulo,
                "resultado": resultado,
                "proceso": self._proceso_datos(proceso),
                "decision": {
                    "fecha": decision.fecha,
                    "texto": decision.texto,
                    "acta": acta.titulo if acta else None,
                },
                "actuaciones": [
                    {"fecha": a.fecha, "tipo": _ACTUACION[a.tipo], "texto": a.texto}
                    for a in actuaciones
                    if a.id != decision.id
                ],
                "url_expediente": url,
            },
            destinatarios=await self._correos_unidad(uow, proceso),
            asunto=f"{titulo} {proceso.radicado} · {resultado}",
            cuerpo=(
                f"Adjuntamos la decisión del proceso {proceso.radicado} ({proceso.conducta}): "
                f"{resultado.lower()}. Consulta el expediente en {url}"
            ),
            unidad_id=proceso.unidad_id,
        )

    async def _cuenta_cobro(
        self, uow: UnidadDeTrabajo, conjunto: Conjunto, cuenta_id: UUID
    ) -> Contenido | None:
        cuenta = await uow.cuentas_cobro.por_id(conjunto.id, cuenta_id)
        if cuenta is None:
            return None
        items = await uow.cuentas_cobro.items(cuenta.id)
        intereses = await uow.cuentas_cobro.intereses(cuenta.id)
        desde = await periodo_arriendo_vigente(uow, conjunto.id, cuenta.unidad_id)
        anteriores = [
            c
            for c in await uow.cuentas_cobro.con_saldo_de_unidad(conjunto.id, cuenta.unidad_id)
            if c.id != cuenta.id
            and c.periodo < cuenta.periodo
            and (desde is None or c.periodo >= desde)
        ]
        referencia = await uow.cuentas_cobro.referencia_de(conjunto.id, cuenta.unidad_id)
        recaudo = await uow.configuracion_recaudo.obtener(conjunto.id)
        saldo_anterior = sum(c.saldo_pendiente for c in anteriores)
        breb = None
        if CanalCuotas.LLAVE_BRE_B in recaudo.canales_cuotas and recaudo.breb_activo:
            breb = {
                "llave": recaudo.breb_llave,
                "tipo": recaudo.breb_tipo_llave.value if recaudo.breb_tipo_llave else None,
                "banco": recaudo.breb_banco,
                "titular": recaudo.breb_titular,
                "nit": recaudo.breb_nit_titular,
            }
        datos: dict[str, object] = {
            "cuenta": {
                "numero": f"{cuenta.anio}-{cuenta.numero:06d}",
                "periodo": cuenta.periodo,
                "unidad": cuenta.unidad_etiqueta,
                "emision": cuenta.fecha_emision,
                "vencimiento": cuenta.fecha_vencimiento,
                "capital": cuenta.valor_capital,
                "interes": cuenta.valor_interes_mora,
                "pagado": cuenta.capital_pagado + cuenta.interes_pagado,
                "saldo": cuenta.saldo_pendiente,
            },
            "anulacion": (
                {
                    "fecha": cuenta.anulada_en,
                    "motivo": cuenta.motivo_anulacion,
                    "por": cuenta.anulada_por_nombre,
                }
                if cuenta.anulada
                else None
            ),
            "items": [{"descripcion": i.descripcion, "valor": i.valor} for i in items],
            "intereses": [
                {
                    "periodo": i.periodo,
                    "tasa": i.tasa_aplicada,
                    "dias": i.dias_mora,
                    "valor": i.valor,
                }
                for i in intereses
                if i.valor > 0
            ],
            "anteriores": [
                {
                    "periodo": c.periodo,
                    "vencimiento": c.fecha_vencimiento,
                    "saldo": c.saldo_pendiente,
                }
                for c in anteriores
            ],
            "saldo_anterior": saldo_anterior,
            "total_a_pagar": saldo_anterior + cuenta.saldo_pendiente,
            "referencia": referencia,
            "breb": breb,
            "wompi": CanalCuotas.WOMPI in recaudo.canales_cuotas and recaudo.wompi_activo,
            "url_pago": f"{self._url}/residente/cartera",
        }
        if cuenta.anulada:
            numero = f"{cuenta.anio}-{cuenta.numero:06d}"
            return Contenido(
                nombre_archivo=f"cuenta-cobro-{cuenta.periodo}-{cuenta.unidad_etiqueta}-anulada.pdf",
                datos={**datos, "anteriores": [], "saldo_anterior": 0, "total_a_pagar": 0},
                destinatarios=await correos_con_finanzas(uow, conjunto.id, cuenta.unidad_id),
                asunto=f"Cuenta de cobro {numero} anulada · {cuenta.unidad_etiqueta}",
                cuerpo=(
                    f"La administración anuló la cuenta de cobro {numero} de la unidad "
                    f"{cuenta.unidad_etiqueta} (periodo {cuenta.periodo}). Ya no debes pagarla; "
                    "lo que hayas abonado a ella queda como saldo a favor de la unidad.\n\n"
                    f"Motivo: {cuenta.motivo_anulacion}\n\n"
                    f"Consulta tu estado de cuenta en {self._url}/residente/cartera"
                ),
                unidad_id=cuenta.unidad_id,
            )
        cuerpo = (
            f"Adjuntamos la cuenta de cobro {cuenta.anio}-{cuenta.numero:06d} de la unidad "
            f"{cuenta.unidad_etiqueta} (periodo {cuenta.periodo}).\n\n"
            f"Valor del periodo: {pesos(cuenta.saldo_pendiente)}\n"
            f"Total a pagar: {pesos(saldo_anterior + cuenta.saldo_pendiente)}\n"
            f"Fecha límite: {cuenta.fecha_vencimiento:%d/%m/%Y}\n"
            f"Referencia de pago: {referencia}\n\n"
            f"Paga o consulta tu estado de cuenta en {self._url}/residente/cartera"
        )
        return Contenido(
            nombre_archivo=f"cuenta-cobro-{cuenta.periodo}-{cuenta.unidad_etiqueta}.pdf",
            datos=datos,
            destinatarios=await correos_con_finanzas(uow, conjunto.id, cuenta.unidad_id),
            asunto=f"Cuenta de cobro {cuenta.periodo} · {cuenta.unidad_etiqueta}",
            cuerpo=cuerpo,
            unidad_id=cuenta.unidad_id,
        )

    async def _recibo(
        self, uow: UnidadDeTrabajo, conjunto: Conjunto, pago_id: UUID
    ) -> Contenido | None:
        pago = await uow.pagos_cuota.por_id(conjunto.id, pago_id)
        if pago is None or pago.numero_recibo is None:
            return None
        # Vigentes; en el recibo anulado, las que tenía al anularse (ya sin efecto).
        aplicaciones = [
            a
            for a in await uow.pagos_cuota.aplicaciones(pago.id)
            if (
                a.revertida_por == "ANULACION_PAGO"
                if pago.anulado_tras_aprobar
                else a.revertida_en is None
            )
        ]
        desde = await periodo_arriendo_vigente(uow, conjunto.id, pago.unidad_id)
        pendientes = [
            c
            for c in await uow.cuentas_cobro.con_saldo_de_unidad(conjunto.id, pago.unidad_id)
            if desde is None or c.periodo >= desde
        ]
        numero = f"{pago.anio_recibo}-{pago.numero_recibo:06d}"
        datos: dict[str, object] = {
            "recibo": {
                "numero": numero,
                "unidad": pago.unidad_etiqueta,
                "fecha_pago": pago.fecha_pago,
                "aprobado": pago.resuelto_en,
                "monto": pago.monto,
                "canal": pago.canal.value,
                "metodo": pago.metodo.value,
                "referencia": pago.referencia or pago.id_externo,
                "saldo_a_favor": (
                    pago.monto - sum(a.monto for a in aplicaciones)
                    if pago.anulado_tras_aprobar
                    else pago.sin_imputar
                ),
            },
            "anulacion": (
                {
                    "fecha": pago.anulado_en,
                    "motivo": pago.motivo_anulacion,
                    "por": pago.anulado_por_nombre,
                    "devolucion": pago.devolucion_fecha,
                }
                if pago.anulado_tras_aprobar
                else None
            ),
            "aplicaciones": [
                {
                    "periodo": a.periodo,
                    "interes": a.monto_interes,
                    "capital": a.monto_capital,
                }
                for a in aplicaciones
            ],
            "saldo_pendiente": sum(c.saldo_pendiente for c in pendientes),
        }
        if pago.anulado_tras_aprobar:
            devolucion = (
                f" La devolución se registró el {pago.devolucion_fecha:%d/%m/%Y}."
                if pago.devolucion_fecha
                else ""
            )
            return Contenido(
                nombre_archivo=f"recibo-{numero}-anulado.pdf",
                datos=datos,
                destinatarios=await correos_con_finanzas(uow, conjunto.id, pago.unidad_id),
                asunto=f"Recibo de pago {numero} anulado",
                cuerpo=(
                    f"La administración anuló el pago de {pesos(pago.monto)} del "
                    f"{pago.fecha_pago:%d/%m/%Y} de la unidad {pago.unidad_etiqueta} (recibo "
                    f"{numero}). Las cuentas que cubría vuelven a quedar pendientes.{devolucion}"
                    f"\n\nMotivo: {pago.motivo_anulacion}\n\nConsulta tu estado de cuenta en "
                    f"{self._url}/residente/cartera"
                ),
                unidad_id=pago.unidad_id,
            )
        cuerpo = (
            f"Recibimos tu pago de {pesos(pago.monto)} del {pago.fecha_pago:%d/%m/%Y} para la "
            f"unidad {pago.unidad_etiqueta}. Adjuntamos el recibo {numero}."
        )
        return Contenido(
            nombre_archivo=f"recibo-{numero}.pdf",
            datos=datos,
            destinatarios=await correos_con_finanzas(uow, conjunto.id, pago.unidad_id),
            asunto=f"Recibo de pago {numero}",
            cuerpo=cuerpo,
            unidad_id=pago.unidad_id,
        )

    async def _certificado(
        self, uow: UnidadDeTrabajo, certificado: CertificadoCartera
    ) -> Contenido:
        codigo = certificado.codigo_verificacion or ""
        url = self.url_verificacion(codigo)
        es_paz = certificado.tipo.value == TipoDocumentoGenerado.PAZ_Y_SALVO.value
        titulo = "Paz y salvo" if es_paz else "Certificado de deuda"
        datos: dict[str, object] = {
            "titulo": titulo,
            "es_paz_y_salvo": es_paz,
            "certificado": {
                "unidad": certificado.unidad_etiqueta,
                "fecha_corte": certificado.fecha_corte,
                "emitido": certificado.emitido_en,
                "vigente_hasta": certificado.vigente_hasta,
                "firmado_por": certificado.firmado_por_nombre,
                "codigo": codigo,
                **(certificado.datos or {}),
            },
            "url_verificacion": url,
            "qr": url,
        }
        usuario = await uow.usuarios.por_id(certificado.solicitado_por_id)
        cuerpo = (
            f"Adjuntamos el {titulo.lower()} de la unidad {certificado.unidad_etiqueta} con "
            f"corte al {certificado.fecha_corte:%d/%m/%Y}.\n\n"
            f"Cualquier persona puede verificar su autenticidad en {url}"
        )
        return Contenido(
            nombre_archivo=f"{'paz-y-salvo' if es_paz else 'certificado-deuda'}-{codigo}.pdf",
            datos=datos,
            destinatarios=(usuario.email,) if usuario is not None else (),
            asunto=f"{titulo} · {certificado.unidad_etiqueta}",
            cuerpo=cuerpo,
            unidad_id=certificado.unidad_id,
        )


# -- relevo -----------------------------------------------------------------------------------

AbrirUnidad = Callable[[Callable[[UnidadDeTrabajo], Awaitable[int]]], Awaitable[int]]


class ResultadoTrabajo(StrEnum):
    PROCESADO = "PROCESADO"
    # Ya estaba procesado (o fallido): un mensaje repetido no genera otra versión.
    OMITIDO = "OMITIDO"
    # Falló y se reintentará (en línea, después de la espera; con cola, cuando SQS lo devuelva).
    REINTENTAR = "REINTENTAR"
    # Falló y agotó los intentos: queda FALLIDO.
    FALLIDO = "FALLIDO"


async def procesar_trabajo(
    uow: UnidadDeTrabajo,
    servicio: ServicioDocumentos,
    trabajo: TrabajoDocumento,
    politica: PoliticaReintentos,
    reloj: Reloj,
) -> ResultadoTrabajo:
    """Procesa un trabajo ya bloqueado y pendiente. El documento y la marca de procesado se
    guardan juntos; si la generación falla, se deshace solo lo suyo (y se borra el PDF que
    alcanzó a subir) y se registra el intento fallido en la misma transacción."""
    try:
        async with uow.punto_de_guardado():
            await servicio.procesar(uow, trabajo)
            await uow.documentos_generados.marcar_procesado(trabajo.id, reloj.ahora())
    except Exception as error:
        intentos = trabajo.intentos + 1
        agotado = politica.agotado(intentos)
        _log.exception(
            "Falló el trabajo de documento %s (intento %s de %s)",
            trabajo.id,
            intentos,
            politica.max_intentos,
        )
        siguiente = None if agotado else politica.proximo_intento(intentos, reloj.ahora())
        await uow.documentos_generados.registrar_fallo(
            trabajo.id, str(error) or type(error).__name__, siguiente
        )
        return ResultadoTrabajo.FALLIDO if agotado else ResultadoTrabajo.REINTENTAR
    return ResultadoTrabajo.PROCESADO


async def procesar_mensaje(
    uow: UnidadDeTrabajo,
    servicio: ServicioDocumentos,
    trabajo_id: UUID,
    politica: PoliticaReintentos,
    reloj: Reloj,
) -> ResultadoTrabajo:
    """Worker: bloquea el trabajo del mensaje (espera a quien lo tenga) y sale si ya no está
    pendiente; así un mensaje duplicado de SQS no genera otra versión ni otro correo."""
    trabajo = await uow.documentos_generados.tomar_trabajo(trabajo_id)
    if trabajo is None:
        return ResultadoTrabajo.OMITIDO
    return await procesar_trabajo(uow, servicio, trabajo, politica, reloj)


async def relevar_trabajos(
    abrir: AbrirUnidad,
    cola: ColaTrabajos | None,
    servicio: ServicioDocumentos,
    reloj: Reloj,
    limite: int,
    politica: PoliticaReintentos,
) -> int:
    """Publica en la cola los trabajos pendientes o, sin cola, los procesa uno por uno.

    Con cola, cada trabajo se marca publicado en su propio punto de guardado: si falla la
    publicación de uno, los demás quedan marcados y no se publican de nuevo. Sin cola, cada
    trabajo va en su transacción; uno que falla queda programado para más tarde (espera
    exponencial) o FALLIDO al agotar los intentos, y los demás siguen."""

    async def publicar(uow: UnidadDeTrabajo) -> int:
        publicados = 0
        for trabajo in await uow.documentos_generados.trabajos_pendientes(limite, reloj.ahora()):
            try:
                async with uow.punto_de_guardado():
                    await uow.documentos_generados.marcar_publicado(trabajo.id, reloj.ahora())
                    if cola is not None:
                        await cola.publicar(trabajo)
            except Exception:
                _log.exception("No se pudo publicar el trabajo de documento %s", trabajo.id)
                continue
            publicados += 1
        return publicados

    if cola is not None:
        return await abrir(publicar)
    procesados = 0
    for _ in range(limite):

        async def uno(uow: UnidadDeTrabajo) -> int:
            trabajo = await uow.documentos_generados.siguiente_en_linea(reloj.ahora())
            if trabajo is None:
                return -1
            resultado = await procesar_trabajo(uow, servicio, trabajo, politica, reloj)
            return 1 if resultado == ResultadoTrabajo.PROCESADO else 0

        try:
            hecho = await abrir(uno)
        except Exception:
            # No se pudo ni registrar el fallo (por ejemplo, se cayó la conexión): el trabajo
            # sigue pendiente y los demás se intentan.
            _log.exception("Falló la generación de un documento")
            continue
        if hecho < 0:
            # No quedan trabajos listos.
            return procesados
        procesados += hecho
    return procesados


# -- consultas --------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class DocumentoConEnvios:
    documento: DocumentoGenerado
    envios: tuple[EnvioDocumento, ...]


async def documento_visible(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, documento_id: UUID
) -> DocumentoGenerado:
    documento = await uow.documentos_generados.por_id(contexto.conjunto_id, documento_id)
    if documento is None:
        raise NoEncontrado("DOCUMENTO_NO_ENCONTRADO", "El documento no existe")
    if documento.tipo == TipoDocumentoGenerado.INFORME_RECAUDO:
        exigir_lectura(contexto)
        return documento
    if documento.tipo == TipoDocumentoGenerado.INFORME_TRANSPARENCIA:
        if not ve_informes(contexto):
            raise AccesoDenegado("ROL_INSUFICIENTE", "Los informes son para los propietarios")
        return documento
    if documento.tipo == TipoDocumentoGenerado.FACTURA_SUSCRIPCION:
        exigir_lectura(contexto)
        return documento
    if documento.tipo in _DOCUMENTOS_CONVIVENCIA:
        proceso = await uow.convivencia.proceso(contexto.conjunto_id, documento.entidad_id)
        visible = proceso is not None and (
            contexto.tiene_rol(Rol.ADMIN, Rol.CONSEJO) or proceso.unidad_id in contexto.unidad_ids
        )
        if not visible:
            raise NoEncontrado("DOCUMENTO_NO_ENCONTRADO", "El documento no existe")
        return documento
    await _exigir_documento_de_cartera(uow, contexto, documento)
    return documento


async def _exigir_documento_de_cartera(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, documento: DocumentoGenerado
) -> None:
    """Cuentas de cobro, recibos y certificados: quien ve las finanzas de la unidad, y el
    arrendatario (y su familiar) solo los de su arriendo (README, sección 9)."""
    conjunto_id = contexto.conjunto_id
    if documento.tipo == TipoDocumentoGenerado.CUENTA_COBRO:
        cuenta = await uow.cuentas_cobro.por_id(conjunto_id, documento.entidad_id)
        if cuenta is not None:
            await exigir_cuenta_visible(uow, contexto, cuenta)
            return
    elif documento.tipo == TipoDocumentoGenerado.RECIBO_PAGO:
        pago = await uow.pagos_cuota.por_id(conjunto_id, documento.entidad_id)
        if pago is not None:
            await exigir_pago_visible(uow, contexto, pago)
            return
    elif documento.tipo in {
        TipoDocumentoGenerado.PAZ_Y_SALVO,
        TipoDocumentoGenerado.CERTIFICADO_DEUDA,
    }:
        certificado = await uow.certificados.por_id(conjunto_id, documento.entidad_id)
        if certificado is not None:
            await exigir_certificado_visible(uow, contexto, certificado)
            return
    raise NoEncontrado("DOCUMENTO_NO_ENCONTRADO", "El documento no existe")


async def ultimo_de(
    uow: UnidadDeTrabajo,
    contexto: ContextoConjunto,
    tipo: TipoDocumentoGenerado,
    entidad_id: UUID,
) -> DocumentoGenerado:
    documento = await uow.documentos_generados.ultimo(contexto.conjunto_id, tipo, entidad_id)
    if documento is None:
        raise NoEncontrado(
            "DOCUMENTO_EN_PROCESO", "El documento aún se está generando; intenta en unos segundos"
        )
    return await documento_visible(uow, contexto, documento.id)


async def _visible_en_listado(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, documento: DocumentoGenerado
) -> bool:
    """Los documentos de convivencia (citaciones y decisiones) solo los ven la administración,
    el consejo y la unidad del proceso, igual que en ``documento_visible``: el AUDITOR y el
    REVISOR_FISCAL leen la cartera, pero no los procesos disciplinarios."""
    if documento.tipo not in _DOCUMENTOS_CONVIVENCIA or contexto.tiene_rol(Rol.ADMIN, Rol.CONSEJO):
        return True
    proceso = await uow.convivencia.proceso(contexto.conjunto_id, documento.entidad_id)
    return proceso is not None and proceso.unidad_id in contexto.unidad_ids


async def listar_con_envios(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, tipo: TipoDocumentoGenerado | None
) -> list[DocumentoConEnvios]:
    exigir_lectura(contexto)
    documentos = [
        d
        for d in await uow.documentos_generados.listar(contexto.conjunto_id, tipo)
        if await _visible_en_listado(uow, contexto, d)
    ]
    return [
        DocumentoConEnvios(documento=d, envios=tuple(await uow.documentos_generados.envios(d.id)))
        for d in documentos
    ]


async def reenviar(
    uow: UnidadDeTrabajo,
    reloj: Reloj,
    contexto: ContextoConjunto,
    documento_id: UUID,
) -> None:
    """Regenera el documento como una versión nueva y lo envía de nuevo."""
    exigir_admin(contexto)
    documento = await documento_visible(uow, contexto, documento_id)
    await uow.documentos_generados.encolar_trabajo(
        contexto.conjunto_id, documento.tipo, documento.entidad_id, True, reloj.ahora()
    )


def codigo_verificacion() -> str:
    """Código público e impredecible para verificar certificados."""
    return secrets.token_hex(8).upper()


# -- informe mensual de recaudo ----------------------------------------------------------------

_ESPACIO_INFORMES = uuid.UUID(int=0)


def entidad_informe(conjunto_id: UUID, periodo: str) -> UUID:
    """Identificador estable del informe de un periodo (una versión por periodo)."""
    return uuid.uuid5(_ESPACIO_INFORMES, f"informe-recaudo:{conjunto_id}:{periodo}")


async def informe_recaudo(
    uow: UnidadDeTrabajo,
    servicio: ServicioDocumentos,
    reloj: Reloj,
    hoy: date,
) -> int:
    """Tarea diaria: envía al consejo y a la administración el informe de recaudo del mes
    anterior de cada conjunto en operación, una sola vez por periodo. No espera al primer día
    del mes: si ese día la tarea no corrió o falló, el informe sale en la siguiente ejecución.
    Cada conjunto va en su propio punto de guardado (uno que falla no deshace a los demás)."""
    periodo = periodo_de(hoy.replace(day=1) - timedelta(days=1))
    desde = inicio_periodo(periodo)
    enviados = 0
    tipo = TipoDocumentoGenerado.INFORME_RECAUDO
    for conjunto in await uow.conjuntos.activos():
        if conjunto.etapa != EtapaConjunto.EN_OPERACION or not conjunto.activo:
            continue
        entidad = entidad_informe(conjunto.id, periodo)
        try:
            async with uow.punto_de_guardado():
                await uow.documentos_generados.bloquear_entidad(conjunto.id, tipo, entidad)
                if await uow.documentos_generados.ultimo(conjunto.id, tipo, entidad) is not None:
                    continue
                await _generar_informe(uow, servicio, conjunto, periodo, desde, hoy, reloj)
        except Exception:
            _log.exception(
                "No se pudo generar el informe de recaudo %s del conjunto %s", periodo, conjunto.id
            )
            continue
        enviados += 1
    return enviados


async def _generar_informe(
    uow: UnidadDeTrabajo,
    servicio: ServicioDocumentos,
    conjunto: Conjunto,
    periodo: str,
    desde: date,
    hoy: date,
    reloj: Reloj,
) -> None:
    datos = await _datos_informe(uow, conjunto.id, periodo, desde, hoy, reloj)
    destinatarios = {
        m.usuario.email
        for rol in (Rol.CONSEJO, Rol.ADMIN)
        for m in await uow.membresias.buscar(conjunto.id, rol=rol)
        if m.usuario.activo
    }
    contenido = Contenido(
        nombre_archivo=f"informe-recaudo-{periodo}.pdf",
        datos=datos,
        destinatarios=tuple(sorted(destinatarios)),
        asunto=f"Informe de recaudo {periodo}",
        cuerpo=(
            f"Adjuntamos el informe de recaudo de {periodo}: facturado "
            f"{pesos(int(str(datos['facturado'])))}, recaudado "
            f"{pesos(int(str(datos['recaudado'])))}.\n\n"
            f"Consulta los indicadores en {servicio.url_app}/consejo/cartera"
        ),
    )
    await servicio.generar(
        uow,
        conjunto,
        TipoDocumentoGenerado.INFORME_RECAUDO,
        entidad_informe(conjunto.id, periodo),
        contenido,
        enviar_correo=True,
    )


async def _datos_informe(
    uow: UnidadDeTrabajo, conjunto_id: UUID, periodo: str, desde: date, hoy: date, reloj: Reloj
) -> dict[str, object]:
    resumen = await calcular_indicadores(uow, conjunto_id, periodo, hoy)
    canales = await uow.pagos_cuota.totales_por_canal(conjunto_id, desde, fin_de_mes(desde))
    unidades = [u for u in await uow.unidades.listar(conjunto_id) if u.activa]
    return {
        "periodo": periodo,
        "generado": reloj.ahora(),
        "facturado": resumen.facturado,
        "recaudado": resumen.recaudado,
        "porcentaje": resumen.porcentaje_recaudo,
        "cartera_vencida": resumen.cartera_vencida,
        "unidades_mora": resumen.unidades_en_mora,
        "unidades": len(unidades),
        "fondo": resumen.saldo_fondo,
        "canales": [{"canal": c.canal.value, "pagos": c.pagos, "total": c.total} for c in canales],
        "edades": [{"tramo": t, "valor": v} for t, v in resumen.cartera_por_edad.items()],
        "morosos": [
            {
                "unidad": m.unidad_etiqueta,
                "cuentas": m.cuentas_vencidas,
                "dias": (hoy - m.vencimiento_mas_antiguo).days,
                "saldo": m.saldo_vencido,
            }
            for m in resumen.morosos
        ],
    }


async def url_documento(
    uow: UnidadDeTrabajo, almacen: AlmacenArchivos, documento: DocumentoGenerado
) -> str:
    return await url_de(
        almacen, await uow.archivos.por_id(documento.conjunto_id, documento.archivo_id)
    )
