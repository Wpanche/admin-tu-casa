"""Fábrica de la aplicación FastAPI."""

import asyncio
import contextlib
import logging
from collections.abc import AsyncIterator, Awaitable, Callable, Sequence
from contextlib import asynccontextmanager
from datetime import date, datetime
from typing import Any
from zoneinfo import ZoneInfo

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from psycopg import errors as pg_errors

from app.api.deps import (
    Dependencias,
    ParametrosCorreo,
    ParametrosPagos,
    ParametrosPorteria,
    ParametrosPush,
)
from app.api.v1 import (
    anuncios,
    asambleas,
    cartera,
    censo,
    comercio,
    comunidad,
    configuracion,
    conjunto,
    contabilidad,
    cuenta,
    derechos_titular,
    domicilios,
    eventos,
    gestion,
    informes,
    licitaciones,
    llamadas,
    parqueaderos,
    plataforma,
    porteria,
    presupuesto,
    push,
    radicacion,
    registros,
    residentes,
    suscripciones,
    transparencia,
    trasteos,
    visitas,
    vitrina,
)
from app.api.v1 import (
    consejo as consejo_api,
)
from app.api.v1 import (
    fraude as fraude_api,
)
from app.api.v1 import notificaciones as notificaciones_api
from app.api.v1 import reservas_externas as reservas_externas_api
from app.application import domicilios as domicilios_casos
from app.application import facturacion_electronica as facturacion
from app.application import fraude, reservas_externas
from app.application.alertas import revisar_controles
from app.application.asambleas import depurar_poderes, recordar_asambleas
from app.application.auditores import gestionar_turnos
from app.application.avisos import (
    Avisos,
    depurar_correos,
    descartar_correos_inactivos,
    despachar_correos,
)
from app.application.cartera import (
    cargar_tasa_referencia,
    facturacion_automatica,
    liquidar_intereses,
)
from app.application.cobros import Pasarela, anonimizar_cobros, conciliar_pagos_wompi
from app.application.comercio import anonimizar_emprendimientos
from app.application.consejo import avisar_periodos_vencidos as avisar_periodos_consejo
from app.application.contabilidad import registrar_facturas
from app.application.convivencia import firmar_vencidos, revisar_rondas
from app.application.derechos_titular import (
    alertar_vencimientos as alertar_solicitudes_titular,
)
from app.application.derechos_titular import expirar_copias, procesar_copias
from app.application.documentos_pdf import informe_recaudo, relevar_trabajos
from app.application.egresos import revisar_votaciones
from app.application.informes import publicar_mensuales
from app.application.llamadas import cerrar_no_contestadas
from app.application.mantenimientos import alertar_vencimientos
from app.application.notificaciones import (
    AvisosDiferidos,
    despachar_avisos_push,
    purgar_avisos_push,
    purgar_notificaciones,
    purgar_suscripciones_inactivas,
)
from app.application.pagos_cuota import conciliar_pagos_cuota_wompi
from app.application.parqueaderos import (
    alertar_tiempos_excedidos,
    finalizar_prestamos,
    vencer_asignaciones_sorteo,
    vencer_avisos_llegada,
)
from app.application.porteria import recordar_correspondencia
from app.application.radicacion import avisar_vencimientos
from app.application.registros import recordar_vencimientos
from app.application.reservas import vencer_pendientes as vencer_reservas_pendientes
from app.application.residencia import aplicar_arriendos_vigentes
from app.application.residentes import avisar_arriendos_por_vencer, cerrar_arriendos_vencidos
from app.application.secretos import limpiar_reemplazados
from app.application.suscripciones import avisar_cambios as avisar_cambios_suscripcion
from app.application.suscripciones import facturar_suscripciones
from app.application.tiempo_real import Difusion
from app.application.visitas import anonimizar_visitantes, vencer_visitas
from app.core.config import Settings, obtener_settings
from app.core.errores import ErrorDominio
from app.domain.domicilios import EnvioPendiente
from app.domain.enums import GRUPO_SUPER_ADMIN
from app.domain.mensajeria import PoliticaReintentos
from app.domain.puertos import UnidadDeTrabajo
from app.domain.puertos_domicilios import ProveedorDomicilios
from app.domain.puertos_facturacion import ProveedorFacturacion
from app.infrastructure.aws.almacen_s3 import AlmacenS3
from app.infrastructure.aws.cola_sqs import ColaSqs, ColaTrabajosSqs
from app.infrastructure.aws.correo_ses import EnviadorSes
from app.infrastructure.aws.llamadas_chime import ProveedorLlamadasChime
from app.infrastructure.aws.secretos import AlmacenSecretosManager
from app.infrastructure.cognito.proveedor import ProveedorIdentidadCognito
from app.infrastructure.cognito.verificador import (
    ProveedorLlavesJwks,
    VerificadorAccessTokenCognito,
)
from app.infrastructure.db.oyente import OyenteEventosPostgres
from app.infrastructure.db.pool import crear_pool
from app.infrastructure.domicilios.contrato_estandar import ContratoEstandar
from app.infrastructure.facturacion.factus import ProveedorFactus
from app.infrastructure.ia.bedrock import AnalizadorBedrock
from app.infrastructure.pdf.generador import GeneradorPdfWeasyprint
from app.infrastructure.push.web_push import CanalWebPush
from app.infrastructure.reloj import RelojSistema
from app.infrastructure.tasas.fuente_http import CamposTasa, FuenteTasaHttp
from app.infrastructure.wompi.cliente import PasarelaWompiHttp

