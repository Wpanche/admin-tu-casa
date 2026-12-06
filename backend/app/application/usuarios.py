"""Cuentas de usuario y membresías."""

from collections.abc import Sequence
from datetime import date, datetime
from functools import partial
from uuid import UUID

from app.application.avisos import Avisos
from app.application.configuracion.motor import MotorConfiguracion
from app.application.cuentas import deshabilitar_si_sin_membresias, registrar_cuenta
from app.application.efectos import EfectosDiferidos, efectos_diferidos
from app.application.terminacion import dar_de_baja_residente
from app.core.errores import AccesoDenegado, Conflicto, NoEncontrado
from app.domain.entidades import (
    ContextoConjunto,
    EventoAuditoria,
    Membresia,
    MiembroConjunto,
    NuevaMembresia,
    Usuario,
)
from app.domain.enums import GRUPO_SUPER_ADMIN, ROLES_OPERATIVOS, Rol, TipoResidente
from app.domain.mensajeria import normalizar_correo
from app.domain.puertos import ProveedorIdentidad, UnidadDeTrabajo


async def crear_super_admin(
    uow: UnidadDeTrabajo, identidad: ProveedorIdentidad, email: str, nombre_completo: str
) -> Usuario:
    """Comando de operación: registra una persona real como SUPER_ADMIN."""
    async with efectos_diferidos() as efectos:
        usuario = await registrar_cuenta(uow, identidad, efectos, email, nombre_completo.strip())
        await uow.auditoria.registrar(
            EventoAuditoria(
                accion="CREAR_SUPER_ADMIN",
                entidad="usuario",
                entidad_id=str(usuario.id),
                usuario_id=None,
                datos={"email": usuario.email},
            )
        )
        efectos.al_confirmar(
            partial(identidad.agregar_a_grupo, usuario.cognito_sub, GRUPO_SUPER_ADMIN)
        )
    return usuario


async def invitar_administrador(
    uow: UnidadDeTrabajo,
    identidad: ProveedorIdentidad,
    invitador: Usuario,
    conjunto_id: UUID,
    email: str,
    nombre_completo: str,
) -> Membresia:
    async with efectos_diferidos() as efectos:
        return await agregar_administrador(
            uow, identidad, efectos, invitador, conjunto_id, email, nombre_completo
        )


async def agregar_administrador(
    uow: UnidadDeTrabajo,
    identidad: ProveedorIdentidad,
    efectos: EfectosDiferidos,
    invitador: Usuario,
    conjunto_id: UUID,
    email: str,
    nombre_completo: str,
) -> Membresia:
    """Registra la membresía de administrador; los efectos en la cuenta van en ``efectos``."""
    if await uow.conjuntos.por_id(conjunto_id) is None:
        raise NoEncontrado("CONJUNTO_NO_ENCONTRADO", "El conjunto no existe")
    existente = await uow.usuarios.por_email(email)
    if existente is not None and await uow.membresias.existe_activa(
        existente.id, conjunto_id, Rol.ADMIN
    ):
        raise Conflicto("MEMBRESIA_EXISTENTE", "La persona ya administra este conjunto")
    usuario = await registrar_cuenta(uow, identidad, efectos, email, nombre_completo.strip())
    membresia = await uow.membresias.crear(
        NuevaMembresia(
            usuario_id=usuario.id,
            conjunto_id=conjunto_id,
            rol=Rol.ADMIN,
            invitado_por_id=invitador.id,
        )
    )
    await uow.auditoria.registrar(
        EventoAuditoria(
            accion="INVITAR_ADMINISTRADOR",
            entidad="membresia",
            entidad_id=str(membresia.id),
            usuario_id=invitador.id,
            conjunto_id=conjunto_id,
            datos={"email": usuario.email},
        )
    )
    return membresia


async def listar_miembros(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto
) -> Sequence[MiembroConjunto]:
    return await uow.membresias.miembros(contexto.conjunto_id)


async def _membresia_operativa(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, membresia_id: UUID
) -> tuple[Membresia, Usuario]:
    """Membresía de guarda o residente del conjunto, sobre la que el ADMIN puede actuar."""
    membresia = await uow.membresias.por_id(contexto.conjunto_id, membresia_id)
    if membresia is None:
        raise NoEncontrado("MEMBRESIA_NO_ENCONTRADA", "La membresía no existe en este conjunto")
    if membresia.rol not in ROLES_OPERATIVOS:
        raise AccesoDenegado(
            "ROL_NO_GESTIONABLE",
            "Los administradores, consejeros, auditores y revisores no se gestionan desde aquí",
        )
    usuario = await uow.usuarios.por_id(membresia.usuario_id)
    if usuario is None:
        raise NoEncontrado("USUARIO_NO_ENCONTRADO", "El usuario no existe")
    return membresia, usuario


