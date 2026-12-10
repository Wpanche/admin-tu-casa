"""Worker: genera los documentos PDF que llegan por SQS, registra los eventos de entrega de
SES, despacha la cola de correos y la de avisos push, envía las facturas electrónicas al
proveedor tecnológico, procesa las revisiones de fraude con IA y prepara las copias de datos
que piden los titulares («Mis datos»). Corre como servicio ECS
(``python -m app.cli worker``); cada mensaje se procesa en su propia transacción y solo se
borra de la cola si se procesó bien (los fallidos vuelven a la cola y, tras varios intentos,
pasan a la DLQ)."""

import asyncio
import logging

from app.api.deps import Dependencias
from app.application.documentos_pdf import ResultadoTrabajo, procesar_mensaje
from app.application.eventos_correo import registrar_evento
from app.domain.puertos import UnidadDeTrabajo
from app.infrastructure.aws.cola_sqs import ColaSqs, MensajeCola, trabajo_de_json
from app.main import (
    despachar_cola,
    en_transaccion,
    enviar_avisos_domicilios,
    enviar_facturas_electronicas,
    preparar_copias_titular,
    procesar_avisos_push,
    procesar_revision_ia,
    relevar_documentos,
)

_log = logging.getLogger("tucasa.worker")


async def _procesar_documento(dependencias: Dependencias, mensaje: MensajeCola) -> None:
    """Procesa el trabajo del mensaje si sigue pendiente (un mensaje repetido no genera otra
    versión). Si falla, el fallo queda registrado en el trabajo y el mensaje se borra: el
    relevo lo publica de nuevo tras la espera exponencial, o queda FALLIDO al agotar los
    intentos. Solo si no se pudo ni registrar el fallo, el mensaje vuelve a la cola."""
    trabajo = trabajo_de_json(mensaje.cuerpo)

    async def procesar(uow: UnidadDeTrabajo) -> ResultadoTrabajo:
        return await procesar_mensaje(
            uow,
            dependencias.documentos,
            trabajo.id,
            dependencias.reintentos_documentos,
            dependencias.reloj,
        )

    resultado = await en_transaccion(dependencias, procesar)
    if resultado in {ResultadoTrabajo.REINTENTAR, ResultadoTrabajo.FALLIDO}:
        _log.warning("El trabajo de documento %s quedó %s", trabajo.id, resultado)


async def _procesar_evento(dependencias: Dependencias, mensaje: MensajeCola) -> None:
    ahora = dependencias.reloj.ahora()

    async def registrar(uow: UnidadDeTrabajo) -> int:
        return int(await registrar_evento(uow, mensaje.cuerpo, ahora))

    await en_transaccion(dependencias, registrar)


async def _consumir(
    dependencias: Dependencias, cola: ColaSqs, espera: int, documentos: bool
) -> int:
    procesados = 0
    for mensaje in await cola.recibir(espera):
        try:
            if documentos:
                await _procesar_documento(dependencias, mensaje)
            else:
                await _procesar_evento(dependencias, mensaje)
        except Exception:
            _log.exception("Falló un mensaje de la cola; se reintentará")
            continue
        await cola.borrar(mensaje.recibo)
        procesados += 1
    return procesados


async def ejecutar_worker(
    dependencias: Dependencias,
    cola_documentos: ColaSqs | None,
    cola_eventos: ColaSqs | None,
    espera_segundos: int,
) -> None:
    # Con DESPACHAR_CORREOS=false (entorno local) los correos se quedan en la cola.
    despachar = (despachar_cola,) if dependencias.correo.despachar_en_segundo_plano else ()
    while True:
        for paso in (
            relevar_documentos,
            *despachar,
            procesar_avisos_push,
            enviar_facturas_electronicas,
            enviar_avisos_domicilios,
            procesar_revision_ia,
            preparar_copias_titular,
        ):
            try:
                await paso(dependencias)
            except Exception:
                _log.exception("Falló %s", paso.__name__)
        esperas = []
        if cola_documentos is not None:
            esperas.append(_consumir(dependencias, cola_documentos, espera_segundos, True))
        if cola_eventos is not None:
            esperas.append(_consumir(dependencias, cola_eventos, espera_segundos, False))
        if esperas:
            for resultado in await asyncio.gather(*esperas, return_exceptions=True):
                if isinstance(resultado, BaseException):
                    _log.error("Falló la lectura de una cola: %s", resultado)
        else:
            await asyncio.sleep(espera_segundos)