_log = logging.getLogger("tucasa")


def _fuente_tasa(settings: Settings) -> FuenteTasaHttp | None:
    if settings.tasa_referencia_url is None:
        return None
    return FuenteTasaHttp(
        settings.tasa_referencia_url,
        CamposTasa(
            vigente_desde=settings.tasa_referencia_campo_desde or "",
            vigente_hasta=settings.tasa_referencia_campo_hasta or "",
            interes_bancario_corriente=settings.tasa_referencia_campo_ibc or "",
            tasa_usura=settings.tasa_referencia_campo_usura or "",
        ),
        settings.tasa_referencia_timeout_segundos,
    )


def analizador_ia(settings: Settings) -> AnalizadorBedrock | None:
    entrada = settings.bedrock_precio_entrada_usd_millon
    salida = settings.bedrock_precio_salida_usd_millon
    if settings.bedrock_modelo is None or entrada is None or salida is None:
        return None
    return AnalizadorBedrock(
        region=settings.bedrock_region or settings.aws_region,
        modelo=settings.bedrock_modelo,
        precio_entrada_usd_millon=entrada,
        precio_salida_usd_millon=salida,
        max_tokens=settings.bedrock_max_tokens,
        max_reintentos=settings.bedrock_max_reintentos,
        timeout_segundos=settings.bedrock_timeout_segundos,
    )


