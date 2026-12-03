"""Documentos PDF de cartera (README, sección 6.4).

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
from uuid import UUID

from app.application.archivos import SOLO_PDF, guardar_archivo, url_de
from app.application.avisos import FIRMA_CORREO, pesos
from app.application.cartera import (
    calcular_indicadores,
    exigir_admin,
    exigir_finanzas_de,
    exigir_lectura,
)
from app.core.errores import NoEncontrado
from app.domain.cartera import (
    CertificadoCartera,
    DocumentoGenerado,
    EnvioDocumento,
    TrabajoDocumento,
    fin_de_mes,
    inicio_periodo,
    periodo_de,
)
from app.domain.entidades import Conjunto, ContextoConjunto, NuevoCorreo
from app.domain.enums import CanalCuotas, EtapaConjunto, Rol, TipoDocumentoGenerado, TipoResidente
from app.domain.puertos import (
    AlmacenArchivos,
    ColaTrabajos,
    GeneradorPdf,
    Reloj,
    UnidadDeTrabajo,
)

_log = logging.getLogger("tucasa.documentos")

_PLANTILLA = {
    TipoDocumentoGenerado.CUENTA_COBRO: "cuenta_cobro.html",
    TipoDocumentoGenerado.RECIBO_PAGO: "recibo_pago.html",
    TipoDocumentoGenerado.PAZ_Y_SALVO: "certificado.html",
    TipoDocumentoGenerado.CERTIFICADO_DEUDA: "certificado.html",
    TipoDocumentoGenerado.INFORME_RECAUDO: "informe_recaudo.html",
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


def _conjunto_datos(conjunto: Conjunto) -> dict[str, object]:
    return {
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
    el titular permite ver las finanzas."""
    correos = {
        m.usuario.email
        for m in await uow.membresias.miembros(conjunto_id)
        if m.membresia.activo
        and m.membresia.rol == Rol.RESIDENT
        and m.membresia.unidad_id == unidad_id
        and (m.membresia.tipo_residente != TipoResidente.FAMILIAR or m.membresia.ve_finanzas)
    }
    return tuple(sorted(correos))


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
        datos = {"conjunto": _conjunto_datos(conjunto), **contenido.datos}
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
            if certificado is None or certificado.codigo_verificacion is None:
                return None
            return await self._certificado(uow, certificado)
        return None

    async def _cuenta_cobro(
        self, uow: UnidadDeTrabajo, conjunto: Conjunto, cuenta_id: UUID
    ) -> Contenido | None:
        cuenta = await uow.cuentas_cobro.por_id(conjunto.id, cuenta_id)
        if cuenta is None:
            return None
        items = await uow.cuentas_cobro.items(cuenta.id)
        intereses = await uow.cuentas_cobro.intereses(cuenta.id)
        anteriores = [
            c
            for c in await uow.cuentas_cobro.con_saldo_de_unidad(conjunto.id, cuenta.unidad_id)
            if c.id != cuenta.id and c.periodo < cuenta.periodo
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
        aplicaciones = await uow.pagos_cuota.aplicaciones(pago.id)
        pendientes = await uow.cuentas_cobro.con_saldo_de_unidad(conjunto.id, pago.unidad_id)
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
                "saldo_a_favor": pago.sin_imputar,
            },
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


