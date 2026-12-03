"""Conjuntos residenciales (plataforma) y consulta del conjunto activo."""

from collections.abc import Sequence
from uuid import UUID

from app.core.errores import Conflicto, NoEncontrado
from app.domain.entidades import Conjunto, EventoAuditoria, NuevoConjunto, Usuario
from app.domain.puertos import UnidadDeTrabajo


async def crear_conjunto(
    uow: UnidadDeTrabajo,
    creador: Usuario,
    nombre: str,
    nit: str,
    direccion: str,
    ciudad: str,
    telefono: str | None,
    email_administracion: str | None,
) -> Conjunto:
    nit = nit.strip()
    if await uow.conjuntos.por_nit(nit) is not None:
        raise Conflicto("NIT_EXISTENTE", "Ya existe un conjunto con ese NIT")
    conjunto = await uow.conjuntos.crear(
        NuevoConjunto(
            nombre=nombre.strip(),
            nit=nit,
            direccion=direccion.strip(),
            ciudad=ciudad.strip(),
            telefono=telefono.strip() if telefono else None,
            email_administracion=email_administracion,
            creado_por_id=creador.id,
        )
    )
    await uow.auditoria.registrar(
        EventoAuditoria(
            accion="CREAR_CONJUNTO",
            entidad="conjunto",
            entidad_id=str(conjunto.id),
            usuario_id=creador.id,
            conjunto_id=conjunto.id,
            datos={"nombre": conjunto.nombre, "nit": conjunto.nit},
        )
    )
    return conjunto


async def listar_conjuntos(uow: UnidadDeTrabajo) -> Sequence[Conjunto]:
    return await uow.conjuntos.listar()


async def obtener_conjunto(uow: UnidadDeTrabajo, conjunto_id: UUID) -> Conjunto:
    conjunto = await uow.conjuntos.por_id(conjunto_id)
    if conjunto is None:
        raise NoEncontrado("CONJUNTO_NO_ENCONTRADO", "El conjunto no existe")
    return conjunto
