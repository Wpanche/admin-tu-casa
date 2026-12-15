"""Vitrina pública del conjunto (README, 6.28): ficha, fotos y vacantes.

La administración (ADMIN) la edita y decide cuándo se publica; el consejo, el auditor y el
revisor fiscal la ven en el portal. El público solo ve una vitrina publicada de un conjunto
activo cuya suscripción no está cancelada.
"""

from dataclasses import dataclass, field, replace
from datetime import date, datetime
from functools import partial
from uuid import UUID

from app.application import logo_conjunto
from app.application.archivos import JPEG, PNG, guardar_archivo
from app.core.errores import AccesoDenegado, Conflicto, DatosInvalidos, NoEncontrado
from app.domain.entidades import Conjunto, ContextoConjunto, Documento, EventoAuditoria
from app.domain.enums import CategoriaDocumento, EstadoSuscripcion, Rol
from app.domain.puertos import AlmacenArchivos, LimpiadorImagenes, UnidadDeTrabajo
from app.domain.vitrina import (
    MAX_DESCRIPCION,
    MAX_DESCRIPCION_FOTO,
    MAX_DOCUMENTOS_PUBLICOS,
    MAX_FOTOS,
    MAX_SECTOR,
    DatosVacante,
    FotoVitrina,
    Vacante,
    Vitrina,
    exigir_publicable,
    limpiar_color,
    limpiar_horario,
    limpiar_lema,
    limpiar_servicios,
    limpiar_telefono_contacto,
    limpiar_whatsapp,
    sugerir_direccion_web,
    validar_anio_construccion,
    validar_contacto,
    validar_direccion_web,
    validar_vacante,
)

_LECTORES = (Rol.ADMIN, Rol.CONSEJO, Rol.AUDITOR, Rol.REVISOR_FISCAL)
# Solo estos documentos del conjunto se pueden descargar desde la página pública.
CATEGORIAS_PUBLICABLES = frozenset(
    {CategoriaDocumento.REGLAMENTO_PH, CategoriaDocumento.MANUAL_CONVIVENCIA}
)
_MAX_INTENTOS_DIRECCION = 50


@dataclass(frozen=True, slots=True)
class DatosVitrina:
    direccion_web: str
    publicada: bool
    descripcion: str
    servicios: list[str]
    mostrar_direccion: bool
    correo_contacto: str | None
    telefono_contacto: str | None
    horario_atencion: list[str] = field(default_factory=list)
    sector: str = ""
    documentos_publicos: list[UUID] = field(default_factory=list)
    color_principal: str | None = None
    lema: str | None = None
    foto_portada_id: UUID | None = None
    whatsapp_contacto: str | None = None
    anio_construccion: int | None = None
    mostrar_total_unidades: bool = False
    usar_color_en_portal: bool = False
    # Campos opcionales que el cliente envió. Los que no envió conservan lo guardado, para que
    # un cliente que aún no los conoce no los borre al guardar. None: los envió todos.
    enviados: frozenset[str] | None = None


# Campos que se conservan si el cliente no los envía.
_CONSERVABLES = (
    "lema",
    "foto_portada_id",
    "whatsapp_contacto",
    "anio_construccion",
    "mostrar_total_unidades",
    "usar_color_en_portal",
)


@dataclass(frozen=True, slots=True)
class IdentidadPortal:
    """El color de la página del conjunto y si el portal interno también lo usa."""

    color_principal: str | None = None
    usar_color_en_portal: bool = False


@dataclass(frozen=True, slots=True)
class VistaVitrina:
    conjunto: Conjunto
    vitrina: Vitrina
    fotos: tuple[FotoVitrina, ...]
    vacantes: tuple[Vacante, ...]
    puede_editar: bool
    # Documentos que se pueden publicar (reglamento y manual de convivencia activos).
    documentos_publicables: tuple[Documento, ...] = ()


@dataclass(frozen=True, slots=True)
class FotoPublica:
    contenido: bytes
    tipo_contenido: str


def _exigir_lector(contexto: ContextoConjunto) -> None:
    if not contexto.tiene_rol(*_LECTORES):
        raise AccesoDenegado("ROL_INSUFICIENTE", "No tienes permiso para ver la página pública")