def dependencias_de_produccion(settings: Settings) -> Dependencias:
    difusion = Difusion()
    cola_documentos = (
        ColaTrabajosSqs(
            ColaSqs(settings.aws_region, settings.sqs_documentos_url, settings.sqs_endpoint_url)
        )
        if settings.sqs_documentos_url
        else None
    )
    return Dependencias(
        pool=crear_pool(
            settings.dsn, settings.db_pool_min, settings.db_pool_max, settings.zona_horaria
        ),
        verificador_tokens=VerificadorAccessTokenCognito(
            ProveedorLlavesJwks(settings.cognito_jwks_url),
            issuer=settings.cognito_issuer,
            client_id=settings.cognito_app_client_id,
        ),
        proveedor_identidad=ProveedorIdentidadCognito(
            settings.aws_region, settings.cognito_user_pool_id
        ),
        reloj=RelojSistema(),
        almacen=AlmacenS3(
            settings.aws_region,
            settings.s3_bucket,
            settings.s3_endpoint_url,
            settings.s3_endpoint_publico_url,
        ),
        enviador_correo=EnviadorSes(
            settings.aws_region, settings.ses_remitente, settings.ses_configuracion_eventos
        ),
        avisos=Avisos(settings.app_url),
        correo=ParametrosCorreo(
            intervalo_segundos=settings.correo_intervalo_segundos,
            lote=settings.correo_lote,
            max_intentos=settings.correo_max_intentos,
            despachar_en_segundo_plano=settings.despachar_correos,
            segundos_reintento=settings.correo_segundos_reintento,
            max_segundos_reintento=settings.correo_max_segundos_reintento,
            minutos_abandono=settings.correo_minutos_abandono,
        ),
        archivo_max_bytes=settings.archivo_max_bytes,
        push=CanalWebPush(
            settings.vapid_llave_publica,
            settings.vapid_llave_privada.get_secret_value(),
            settings.vapid_contacto,
            settings.push_timeout_segundos,
            settings.push_hosts_permitidos,
        ),
        llamadas=ProveedorLlamadasChime(settings.aws_region),
        porteria=ParametrosPorteria(
            intentos_por_minuto=settings.porteria_intentos_por_minuto,
            timbre_segundos=settings.llamada_timbre_segundos,
        ),
        zona_horaria=ZoneInfo(settings.zona_horaria),
        secretos=AlmacenSecretosManager(
            settings.aws_region, settings.secretos_prefijo, settings.secretos_endpoint_url
        ),
        wompi=PasarelaWompiHttp(
            settings.wompi_url_pruebas,
            settings.wompi_url_produccion,
            settings.wompi_url_checkout,
            settings.wompi_timeout_segundos,
        ),
        pagos=ParametrosPagos(
            minutos_enlace=settings.wompi_minutos_enlace,
            sse_keepalive_segundos=settings.sse_keepalive_segundos,
            sse_max_segundos=settings.sse_max_segundos,
        ),
        difusion=difusion,
        oyente=OyenteEventosPostgres(settings.dsn, difusion),
        generador_pdf=GeneradorPdfWeasyprint(ZoneInfo(settings.zona_horaria)),
        mfa_cache_segundos=settings.mfa_cache_segundos,
        cola_documentos=cola_documentos,
        fuente_tasa=_fuente_tasa(settings),
        analizador_ia=analizador_ia(settings),
        ia_minutos_abandono=settings.ia_minutos_abandono,
        ia_max_intentos=settings.ia_max_intentos,
        reintentos_documentos=PoliticaReintentos(
            settings.documentos_max_intentos,
            settings.documentos_segundos_reintento,
            settings.documentos_max_segundos_reintento,
        ),
        parametros_push=ParametrosPush(
            lote=settings.push_lote,
            concurrencia=settings.push_concurrencia,
            max_intentos=settings.push_max_intentos,
            segundos_reintento=settings.push_segundos_reintento,
            max_segundos_reintento=settings.push_max_segundos_reintento,
            minutos_abandono=settings.push_minutos_abandono,
            hosts_permitidos=settings.push_hosts_permitidos,
        ),
        facturador=ProveedorFactus(
            settings.factus_url_pruebas,
            settings.factus_url_produccion,
            settings.factus_timeout_segundos,
        ),
        envio_facturas=facturacion.ParametrosEnvio(
            minutos_abandono=settings.factus_minutos_abandono,
            max_minutos_reintento=settings.factus_max_minutos_reintento,
        ),
        domicilios=ContratoEstandar(settings.domicilios_timeout_segundos),
        dias_recuperacion_secretos=settings.secretos_dias_recuperacion,
        envio_domicilios=domicilios_casos.ParametrosEnvioDomicilios(
            minutos_abandono=settings.domicilios_minutos_abandono,
            max_intentos=settings.domicilios_max_intentos,
            max_minutos_reintento=settings.domicilios_max_minutos_reintento,
        ),
    )


async def despachar_cola(dependencias: Dependencias) -> int:
    """Envía un lote de la cola de correos: lo toma en una transacción corta, envía sin
    transacción abierta y cierra cada correo en la suya."""
    return await despachar_correos(
        dependencias.en_transaccion,
        dependencias.enviador_correo,
        dependencias.almacen,
        dependencias.reloj,
        dependencias.correo.lote,
        dependencias.correo.reintentos,
        dependencias.correo.minutos_abandono,
    )


async def procesar_avisos_push(dependencias: Dependencias) -> int:
    """Envía un lote de la bandeja de salida de avisos push."""
    parametros = dependencias.parametros_push
    return await despachar_avisos_push(
        dependencias.en_transaccion,
        dependencias.notificaciones,
        dependencias.reloj,
        parametros.reintentos,
        parametros.lote,
        parametros.concurrencia,
        parametros.minutos_abandono,
    )


async def en_transaccion[T](
    dependencias: Dependencias, trabajo: Callable[[UnidadDeTrabajo], Awaitable[T]]
) -> T:
    return await dependencias.en_transaccion(trabajo)


async def preparar_copias_titular(dependencias: Dependencias) -> int:
    """Prepara las copias de datos que pidieron los titulares («Mis datos»)."""

    async def preparar(uow: UnidadDeTrabajo) -> int:
        return await procesar_copias(
            uow,
            dependencias.almacen,
            dependencias.notificaciones,
            dependencias.reintentos_documentos,
            dependencias.reloj.ahora(),
            dependencias.lote_copias_titular,
        )

    return await en_transaccion(dependencias, preparar)


async def relevar_documentos(dependencias: Dependencias) -> int:
    """Publica en SQS los trabajos de documentos pendientes o, sin cola, los procesa."""
    return await relevar_trabajos(
        lambda trabajo: en_transaccion(dependencias, trabajo),
        dependencias.cola_documentos,
        dependencias.documentos,
        dependencias.reloj,
        dependencias.lote_documentos,
        dependencias.reintentos_documentos,
    )


