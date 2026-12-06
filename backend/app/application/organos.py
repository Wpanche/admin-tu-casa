"""Órganos de control del conjunto, registrados por la plataforma con el acta que los nombra.

- Consejeros: deben ser propietarios activos del conjunto. Quien deja de ser propietario (sin
  otra propiedad activa en el conjunto) sale del consejo.
- Revisor fiscal: uno activo a la vez; puede ser una persona externa al conjunto.
"""

from collections.abc import Sequence
from datetime import date, datetime
from uuid import UUID

from app.application.archivos import SOLO_PDF, guardar_archivo
from app.application.avisos import Avisos
from app.application.configuracion.motor import MotorConfiguracion
from app.application.cuentas import deshabilitar_si_sin_membresias, registrar_cuenta
from app.application.efectos import efectos_diferidos
from app.core.errores import Conflicto, NoEncontrado
from app.domain.entidades import (
    Documento,
    EventoAuditoria,
    MiembroConjunto,
    NuevaMembresia,
    Usuario,
)
from app.domain.enums import CategoriaDocumento, Rol, TipoResidente
from app.domain.puertos import AlmacenArchivos, ProveedorIdentidad, UnidadDeTrabajo


async def _exigir_conjunto(uow: UnidadDeTrabajo, conjunto_id: UUID) -> None:
    if await uow.conjuntos.por_id(conjunto_id) is None:
        raise NoEncontrado("CONJUNTO_NO_ENCONTRADO", "El conjunto no existe")


async def _exigir_acta(uow: UnidadDeTrabajo, conjunto_id: UUID, acta_id: UUID) -> None:
    acta = await uow.documentos.por_id(conjunto_id, acta_id)
    if acta is None or acta.categoria != CategoriaDocumento.ACTA_ASAMBLEA:
        raise NoEncontrado("ACTA_NO_ENCONTRADA", "El acta no existe en este conjunto")


async def _auditar(
    uow: UnidadDeTrabajo,
    actor_id: UUID | None,
    conjunto_id: UUID,
    accion: str,
    membresia_id: UUID,
    **datos: object,
) -> None:
    await uow.auditoria.registrar(
        EventoAuditoria(
            accion=accion,
            entidad="membresia",
            entidad_id=str(membresia_id),
            usuario_id=actor_id,
            conjunto_id=conjunto_id,
            datos=dict(datos),
        )
    )


async def subir_acta(
    uow: UnidadDeTrabajo,
    almacen: AlmacenArchivos,
    actor: Usuario,
    conjunto_id: UUID,
    titulo: str,
    nombre_archivo: str,
    contenido: bytes,
    visible_para_residentes: bool,
    max_bytes: int,
) -> Documento:
    await _exigir_conjunto(uow, conjunto_id)
    archivo = await guardar_archivo(
        uow,
        almacen,
        conjunto_id,
        actor.id,
        "actas",
        nombre_archivo,
        contenido,
        SOLO_PDF,
        max_bytes,
    )
    documento = await uow.documentos.crear(
        conjunto_id,
        titulo.strip(),
        CategoriaDocumento.ACTA_ASAMBLEA,
        archivo.id,
        visible_para_residentes,
        actor.id,
    )
    await uow.auditoria.registrar(
        EventoAuditoria(
            accion="SUBIR_ACTA",
            entidad="documento",
            entidad_id=str(documento.id),
            usuario_id=actor.id,
            conjunto_id=conjunto_id,
        )
    )
    return documento


async def actas(uow: UnidadDeTrabajo, conjunto_id: UUID) -> Sequence[Documento]:
    await _exigir_conjunto(uow, conjunto_id)
    return await uow.documentos.listar(conjunto_id, frozenset({CategoriaDocumento.ACTA_ASAMBLEA}))


