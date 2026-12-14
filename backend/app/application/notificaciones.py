"""Servicio de notificaciones inmediatas (sección 6.25).

Cada aviso va por Web Push a todos los dispositivos de la persona. Si no tiene push activo
(o ningún envío llega), se intenta por los canales adicionales configurados (WhatsApp, cuando
exista un proveedor) y, como último recurso, por correo, si el aviso lo admite.

Los avisos no se envían dentro de la transacción que los origina: se encolan en la bandeja de
salida ``avisos_push`` (si la transacción se revierte, no sale nada) y un despachador los envía
después, sin transacción abierta, con concurrencia acotada y reintentos con espera exponencial.
"""

import asyncio
import json
import logging
from collections.abc import Collection, Iterable, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Protocol
from uuid import UUID

from app.domain.entidades import NuevoCorreo, Usuario
from app.domain.enums import Rol
from app.domain.mensajeria import PoliticaReintentos
from app.domain.puertos import (
    AvisoInmediato,
    AvisoPushTomado,
    CanalAdicional,
    CanalPush,
    EstadoAvisoPush,
    EventoTiempoReal,
    Reloj,
    ResultadoPush,
    Transacciones,
    UnidadDeTrabajo,
)
from app.domain.texto_enriquecido import a_texto

_log = logging.getLogger(__name__)

_FIRMA = "\n\n—\ntuCasa · Este es un mensaje automático; no respondas a este correo."


EVENTO_NOTIFICACION = "NOTIFICACION"
# Un NOTIFY de PostgreSQL admite unos 8000 bytes: con muchos destinatarios (un comunicado a todo
# el conjunto) el evento va a todo el conjunto y cada pantalla vuelve a pedir su propia bandeja.
_MAX_DESTINATARIOS_EVENTO = 100


def evento_notificacion(conjunto_id: UUID, usuarios: Collection[UUID]) -> EventoTiempoReal:
    """Avisa a las pantallas abiertas de los destinatarios que tienen una notificación nueva."""
    if len(usuarios) > _MAX_DESTINATARIOS_EVENTO:
        return EventoTiempoReal(
            conjunto_id=conjunto_id, tipo=EVENTO_NOTIFICACION, roles=frozenset(Rol)
        )
    return EventoTiempoReal(
        conjunto_id=conjunto_id, tipo=EVENTO_NOTIFICACION, usuario_ids=frozenset(usuarios)
    )


def contenido_push(aviso: AvisoInmediato) -> str:
    """Carga útil en el formato que entiende el service worker de Angular."""
    separador = "&" if "?" in aviso.ruta else "?"
    acciones = {
        accion: {
            "operation": "navigateLastFocusedOrOpen",
            "url": f"{aviso.ruta}{separador}accion={accion}",
        }
        for accion, _ in aviso.acciones
    }
    return json.dumps(
        {
            "notification": {
                "title": aviso.titulo,
                "body": aviso.cuerpo,
                "tag": aviso.etiqueta,
                "renotify": True,
                "icon": "icons/icono-192.png",
                "actions": [{"action": a, "title": t} for a, t in aviso.acciones],
                "data": {
                    "tipo": aviso.tipo,
                    "onActionClick": {
                        "default": {"operation": "navigateLastFocusedOrOpen", "url": aviso.ruta},
                        **acciones,
                    },
                },
            }
        },
        ensure_ascii=False,
    )


def aviso_a_datos(aviso: AvisoInmediato) -> dict[str, object]:
    """Forma en que el aviso se guarda en la bandeja de salida."""
    return {
        "tipo": aviso.tipo,
        "titulo": aviso.titulo,
        "cuerpo": aviso.cuerpo,
        "ruta": aviso.ruta,
        "etiqueta": aviso.etiqueta,
        "acciones": [[accion, texto] for accion, texto in aviso.acciones],
        "respaldoCorreo": aviso.respaldo_correo,
    }


def aviso_de_datos(datos: dict[str, object]) -> AvisoInmediato:
    acciones = datos.get("acciones")
    return AvisoInmediato(
        tipo=str(datos["tipo"]),
        titulo=str(datos["titulo"]),
        cuerpo=str(datos["cuerpo"]),
        ruta=str(datos["ruta"]),
        etiqueta=str(datos["etiqueta"]),
        acciones=tuple(
            (str(par[0]), str(par[1]))
            for par in (acciones if isinstance(acciones, list) else [])
            if isinstance(par, list) and len(par) == 2  # noqa: PLR2004 - (acción, texto)
        ),
        respaldo_correo=bool(datos.get("respaldoCorreo", True)),
    )


