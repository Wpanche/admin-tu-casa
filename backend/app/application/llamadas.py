"""Llamadas de audio de la portería a la unidad (Amazon Chime SDK).

El guarda llama a la unidad desde la tablet; la llamada entra a la app de quienes viven en
ella. Nadie ve el número de nadie: el audio pasa por una sala del proveedor. No se graba el
audio; solo queda el registro de la llamada.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import UUID, uuid4

from app.application.notificaciones import ServicioNotificaciones
from app.application.visitas import residentes_que_habitan
from app.core.errores import AccesoDenegado, Conflicto, NoEncontrado
from app.domain.entidades import ContextoConjunto
from app.domain.enums import EstadoLlamada, Rol
from app.domain.porteria import LlamadaPorteria
from app.domain.puertos import AvisoInmediato, ProveedorLlamadas, UnidadDeTrabajo


@dataclass(frozen=True, slots=True)
class Conexion:
    """Lo que el cliente necesita para unirse a la sala."""

    llamada: LlamadaPorteria
    sala: dict[str, object]
    participante: dict[str, object]


async def llamar(
    uow: UnidadDeTrabajo,
    proveedor: ProveedorLlamadas,
    notificaciones: ServicioNotificaciones,
    contexto: ContextoConjunto,
    unidad_id: UUID,
    autorizacion_id: UUID | None,
    ahora: datetime,
) -> Conexion:
    if not contexto.tiene_rol(Rol.GUARD):
        raise AccesoDenegado("ROL_INSUFICIENTE", "Acción reservada a la portería")
    unidad = await uow.unidades.por_id(contexto.conjunto_id, unidad_id)
    if unidad is None or not unidad.activa:
        raise NoEncontrado("UNIDAD_NO_ENCONTRADA", "La unidad no existe")
    if autorizacion_id is not None:
        visita = await uow.visitas.por_id(contexto.conjunto_id, autorizacion_id)
        if visita is None or visita.unidad_id != unidad_id:
            raise NoEncontrado("VISITA_NO_ENCONTRADA", "La visita no existe")
    residentes = await residentes_que_habitan(uow, contexto.conjunto_id, unidad_id)
    if not residentes:
        raise Conflicto(
            "UNIDAD_SIN_RESIDENTES",
            "Nadie de la unidad usa tuCasa; sigue el protocolo del conjunto",
        )
    sala = await proveedor.crear_sala(str(uuid4()))
    participante = await proveedor.agregar_participante(sala.id, f"guarda-{contexto.usuario.id}")
    llamada = await uow.llamadas.crear(
        contexto.conjunto_id, unidad_id, contexto.usuario.id, autorizacion_id, sala, ahora
    )
    await notificaciones.notificar(
        uow,
        contexto.conjunto_id,
        residentes,
        AvisoInmediato(
            tipo="LLAMADA_PORTERIA",
            titulo="Llamada de portería",
            cuerpo=f"La portería está llamando a {llamada.unidad_etiqueta}.",
            ruta=f"/llamadas/{llamada.id}",
            etiqueta=f"llamada-{llamada.id}",
            acciones=(("contestar", "Contestar"),),
            respaldo_correo=False,
        ),
    )
    return Conexion(llamada=llamada, sala=sala.datos, participante=participante)


async def entrantes(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, ahora: datetime, timbre_segundos: int
) -> Sequence[LlamadaPorteria]:
    if not contexto.unidad_ids:
        return []
    return await uow.llamadas.timbrando(
        contexto.conjunto_id, contexto.unidad_ids, ahora - timedelta(seconds=timbre_segundos)
    )


async def _llamada(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, llamada_id: UUID
) -> LlamadaPorteria:
    llamada = await uow.llamadas.por_id(contexto.conjunto_id, llamada_id, bloquear=True)
    if llamada is None:
        raise NoEncontrado("LLAMADA_NO_ENCONTRADA", "La llamada no existe")
    es_guarda = contexto.tiene_rol(Rol.GUARD)
    es_residente = any(m.reside_en_unidad for m in contexto.residencias(llamada.unidad_id))
    if not (es_guarda or es_residente):
        raise NoEncontrado("LLAMADA_NO_ENCONTRADA", "La llamada no existe")
    return llamada


async def obtener(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, llamada_id: UUID
) -> LlamadaPorteria:
    return await _llamada(uow, contexto, llamada_id)


def _exigir_residente(contexto: ContextoConjunto, llamada: LlamadaPorteria) -> None:
    if not any(m.reside_en_unidad for m in contexto.residencias(llamada.unidad_id)):
        raise NoEncontrado("LLAMADA_NO_ENCONTRADA", "La llamada no existe")


async def contestar(
    uow: UnidadDeTrabajo,
    proveedor: ProveedorLlamadas,
    contexto: ContextoConjunto,
    llamada_id: UUID,
    ahora: datetime,
    timbre_segundos: int,
) -> Conexion:
    llamada = await _llamada(uow, contexto, llamada_id)
    _exigir_residente(contexto, llamada)
    vencida = ahora - llamada.inicio > timedelta(seconds=timbre_segundos)
    if llamada.estado != EstadoLlamada.TIMBRANDO or vencida:
        raise Conflicto("LLAMADA_NO_DISPONIBLE", "La llamada ya terminó o la contestó otra persona")
    participante = await proveedor.agregar_participante(
        llamada.sala_id, f"residente-{contexto.usuario.id}"
    )
    await uow.llamadas.cambiar_estado(
        contexto.conjunto_id,
        llamada.id,
        EstadoLlamada.CONTESTADA,
        ahora,
        contestada_por_id=contexto.usuario.id,
    )
    actualizada = await _llamada(uow, contexto, llamada.id)
    return Conexion(llamada=actualizada, sala=llamada.sala_datos, participante=participante)


async def rechazar(
    uow: UnidadDeTrabajo,
    proveedor: ProveedorLlamadas,
    contexto: ContextoConjunto,
    llamada_id: UUID,
    ahora: datetime,
) -> LlamadaPorteria:
    llamada = await _llamada(uow, contexto, llamada_id)
    _exigir_residente(contexto, llamada)
    if llamada.estado != EstadoLlamada.TIMBRANDO:
        raise Conflicto("LLAMADA_NO_DISPONIBLE", "La llamada ya terminó")
    await uow.llamadas.cambiar_estado(
        contexto.conjunto_id, llamada.id, EstadoLlamada.RECHAZADA, ahora
    )
    await proveedor.cerrar_sala(llamada.sala_id)
    return await _llamada(uow, contexto, llamada.id)


async def colgar(
    uow: UnidadDeTrabajo,
    proveedor: ProveedorLlamadas,
    contexto: ContextoConjunto,
    llamada_id: UUID,
    ahora: datetime,
) -> LlamadaPorteria:
    """Termina la llamada. Si nadie contestó, queda como no contestada."""
    llamada = await _llamada(uow, contexto, llamada_id)
    if llamada.estado == EstadoLlamada.TIMBRANDO:
        if not contexto.tiene_rol(Rol.GUARD):
            raise Conflicto("LLAMADA_SIN_CONTESTAR", "Para no contestar, rechaza la llamada")
        estado = EstadoLlamada.NO_CONTESTADA
    elif llamada.estado == EstadoLlamada.CONTESTADA:
        estado = EstadoLlamada.TERMINADA
    else:
        return llamada
    await uow.llamadas.cambiar_estado(contexto.conjunto_id, llamada.id, estado, ahora)
    await proveedor.cerrar_sala(llamada.sala_id)
    return await _llamada(uow, contexto, llamada.id)


async def historial(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, unidad_id: UUID | None
) -> Sequence[LlamadaPorteria]:
    if contexto.tiene_rol(Rol.GUARD, Rol.ADMIN):
        return await uow.llamadas.listar(contexto.conjunto_id, unidad_id)
    if unidad_id is None or unidad_id not in contexto.unidad_ids:
        raise NoEncontrado("UNIDAD_NO_ENCONTRADA", "La unidad no existe")
    return await uow.llamadas.listar(contexto.conjunto_id, unidad_id)