async def _exigir_cuenta_operativa(uow: UnidadDeTrabajo, usuario: Usuario) -> None:
    """Las acciones sobre la cuenta (contraseña, MFA) afectan todos sus conjuntos."""
    if await uow.usuarios.tiene_membresia_de_control(usuario.id):
        raise AccesoDenegado(
            "CUENTA_DE_CONTROL",
            "La cuenta tiene un rol de control en algún conjunto; solo tuCasa puede gestionarla",
        )


async def _auditar(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, accion: str, membresia: Membresia
) -> None:
    await uow.auditoria.registrar(
        EventoAuditoria(
            accion=accion,
            entidad="membresia",
            entidad_id=str(membresia.id),
            usuario_id=contexto.usuario.id,
            conjunto_id=contexto.conjunto_id,
            datos={"usuarioId": str(membresia.usuario_id), "rol": str(membresia.rol)},
        )
    )


async def reenviar_invitacion(
    uow: UnidadDeTrabajo,
    identidad: ProveedorIdentidad,
    contexto: ContextoConjunto,
    membresia_id: UUID,
) -> None:
    membresia, usuario = await _membresia_operativa(uow, contexto, membresia_id)
    await _exigir_cuenta_operativa(uow, usuario)
    await _auditar(uow, contexto, "REENVIAR_INVITACION", membresia)
    await identidad.reenviar_invitacion(usuario.cognito_sub)


async def restablecer_contrasena(
    uow: UnidadDeTrabajo,
    identidad: ProveedorIdentidad,
    contexto: ContextoConjunto,
    membresia_id: UUID,
) -> None:
    membresia, usuario = await _membresia_operativa(uow, contexto, membresia_id)
    await _exigir_cuenta_operativa(uow, usuario)
    await _auditar(uow, contexto, "RESTABLECER_CONTRASENA", membresia)
    await identidad.restablecer_contrasena(usuario.cognito_sub)


async def restablecer_mfa(
    uow: UnidadDeTrabajo,
    identidad: ProveedorIdentidad,
    contexto: ContextoConjunto,
    membresia_id: UUID,
) -> str:
    """Devuelve el identificador de la cuenta en Cognito, para olvidar su MFA en caché."""
    membresia, usuario = await _membresia_operativa(uow, contexto, membresia_id)
    await _exigir_cuenta_operativa(uow, usuario)
    await _auditar(uow, contexto, "RESTABLECER_MFA", membresia)
    await identidad.restablecer_mfa(usuario.cognito_sub)
    return usuario.cognito_sub


async def _auditar_baja(
    uow: UnidadDeTrabajo,
    contexto: ContextoConjunto,
    afectados: Sequence[MiembroConjunto],
) -> None:
    for miembro in afectados:
        await _auditar(uow, contexto, "DESACTIVAR_MEMBRESIA", miembro.membresia)


async def desactivar_membresia(
    uow: UnidadDeTrabajo,
    identidad: ProveedorIdentidad,
    motor: MotorConfiguracion,
    avisos: Avisos,
    contexto: ContextoConjunto,
    membresia_id: UUID,
    hoy: date,
    ahora: datetime,
) -> Membresia:
    membresia, usuario = await _membresia_operativa(uow, contexto, membresia_id)
    if not membresia.activo:
        return membresia
    async with efectos_diferidos() as efectos:
        if membresia.rol == Rol.RESIDENT:
            # Igual que terminar al ocupante (hogar, visitas, trasteos, vehículos y consejo),
            # pero sin cerrar el periodo: la administración puede reactivarla.
            miembro = await uow.membresias.miembro(contexto.conjunto_id, membresia.id)
            if miembro is None:
                raise NoEncontrado("MEMBRESIA_NO_ENCONTRADA", "La membresía no existe")
            afectados = await dar_de_baja_residente(
                uow,
                identidad,
                efectos,
                motor,
                avisos,
                contexto.usuario.id,
                miembro,
                hoy,
                ahora,
                terminar=False,
            )
            await _auditar_baja(uow, contexto, afectados)
        else:
            actualizada = await uow.membresias.cambiar_estado(
                contexto.conjunto_id, membresia.id, False
            )
            await _auditar(uow, contexto, "DESACTIVAR_MEMBRESIA", actualizada)
            # La cuenta se deshabilita al final: si falla, la transacción se revierte.
            await deshabilitar_si_sin_membresias(uow, identidad, efectos, usuario)
    actual = await uow.membresias.por_id(contexto.conjunto_id, membresia.id)
    if actual is None:
        raise NoEncontrado("MEMBRESIA_NO_ENCONTRADA", "La membresía no existe")
    return actual


