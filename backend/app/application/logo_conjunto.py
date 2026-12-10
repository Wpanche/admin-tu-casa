"""Logo del conjunto.

La administración lo sube (JPG o PNG, sin metadatos) y encabeza los documentos PDF (cuentas
de cobro, recibos, paz y salvos, certificados…), la página pública y el portal de todos los
miembros del conjunto. No pasa por la aprobación del consejo: es imagen, no un dato legal.
"""

import base64
from dataclasses import dataclass
from datetime import datetime
from functools import partial
from uuid import UUID

from app.application.archivos import JPEG, PNG, guardar_archivo
from app.core.errores import AccesoDenegado, NoEncontrado
from app.domain.entidades import Archivo, ContextoConjunto, EventoAuditoria
from app.domain.enums import Rol
from app.domain.puertos import AlmacenArchivos, LimpiadorImagenes, UnidadDeTrabajo

# Un logo no necesita más: así los PDF y el portal cargan rápido.
MAX_BYTES_LOGO = 2_000_000


@dataclass(frozen=True, slots=True)
class Logo:
    """La imagen y su versión (huella del contenido), para las cachés y los enlaces."""

    version: str
    contenido: bytes
    tipo_contenido: str

    def data_uri(self) -> str:
        """Para incrustarlo en los PDF sin que WeasyPrint tenga que pedir nada por la red."""
        codificado = base64.b64encode(self.contenido).decode("ascii")
        return f"data:{self.tipo_contenido};base64,{codificado}"


def _exigir_admin(contexto: ContextoConjunto) -> None:
    if not contexto.tiene_rol(Rol.ADMIN):
        raise AccesoDenegado("SOLO_ADMIN", "Solo la administración cambia el logo del conjunto")


async def _borrar(
    uow: UnidadDeTrabajo, almacen: AlmacenArchivos, conjunto_id: UUID, archivo_id: UUID
) -> None:
    # El objeto se borra del almacén solo si la transacción se confirma.
    for llave in await uow.archivos.eliminar(conjunto_id, [archivo_id]):
        uow.al_confirmar(partial(almacen.eliminar, llave))


async def _auditar(uow: UnidadDeTrabajo, contexto: ContextoConjunto, accion: str) -> None:
    await uow.auditoria.registrar(
        EventoAuditoria(
            accion=accion,
            entidad="conjunto",
            entidad_id=str(contexto.conjunto_id),
            usuario_id=contexto.usuario.id,
            conjunto_id=contexto.conjunto_id,
            datos={},
        )
    )


async def cambiar(
    uow: UnidadDeTrabajo,
    almacen: AlmacenArchivos,
    limpiador: LimpiadorImagenes,
    contexto: ContextoConjunto,
    archivo: tuple[str, bytes],
    ahora: datetime,
) -> None:
    _exigir_admin(contexto)
    nombre, contenido = archivo
    guardado = await guardar_archivo(
        uow,
        almacen,
        contexto.conjunto_id,
        contexto.usuario.id,
        "logo",
        nombre,
        contenido,
        (PNG, JPEG),
        MAX_BYTES_LOGO,
        limpiador,
    )
    anterior = await uow.conjuntos.fijar_logo(
        contexto.conjunto_id, guardado.id, contexto.usuario.id, ahora
    )
    if anterior is not None:
        await _borrar(uow, almacen, contexto.conjunto_id, anterior)
    await _auditar(uow, contexto, "LOGO_CAMBIADO")


async def quitar(
    uow: UnidadDeTrabajo, almacen: AlmacenArchivos, contexto: ContextoConjunto
) -> None:
    _exigir_admin(contexto)
    anterior = await uow.conjuntos.quitar_logo(contexto.conjunto_id)
    if anterior is None:
        raise NoEncontrado("SIN_LOGO", "El conjunto no tiene logo")
    await _borrar(uow, almacen, contexto.conjunto_id, anterior)
    await _auditar(uow, contexto, "LOGO_QUITADO")


async def _archivo(uow: UnidadDeTrabajo, conjunto_id: UUID) -> Archivo | None:
    archivo_id = await uow.conjuntos.logo(conjunto_id)
    return await uow.archivos.por_id(conjunto_id, archivo_id) if archivo_id else None


def _version(archivo: Archivo) -> str:
    # La huella del contenido: no expone ids internos y cambia si cambia la imagen.
    return archivo.hash_sha256[:16]


async def version(uow: UnidadDeTrabajo, conjunto_id: UUID) -> str | None:
    archivo = await _archivo(uow, conjunto_id)
    return _version(archivo) if archivo else None


async def leer(uow: UnidadDeTrabajo, almacen: AlmacenArchivos, conjunto_id: UUID) -> Logo | None:
    archivo = await _archivo(uow, conjunto_id)
    if archivo is None:
        return None
    return Logo(_version(archivo), await almacen.leer(archivo.llave), archivo.tipo_contenido)


async def obtener(uow: UnidadDeTrabajo, almacen: AlmacenArchivos, conjunto_id: UUID) -> Logo:
    logo = await leer(uow, almacen, conjunto_id)
    if logo is None:
        raise NoEncontrado("SIN_LOGO", "El conjunto no tiene logo")
    return logo