async def _enviar_un_documento(
    dependencias: Dependencias,
    proveedor: ProveedorFacturacion,
    parametros: facturacion.ParametrosEnvio,
) -> bool:
    """Toma un documento en una transacción, lo envía sin transacción abierta (la DIAN
    tarda unos segundos) y guarda el resultado en otra. Falso si no había nada por enviar."""
    tomados: list[facturacion.TrabajoEnvio] = []

    async def tomar(uow: UnidadDeTrabajo) -> int:
        trabajo = await facturacion.tomar(
            uow, dependencias.reloj.ahora(), parametros.minutos_abandono
        )
        tomados.extend([trabajo] if trabajo else [])
        return len(tomados)

    if not await en_transaccion(dependencias, tomar):
        return False
    trabajo = tomados[0]
    resultado = await facturacion.enviar(trabajo, proveedor, dependencias.secretos)

    async def cerrar(uow: UnidadDeTrabajo) -> int:
        await facturacion.cerrar(
            uow,
            dependencias.notificaciones,
            trabajo,
            resultado,
            dependencias.reloj.ahora(),
            parametros.max_minutos_reintento,
        )
        return 1

    await en_transaccion(dependencias, cerrar)
    return True


async def enviar_facturas_electronicas(dependencias: Dependencias) -> int:
    """Envía al proveedor, una por una, las facturas y notas crédito pendientes."""
    proveedor, parametros = dependencias.facturador, dependencias.envio_facturas
    if proveedor is None or parametros is None:
        return 0
    enviados = 0
    while enviados < dependencias.lote_documentos and await _enviar_un_documento(
        dependencias, proveedor, parametros
    ):
        enviados += 1
    return enviados


async def _enviar_un_aviso_domicilio(
    dependencias: Dependencias,
    proveedor: ProveedorDomicilios,
    parametros: domicilios_casos.ParametrosEnvioDomicilios,
) -> bool:
    """Toma un aviso en una transacción, lo envía sin transacción abierta y guarda el
    resultado en otra. Falso si no había nada por enviar."""
    tomados: list[EnvioPendiente] = []

    async def tomar(uow: UnidadDeTrabajo) -> int:
        envio = await domicilios_casos.tomar_envio(uow, dependencias.reloj.ahora(), parametros)
        tomados.extend([envio] if envio else [])
        return len(tomados)

    if not await en_transaccion(dependencias, tomar):
        return False
    envio = tomados[0]
    resultado = await domicilios_casos.enviar(envio, proveedor, dependencias.firmas_domicilios)

    async def cerrar(uow: UnidadDeTrabajo) -> int:
        await domicilios_casos.cerrar_envio(
            uow, envio, resultado, dependencias.reloj.ahora(), parametros
        )
        return 1

    await en_transaccion(dependencias, cerrar)
    return True


async def enviar_avisos_domicilios(dependencias: Dependencias) -> int:
    """Envía a las apps de domicilios, uno por uno, los avisos de entrada y salida."""
    proveedor, parametros = dependencias.domicilios, dependencias.envio_domicilios
    if proveedor is None or parametros is None:
        return 0
    enviados = 0
    while enviados < dependencias.lote_documentos and await _enviar_un_aviso_domicilio(
        dependencias, proveedor, parametros
    ):
        enviados += 1
    return enviados


async def procesar_revision_ia(dependencias: Dependencias) -> int:
    """Cierra las revisiones abandonadas sin intentos, toma una revisión de fraude en una
    transacción, la analiza sin transacción abierta (la IA tarda; cada llamada guarda su gasto
    y renueva el latido en una transacción corta) y guarda el resultado en otra."""

    async def agotar(uow: UnidadDeTrabajo) -> int:
        return await fraude.agotar_abandonadas(
            uow,
            dependencias.notificaciones,
            _correos_super_admin(dependencias),
            dependencias.avisos.url_app,
            dependencias.hoy(),
            dependencias.reloj.ahora(),
            dependencias.ia_minutos_abandono,
            dependencias.ia_max_intentos,
        )

    await en_transaccion(dependencias, agotar)
    tomadas: list[fraude.TrabajoRevision] = []

    async def tomar(uow: UnidadDeTrabajo) -> int:
        trabajo = await fraude.tomar(
            uow,
            dependencias.reloj.ahora(),
            dependencias.hoy(),
            dependencias.zona_horaria,
            dependencias.ia_minutos_abandono,
            dependencias.ia_max_intentos,
        )
        tomadas.extend([trabajo] if trabajo else [])
        return len(tomadas)

    if not await en_transaccion(dependencias, tomar):
        return 0
    trabajo = tomadas[0]
    estado, resultado = await fraude.analizar_revision(
        trabajo,
        dependencias.analizador_ia,
        dependencias.almacen,
        fraude.SeguimientoEnBase(
            lambda paso: en_transaccion(dependencias, paso),
            trabajo.revision,
            dependencias.reloj.ahora,
        ),
    )

    async def cerrar(uow: UnidadDeTrabajo) -> int:
        await fraude.cerrar(
            uow,
            dependencias.notificaciones,
            _correos_super_admin(dependencias),
            dependencias.avisos.url_app,
            trabajo,
            estado,
            resultado,
            dependencias.hoy(),
            dependencias.reloj.ahora(),
        )
        return 1

    return await en_transaccion(dependencias, cerrar)


