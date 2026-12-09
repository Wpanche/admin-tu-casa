"""Unidades en arriendo y en venta (README, 6.30).

El propietario publica el anuncio de su unidad; la administración (ADMIN) lo aprueba o lo
rechaza con motivo. Solo los aprobados y sin vencer salen en la página pública, y solo mientras
su autor siga siendo propietario de la unidad. El consejo, el auditor y el revisor fiscal los
consultan.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from functools import partial
from uuid import UUID

from app.application.archivos import JPEG, PNG, guardar_archivo
from app.application.notificaciones import ServicioNotificaciones
from app.application.vitrina import FotoPublica, conjunto_publicado
from app.core.errores import AccesoDenegado, Conflicto, DatosInvalidos, NoEncontrado
from app.domain.anuncios import (
    MAX_DESCRIPCION_FOTO,
    MAX_FOTOS_ANUNCIO,
    Anuncio,
    DatosAnuncio,
    EstadoAnuncio,
    FotoAnuncio,
    TipoAnuncio,
    validar_anuncio,
    validar_motivo,
    vencimiento,
)
from app.domain.entidades import ContextoConjunto, EventoAuditoria, Unidad, Usuario
from app.domain.enums import Rol, TipoResidente
from app.domain.puertos import AlmacenArchivos, AvisoInmediato, LimpiadorImagenes, UnidadDeTrabajo

_LECTORES = (Rol.ADMIN, Rol.CONSEJO, Rol.AUDITOR, Rol.REVISOR_FISCAL)
_TIPO = {TipoAnuncio.ARRIENDO: "arriendo", TipoAnuncio.VENTA: "venta"}


@dataclass(frozen=True, slots=True)
class AnuncioConFotos:
    anuncio: Anuncio
    fotos: tuple[FotoAnuncio, ...]


@dataclass(frozen=True, slots=True)
class MisAnuncios:
    anuncios: tuple[AnuncioConFotos, ...]
    # Unidades de las que el usuario es propietario: las que puede anunciar.
    unidades: tuple[Unidad, ...]


def _unidades_propias(contexto: ContextoConjunto) -> set[UUID]:
    return {
        m.unidad_id
        for m in contexto.membresias
        if m.unidad_id is not None
        and m.rol == Rol.RESIDENT
        and m.tipo_residente == TipoResidente.PROPIETARIO
    }


def _exigir_lector(contexto: ContextoConjunto) -> None:
    if not contexto.tiene_rol(*_LECTORES):
        raise AccesoDenegado("ROL_INSUFICIENTE", "No tienes permiso para ver los anuncios")


def _exigir_admin(contexto: ContextoConjunto) -> None:
    if not contexto.tiene_rol(Rol.ADMIN):
        raise AccesoDenegado("ROL_INSUFICIENTE", "Solo la administración revisa los anuncios")


async def _con_fotos(
    uow: UnidadDeTrabajo, conjunto_id: UUID, anuncios: Sequence[Anuncio]
) -> tuple[AnuncioConFotos, ...]:
    fotos = await uow.anuncios.fotos(conjunto_id, [a.id for a in anuncios])
    return tuple(
        AnuncioConFotos(a, tuple(f for f in fotos if f.anuncio_id == a.id)) for a in anuncios
    )


async def _vista(uow: UnidadDeTrabajo, anuncio: Anuncio) -> AnuncioConFotos:
    return (await _con_fotos(uow, anuncio.conjunto_id, [anuncio]))[0]


async def _anuncio(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, anuncio_id: UUID, *, bloquear: bool = False
) -> Anuncio:
    anuncio = await uow.anuncios.anuncio(contexto.conjunto_id, anuncio_id, bloquear=bloquear)
    if anuncio is None:
        raise NoEncontrado("ANUNCIO_NO_ENCONTRADO", "El anuncio no existe")
    return anuncio


async def _propio(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, anuncio_id: UUID, *, bloquear: bool = False
) -> Anuncio:
    """El anuncio del usuario, que debe seguir siendo propietario de la unidad."""
    anuncio = await _anuncio(uow, contexto, anuncio_id, bloquear=bloquear)
    if anuncio.publicado_por_id != contexto.usuario.id:
        raise NoEncontrado("ANUNCIO_NO_ENCONTRADO", "El anuncio no existe")
    if anuncio.unidad_id not in _unidades_propias(contexto):
        raise AccesoDenegado(
            "NO_ES_PROPIETARIO", "Solo el propietario de la unidad puede cambiar el anuncio"
        )
    if not anuncio.editable:
        raise Conflicto("ANUNCIO_RETIRADO", "El anuncio está retirado")
    return anuncio


async def _auditar(
    uow: UnidadDeTrabajo,
    contexto: ContextoConjunto,
    accion: str,
    anuncio_id: UUID,
    datos: dict[str, object],
) -> None:
    await uow.auditoria.registrar(
        EventoAuditoria(
            accion=accion,
            entidad="anuncio_unidad",
            entidad_id=str(anuncio_id),
            usuario_id=contexto.usuario.id,
            conjunto_id=contexto.conjunto_id,
            datos=datos,
        )
    )


async def _avisar(
    uow: UnidadDeTrabajo,
    notificaciones: ServicioNotificaciones,
    conjunto_id: UUID,
    usuarios: Sequence[Usuario],
    titulo: str,
    cuerpo: str,
    ruta: str,
    anuncio_id: UUID,
) -> None:
    await notificaciones.notificar(
        uow,
        conjunto_id,
        usuarios,
        AvisoInmediato(
            tipo="ANUNCIO_UNIDAD",
            titulo=titulo,
            cuerpo=cuerpo,
            ruta=ruta,
            etiqueta=f"anuncio-{anuncio_id}",
        ),
    )


async def _avisar_administracion(
    uow: UnidadDeTrabajo, notificaciones: ServicioNotificaciones, anuncio: Anuncio
) -> None:
    admins = [m.usuario for m in await uow.membresias.buscar(anuncio.conjunto_id, rol=Rol.ADMIN)]
    await _avisar(
        uow,
        notificaciones,
        anuncio.conjunto_id,
        admins,
        "Anuncio por revisar",
        f"{anuncio.unidad_etiqueta}: {_TIPO[anuncio.tipo]} · {anuncio.datos.titulo}",
        "/pagina-publica",
        anuncio.id,
    )


async def _avisar_autor(
    uow: UnidadDeTrabajo,
    notificaciones: ServicioNotificaciones,
    anuncio: Anuncio,
    titulo: str,
    cuerpo: str,
) -> None:
    autor = await uow.usuarios.por_id(anuncio.publicado_por_id)
    if autor is not None:
        await _avisar(
            uow,
            notificaciones,
            anuncio.conjunto_id,
            [autor],
            titulo,
            cuerpo,
            "/mis-anuncios",
            anuncio.id,
        )


# -- propietario ------------------------------------------------------------------------------


async def mis_anuncios(uow: UnidadDeTrabajo, contexto: ContextoConjunto) -> MisAnuncios:
    propias = _unidades_propias(contexto)
    unidades = [
        u
        for u in [await uow.unidades.por_id(contexto.conjunto_id, i) for i in sorted(propias)]
        if u is not None and u.activa
    ]
    anuncios = await uow.anuncios.de_usuario(contexto.conjunto_id, contexto.usuario.id)
    return MisAnuncios(
        anuncios=await _con_fotos(uow, contexto.conjunto_id, anuncios),
        unidades=tuple(sorted(unidades, key=lambda u: (u.torre_bloque, u.numero))),
    )


async def crear(
    uow: UnidadDeTrabajo,
    notificaciones: ServicioNotificaciones,
    contexto: ContextoConjunto,
    unidad_id: UUID,
    tipo: TipoAnuncio,
    datos: DatosAnuncio,
    ahora: datetime,
) -> AnuncioConFotos:
    if unidad_id not in _unidades_propias(contexto):
        raise AccesoDenegado(
            "NO_ES_PROPIETARIO", "Solo el propietario de la unidad puede anunciarla"
        )
    unidad = await uow.unidades.por_id(contexto.conjunto_id, unidad_id)
    if unidad is None or not unidad.activa:
        raise NoEncontrado("UNIDAD_NO_ENCONTRADA", "La unidad no existe")
    validos = validar_anuncio(datos)
    # Un anuncio de quien ya vendió no bloquea al propietario actual (ni reaparece si el
    # anterior vuelve a tener una membresía).
    await uow.anuncios.retirar_de_exautores(
        contexto.conjunto_id, unidad_id, tipo, "El autor ya no es propietario de la unidad", ahora
    )
    nuevo_id = await uow.anuncios.crear(
        contexto.conjunto_id, unidad_id, tipo, contexto.usuario.id, validos, ahora
    )
    if nuevo_id is None:
        raise Conflicto(
            "ANUNCIO_VIGENTE", f"La unidad ya tiene un anuncio de {_TIPO[tipo]} vigente"
        )
    anuncio = await _anuncio(uow, contexto, nuevo_id)
    await _auditar(
        uow, contexto, "ANUNCIO_CREADO", anuncio.id, {"tipo": tipo, "unidad": str(unidad_id)}
    )
    await _avisar_administracion(uow, notificaciones, anuncio)
    return await _vista(uow, anuncio)


async def _a_revision(
    uow: UnidadDeTrabajo,
    notificaciones: ServicioNotificaciones,
    contexto: ContextoConjunto,
    anuncio: Anuncio,
    ahora: datetime,
) -> None:
    """Un cambio del propietario vuelve a pasar por la administración."""
    if anuncio.estado == EstadoAnuncio.PENDIENTE:
        return
    if anuncio.estado == EstadoAnuncio.RECHAZADO and await uow.anuncios.hay_vigente(
        anuncio.unidad_id, anuncio.tipo, anuncio.id
    ):
        raise Conflicto(
            "ANUNCIO_VIGENTE", f"La unidad ya tiene otro anuncio de {_TIPO[anuncio.tipo]} vigente"
        )
    await uow.anuncios.a_revision(contexto.conjunto_id, anuncio.id, ahora)
    await _avisar_administracion(uow, notificaciones, anuncio)


async def actualizar(
    uow: UnidadDeTrabajo,
    notificaciones: ServicioNotificaciones,
    contexto: ContextoConjunto,
    anuncio_id: UUID,
    datos: DatosAnuncio,
    ahora: datetime,
) -> AnuncioConFotos:
    anuncio = await _propio(uow, contexto, anuncio_id, bloquear=True)
    validos = validar_anuncio(datos)
    await _a_revision(uow, notificaciones, contexto, anuncio, ahora)
    await uow.anuncios.actualizar(contexto.conjunto_id, anuncio.id, validos, ahora)
    await _auditar(uow, contexto, "ANUNCIO_EDITADO", anuncio.id, {})
    return await _vista(uow, await _anuncio(uow, contexto, anuncio.id))


async def agregar_foto(
    uow: UnidadDeTrabajo,
    almacen: AlmacenArchivos,
    limpiador: LimpiadorImagenes,
    notificaciones: ServicioNotificaciones,
    contexto: ContextoConjunto,
    anuncio_id: UUID,
    descripcion: str,
    archivo: tuple[str, bytes],
    max_bytes: int,
    ahora: datetime,
) -> AnuncioConFotos:
    # El anuncio queda bloqueado: dos subidas simultáneas no pasan el cupo.
    anuncio = await _propio(uow, contexto, anuncio_id, bloquear=True)
    texto = " ".join(descripcion.split())
    if not texto or len(texto) > MAX_DESCRIPCION_FOTO:
        raise DatosInvalidos(
            "DESCRIPCION_FOTO_INVALIDA", "Describe la foto en máximo 150 caracteres"
        )
    if await uow.anuncios.contar_fotos(anuncio.id) >= MAX_FOTOS_ANUNCIO:
        raise Conflicto("DEMASIADAS_FOTOS", f"Un anuncio admite máximo {MAX_FOTOS_ANUNCIO} fotos")
    # Antes de guardar en el almacén: si no puede volver a revisión, no queda un archivo suelto.
    await _a_revision(uow, notificaciones, contexto, anuncio, ahora)
    nombre, contenido = archivo
    guardado = await guardar_archivo(
        uow,
        almacen,
        contexto.conjunto_id,
        contexto.usuario.id,
        "anuncios",
        nombre,
        contenido,
        (JPEG, PNG),
        max_bytes,
        limpiador,
    )
    await uow.anuncios.agregar_foto(contexto.conjunto_id, anuncio.id, guardado.id, texto, ahora)
    return await _vista(uow, await _anuncio(uow, contexto, anuncio.id))


async def quitar_foto(
    uow: UnidadDeTrabajo,
    almacen: AlmacenArchivos,
    notificaciones: ServicioNotificaciones,
    contexto: ContextoConjunto,
    anuncio_id: UUID,
    foto_id: UUID,
    ahora: datetime,
) -> AnuncioConFotos:
    anuncio = await _propio(uow, contexto, anuncio_id, bloquear=True)
    archivo_id = await uow.anuncios.quitar_foto(contexto.conjunto_id, anuncio.id, foto_id)
    if archivo_id is None:
        raise NoEncontrado("FOTO_NO_ENCONTRADA", "La foto no existe")
    # Cambiar las fotos también es un cambio del anuncio: vuelve a revisión (README, 6.30).
    await _a_revision(uow, notificaciones, contexto, anuncio, ahora)
    # El objeto se borra del almacén solo si la transacción se confirma.
    for llave in await uow.archivos.eliminar(contexto.conjunto_id, [archivo_id]):
        uow.al_confirmar(partial(almacen.eliminar, llave))
    return await _vista(uow, anuncio)


async def renovar(
    uow: UnidadDeTrabajo,
    notificaciones: ServicioNotificaciones,
    contexto: ContextoConjunto,
    anuncio_id: UUID,
    ahora: datetime,
) -> AnuncioConFotos:
    anuncio = await _propio(uow, contexto, anuncio_id, bloquear=True)
    if anuncio.estado != EstadoAnuncio.APROBADO:
        raise Conflicto("ANUNCIO_NO_APROBADO", "Solo se renueva un anuncio aprobado")
    if anuncio.vence_en is None or anuncio.vence_en <= ahora:
        # Vencido ya no se ve: vuelve a la administración, que lo aprueba por otros 90 días.
        await _a_revision(uow, notificaciones, contexto, anuncio, ahora)
        await _auditar(uow, contexto, "ANUNCIO_RENOVADO", anuncio.id, {"aRevision": True})
        return await _vista(uow, await _anuncio(uow, contexto, anuncio.id))
    await uow.anuncios.renovar(contexto.conjunto_id, anuncio.id, vencimiento(ahora), ahora)
    await _auditar(uow, contexto, "ANUNCIO_RENOVADO", anuncio.id, {})
    return await _vista(uow, await _anuncio(uow, contexto, anuncio.id))


async def retirar(
    uow: UnidadDeTrabajo,
    notificaciones: ServicioNotificaciones,
    contexto: ContextoConjunto,
    anuncio_id: UUID,
    motivo: str | None,
    ahora: datetime,
) -> AnuncioConFotos:
    """El autor lo retira cuando quiera; la administración, con motivo (le llega al autor)."""
    anuncio = await _anuncio(uow, contexto, anuncio_id, bloquear=True)
    es_autor = anuncio.publicado_por_id == contexto.usuario.id
    if not es_autor and not contexto.tiene_rol(Rol.ADMIN):
        raise NoEncontrado("ANUNCIO_NO_ENCONTRADO", "El anuncio no existe")
    if anuncio.estado == EstadoAnuncio.RETIRADO:
        raise Conflicto("ANUNCIO_RETIRADO", "El anuncio ya está retirado")
    escrito = (motivo or "").strip()
    texto = validar_motivo(escrito) if not es_autor or escrito else None
    await uow.anuncios.retirar(contexto.conjunto_id, anuncio.id, contexto.usuario.id, texto, ahora)
    await _auditar(
        uow, contexto, "ANUNCIO_RETIRADO", anuncio.id, {"porAdministracion": not es_autor}
    )
    if not es_autor:
        await _avisar_autor(
            uow,
            notificaciones,
            anuncio,
            "La administración retiró tu anuncio",
            f"{anuncio.datos.titulo}: {texto}",
        )
    return await _vista(uow, await _anuncio(uow, contexto, anuncio.id))


# -- administración ---------------------------------------------------------------------------


async def listar(uow: UnidadDeTrabajo, contexto: ContextoConjunto) -> tuple[AnuncioConFotos, ...]:
    _exigir_lector(contexto)
    return await _con_fotos(
        uow, contexto.conjunto_id, await uow.anuncios.listar(contexto.conjunto_id)
    )


async def _pendiente(uow: UnidadDeTrabajo, contexto: ContextoConjunto, anuncio_id: UUID) -> Anuncio:
    _exigir_admin(contexto)
    anuncio = await _anuncio(uow, contexto, anuncio_id, bloquear=True)
    if anuncio.estado != EstadoAnuncio.PENDIENTE:
        raise Conflicto("ANUNCIO_YA_REVISADO", "El anuncio ya fue revisado")
    return anuncio


async def aprobar(
    uow: UnidadDeTrabajo,
    notificaciones: ServicioNotificaciones,
    contexto: ContextoConjunto,
    anuncio_id: UUID,
    ahora: datetime,
) -> AnuncioConFotos:
    anuncio = await _pendiente(uow, contexto, anuncio_id)
    if not await uow.anuncios.autor_es_propietario(contexto.conjunto_id, anuncio.id):
        raise Conflicto(
            "AUTOR_NO_PROPIETARIO",
            "Quien publicó el anuncio ya no es propietario de la unidad; recházalo",
        )
    await uow.anuncios.aprobar(
        contexto.conjunto_id, anuncio.id, contexto.usuario.id, vencimiento(ahora), ahora
    )
    await _auditar(uow, contexto, "ANUNCIO_APROBADO", anuncio.id, {})
    await _avisar_autor(
        uow,
        notificaciones,
        anuncio,
        "Tu anuncio quedó publicado",
        f"{anuncio.datos.titulo} ya se ve en la página pública del conjunto.",
    )
    return await _vista(uow, await _anuncio(uow, contexto, anuncio.id))


async def rechazar(
    uow: UnidadDeTrabajo,
    notificaciones: ServicioNotificaciones,
    contexto: ContextoConjunto,
    anuncio_id: UUID,
    motivo: str,
    ahora: datetime,
) -> AnuncioConFotos:
    anuncio = await _pendiente(uow, contexto, anuncio_id)
    texto = validar_motivo(motivo)
    await uow.anuncios.rechazar(contexto.conjunto_id, anuncio.id, contexto.usuario.id, texto, ahora)
    await _auditar(uow, contexto, "ANUNCIO_RECHAZADO", anuncio.id, {})
    await _avisar_autor(
        uow,
        notificaciones,
        anuncio,
        "Tu anuncio necesita cambios",
        f"{anuncio.datos.titulo}: {texto}",
    )
    return await _vista(uow, await _anuncio(uow, contexto, anuncio.id))


async def foto(
    uow: UnidadDeTrabajo,
    almacen: AlmacenArchivos,
    contexto: ContextoConjunto,
    anuncio_id: UUID,
    foto_id: UUID,
) -> FotoPublica:
    """Una foto para el portal: la ve el autor del anuncio o quien lo revisa."""
    anuncio = await _anuncio(uow, contexto, anuncio_id)
    if anuncio.publicado_por_id != contexto.usuario.id:
        _exigir_lector(contexto)
    return await _leer_foto(uow, almacen, contexto.conjunto_id, anuncio_id, foto_id)


async def _leer_foto(
    uow: UnidadDeTrabajo,
    almacen: AlmacenArchivos,
    conjunto_id: UUID,
    anuncio_id: UUID,
    foto_id: UUID,
) -> FotoPublica:
    encontrada = await uow.anuncios.foto(conjunto_id, anuncio_id, foto_id)
    archivo = await uow.archivos.por_id(conjunto_id, encontrada.archivo_id) if encontrada else None
    if archivo is None:
        raise NoEncontrado("FOTO_NO_ENCONTRADA", "La foto no existe")
    return FotoPublica(await almacen.leer(archivo.llave), archivo.tipo_contenido)


# -- público ----------------------------------------------------------------------------------


async def publicos(
    uow: UnidadDeTrabajo, conjunto_id: UUID, ahora: datetime
) -> tuple[AnuncioConFotos, ...]:
    return await _con_fotos(uow, conjunto_id, await uow.anuncios.publicos(conjunto_id, ahora))


async def foto_publica(
    uow: UnidadDeTrabajo,
    almacen: AlmacenArchivos,
    direccion_web: str,
    anuncio_id: UUID,
    foto_id: UUID,
    ahora: datetime,
) -> FotoPublica:
    conjunto, _ = await conjunto_publicado(uow, direccion_web)
    if anuncio_id not in {a.id for a in await uow.anuncios.publicos(conjunto.id, ahora)}:
        raise NoEncontrado("FOTO_NO_ENCONTRADA", "La foto no existe")
    return await _leer_foto(uow, almacen, conjunto.id, anuncio_id, foto_id)
