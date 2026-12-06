"""Muro de comunicados (sección 6.6).

La administración publica, edita, fija o retira comunicados, con un adjunto opcional (PDF o
imagen). Todos los miembros del conjunto los leen y reciben una notificación al publicarse.
El contenido es texto plano: el cliente lo muestra con saltos de línea y nunca como HTML.
"""

from collections.abc import Sequence
from datetime import datetime
from uuid import UUID

from app.application.archivos import PDF_O_IMAGEN, guardar_archivo, url_de
from app.application.notificaciones import ServicioNotificaciones, extracto
from app.core.errores import AccesoDenegado, DatosInvalidos, NoEncontrado
from app.domain.comunidad import Comunicado, DatosComunicado
from app.domain.entidades import ContextoConjunto, EventoAuditoria, Usuario
from app.domain.enums import CategoriaComunicado, Rol
from app.domain.puertos import AlmacenArchivos, AvisoInmediato, LimpiadorImagenes, UnidadDeTrabajo

_MAX_TITULO = 150
_MAX_CONTENIDO = 10_000
_LIMITE_MURO = 100


def _exigir_admin(contexto: ContextoConjunto) -> None:
    if not contexto.tiene_rol(Rol.ADMIN):
        raise AccesoDenegado("ROL_INSUFICIENTE", "Acción reservada a la administración")


def _limpiar(datos: DatosComunicado) -> DatosComunicado:
    titulo = " ".join(datos.titulo.split())
    contenido = datos.contenido.strip()
    if not titulo or len(titulo) > _MAX_TITULO:
        raise DatosInvalidos("TITULO_INVALIDO", f"El título debe tener de 1 a {_MAX_TITULO} letras")
    if not contenido or len(contenido) > _MAX_CONTENIDO:
        raise DatosInvalidos(
            "CONTENIDO_INVALIDO", f"El contenido debe tener de 1 a {_MAX_CONTENIDO} caracteres"
        )
    return DatosComunicado(
        titulo=titulo, contenido=contenido, categoria=datos.categoria, fijado=datos.fijado
    )


async def _miembros(uow: UnidadDeTrabajo, conjunto_id: UUID) -> list[Usuario]:
    vistos: dict[UUID, Usuario] = {}
    for miembro in await uow.membresias.buscar(conjunto_id):
        vistos.setdefault(miembro.usuario.id, miembro.usuario)
    return list(vistos.values())


async def publicar(
    uow: UnidadDeTrabajo,
    almacen: AlmacenArchivos,
    limpiador: LimpiadorImagenes,
    notificaciones: ServicioNotificaciones,
    contexto: ContextoConjunto,
    datos: DatosComunicado,
    adjunto: tuple[str, bytes] | None,
    max_bytes: int,
    ahora: datetime,
) -> Comunicado:
    _exigir_admin(contexto)
    limpio = _limpiar(datos)
    archivo_id = None
    if adjunto is not None:
        nombre, contenido = adjunto
        archivo = await guardar_archivo(
            uow,
            almacen,
            contexto.conjunto_id,
            contexto.usuario.id,
            "comunicados",
            nombre,
            contenido,
            PDF_O_IMAGEN,
            max_bytes,
            limpiador=limpiador,
        )
        archivo_id = archivo.id
    comunicado = await uow.comunicados.crear(
        contexto.conjunto_id, contexto.usuario.id, limpio, archivo_id, ahora
    )
    await uow.auditoria.registrar(
        EventoAuditoria(
            accion="COMUNICADO_PUBLICADO",
            entidad="comunicado",
            entidad_id=str(comunicado.id),
            usuario_id=contexto.usuario.id,
            conjunto_id=contexto.conjunto_id,
            datos={"titulo": limpio.titulo, "categoria": limpio.categoria},
        )
    )
    await notificaciones.notificar(
        uow,
        contexto.conjunto_id,
        await _miembros(uow, contexto.conjunto_id),
        AvisoInmediato(
            tipo="COMUNICADO",
            titulo=limpio.titulo,
            cuerpo=extracto(limpio.contenido),
            ruta="/comunicados",
            etiqueta=f"comunicado-{comunicado.id}",
        ),
    )
    return comunicado


async def editar(
    uow: UnidadDeTrabajo,
    contexto: ContextoConjunto,
    comunicado_id: UUID,
    datos: DatosComunicado,
    ahora: datetime,
) -> Comunicado:
    _exigir_admin(contexto)
    await obtener(uow, contexto, comunicado_id)
    limpio = _limpiar(datos)
    await uow.comunicados.actualizar(contexto.conjunto_id, comunicado_id, limpio, ahora)
    await uow.auditoria.registrar(
        EventoAuditoria(
            accion="COMUNICADO_EDITADO",
            entidad="comunicado",
            entidad_id=str(comunicado_id),
            usuario_id=contexto.usuario.id,
            conjunto_id=contexto.conjunto_id,
            datos={"titulo": limpio.titulo, "fijado": limpio.fijado},
        )
    )
    return await obtener(uow, contexto, comunicado_id)


async def retirar(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, comunicado_id: UUID, ahora: datetime
) -> None:
    _exigir_admin(contexto)
    await obtener(uow, contexto, comunicado_id)
    await uow.comunicados.retirar(contexto.conjunto_id, comunicado_id, ahora)
    await uow.auditoria.registrar(
        EventoAuditoria(
            accion="COMUNICADO_RETIRADO",
            entidad="comunicado",
            entidad_id=str(comunicado_id),
            usuario_id=contexto.usuario.id,
            conjunto_id=contexto.conjunto_id,
        )
    )


async def listar(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, categoria: CategoriaComunicado | None
) -> Sequence[Comunicado]:
    """Cualquier miembro del conjunto ve el muro: primero los fijados, luego los recientes."""
    return await uow.comunicados.listar(contexto.conjunto_id, categoria, _LIMITE_MURO)


async def obtener(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, comunicado_id: UUID
) -> Comunicado:
    comunicado = await uow.comunicados.por_id(contexto.conjunto_id, comunicado_id)
    if comunicado is None:
        raise NoEncontrado("COMUNICADO_NO_ENCONTRADO", "El comunicado no existe")
    return comunicado


async def adjunto(
    uow: UnidadDeTrabajo, almacen: AlmacenArchivos, contexto: ContextoConjunto, comunicado_id: UUID
) -> str:
    comunicado = await obtener(uow, contexto, comunicado_id)
    if comunicado.adjunto_archivo_id is None:
        raise NoEncontrado("ARCHIVO_NO_ENCONTRADO", "El comunicado no tiene adjunto")
    return await url_de(
        almacen, await uow.archivos.por_id(contexto.conjunto_id, comunicado.adjunto_archivo_id)
    )