def _correos_super_admin(dependencias: Dependencias) -> fraude.CorreosSuperAdmin:
    """Los correos del SUPER_ADMIN se consultan solo si hay que avisar."""

    async def correos() -> Sequence[str]:
        return await dependencias.proveedor_identidad.correos_del_grupo(GRUPO_SUPER_ADMIN)

    return correos


def _pasarela(dependencias: Dependencias) -> Pasarela:
    return Pasarela(
        wompi=dependencias.wompi,
        secretos=dependencias.secretos,
        minutos_enlace=dependencias.pagos.minutos_enlace,
    )


async def facturar_y_avisar_suscripciones(
    dependencias: Dependencias, hoy: date, ahora: datetime
) -> int:
    """Revisa las suscripciones en una transacción y, ya confirmada, avisa los cambios de
    estado en otra: un aviso nunca sale por un cambio que luego se revirtió."""
    async with dependencias.transaccion() as uow:
        resultado = await facturar_suscripciones(uow, hoy, ahora)
    if resultado.avisos:
        try:
            async with dependencias.transaccion() as uow:
                await avisar_cambios_suscripcion(
                    uow,
                    dependencias.notificaciones,
                    resultado.avisos,
                )
        except Exception:
            _log.exception("No se pudieron enviar los avisos de las suscripciones")
    return resultado.emitidas


async def _entregar_diferidos(
    dependencias: Dependencias, nombre: str, avisos: AvisosDiferidos
) -> None:
    try:
        async with dependencias.transaccion() as uow:
            await avisos.entregar(uow, dependencias.notificaciones)
    except Exception:
        _log.exception("No se pudieron enviar los avisos de la tarea periódica %s", nombre)