def _exigir_admin(contexto: ContextoConjunto) -> None:
    if not contexto.tiene_rol(Rol.ADMIN):
        raise AccesoDenegado("ROL_INSUFICIENTE", "Solo la administración edita la página pública")


async def _conjunto(uow: UnidadDeTrabajo, conjunto_id: UUID) -> Conjunto:
    conjunto = await uow.conjuntos.por_id(conjunto_id)
    if conjunto is None:
        raise NoEncontrado("CONJUNTO_NO_ENCONTRADO", "El conjunto no existe")
    return conjunto


async def _direccion_libre(uow: UnidadDeTrabajo, conjunto: Conjunto) -> str:
    base = sugerir_direccion_web(conjunto.nombre)
    for intento in range(_MAX_INTENTOS_DIRECCION):
        candidata = base if intento == 0 else f"{base[:55]}-{intento + 1}"
        if not await uow.vitrina.direccion_ocupada(candidata, conjunto.id):
            return candidata
    return f"{base[:40]}-{str(conjunto.id)[:8]}"


async def _vitrina_o_borrador(uow: UnidadDeTrabajo, conjunto: Conjunto) -> Vitrina:
    """La vitrina guardada o, si aún no existe, un borrador sin publicar con la dirección
    sugerida (no se guarda hasta que la administración lo haga)."""
    guardada = await uow.vitrina.de_conjunto(conjunto.id)
    if guardada is not None:
        return guardada
    return Vitrina(
        conjunto_id=conjunto.id,
        direccion_web=await _direccion_libre(uow, conjunto),
        publicada=False,
        descripcion="",
        servicios=(),
        mostrar_direccion=True,
        correo_contacto=conjunto.email_administracion,
        telefono_contacto=conjunto.telefono,
        actualizada_en=None,
    )


async def _vista(uow: UnidadDeTrabajo, contexto: ContextoConjunto) -> VistaVitrina:
    conjunto = await _conjunto(uow, contexto.conjunto_id)
    return VistaVitrina(
        conjunto=conjunto,
        vitrina=await _vitrina_o_borrador(uow, conjunto),
        fotos=tuple(await uow.vitrina.fotos(conjunto.id)),
        vacantes=tuple(await uow.vitrina.vacantes(conjunto.id)),
        puede_editar=contexto.tiene_rol(Rol.ADMIN),
        documentos_publicables=await _publicables(uow, conjunto.id),
    )


async def _publicables(uow: UnidadDeTrabajo, conjunto_id: UUID) -> tuple[Documento, ...]:
    return tuple(await uow.documentos.listar(conjunto_id, categorias=CATEGORIAS_PUBLICABLES))


async def documentos_publicados(uow: UnidadDeTrabajo, vitrina: Vitrina) -> tuple[Documento, ...]:
    """Los documentos elegidos que siguen activos y son de una categoría publicable."""
    elegidos = set(vitrina.documentos_publicos)
    return tuple(d for d in await _publicables(uow, vitrina.conjunto_id) if d.id in elegidos)


async def _auditar(
    uow: UnidadDeTrabajo,
    contexto: ContextoConjunto,
    accion: str,
    entidad_id: UUID,
    datos: dict[str, object],
) -> None:
    await uow.auditoria.registrar(
        EventoAuditoria(
            accion=accion,
            entidad="vitrina",
            entidad_id=str(entidad_id),
            usuario_id=contexto.usuario.id,
            conjunto_id=contexto.conjunto_id,
            datos=datos,
        )
    )


async def consultar(uow: UnidadDeTrabajo, contexto: ContextoConjunto) -> VistaVitrina:
    _exigir_lector(contexto)
    return await _vista(uow, contexto)


async def _validar_documentos(
    uow: UnidadDeTrabajo, conjunto_id: UUID, ids: list[UUID]
) -> tuple[UUID, ...]:
    unicos = tuple(dict.fromkeys(ids))
    if len(unicos) > MAX_DOCUMENTOS_PUBLICOS:
        raise DatosInvalidos(
            "DEMASIADOS_DOCUMENTOS",
            f"Se pueden publicar máximo {MAX_DOCUMENTOS_PUBLICOS} documentos",
        )
    publicables = {d.id for d in await _publicables(uow, conjunto_id)}
    if any(i not in publicables for i in unicos):
        raise DatosInvalidos(
            "DOCUMENTO_NO_PUBLICABLE",
            "Solo se publican el reglamento de propiedad horizontal y el manual de convivencia",
        )
    return unicos