async def _propietarios(uow: UnidadDeTrabajo, conjunto_id: UUID) -> Sequence[MiembroConjunto]:
    await _exigir_conjunto(uow, conjunto_id)
    return await uow.membresias.buscar(
        conjunto_id, rol=Rol.RESIDENT, tipo_residente=TipoResidente.PROPIETARIO
    )


async def _registrar_consulta(
    uow: UnidadDeTrabajo, actor: Usuario, conjunto_id: UUID, accion: str, cantidad: int
) -> None:
    """El SUPER_ADMIN ve datos personales de cualquier conjunto sin pertenecer a él: cada
    consulta queda en la auditoría del conjunto, como las de consejeros y auditores."""
    await uow.auditoria.registrar(
        EventoAuditoria(
            accion=accion,
            entidad="conjunto",
            entidad_id=str(conjunto_id),
            usuario_id=actor.id,
            conjunto_id=conjunto_id,
            datos={"personas": cantidad},
        )
    )


async def propietarios(
    uow: UnidadDeTrabajo, actor: Usuario, conjunto_id: UUID
) -> Sequence[MiembroConjunto]:
    encontrados = await _propietarios(uow, conjunto_id)
    await _registrar_consulta(
        uow, actor, conjunto_id, "CONSULTAR_PROPIETARIOS_PLATAFORMA", len(encontrados)
    )
    return encontrados


async def organos(
    uow: UnidadDeTrabajo, actor: Usuario, conjunto_id: UUID
) -> Sequence[MiembroConjunto]:
    await _exigir_conjunto(uow, conjunto_id)
    encontrados = [
        *await uow.membresias.buscar(conjunto_id, rol=Rol.CONSEJO),
        *await uow.membresias.buscar(conjunto_id, rol=Rol.REVISOR_FISCAL),
    ]
    await _registrar_consulta(
        uow, actor, conjunto_id, "CONSULTAR_ORGANOS_PLATAFORMA", len(encontrados)
    )
    return encontrados


async def registrar_consejero(
    uow: UnidadDeTrabajo, actor: Usuario, conjunto_id: UUID, usuario_id: UUID, acta_id: UUID
) -> MiembroConjunto:
    await _exigir_conjunto(uow, conjunto_id)
    await _exigir_acta(uow, conjunto_id, acta_id)
    if not any(m.usuario.id == usuario_id for m in await _propietarios(uow, conjunto_id)):
        raise Conflicto(
            "NO_ES_PROPIETARIO", "Solo un propietario activo del conjunto puede ser consejero"
        )
    if await uow.membresias.existe_activa(usuario_id, conjunto_id, Rol.CONSEJO):
        raise Conflicto("MEMBRESIA_EXISTENTE", "La persona ya es consejera de este conjunto")
    membresia = await uow.membresias.crear(
        NuevaMembresia(
            usuario_id=usuario_id,
            conjunto_id=conjunto_id,
            rol=Rol.CONSEJO,
            invitado_por_id=actor.id,
            acta_documento_id=acta_id,
        )
    )
    await _auditar(uow, actor.id, conjunto_id, "REGISTRAR_CONSEJERO", membresia.id)
    miembro = await uow.membresias.miembro(conjunto_id, membresia.id)
    if miembro is None:
        raise NoEncontrado("MEMBRESIA_NO_ENCONTRADA", "La membresía no existe")
    return miembro