async def ejecutar_tareas_periodicas(dependencias: Dependencias) -> dict[str, int]:
    """Cada tarea corre en su propia transacción: si una falla, las demás siguen.

    Las tareas con ``AvisosDiferidos`` acumulan sus avisos y estos salen después de confirmar
    su transacción: nadie recibe un push de un cambio que se revirtió."""
    ahora = dependencias.reloj.ahora()
    hoy = dependencias.hoy()
    motor = dependencias.motor
    diferidos = {
        nombre: AvisosDiferidos()
        for nombre in ("reservasVencidas", "sancionesEnFirme", "alertasVencimientos")
    }
    tareas: dict[str, Callable[[UnidadDeTrabajo], Awaitable[int]]] = {
        "solicitudesVencidas": lambda uow: motor.vencer(uow, ahora),
        "recordatoriosSolicitudes": lambda uow: motor.recordar(uow, ahora),
        "arriendosCerrados": lambda uow: cerrar_arriendos_vencidos(
            uow, dependencias.proveedor_identidad, motor, dependencias.avisos, hoy, ahora
        ),
        "arriendosAplicados": lambda uow: aplicar_arriendos_vigentes(uow, hoy),
        "arriendosPorVencer": lambda uow: avisar_arriendos_por_vencer(
            uow, dependencias.avisos, hoy
        ),
        "recordatoriosMascotas": lambda uow: recordar_vencimientos(uow, dependencias.avisos, hoy),
        "periodosConsejoVencidos": lambda uow: avisar_periodos_consejo(
            uow, dependencias.avisos, hoy, ahora
        ),
        "visitasVencidas": lambda uow: vencer_visitas(uow, ahora),
        "llamadasNoContestadas": lambda uow: cerrar_no_contestadas(
            uow, dependencias.llamadas, ahora, dependencias.porteria.timbre_segundos
        ),
        "domiciliosVencidos": lambda uow: domicilios_casos.vencer(uow, ahora),
        "eventosDomiciliosPurgados": lambda uow: domicilios_casos.purgar_eventos(uow, ahora),
        "emprendimientosAnonimizados": lambda uow: anonimizar_emprendimientos(
            uow, dependencias.almacen, ahora
        ),
        "secretosReemplazados": lambda uow: limpiar_reemplazados(
            uow, dependencias.secretos, ahora, dependencias.dias_recuperacion_secretos
        ),
        "datosVisitantesAnonimizados": lambda uow: anonimizar_visitantes(uow, ahora),
        # «Mis datos»: copias por preparar y vencidas, y solicitudes por vencer o vencidas.
        "copiasDatosTitular": lambda uow: procesar_copias(
            uow,
            dependencias.almacen,
            dependencias.notificaciones,
            dependencias.reintentos_documentos,
            ahora,
            dependencias.lote_copias_titular,
        ),
        "copiasDatosTitularVencidas": lambda uow: expirar_copias(
            uow, dependencias.almacen, ahora, dependencias.lote_copias_titular
        ),
        "solicitudesTitularPorVencer": lambda uow: alertar_solicitudes_titular(
            uow, dependencias.notificaciones, _correos_super_admin(dependencias), hoy, ahora
        ),
        "tiemposExcedidos": lambda uow: alertar_tiempos_excedidos(
            uow, dependencias.notificaciones, ahora
        ),
        "correspondenciaPendiente": lambda uow: recordar_correspondencia(
            uow, dependencias.notificaciones, ahora
        ),
        "documentosRadicadosPorVencer": lambda uow: avisar_vencimientos(
            uow, dependencias.notificaciones, dependencias.hoy(), ahora
        ),
        "asambleasProximas": lambda uow: recordar_asambleas(
            uow, dependencias.notificaciones, ahora
        ),
        # Retención del reglamento: copias escaneadas y documentos de los apoderados.
        "poderesDepurados": lambda uow: depurar_poderes(uow, dependencias.almacen, ahora),
        "avisosLlegadaVencidos": lambda uow: vencer_avisos_llegada(uow, ahora),
        "prestamosFinalizados": lambda uow: finalizar_prestamos(uow, ahora),
        "asignacionesSorteoVencidas": lambda uow: vencer_asignaciones_sorteo(
            uow, dependencias.hoy(), ahora
        ),
        "pagosWompiConciliados": lambda uow: conciliar_pagos_wompi(
            uow,
            dependencias.reloj,
            dependencias.notificaciones,
            _pasarela(dependencias),
            ahora,
        ),
        "placasParqueaderoAnonimizadas": lambda uow: anonimizar_cobros(uow, ahora),
        # Reservas de externos (6.31): pagos de Wompi sin confirmar y plazos vencidos.
        "pagosReservasExternasConciliados": lambda uow: reservas_externas.conciliar_pagos_wompi(
            uow,
            _pasarela(dependencias),
            dependencias.avisos,
            dependencias.notificaciones,
            dependencias.ahora_local(),
        ),
        "reservasExternasVencidas": lambda uow: reservas_externas.vencer(
            uow, dependencias.avisos, dependencias.ahora_local()
        ),
        # Antes de facturar: las multas que quedan en firme entran en la cuenta del periodo.
        "reservasVencidas": lambda uow: vencer_reservas_pendientes(
            uow, diferidos["reservasVencidas"], dependencias.ahora_local()
        ),
        "sancionesEnFirme": lambda uow: firmar_vencidos(
            uow, diferidos["sancionesEnFirme"], hoy, ahora
        ),
        "rondasConsejo": lambda uow: revisar_rondas(uow, dependencias.notificaciones, hoy, ahora),
        "votacionesEgresos": lambda uow: revisar_votaciones(
            uow, dependencias.notificaciones, hoy, ahora
        ),
        "turnosAuditoria": lambda uow: gestionar_turnos(
            uow, dependencias.notificaciones, hoy, ahora
        ),
        "alertasControl": lambda uow: revisar_controles(
            uow, dependencias.notificaciones, hoy, ahora
        ),
        "facturasElectronicas": lambda uow: registrar_facturas(uow, ahora),
        "alertasVencimientos": lambda uow: alertar_vencimientos(
            uow, diferidos["alertasVencimientos"], hoy, ahora
        ),
        # Cartera: primero la tasa del periodo, luego los intereses y la facturación.
        "tasaReferencia": lambda uow: cargar_tasa_referencia(
            uow,
            dependencias.fuente_tasa,
            dependencias.proveedor_identidad,
            dependencias.avisos,
            hoy,
        ),
        "interesesMora": lambda uow: liquidar_intereses(uow, dependencias.reloj, hoy),
        "facturacionAutomatica": lambda uow: facturacion_automatica(uow, dependencias.reloj, hoy),
        "pagosCuotaWompiConciliados": lambda uow: conciliar_pagos_cuota_wompi(
            uow, dependencias.reloj, _pasarela(dependencias), hoy, ahora
        ),
        # Retención de la mensajería: cuerpos de correos viejos, correos en cola de conjuntos
        # inactivos, avisos push cerrados y suscripciones push de cuentas deshabilitadas.
        "correosDepurados": lambda uow: depurar_correos(uow, ahora),
        "correosDescartados": lambda uow: descartar_correos_inactivos(uow, ahora),
        "avisosPushPurgados": lambda uow: purgar_avisos_push(uow, ahora),
        "notificacionesPurgadas": lambda uow: purgar_notificaciones(uow, ahora),
        "suscripcionesPushInactivas": purgar_suscripciones_inactivas,
        "informeRecaudo": lambda uow: informe_recaudo(
            uow, dependencias.documentos, dependencias.reloj, hoy
        ),
        "informesTransparencia": lambda uow: publicar_mensuales(
            uow, dependencias.documentos, ahora, hoy
        ),
        # Encola la revisión de fraude del último periodo; el worker la procesa.
        "revisionesFraude": lambda uow: fraude.programar(
            uow,
            _correos_super_admin(dependencias),
            dependencias.avisos.url_app,
            hoy,
            ahora,
            dependencias.zona_horaria,
            dependencias.ia_max_intentos,
        ),
    }
    resultado: dict[str, int] = {}
    for nombre, tarea in tareas.items():
        try:
            async with dependencias.transaccion() as uow:
                resultado[nombre] = await tarea(uow)
        except Exception:
            _log.exception("Falló la tarea periódica %s", nombre)
            resultado[nombre] = -1
            if nombre in diferidos:
                diferidos[nombre].descartar()
            continue
        if diferidos.get(nombre):
            await _entregar_diferidos(dependencias, nombre, diferidos[nombre])
    # Plataforma: facturas de suscripción, vencimientos y estado de cada conjunto.
    try:
        resultado["suscripciones"] = await facturar_y_avisar_suscripciones(dependencias, hoy, ahora)
    except Exception:
        _log.exception("Falló la tarea periódica suscripciones")
        resultado["suscripciones"] = -1
    try:
        resultado["documentosRelevados"] = await relevar_documentos(dependencias)
    except Exception:
        _log.exception("Falló el relevo de documentos")
        resultado["documentosRelevados"] = -1
    resultado["correosEnviados"] = await despachar_cola(dependencias)
    try:
        resultado["avisosPush"] = await procesar_avisos_push(dependencias)
    except Exception:
        _log.exception("Falló el despacho de avisos push")
        resultado["avisosPush"] = -1
    return resultado