def _texto_opcional(valor: str | None) -> str | None:
    limpio = (valor or "").strip()
    return limpio or None


def _telefono_contacto(telefono: str | None, anterior: Vitrina | None) -> str | None:
    """El teléfono se valida al cambiarlo: uno guardado antes de la validación (texto libre) no
    impide guardar los demás campos de la página."""
    texto = _texto_opcional(telefono)
    if anterior is not None and texto is not None and texto == anterior.telefono_contacto:
        return texto
    return limpiar_telefono_contacto(texto)


def _con_lo_guardado(datos: DatosVitrina, anterior: Vitrina | None) -> DatosVitrina:
    """Los campos opcionales que el cliente no envió toman el valor guardado."""
    if datos.enviados is None or anterior is None:
        return datos
    previos = {c: getattr(anterior, c) for c in _CONSERVABLES if c not in datos.enviados}
    return replace(datos, **previos)


async def _validar_portada(
    uow: UnidadDeTrabajo, conjunto_id: UUID, foto_id: UUID | None
) -> UUID | None:
    if foto_id is not None and foto_id not in {f.id for f in await uow.vitrina.fotos(conjunto_id)}:
        raise DatosInvalidos(
            "FOTO_PORTADA_INVALIDA", "La portada debe ser una de las fotos de la página"
        )
    return foto_id


async def identidad_portal(uow: UnidadDeTrabajo, conjunto_id: UUID) -> IdentidadPortal:
    """El color de marca del conjunto para el portal; sin página guardada, el de tuCasa."""
    vitrina = await uow.vitrina.de_conjunto(conjunto_id)
    if vitrina is None:
        return IdentidadPortal()
    return IdentidadPortal(vitrina.color_principal, vitrina.usar_color_en_portal)


async def guardar(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, datos: DatosVitrina, ahora: datetime
) -> VistaVitrina:
    _exigir_admin(contexto)
    conjunto = await _conjunto(uow, contexto.conjunto_id)
    direccion = validar_direccion_web(datos.direccion_web)
    if await uow.vitrina.direccion_ocupada(direccion, conjunto.id):
        raise Conflicto("DIRECCION_WEB_OCUPADA", "Otro conjunto ya usa esa dirección web")
    anterior = await uow.vitrina.de_conjunto(conjunto.id)
    datos = _con_lo_guardado(datos, anterior)
    vitrina = Vitrina(
        conjunto_id=conjunto.id,
        direccion_web=direccion,
        publicada=datos.publicada,
        descripcion=datos.descripcion.strip(),
        servicios=limpiar_servicios(datos.servicios),
        mostrar_direccion=datos.mostrar_direccion,
        correo_contacto=_texto_opcional(datos.correo_contacto),
        telefono_contacto=_telefono_contacto(datos.telefono_contacto, anterior),
        actualizada_en=ahora,
        horario_atencion=limpiar_horario(datos.horario_atencion),
        sector=datos.sector.strip(),
        documentos_publicos=await _validar_documentos(uow, conjunto.id, datos.documentos_publicos),
        color_principal=limpiar_color(datos.color_principal),
        banner_archivo_id=anterior.banner_archivo_id if anterior else None,
        lema=limpiar_lema(datos.lema),
        foto_portada_id=await _validar_portada(uow, conjunto.id, datos.foto_portada_id),
        whatsapp_contacto=limpiar_whatsapp(datos.whatsapp_contacto),
        anio_construccion=validar_anio_construccion(datos.anio_construccion, ahora.date()),
        mostrar_total_unidades=datos.mostrar_total_unidades,
        usar_color_en_portal=datos.usar_color_en_portal,
    )
    if len(vitrina.sector) > MAX_SECTOR:
        raise DatosInvalidos(
            "SECTOR_INVALIDO", "El texto del sector admite máximo 1.500 caracteres"
        )
    if len(vitrina.descripcion) > MAX_DESCRIPCION:
        raise DatosInvalidos(
            "DESCRIPCION_INVALIDA", "La descripción admite máximo 4.000 caracteres"
        )
    validar_contacto(vitrina.correo_contacto)
    exigir_publicable(vitrina)
    await uow.vitrina.guardar(vitrina, contexto.usuario.id, ahora)
    # La primera vez que se guarda sin publicar no hay nada que retirar.
    if (anterior is None and vitrina.publicada) or (
        anterior is not None and anterior.publicada != vitrina.publicada
    ):
        await _auditar(
            uow,
            contexto,
            "VITRINA_PUBLICADA" if vitrina.publicada else "VITRINA_RETIRADA",
            conjunto.id,
            {"direccionWeb": direccion},
        )
    return await _vista(uow, contexto)


