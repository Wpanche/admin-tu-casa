"""PQRS: peticiones, quejas, reclamos y sugerencias (sección 6.7).

Cualquier residente de la unidad radica una PQRS (con evidencia opcional) y recibe un radicado
consecutivo por conjunto y año (``PQRS-2026-0001``). La conversación es un hilo de mensajes;
la administración emite la respuesta oficial, que deja la PQRS ``RESUELTO``. Si quien la radicó
responde después, vuelve a ``EN_PROCESO``; cualquiera de las partes la cierra una vez resuelta.
El consejo lee las PQRS; el auditor y el revisor fiscal solo ven las estadísticas.

Quién ve y quién responde: el propietario ve todas las PQRS de su unidad; el arrendatario y el
familiar, las radicadas desde el inicio de su membresía (no las del ocupante anterior). Además
de la administración, solo responden o cierran una PQRS quien la radicó y su hogar vigente (el
titular y los familiares de su mismo hogar en la unidad).

Flujo: ABIERTO → EN_PROCESO (primera respuesta de la administración) → RESUELTO (respuesta
oficial) → CERRADO. Desde RESUELTO un nuevo mensaje del residente la reabre.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from app.application.archivos import PDF_O_IMAGEN, guardar_archivo, url_de
from app.application.notificaciones import ServicioNotificaciones, extracto
from app.core.errores import AccesoDenegado, Conflicto, DatosInvalidos, NoEncontrado
from app.domain.comunidad import MensajePqrs, NuevaPqrs, Pqrs, ResumenPqrs
from app.domain.entidades import ContextoConjunto, EventoAuditoria, Membresia
from app.domain.enums import EstadoPqrs, Rol, TipoPqrs
from app.domain.puertos import AlmacenArchivos, AvisoInmediato, LimpiadorImagenes, UnidadDeTrabajo
from app.domain.texto_enriquecido import texto_enriquecido

_MAX_ASUNTO = 150
_MAX_TEXTO = 5000
ROLES_ESTADISTICAS = (Rol.ADMIN, Rol.CONSEJO, Rol.AUDITOR, Rol.REVISOR_FISCAL)


@dataclass(frozen=True, slots=True)
class DetallePqrs:
    pqrs: Pqrs
    mensajes: Sequence[MensajePqrs]
    # Si quien consulta puede escribir en el hilo y cerrarla (la administración, quien la
    # radicó o su hogar vigente).
    puedo_responder: bool = False


def _texto(valor: str, codigo: str, nombre: str, maximo: int) -> str:
    limpio = valor.strip()
    if not limpio or len(limpio) > maximo:
        raise DatosInvalidos(codigo, f"{nombre} debe tener de 1 a {maximo} caracteres")
    return limpio


async def _guardar(
    uow: UnidadDeTrabajo,
    almacen: AlmacenArchivos,
    limpiador: LimpiadorImagenes,
    contexto: ContextoConjunto,
    adjunto: tuple[str, bytes] | None,
    max_bytes: int,
) -> UUID | None:
    if adjunto is None:
        return None
    nombre, contenido = adjunto
    archivo = await guardar_archivo(
        uow,
        almacen,
        contexto.conjunto_id,
        contexto.usuario.id,
        "pqrs",
        nombre,
        contenido,
        PDF_O_IMAGEN,
        max_bytes,
        limpiador=limpiador,
    )
    return archivo.id


async def _avisar_admin(
    uow: UnidadDeTrabajo,
    notificaciones: ServicioNotificaciones,
    conjunto_id: UUID,
    aviso: AvisoInmediato,
) -> None:
    miembros = await uow.membresias.buscar(conjunto_id, rol=Rol.ADMIN)
    await notificaciones.notificar(uow, conjunto_id, [m.usuario for m in miembros], aviso)


async def radicar(
    uow: UnidadDeTrabajo,
    almacen: AlmacenArchivos,
    limpiador: LimpiadorImagenes,
    notificaciones: ServicioNotificaciones,
    contexto: ContextoConjunto,
    unidad_id: UUID,
    tipo: TipoPqrs,
    asunto: str,
    descripcion: str,
    evidencia: tuple[str, bytes] | None,
    max_bytes: int,
    ahora: datetime,
) -> Pqrs:
    if not contexto.residencias(unidad_id):
        raise AccesoDenegado(
            "SOLO_RESIDENTES", "Solo los residentes de la unidad pueden radicar una PQRS"
        )
    nueva = NuevaPqrs(
        conjunto_id=contexto.conjunto_id,
        unidad_id=unidad_id,
        creado_por_id=contexto.usuario.id,
        tipo=tipo,
        asunto=" ".join(_texto(asunto, "ASUNTO_INVALIDO", "El asunto", _MAX_ASUNTO).split()),
        descripcion=texto_enriquecido(
            descripcion, "DESCRIPCION_INVALIDA", "La descripción", _MAX_TEXTO
        ),
        evidencia_archivo_id=await _guardar(
            uow, almacen, limpiador, contexto, evidencia, max_bytes
        ),
        creado_en=ahora,
    )
    pqrs = await uow.pqrs.crear(nueva)
    await uow.auditoria.registrar(
        EventoAuditoria(
            accion="PQRS_RADICADA",
            entidad="pqrs",
            entidad_id=str(pqrs.id),
            usuario_id=contexto.usuario.id,
            conjunto_id=contexto.conjunto_id,
            datos={"radicado": pqrs.radicado, "tipo": tipo},
        )
    )
    await _avisar_admin(
        uow,
        notificaciones,
        contexto.conjunto_id,
        AvisoInmediato(
            tipo="PQRS_RADICADA",
            titulo=f"Nueva PQRS {pqrs.radicado}",
            cuerpo=f"{pqrs.unidad_etiqueta}: {pqrs.asunto}",
            ruta=f"/pqrs/{pqrs.id}",
            etiqueta=f"pqrs-{pqrs.id}",
        ),
    )
    return pqrs


async def listar(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, estado: EstadoPqrs | None
) -> Sequence[Pqrs]:
    estados = frozenset({estado}) if estado else None
    if contexto.tiene_rol(Rol.ADMIN, Rol.CONSEJO):
        return await uow.pqrs.listar(contexto.conjunto_id, None, estados)
    if not contexto.unidad_ids:
        raise AccesoDenegado("ROL_INSUFICIENTE", "No tienes permiso para esta acción")
    return await uow.pqrs.listar(contexto.conjunto_id, contexto.historial_por_unidad, estados)


async def _pqrs(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, pqrs_id: UUID, *, bloquear: bool = False
) -> Pqrs:
    pqrs = await uow.pqrs.por_id(contexto.conjunto_id, pqrs_id, bloquear=bloquear)
    visible = pqrs is not None and (
        contexto.tiene_rol(Rol.ADMIN, Rol.CONSEJO)
        or (
            pqrs.unidad_id in contexto.unidad_ids
            and contexto.ve_historial(pqrs.unidad_id, pqrs.creado_en)
        )
    )
    if pqrs is None or not visible:
        raise NoEncontrado("PQRS_NO_ENCONTRADA", "La PQRS no existe")
    return pqrs


def _hogar(membresia: Membresia) -> UUID:
    """Membresía del titular del hogar (el familiar apunta a ella; el titular es la suya)."""
    return membresia.hogar_de_id or membresia.id


async def _es_parte(uow: UnidadDeTrabajo, contexto: ContextoConjunto, pqrs: Pqrs) -> bool:
    """Si quien consulta es quien radicó la PQRS o pertenece a su hogar vigente en la unidad."""
    propias = contexto.residencias(pqrs.unidad_id)
    if not propias:
        return False
    if pqrs.creado_por_id == contexto.usuario.id:
        return True
    hogares = {_hogar(m) for m in propias}
    return any(
        m.usuario.id == pqrs.creado_por_id and _hogar(m.membresia) in hogares
        for m in await uow.membresias.buscar(
            contexto.conjunto_id, rol=Rol.RESIDENT, unidad_id=pqrs.unidad_id
        )
    )


async def _puede_responder(uow: UnidadDeTrabajo, contexto: ContextoConjunto, pqrs: Pqrs) -> bool:
    return contexto.tiene_rol(Rol.ADMIN) or await _es_parte(uow, contexto, pqrs)


async def detalle(uow: UnidadDeTrabajo, contexto: ContextoConjunto, pqrs_id: UUID) -> DetallePqrs:
    pqrs = await _pqrs(uow, contexto, pqrs_id)
    return DetallePqrs(
        pqrs=pqrs,
        mensajes=await uow.pqrs.mensajes(contexto.conjunto_id, pqrs.id),
        puedo_responder=await _puede_responder(uow, contexto, pqrs),
    )


async def responder(
    uow: UnidadDeTrabajo,
    almacen: AlmacenArchivos,
    limpiador: LimpiadorImagenes,
    notificaciones: ServicioNotificaciones,
    contexto: ContextoConjunto,
    pqrs_id: UUID,
    mensaje: str,
    respuesta_oficial: bool,
    adjunto: tuple[str, bytes] | None,
    max_bytes: int,
    ahora: datetime,
) -> DetallePqrs:
    """Agrega un mensaje al hilo. Solo la administración da la respuesta oficial."""
    pqrs = await _pqrs(uow, contexto, pqrs_id, bloquear=True)
    es_admin = contexto.tiene_rol(Rol.ADMIN)
    if not await _puede_responder(uow, contexto, pqrs):
        raise AccesoDenegado("SOLO_LECTURA", "Puedes leer esta PQRS, pero no responderla")
    if respuesta_oficial and not es_admin:
        raise AccesoDenegado("SOLO_ADMIN", "Solo la administración da la respuesta oficial")
    if pqrs.estado == EstadoPqrs.CERRADO:
        raise Conflicto("PQRS_CERRADA", "La PQRS está cerrada")
    texto = texto_enriquecido(mensaje, "MENSAJE_INVALIDO", "El mensaje", _MAX_TEXTO)
    archivo_id = await _guardar(uow, almacen, limpiador, contexto, adjunto, max_bytes)
    # Si quien escribe es a la vez ADMIN y residente de la unidad, actúa como administración.
    await uow.pqrs.agregar_mensaje(
        contexto.conjunto_id,
        pqrs.id,
        contexto.usuario.id,
        texto,
        archivo_id,
        es_admin,
        respuesta_oficial,
        ahora,
    )
    if respuesta_oficial:
        nuevo_estado = EstadoPqrs.RESUELTO
    elif (es_admin and pqrs.estado == EstadoPqrs.ABIERTO) or (
        not es_admin and pqrs.estado == EstadoPqrs.RESUELTO
    ):
        nuevo_estado = EstadoPqrs.EN_PROCESO
    else:
        nuevo_estado = pqrs.estado
    await uow.pqrs.cambiar_estado(contexto.conjunto_id, pqrs.id, nuevo_estado, ahora)
    if respuesta_oficial:
        await uow.auditoria.registrar(
            EventoAuditoria(
                accion="PQRS_RESUELTA",
                entidad="pqrs",
                entidad_id=str(pqrs.id),
                usuario_id=contexto.usuario.id,
                conjunto_id=contexto.conjunto_id,
                datos={"radicado": pqrs.radicado},
            )
        )
    aviso = AvisoInmediato(
        tipo="PQRS_MENSAJE",
        titulo=(
            f"Respuesta oficial a {pqrs.radicado}"
            if respuesta_oficial
            else f"Nuevo mensaje en {pqrs.radicado}"
        ),
        cuerpo=extracto(texto),
        ruta=f"/pqrs/{pqrs.id}",
        etiqueta=f"pqrs-{pqrs.id}",
    )
    if es_admin:
        autor = await uow.usuarios.por_id(pqrs.creado_por_id)
        if autor is not None and autor.id != contexto.usuario.id:
            await notificaciones.notificar(uow, contexto.conjunto_id, [autor], aviso)
    else:
        await _avisar_admin(uow, notificaciones, contexto.conjunto_id, aviso)
    return await detalle(uow, contexto, pqrs.id)


async def cerrar(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, pqrs_id: UUID, ahora: datetime
) -> DetallePqrs:
    pqrs = await _pqrs(uow, contexto, pqrs_id, bloquear=True)
    if not await _puede_responder(uow, contexto, pqrs):
        raise AccesoDenegado("SOLO_LECTURA", "Puedes leer esta PQRS, pero no cerrarla")
    if pqrs.estado != EstadoPqrs.RESUELTO:
        raise Conflicto("PQRS_SIN_RESOLVER", "Solo se cierra una PQRS con respuesta oficial")
    await uow.pqrs.cambiar_estado(contexto.conjunto_id, pqrs.id, EstadoPqrs.CERRADO, ahora)
    await uow.auditoria.registrar(
        EventoAuditoria(
            accion="PQRS_CERRADA",
            entidad="pqrs",
            entidad_id=str(pqrs.id),
            usuario_id=contexto.usuario.id,
            conjunto_id=contexto.conjunto_id,
            datos={"radicado": pqrs.radicado},
        )
    )
    return await detalle(uow, contexto, pqrs.id)


async def resumen(uow: UnidadDeTrabajo, contexto: ContextoConjunto) -> ResumenPqrs:
    """Estadísticas sin datos personales."""
    if not contexto.tiene_rol(*ROLES_ESTADISTICAS):
        raise AccesoDenegado("ROL_INSUFICIENTE", "No tienes permiso para esta acción")
    return await uow.pqrs.resumen(contexto.conjunto_id)


async def evidencia(
    uow: UnidadDeTrabajo,
    almacen: AlmacenArchivos,
    contexto: ContextoConjunto,
    pqrs_id: UUID,
    mensaje_id: UUID | None,
) -> str:
    """URL temporal de la evidencia de la PQRS o del adjunto de uno de sus mensajes."""
    pqrs = await _pqrs(uow, contexto, pqrs_id)
    if mensaje_id is None:
        archivo_id = pqrs.evidencia_archivo_id
    else:
        mensajes = await uow.pqrs.mensajes(contexto.conjunto_id, pqrs.id)
        mensaje = next((m for m in mensajes if m.id == mensaje_id), None)
        archivo_id = mensaje.adjunto_archivo_id if mensaje else None
    if archivo_id is None:
        raise NoEncontrado("ARCHIVO_NO_ENCONTRADO", "No hay archivo adjunto")
    return await url_de(almacen, await uow.archivos.por_id(contexto.conjunto_id, archivo_id))