async def _despachador(dependencias: Dependencias) -> None:
    while True:
        try:
            await relevar_documentos(dependencias)
        except Exception:
            _log.exception("Falló el relevo de documentos")
        try:
            await despachar_cola(dependencias)
        except Exception:
            _log.exception("Falló el despacho de la cola de correos")
        try:
            await preparar_copias_titular(dependencias)
        except Exception:
            _log.exception("Falló la preparación de las copias de datos")
        await asyncio.sleep(dependencias.correo.intervalo_segundos)


async def _despachador_push(dependencias: Dependencias) -> None:
    """Envía los avisos push apenas una petición los confirma (``despertar_push``) y, por si
    acaso, cada ``intervalo_segundos`` (reintentos y avisos de otros procesos)."""
    while True:
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(
                dependencias.despertar_push.wait(), dependencias.correo.intervalo_segundos
            )
        dependencias.despertar_push.clear()
        try:
            while await procesar_avisos_push(dependencias) >= dependencias.parametros_push.lote:
                pass
        except Exception:
            _log.exception("Falló el despacho de avisos push")


def _construir(app: FastAPI) -> FastAPI:
    """Rutas y manejadores de error, comunes a la app real y a la exportación del contrato."""

    @app.exception_handler(ErrorDominio)
    async def manejar_error_dominio(_: Request, error: ErrorDominio) -> JSONResponse:
        return JSONResponse(
            status_code=error.estado_http,
            content={"codigo": error.codigo, "mensaje": error.mensaje},
        )

    @app.exception_handler(pg_errors.UniqueViolation)
    async def manejar_duplicado(_: Request, __: pg_errors.UniqueViolation) -> JSONResponse:
        return JSONResponse(
            status_code=409,
            content={"codigo": "DATO_DUPLICADO", "mensaje": "El registro ya existe"},
        )

    @app.exception_handler(pg_errors.CheckViolation)
    async def manejar_restriccion(_: Request, error: pg_errors.CheckViolation) -> JSONResponse:
        # Respaldo: la aplicación valida antes; si un dato llega a la regla de la base, es un
        # error de quien lo envió, no del servidor.
        _log.warning("Restricción de la base: %s", error.diag.constraint_name)
        return JSONResponse(
            status_code=422,
            content={"codigo": "DATOS_INVALIDOS", "mensaje": "Algún dato no es válido"},
        )

    @app.exception_handler(pg_errors.NumericValueOutOfRange)
    async def manejar_fuera_de_rango(
        _: Request, error: pg_errors.NumericValueOutOfRange
    ) -> JSONResponse:
        # Respaldo: un número más grande de lo que cabe en la columna (un monto con ceros de
        # más) es un dato inválido de quien lo envió, no un error del servidor.
        _log.warning("Valor fuera de rango en la base: %s", error.diag.message_primary)
        return JSONResponse(
            status_code=422,
            content={
                "codigo": "VALOR_FUERA_DE_RANGO",
                "mensaje": "Un valor es demasiado grande; revisa las cifras",
            },
        )

    @app.exception_handler(pg_errors.ExclusionViolation)
    async def manejar_cruce(_: Request, __: pg_errors.ExclusionViolation) -> JSONResponse:
        # Respaldo de la base cuando dos peticiones reservan la misma franja a la vez.
        return JSONResponse(
            status_code=409,
            content={"codigo": "FRANJA_OCUPADA", "mensaje": "La franja ya está reservada"},
        )

    @app.get("/health", tags=["operacion"])
    async def salud(request: Request) -> dict[str, str]:
        dependencias: Dependencias = request.app.state.dependencias
        async with dependencias.pool.connection() as conexion:
            await conexion.execute("SELECT 1")
        return {"estado": "ok"}

    for router in (
        cuenta.router,
        plataforma.router,
        conjunto.router,
        censo.router,
        configuracion.router,
        residentes.router,
        registros.router,
        push.router,
        visitas.router,
        porteria.router,
        trasteos.router,
        llamadas.router,
        parqueaderos.router,
        cartera.router,
        cartera.publico,
        comunidad.router,
        gestion.router,
        transparencia.router,
        presupuesto.router,
        asambleas.router,
        radicacion.router,
        radicacion.publico,
        informes.router,
        contabilidad.router,
        suscripciones.router,
        suscripciones.publico,
        fraude_api.router,
        comercio.router,
        domicilios.router,
        eventos.router,
        derechos_titular.router,
        vitrina.router,
        vitrina.publico,
        licitaciones.router,
        licitaciones.publico,
        anuncios.router,
        anuncios.publico,
        reservas_externas_api.router,
        reservas_externas_api.publico,
        notificaciones_api.router,
        consejo_api.router,
    ):
        app.include_router(router, prefix="/api/v1")
    return app