async def agregar_foto(
    uow: UnidadDeTrabajo,
    almacen: AlmacenArchivos,
    limpiador: LimpiadorImagenes,
    contexto: ContextoConjunto,
    descripcion: str,
    archivo: tuple[str, bytes],
    max_bytes: int,
    ahora: datetime,
) -> VistaVitrina:
    _exigir_admin(contexto)
    texto = " ".join(descripcion.split())
    if not texto or len(texto) > MAX_DESCRIPCION_FOTO:
        raise DatosInvalidos(
            "DESCRIPCION_FOTO_INVALIDA", "Describe la foto en máximo 150 caracteres"
        )
    if await uow.vitrina.contar_fotos(contexto.conjunto_id) >= MAX_FOTOS:
        raise Conflicto("DEMASIADAS_FOTOS", f"La página admite máximo {MAX_FOTOS} fotos")
    nombre, contenido = archivo
    guardado = await guardar_archivo(
        uow,
        almacen,
        contexto.conjunto_id,
        contexto.usuario.id,
        "vitrina",
        nombre,
        contenido,
        (JPEG, PNG),
        max_bytes,
        limpiador,
    )
    await uow.vitrina.agregar_foto(
        contexto.conjunto_id, guardado.id, texto, contexto.usuario.id, ahora
    )
    # El cupo se vuelve a contar con el conjunto bloqueado: dos subidas simultáneas no lo pasan.
    if await uow.vitrina.contar_fotos(contexto.conjunto_id) > MAX_FOTOS:
        raise Conflicto("DEMASIADAS_FOTOS", f"La página admite máximo {MAX_FOTOS} fotos")
    return await _vista(uow, contexto)


async def cambiar_banner(
    uow: UnidadDeTrabajo,
    almacen: AlmacenArchivos,
    limpiador: LimpiadorImagenes,
    contexto: ContextoConjunto,
    archivo: tuple[str, bytes] | None,
    max_bytes: int,
) -> VistaVitrina:
    """Pone la imagen de portada de la página, o la quita con ``archivo=None``. La anterior se
    borra del almacén al confirmar."""
    _exigir_admin(contexto)
    nuevo: UUID | None = None
    if archivo is not None:
        nombre, contenido = archivo
        guardado = await guardar_archivo(
            uow,
            almacen,
            contexto.conjunto_id,
            contexto.usuario.id,
            "vitrina",
            nombre,
            contenido,
            (JPEG, PNG),
            max_bytes,
            limpiador,
        )
        nuevo = guardado.id
    existe, previo = await uow.vitrina.cambiar_banner(contexto.conjunto_id, nuevo)
    if not existe:
        raise Conflicto(
            "VITRINA_SIN_GUARDAR", "Guarda la ficha de la página antes de subir la portada"
        )
    if previo is not None:
        for llave in await uow.archivos.eliminar(contexto.conjunto_id, [previo]):
            uow.al_confirmar(partial(almacen.eliminar, llave))
    return await _vista(uow, contexto)


