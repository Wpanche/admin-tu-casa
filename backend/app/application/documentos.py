"""Repositorio documental del conjunto (reglamento, manual, actas, estados financieros).

Visibilidad:
- ADMIN, CONSEJO, REVISOR_FISCAL y AUDITOR ven todos los documentos.
- Los residentes ven los publicados para residentes; los estados financieros solo los
  ven los propietarios y los familiares a quienes el propietario se lo permita.
- Los guardas no acceden al repositorio.
"""

from collections.abc import Sequence
from uuid import UUID

from app.application.archivos import SOLO_PDF, guardar_archivo, url_de
from app.core.errores import AccesoDenegado, Conflicto, NoEncontrado
from app.domain.entidades import ContextoConjunto, Documento, EventoAuditoria
from app.domain.enums import CategoriaDocumento, Rol, TipoResidente
from app.domain.puertos import AlmacenArchivos, UnidadDeTrabajo

_ROLES_CON_VISTA_COMPLETA = (Rol.ADMIN, Rol.CONSEJO, Rol.REVISOR_FISCAL, Rol.AUDITOR)


def ve_finanzas(contexto: ContextoConjunto) -> bool:
    """Si un residente puede ver la información financiera del conjunto."""
    return any(
        m.rol == Rol.RESIDENT
        and (
            m.tipo_residente == TipoResidente.PROPIETARIO
            or (m.tipo_residente == TipoResidente.FAMILIAR and m.ve_finanzas)
        )
        for m in contexto.membresias
    )


def _alcance(contexto: ContextoConjunto) -> tuple[frozenset[CategoriaDocumento] | None, bool]:
    """(categorías permitidas o None para todas, solo visibles para residentes)."""
    if contexto.tiene_rol(*_ROLES_CON_VISTA_COMPLETA):
        return None, False
    if not contexto.tiene_rol(Rol.RESIDENT):
        raise AccesoDenegado("ROL_INSUFICIENTE", "No tienes acceso a los documentos")
    categorias = frozenset(CategoriaDocumento)
    if not ve_finanzas(contexto):
        categorias -= {CategoriaDocumento.ESTADOS_FINANCIEROS}
    return categorias, True


async def listar(
    uow: UnidadDeTrabajo,
    contexto: ContextoConjunto,
    categoria: CategoriaDocumento | None = None,
) -> Sequence[Documento]:
    categorias, solo_visibles = _alcance(contexto)
    if categoria is not None:
        if categorias is not None and categoria not in categorias:
            return []
        categorias = frozenset({categoria})
    return await uow.documentos.listar(contexto.conjunto_id, categorias, solo_visibles)


async def obtener(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, documento_id: UUID
) -> Documento:
    categorias, solo_visibles = _alcance(contexto)
    documento = await uow.documentos.por_id(contexto.conjunto_id, documento_id)
    if (
        documento is None
        or (categorias is not None and documento.categoria not in categorias)
        or (solo_visibles and not documento.visible_para_residentes)
    ):
        raise NoEncontrado("DOCUMENTO_NO_ENCONTRADO", "El documento no existe")
    return documento


async def url_descarga(
    uow: UnidadDeTrabajo, almacen: AlmacenArchivos, contexto: ContextoConjunto, documento_id: UUID
) -> str:
    documento = await obtener(uow, contexto, documento_id)
    return await url_de(almacen, documento.archivo)


async def publicar(
    uow: UnidadDeTrabajo,
    almacen: AlmacenArchivos,
    contexto: ContextoConjunto,
    titulo: str,
    categoria: CategoriaDocumento,
    visible_para_residentes: bool,
    nombre_archivo: str,
    contenido: bytes,
    max_bytes: int,
) -> Documento:
    archivo = await guardar_archivo(
        uow,
        almacen,
        contexto.conjunto_id,
        contexto.usuario.id,
        "documentos",
        nombre_archivo,
        contenido,
        SOLO_PDF,
        max_bytes,
    )
    documento = await uow.documentos.crear(
        contexto.conjunto_id,
        titulo.strip(),
        categoria,
        archivo.id,
        visible_para_residentes,
        contexto.usuario.id,
    )
    await _auditar(uow, contexto, "PUBLICAR_DOCUMENTO", documento.id)
    return documento


async def actualizar(
    uow: UnidadDeTrabajo,
    contexto: ContextoConjunto,
    documento_id: UUID,
    titulo: str,
    visible_para_residentes: bool,
) -> Documento:
    await obtener(uow, contexto, documento_id)
    documento = await uow.documentos.actualizar(
        contexto.conjunto_id, documento_id, titulo.strip(), visible_para_residentes
    )
    await _auditar(uow, contexto, "ACTUALIZAR_DOCUMENTO", documento_id)
    return documento


async def retirar(uow: UnidadDeTrabajo, contexto: ContextoConjunto, documento_id: UUID) -> None:
    await obtener(uow, contexto, documento_id)
    if await uow.documentos.en_uso_como_acta(contexto.conjunto_id, documento_id):
        raise Conflicto(
            "ACTA_EN_USO", "El documento es el acta de nombramiento de un consejero o revisor"
        )
    await uow.documentos.desactivar(contexto.conjunto_id, documento_id)
    await _auditar(uow, contexto, "RETIRAR_DOCUMENTO", documento_id)


async def _auditar(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, accion: str, documento_id: UUID
) -> None:
    await uow.auditoria.registrar(
        EventoAuditoria(
            accion=accion,
            entidad="documento",
            entidad_id=str(documento_id),
            usuario_id=contexto.usuario.id,
            conjunto_id=contexto.conjunto_id,
        )
    )