@dataclass(slots=True)
class ResultadoAvisoPush:
    """Lo que pasó al enviar un aviso tomado (sin transacción abierta)."""

    entregadas: list[UUID] = field(default_factory=list)
    caducadas: list[UUID] = field(default_factory=list)
    fallos: int = 0
    # Lo entregó un canal adicional (cuando no llegó por push).
    por_adicional: bool = False
    # La cuenta está deshabilitada: no se envía nada.
    descartado: bool = False
    error: str | None = None


class ServicioNotificaciones:
    def __init__(
        self,
        push: CanalPush,
        reloj: Reloj,
        url_app: str,
        adicionales: Sequence[CanalAdicional] = (),
    ) -> None:
        self._push = push
        self._reloj = reloj
        self._url = url_app.rstrip("/")
        self._adicionales = tuple(adicionales)

    @property
    def llave_publica(self) -> str:
        return self._push.llave_publica

    async def notificar(
        self,
        uow: UnidadDeTrabajo,
        conjunto_id: UUID | None,
        usuarios: Iterable[Usuario],
        aviso: AvisoInmediato,
        ventana: timedelta | None = None,
    ) -> int:
        """Encola el aviso para cada persona una sola vez, en la transacción de ``uow``, y lo deja
        en su bandeja de la web (la campana), tenga o no push. Quien no tiene ningún dispositivo
        suscrito (ni canal adicional) recibe de una vez el correo de respaldo, si el aviso lo
        admite. Devuelve cuántos avisos push quedaron en cola.

        Con ``ventana``, quien ya recibió un aviso del mismo tipo en el conjunto dentro de ese
        lapso no recibe otro: evita la ráfaga de avisos (p. ej. varios ingresos seguidos)."""
        datos = aviso_a_datos(aviso)
        encolados = 0
        vistos: set[UUID] = set()
        ahora = self._reloj.ahora()
        for usuario in usuarios:
            if usuario.id in vistos or not usuario.activo:
                continue
            vistos.add(usuario.id)
            if ventana is not None and await uow.notificaciones.recibio_desde(
                usuario.id, conjunto_id, aviso.tipo, ahora - ventana
            ):
                continue
            await uow.notificaciones.registrar(usuario.id, conjunto_id, aviso, ahora)
            if self._adicionales or await uow.suscripciones_push.de_usuario(usuario.id):
                await uow.avisos_push.encolar(usuario.id, conjunto_id, aviso.tipo, datos, ahora)
                encolados += 1
            elif aviso.respaldo_correo:
                await self._encolar_respaldo(uow, conjunto_id, usuario, aviso)
        if conjunto_id is not None and vistos:
            await uow.eventos.publicar(evento_notificacion(conjunto_id, vistos))
        return encolados

    async def notificar_rol(
        self, uow: UnidadDeTrabajo, conjunto_id: UUID, rol: Rol, aviso: AvisoInmediato
    ) -> int:
        """Avisa a todas las personas del conjunto con ``rol`` (p. ej. la administración ante
        una solicitud de un residente)."""
        miembros = await uow.membresias.buscar(conjunto_id, rol=rol)
        return await self.notificar(uow, conjunto_id, [m.usuario for m in miembros], aviso)

    async def _encolar_respaldo(
        self,
        uow: UnidadDeTrabajo,
        conjunto_id: UUID | None,
        usuario: Usuario,
        aviso: AvisoInmediato,
    ) -> None:
        await uow.correos.encolar(
            NuevoCorreo(
                conjunto_id=conjunto_id,
                tipo=aviso.tipo,
                destinatario=usuario.email,
                asunto=aviso.titulo,
                cuerpo=(
                    f"{aviso.cuerpo}\n\nÁbrelo en {self._url}{aviso.ruta}\n\n"
                    "Activa las notificaciones de tuCasa en tu celular para recibir "
                    "estos avisos al instante." + _FIRMA
                ),
            )
        )

    async def enviar(self, tomado: AvisoPushTomado) -> ResultadoAvisoPush:
        """Envía un aviso tomado a todos los dispositivos de la persona (sin transacción
        abierta). Si no llegó a ninguno y no queda nada por reintentar, prueba los canales
        adicionales."""
        resultado = ResultadoAvisoPush()
        if not tomado.usuario.activo:
            resultado.descartado = True
            return resultado
        try:
            aviso = aviso_de_datos(tomado.aviso)
        except (KeyError, TypeError, ValueError) as error:
            resultado.error = f"Aviso con formato inválido: {error}"
            return resultado
        contenido = contenido_push(aviso)
        for suscripcion in tomado.suscripciones:
            try:
                estado = await self._push.enviar(suscripcion, contenido)
            except Exception as error:
                _log.warning("Falló un envío push: %s", error)
                estado = ResultadoPush.FALLO
            if estado == ResultadoPush.ENTREGADO:
                resultado.entregadas.append(suscripcion.id)
            elif estado == ResultadoPush.CADUCADA:
                resultado.caducadas.append(suscripcion.id)
            else:
                resultado.fallos += 1
        if not resultado.entregadas and not resultado.fallos:
            resultado.por_adicional = await self._por_adicionales(tomado.usuario, aviso)
        return resultado

    async def cerrar(
        self,
        uow: UnidadDeTrabajo,
        tomado: AvisoPushTomado,
        resultado: ResultadoAvisoPush,
        politica: PoliticaReintentos,
    ) -> EstadoAvisoPush | None:
        """Guarda el resultado del envío: borra las suscripciones caducadas, marca las usadas y
        cierra o reprograma el aviso. Sin entrega, el aviso sale por correo si lo admite.
        Devuelve el estado final (``None`` si se reprogramó)."""
        ahora = self._reloj.ahora()
        for suscripcion_id in resultado.caducadas:
            await uow.suscripciones_push.eliminar_por_id(suscripcion_id)
        for suscripcion_id in resultado.entregadas:
            await uow.suscripciones_push.marcar_usada(suscripcion_id, ahora)
        intentos = tomado.intentos + 1
        if resultado.descartado:
            estado = EstadoAvisoPush.DESCARTADO
        elif resultado.entregadas:
            estado = EstadoAvisoPush.ENVIADO
        elif resultado.por_adicional:
            estado = EstadoAvisoPush.RESPALDO
        elif resultado.fallos and not politica.agotado(intentos):
            await uow.avisos_push.reprogramar(
                tomado.id,
                f"{resultado.fallos} envíos fallidos",
                politica.proximo_intento(intentos, ahora),
            )
            return None
        elif resultado.error is None and aviso_de_datos(tomado.aviso).respaldo_correo:
            await self._encolar_respaldo(
                uow, tomado.conjunto_id, tomado.usuario, aviso_de_datos(tomado.aviso)
            )
            estado = EstadoAvisoPush.RESPALDO
        else:
            estado = EstadoAvisoPush.FALLIDO
        await uow.avisos_push.cerrar(tomado.id, estado, resultado.error, ahora)
        return estado

    async def _por_adicionales(self, usuario: Usuario, aviso: AvisoInmediato) -> bool:
        for canal in self._adicionales:
            try:
                if await canal.notificar(usuario, aviso):
                    return True
            except Exception:
                _log.exception("Falló un canal adicional de avisos")
        return False