async def relevar_trabajos(
    abrir: AbrirUnidad,
    cola: ColaTrabajos | None,
    servicio: ServicioDocumentos,
    reloj: Reloj,
    limite: int,
) -> int:
    """Publica en la cola los trabajos pendientes o, sin cola, los procesa uno por uno (cada
    uno en su transacción: un PDF fallido no bloquea a los demás)."""

    async def pendientes(uow: UnidadDeTrabajo) -> int:
        trabajos = await uow.documentos_generados.trabajos_pendientes(limite)
        for trabajo in trabajos:
            if cola is not None:
                await cola.publicar(trabajo)
                await uow.documentos_generados.marcar_publicado(trabajo.id, reloj.ahora())
        return len(trabajos) if cola is not None else 0

    if cola is not None:
        return await abrir(pendientes)
    procesados = 0
    for _ in range(limite):

        async def uno(uow: UnidadDeTrabajo) -> int:
            trabajos = await uow.documentos_generados.trabajos_pendientes(1)
            if not trabajos:
                return 0
            trabajo = trabajos[0]
            await servicio.procesar(uow, trabajo)
            await uow.documentos_generados.marcar_publicado(trabajo.id, reloj.ahora())
            return 1

        try:
            hecho = await abrir(uno)
        except Exception:
            _log.exception("Falló la generación de un documento")
            break
        if hecho == 0:
            break
        procesados += hecho
    return procesados


# -- consultas --------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class DocumentoConEnvios:
    documento: DocumentoGenerado
    envios: tuple[EnvioDocumento, ...]


async def _unidad_de_documento(uow: UnidadDeTrabajo, documento: DocumentoGenerado) -> UUID | None:
    conjunto_id = documento.conjunto_id
    if documento.tipo == TipoDocumentoGenerado.CUENTA_COBRO:
        cuenta = await uow.cuentas_cobro.por_id(conjunto_id, documento.entidad_id)
        return cuenta.unidad_id if cuenta else None
    if documento.tipo == TipoDocumentoGenerado.RECIBO_PAGO:
        pago = await uow.pagos_cuota.por_id(conjunto_id, documento.entidad_id)
        return pago.unidad_id if pago else None
    if documento.tipo in {
        TipoDocumentoGenerado.PAZ_Y_SALVO,
        TipoDocumentoGenerado.CERTIFICADO_DEUDA,
    }:
        certificado = await uow.certificados.por_id(conjunto_id, documento.entidad_id)
        return certificado.unidad_id if certificado else None
    return None


async def documento_visible(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, documento_id: UUID
) -> DocumentoGenerado:
    documento = await uow.documentos_generados.por_id(contexto.conjunto_id, documento_id)
    if documento is None:
        raise NoEncontrado("DOCUMENTO_NO_ENCONTRADO", "El documento no existe")
    if documento.tipo == TipoDocumentoGenerado.INFORME_RECAUDO:
        exigir_lectura(contexto)
        return documento
    unidad_id = await _unidad_de_documento(uow, documento)
    if unidad_id is None:
        raise NoEncontrado("DOCUMENTO_NO_ENCONTRADO", "El documento no existe")
    exigir_finanzas_de(contexto, unidad_id)
    return documento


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


async def listar_con_envios(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, tipo: TipoDocumentoGenerado | None
) -> list[DocumentoConEnvios]:
    exigir_lectura(contexto)
    documentos = await uow.documentos_generados.listar(contexto.conjunto_id, tipo)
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
    """Tarea mensual: el primer día de cada mes envía al consejo y a la administración el
    informe de recaudo del mes anterior de cada conjunto en operación (una sola vez)."""
    if hoy.day != 1:
        return 0
    periodo = periodo_de(hoy - timedelta(days=1))
    desde = inicio_periodo(periodo)
    enviados = 0
    for conjunto in await uow.conjuntos.listar():
        if conjunto.etapa != EtapaConjunto.EN_OPERACION or not conjunto.activo:
            continue
        entidad = entidad_informe(conjunto.id, periodo)
        tipo = TipoDocumentoGenerado.INFORME_RECAUDO
        if await uow.documentos_generados.ultimo(conjunto.id, tipo, entidad) is not None:
            continue
        datos = await _datos_informe(uow, conjunto.id, periodo, desde, hoy, reloj)
        destinatarios = {
            m.usuario.email
            for rol in (Rol.CONSEJO, Rol.ADMIN)
            for m in await uow.membresias.buscar(conjunto.id, rol=rol)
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
        await servicio.generar(uow, conjunto, tipo, entidad, contenido, enviar_correo=True)
        enviados += 1
    return enviados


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