_TITULO = "tuCasa API"
_VERSION = "1.0.0"


def crear_app(dependencias: Dependencias, cors_origins: list[str]) -> FastAPI:
    @asynccontextmanager
    async def ciclo_de_vida(app: FastAPI) -> AsyncIterator[None]:
        await dependencias.pool.open(wait=True)
        await dependencias.oyente.iniciar()
        tareas = (
            [
                asyncio.create_task(_despachador(dependencias)),
                asyncio.create_task(_despachador_push(dependencias)),
            ]
            if dependencias.correo.despachar_en_segundo_plano
            else []
        )
        try:
            yield
        finally:
            for tarea in tareas:
                tarea.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await tarea
            await dependencias.oyente.detener()
            await dependencias.pool.close()

    app = FastAPI(title=_TITULO, version=_VERSION, lifespan=ciclo_de_vida)
    app.state.dependencias = dependencias
    app.add_middleware(
        CORSMiddleware,
        allow_origins=cors_origins,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["Authorization", "Content-Type", "X-Conjunto-Id"],
    )
    return _construir(app)


def contrato_openapi() -> dict[str, Any]:
    """Esquema OpenAPI sin conectarse a nada: lo usa el frontend para generar su cliente."""
    return _construir(FastAPI(title=_TITULO, version=_VERSION)).openapi()


def crear_app_de_produccion() -> FastAPI:
    settings = obtener_settings()
    return crear_app(dependencias_de_produccion(settings), settings.cors_origins)