async def despachar_avisos_push(
    transacciones: Transacciones,
    servicio: ServicioNotificaciones,
    reloj: Reloj,
    politica: PoliticaReintentos,
    lote: int,
    concurrencia: int,
    minutos_abandono: int,
) -> int:
    """Toma un lote de la bandeja de salida en una transacción corta, lo envía sin transacción
    abierta (a lo sumo ``concurrencia`` personas a la vez) y guarda el resultado de cada aviso
    en su propia transacción. Devuelve cuántos avisos cerró o reprogramó."""
    ahora = reloj.ahora()

    async def tomar(uow: UnidadDeTrabajo) -> Sequence[AvisoPushTomado]:
        return await uow.avisos_push.tomar(lote, ahora, ahora - timedelta(minutes=minutos_abandono))

    tomados = await transacciones(tomar)
    if not tomados:
        return 0
    semaforo = asyncio.Semaphore(concurrencia)

    async def enviar(tomado: AvisoPushTomado) -> ResultadoAvisoPush:
        async with semaforo:
            return await servicio.enviar(tomado)

    resultados = await asyncio.gather(*(enviar(t) for t in tomados))
    cerrados = 0
    for tomado, resultado in zip(tomados, resultados, strict=True):

        async def cerrar(
            uow: UnidadDeTrabajo,
            tomado: AvisoPushTomado = tomado,
            resultado: ResultadoAvisoPush = resultado,
        ) -> EstadoAvisoPush | None:
            return await servicio.cerrar(uow, tomado, resultado, politica)

        try:
            await transacciones(cerrar)
            cerrados += 1
        except Exception:
            # Queda tomado: otro despachador lo retoma cuando se dé por abandonado.
            _log.exception("No se pudo guardar el resultado del aviso push %s", tomado.id)
    return cerrados