async def _exigir_residencia_reactivable(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, membresia: Membresia
) -> None:
    """La unidad debe seguir activa y, si es un familiar, su titular también."""
    if membresia.unidad_id is not None:
        unidad = await uow.unidades.por_id(contexto.conjunto_id, membresia.unidad_id)
        if unidad is None or not unidad.activa:
            raise Conflicto("UNIDAD_INACTIVA", "La unidad está dada de baja")
    if membresia.tipo_residente == TipoResidente.FAMILIAR:
        titular = (
            await uow.membresias.por_id(contexto.conjunto_id, membresia.hogar_de_id)
            if membresia.hogar_de_id is not None
            else None
        )
        if titular is None or not titular.activo:
            raise Conflicto(
                "TITULAR_INACTIVO", "El titular del hogar no está activo; reactívalo primero"
            )


async def reactivar_membresia(
    uow: UnidadDeTrabajo,
    identidad: ProveedorIdentidad,
    contexto: ContextoConjunto,
    membresia_id: UUID,
    hoy: date,
) -> Membresia:
    membresia, usuario = await _membresia_operativa(uow, contexto, membresia_id)
    if membresia.activo:
        return membresia
    if membresia.fecha_fin is not None and membresia.fecha_fin < hoy:
        raise Conflicto("MEMBRESIA_VENCIDA", "El periodo de esta membresía ya terminó")
    if membresia.rol == Rol.RESIDENT:
        await _exigir_residencia_reactivable(uow, contexto, membresia)
    async with efectos_diferidos() as efectos:
        actualizada = await uow.membresias.cambiar_estado(contexto.conjunto_id, membresia.id, True)
        await _auditar(uow, contexto, "REACTIVAR_MEMBRESIA", actualizada)
        if not usuario.activo:
            await uow.usuarios.cambiar_activo(usuario.id, True)
        efectos.al_confirmar(partial(identidad.habilitar, usuario.cognito_sub))
    return actualizada


# -- lista de supresión de correos ---------------------------------------------------------------


async def correos_suprimidos(
    uow: UnidadDeTrabajo, miembros: Sequence[MiembroConjunto]
) -> frozenset[str]:
    """Correos (normalizados) de los miembros que están en la lista de supresión: no reciben
    correos por un rebote permanente o una queja."""
    return await uow.correos.suprimidos([m.usuario.email for m in miembros])


async def quitar_supresion_de_miembro(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, membresia_id: UUID
) -> None:
    """El ADMIN saca de la lista de supresión el correo de un miembro del conjunto (por
    ejemplo, después de que la persona corrigió su buzón). Queda en la auditoría."""
    membresia = await uow.membresias.por_id(contexto.conjunto_id, membresia_id)
    if membresia is None:
        raise NoEncontrado("MEMBRESIA_NO_ENCONTRADA", "La membresía no existe en este conjunto")
    usuario = await uow.usuarios.por_id(membresia.usuario_id)
    if usuario is None:
        raise NoEncontrado("USUARIO_NO_ENCONTRADO", "El usuario no existe")
    await _quitar_supresion(uow, usuario.email, contexto.usuario.id, contexto.conjunto_id)


async def quitar_supresion(uow: UnidadDeTrabajo, super_admin: Usuario, email: str) -> None:
    """El SUPER_ADMIN saca una dirección de la lista de supresión. Queda en la auditoría."""
    await _quitar_supresion(uow, email, super_admin.id, None)


async def _quitar_supresion(
    uow: UnidadDeTrabajo, email: str, usuario_id: UUID, conjunto_id: UUID | None
) -> None:
    if not await uow.correos.quitar_supresion(email):
        raise NoEncontrado("CORREO_NO_SUPRIMIDO", "El correo no está en la lista de supresión")
    await uow.auditoria.registrar(
        EventoAuditoria(
            accion="QUITAR_SUPRESION_CORREO",
            entidad="correo",
            entidad_id=None,
            usuario_id=usuario_id,
            conjunto_id=conjunto_id,
            datos={"email": normalizar_correo(email)},
        )
    )