async def _leer_banner(
    uow: UnidadDeTrabajo, almacen: AlmacenArchivos, vitrina: Vitrina | None
) -> FotoPublica:
    archivo_id = vitrina.banner_archivo_id if vitrina else None
    archivo = (
        await uow.archivos.por_id(vitrina.conjunto_id, archivo_id)
        if vitrina is not None and archivo_id is not None
        else None
    )
    if archivo is None:
        raise NoEncontrado("BANNER_NO_ENCONTRADO", "La página no tiene imagen de portada")
    return FotoPublica(await almacen.leer(archivo.llave), archivo.tipo_contenido)


async def banner_interno(
    uow: UnidadDeTrabajo, almacen: AlmacenArchivos, contexto: ContextoConjunto
) -> FotoPublica:
    """La portada para la vista previa del portal, aunque la página no esté publicada."""
    _exigir_lector(contexto)
    return await _leer_banner(uow, almacen, await uow.vitrina.de_conjunto(contexto.conjunto_id))


async def banner_publico(
    uow: UnidadDeTrabajo, almacen: AlmacenArchivos, direccion_web: str
) -> FotoPublica:
    _, vitrina = await _publicada(uow, direccion_web)
    return await _leer_banner(uow, almacen, vitrina)


async def quitar_foto(
    uow: UnidadDeTrabajo, almacen: AlmacenArchivos, contexto: ContextoConjunto, foto_id: UUID
) -> VistaVitrina:
    _exigir_admin(contexto)
    archivo_id = await uow.vitrina.quitar_foto(contexto.conjunto_id, foto_id)
    if archivo_id is None:
        raise NoEncontrado("FOTO_NO_ENCONTRADA", "La foto no existe")
    # El objeto se borra del almacén solo si la transacción se confirma.
    for llave in await uow.archivos.eliminar(contexto.conjunto_id, [archivo_id]):
        uow.al_confirmar(partial(almacen.eliminar, llave))
    return await _vista(uow, contexto)


async def ordenar_fotos(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, ids: list[UUID]
) -> VistaVitrina:
    _exigir_admin(contexto)
    actuales = {f.id for f in await uow.vitrina.fotos(contexto.conjunto_id)}
    if set(ids) != actuales or len(ids) != len(actuales):
        raise DatosInvalidos("ORDEN_INVALIDO", "El orden debe incluir cada foto una sola vez")
    await uow.vitrina.ordenar_fotos(contexto.conjunto_id, ids)
    return await _vista(uow, contexto)


async def foto_interna(
    uow: UnidadDeTrabajo, almacen: AlmacenArchivos, contexto: ContextoConjunto, foto_id: UUID
) -> FotoPublica:
    """Una foto para la vista previa del portal, aunque la página no esté publicada."""
    _exigir_lector(contexto)
    return await _leer_foto(uow, almacen, contexto.conjunto_id, foto_id)


async def _leer_foto(
    uow: UnidadDeTrabajo, almacen: AlmacenArchivos, conjunto_id: UUID, foto_id: UUID
) -> FotoPublica:
    foto = await uow.vitrina.foto(conjunto_id, foto_id)
    archivo = await uow.archivos.por_id(conjunto_id, foto.archivo_id) if foto else None
    if archivo is None:
        raise NoEncontrado("FOTO_NO_ENCONTRADA", "La foto no existe")
    return FotoPublica(await almacen.leer(archivo.llave), archivo.tipo_contenido)


async def crear_vacante(
    uow: UnidadDeTrabajo,
    contexto: ContextoConjunto,
    datos: DatosVacante,
    hoy: date,
    ahora: datetime,
) -> VistaVitrina:
    _exigir_admin(contexto)
    vacante = await uow.vitrina.crear_vacante(
        contexto.conjunto_id, validar_vacante(datos, hoy), contexto.usuario.id, ahora
    )
    await _auditar(uow, contexto, "VACANTE_PUBLICADA", vacante.id, {"cargo": vacante.datos.cargo})
    return await _vista(uow, contexto)


async def actualizar_vacante(
    uow: UnidadDeTrabajo,
    contexto: ContextoConjunto,
    vacante_id: UUID,
    datos: DatosVacante,
    hoy: date,
    ahora: datetime,
) -> VistaVitrina:
    _exigir_admin(contexto)
    actualizada = await uow.vitrina.actualizar_vacante(
        contexto.conjunto_id, vacante_id, validar_vacante(datos, hoy), ahora
    )
    if actualizada is None:
        raise NoEncontrado("VACANTE_NO_ENCONTRADA", "La vacante no existe o ya está cerrada")
    return await _vista(uow, contexto)