async def purgar_avisos_push(uow: UnidadDeTrabajo, ahora: datetime) -> int:
    """Tarea periódica: borra los avisos cerrados hace más de los días que fija la plataforma
    (se leen en cada corrida)."""
    retencion = await uow.retencion.plataforma()
    return await uow.avisos_push.purgar(ahora - timedelta(days=retencion.dias_avisos_push))


async def purgar_notificaciones(uow: UnidadDeTrabajo, ahora: datetime) -> int:
    """Tarea periódica: borra de la bandeja de la web las notificaciones con más días que la
    retención de los avisos push (es el mismo aviso, visto en otro lugar)."""
    retencion = await uow.retencion.plataforma()
    return await uow.notificaciones.purgar(ahora - timedelta(days=retencion.dias_avisos_push))


async def purgar_suscripciones_inactivas(uow: UnidadDeTrabajo) -> int:
    """Tarea periódica: borra las suscripciones push de las cuentas deshabilitadas."""
    return await uow.suscripciones_push.eliminar_de_inactivos()


class Notificador(Protocol):
    """Quien entrega (o acumula para después) un aviso inmediato."""

    async def notificar(
        self,
        uow: UnidadDeTrabajo,
        conjunto_id: UUID | None,
        usuarios: Iterable[Usuario],
        aviso: AvisoInmediato,
    ) -> int: ...


@dataclass(frozen=True, slots=True)
class _AvisoPendiente:
    conjunto_id: UUID | None
    usuarios: tuple[Usuario, ...]
    aviso: AvisoInmediato


class AvisosDiferidos:
    """Acumula avisos para enviarlos cuando lo que anuncian ya quedó guardado.

    Las tareas periódicas procesan cada ítem en un punto de guardado y entregan sus avisos
    solo si el ítem se guardó; ``main`` entrega los de la tarea después de confirmar su
    transacción, así nadie recibe un push de un cambio que luego se revirtió.
    """

    def __init__(self) -> None:
        self._pendientes: list[_AvisoPendiente] = []

    def __len__(self) -> int:
        return len(self._pendientes)

    async def notificar(
        self,
        uow: UnidadDeTrabajo,
        conjunto_id: UUID | None,
        usuarios: Iterable[Usuario],
        aviso: AvisoInmediato,
    ) -> int:
        del uow
        self._pendientes.append(_AvisoPendiente(conjunto_id, tuple(usuarios), aviso))
        return 0

    def descartar(self) -> None:
        self._pendientes.clear()

    async def entregar(self, uow: UnidadDeTrabajo, destino: Notificador) -> int:
        """Pasa los avisos a ``destino``; cada uno en su punto de guardado, para que un envío
        que falla no deshaga los demás ni lo ya guardado. Devuelve cuántos entregó."""
        entregados = 0
        while self._pendientes:
            pendiente = self._pendientes.pop(0)
            try:
                async with uow.punto_de_guardado():
                    await destino.notificar(
                        uow, pendiente.conjunto_id, pendiente.usuarios, pendiente.aviso
                    )
                entregados += 1
            except Exception:
                _log.exception("No se pudo enviar el aviso %s", pendiente.aviso.tipo)
        return entregados


_MAX_EXTRACTO = 140


def extracto(texto: str, maximo: int = _MAX_EXTRACTO) -> str:
    """Primeros caracteres de un texto para el cuerpo de una notificación (sin formato HTML)."""
    texto = " ".join(a_texto(texto).split())
    return texto if len(texto) <= maximo else f"{texto[: maximo - 3]}..."