async def registrar_revisor(
    uow: UnidadDeTrabajo,
    identidad: ProveedorIdentidad,
    actor: Usuario,
    conjunto_id: UUID,
    email: str,
    nombre_completo: str,
    acta_id: UUID,
) -> MiembroConjunto:
    await _exigir_conjunto(uow, conjunto_id)
    await _exigir_acta(uow, conjunto_id, acta_id)
    if await uow.membresias.buscar(conjunto_id, rol=Rol.REVISOR_FISCAL):
        raise Conflicto("REVISOR_EXISTENTE", "El conjunto ya tiene revisor fiscal; retíralo antes")
    async with efectos_diferidos() as efectos:
        usuario = await registrar_cuenta(uow, identidad, efectos, email, nombre_completo.strip())
        membresia = await uow.membresias.crear(
            NuevaMembresia(
                usuario_id=usuario.id,
                conjunto_id=conjunto_id,
                rol=Rol.REVISOR_FISCAL,
                invitado_por_id=actor.id,
                acta_documento_id=acta_id,
            )
        )
        await _auditar(uow, actor.id, conjunto_id, "REGISTRAR_REVISOR_FISCAL", membresia.id)
        miembro = await uow.membresias.miembro(conjunto_id, membresia.id)
        if miembro is None:
            raise NoEncontrado("MEMBRESIA_NO_ENCONTRADA", "La membresía no existe")
    return miembro


async def retirar(
    uow: UnidadDeTrabajo,
    identidad: ProveedorIdentidad,
    motor: MotorConfiguracion,
    actor: Usuario,
    conjunto_id: UUID,
    membresia_id: UUID,
    hoy: date,
    ahora: datetime,
) -> None:
    """Retira a un consejero o al revisor fiscal. Las solicitudes pendientes se reevalúan."""
    miembro = await uow.membresias.miembro(conjunto_id, membresia_id)
    if miembro is None or miembro.membresia.rol not in (Rol.CONSEJO, Rol.REVISOR_FISCAL):
        raise NoEncontrado("MEMBRESIA_NO_ENCONTRADA", "El consejero o revisor no existe")
    if not miembro.membresia.activo:
        return
    async with efectos_diferidos() as efectos:
        await uow.membresias.terminar(conjunto_id, membresia_id, hoy, ahora)
        await _auditar(uow, actor.id, conjunto_id, f"RETIRAR_{miembro.membresia.rol}", membresia_id)
        if miembro.membresia.rol == Rol.CONSEJO:
            await motor.reevaluar_por_retiro(uow, conjunto_id, miembro.usuario.id, actor.id)
        # La cuenta se deshabilita al final, después de la auditoría y los avisos.
        await deshabilitar_si_sin_membresias(uow, identidad, efectos, miembro.usuario)


async def retirar_del_consejo_sin_propiedad(
    uow: UnidadDeTrabajo,
    motor: MotorConfiguracion,
    avisos: Avisos,
    actor_id: UUID | None,
    conjunto_id: UUID,
    usuario: Usuario,
    hoy: date,
    ahora: datetime,
) -> bool:
    """Si la persona ya no tiene propiedades activas en el conjunto, sale del consejo.

    Sus solicitudes pendientes se reevalúan sin su voto. Quien llama decide después si la cuenta
    se queda sin membresías. Devuelve si la retiró.
    """
    propiedades = await uow.membresias.buscar(
        conjunto_id,
        rol=Rol.RESIDENT,
        tipo_residente=TipoResidente.PROPIETARIO,
        incluir_fuera_de_vigencia=True,
    )
    if any(m.usuario.id == usuario.id for m in propiedades):
        return False
    consejos = [
        m
        for m in await uow.membresias.buscar(
            conjunto_id, rol=Rol.CONSEJO, incluir_fuera_de_vigencia=True
        )
        if m.usuario.id == usuario.id
    ]
    if not consejos:
        return False
    for consejo in consejos:
        await uow.membresias.terminar(conjunto_id, consejo.membresia.id, hoy, ahora)
        await _auditar(
            uow,
            actor_id,
            conjunto_id,
            "RETIRAR_CONSEJO",
            consejo.membresia.id,
            motivo="Dejó de ser propietario en el conjunto",
        )
    conjunto = await uow.conjuntos.por_id(conjunto_id)
    if conjunto is not None:
        await avisos.consejero_retirado(uow, conjunto, usuario)
    await motor.reevaluar_por_retiro(uow, conjunto_id, usuario.id, actor_id)
    return True