async def cerrar_vacante(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, vacante_id: UUID, ahora: datetime
) -> VistaVitrina:
    _exigir_admin(contexto)
    if not await uow.vitrina.cerrar_vacante(contexto.conjunto_id, vacante_id, ahora):
        raise NoEncontrado("VACANTE_NO_ENCONTRADA", "La vacante no existe o ya está cerrada")
    await _auditar(uow, contexto, "VACANTE_CERRADA", vacante_id, {})
    return await _vista(uow, contexto)


# -- público (sin sesión) ---------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class VitrinaPublica:
    conjunto: Conjunto
    vitrina: Vitrina
    fotos: tuple[FotoVitrina, ...]
    vacantes: tuple[Vacante, ...]
    documentos: tuple[Documento, ...] = ()
    # Viviendas activas del conjunto, solo si la administración decidió mostrarlas.
    total_viviendas: int | None = None


async def _publicada(uow: UnidadDeTrabajo, direccion_web: str) -> tuple[Conjunto, Vitrina]:
    """La vitrina solo existe para el público si está publicada, el conjunto está activo y su
    suscripción no está cancelada. Si no, responde 404 sin decir por qué."""
    no_existe = NoEncontrado("VITRINA_NO_ENCONTRADA", "Esta página no existe")
    vitrina = await uow.vitrina.por_direccion(direccion_web.strip().lower())
    if vitrina is None or not vitrina.publicada:
        raise no_existe
    conjunto = await uow.conjuntos.por_id(vitrina.conjunto_id)
    if conjunto is None or not conjunto.activo:
        raise no_existe
    if await uow.suscripciones.estado_de(conjunto.id) == EstadoSuscripcion.CANCELADA:
        raise no_existe
    return conjunto, vitrina


async def conjunto_publicado(uow: UnidadDeTrabajo, direccion_web: str) -> tuple[Conjunto, Vitrina]:
    """El conjunto de una página pública vigente (404 si no lo está)."""
    return await _publicada(uow, direccion_web)


async def publica(uow: UnidadDeTrabajo, direccion_web: str, hoy: date) -> VitrinaPublica:
    conjunto, vitrina = await _publicada(uow, direccion_web)
    if not vitrina.mostrar_direccion:
        conjunto = replace(conjunto, direccion="")
    return VitrinaPublica(
        conjunto=conjunto,
        vitrina=vitrina,
        fotos=tuple(await uow.vitrina.fotos(conjunto.id)),
        vacantes=tuple(v for v in await uow.vitrina.vacantes(conjunto.id) if v.abierta(hoy)),
        documentos=await documentos_publicados(uow, vitrina),
        total_viviendas=(
            await uow.suscripciones.viviendas_activas(conjunto.id)
            if vitrina.mostrar_total_unidades
            else None
        ),
    )


async def logo_publico(
    uow: UnidadDeTrabajo, almacen: AlmacenArchivos, direccion_web: str
) -> logo_conjunto.Logo:
    conjunto, _ = await _publicada(uow, direccion_web)
    return await logo_conjunto.obtener(uow, almacen, conjunto.id)


async def documento_publico(
    uow: UnidadDeTrabajo, almacen: AlmacenArchivos, direccion_web: str, documento_id: UUID
) -> tuple[Documento, bytes]:
    """Un documento publicado por la administración (404 si no está en la página)."""
    _, vitrina = await _publicada(uow, direccion_web)
    for documento in await documentos_publicados(uow, vitrina):
        if documento.id == documento_id:
            return documento, await almacen.leer(documento.archivo.llave)
    raise NoEncontrado("DOCUMENTO_NO_ENCONTRADO", "El documento no existe")


async def foto_publica(
    uow: UnidadDeTrabajo, almacen: AlmacenArchivos, direccion_web: str, foto_id: UUID
) -> FotoPublica:
    conjunto, _ = await _publicada(uow, direccion_web)
    return await _leer_foto(uow, almacen, conjunto.id, foto_id)
