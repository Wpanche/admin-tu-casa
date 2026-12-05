"""Cuentas de usuario y membresías."""

from collections.abc import Sequence
from datetime import date
from uuid import UUID

from app.core.errores import AccesoDenegado, Conflicto, NoEncontrado
from app.domain.entidades import (
    ContextoConjunto,
    EventoAuditoria,
    Membresia,
    MiembroConjunto,
    NuevaMembresia,
    NuevoUsuario,
    Usuario,
)
from app.domain.enums import GRUPO_SUPER_ADMIN, ROLES_OPERATIVOS, Rol
from app.domain.puertos import ProveedorIdentidad, UnidadDeTrabajo


async def registrar_cuenta(
    uow: UnidadDeTrabajo, identidad: ProveedorIdentidad, email: str, nombre_completo: str
) -> tuple[Usuario, bool]:
    """Devuelve el usuario (existente o nuevo) y si se creó una cuenta nueva."""
    existente = await uow.usuarios.por_email(email)
    if existente is not None:
        return existente, False
    sub = await identidad.invitar(email, nombre_completo)
    try:
        usuario = await uow.usuarios.crear(
            NuevoUsuario(cognito_sub=sub, email=email, nombre_completo=nombre_completo)
        )
    except Exception:
        await identidad.eliminar(sub)
        raise
    return usuario, True


async def deshabilitar_si_sin_membresias(
    uow: UnidadDeTrabajo, identidad: ProveedorIdentidad, usuario: Usuario
) -> None:
    """Sin otras membresías activas, la cuenta se deshabilita y se cierran sus sesiones."""
    if await uow.membresias.contar_activas_de_usuario(usuario.id) == 0:
        await identidad.deshabilitar(usuario.cognito_sub)
        await identidad.cerrar_sesiones(usuario.cognito_sub)


async def crear_super_admin(
    uow: UnidadDeTrabajo, identidad: ProveedorIdentidad, email: str, nombre_completo: str
) -> Usuario:
    """Comando de operación: registra una persona real como SUPER_ADMIN."""
    usuario, _ = await registrar_cuenta(uow, identidad, email, nombre_completo.strip())
    await identidad.agregar_a_grupo(usuario.cognito_sub, GRUPO_SUPER_ADMIN)
    await uow.auditoria.registrar(
        EventoAuditoria(
            accion="CREAR_SUPER_ADMIN",
            entidad="usuario",
            entidad_id=str(usuario.id),
            usuario_id=None,
            datos={"email": usuario.email},
        )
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
    if await uow.conjuntos.por_id(conjunto_id) is None:
        raise NoEncontrado("CONJUNTO_NO_ENCONTRADO", "El conjunto no existe")
    usuario, _ = await registrar_cuenta(uow, identidad, email, nombre_completo.strip())
    if not usuario.activo:
        raise Conflicto("USUARIO_INACTIVO", "La cuenta está desactivada")
    if await uow.membresias.existe_activa(usuario.id, conjunto_id, Rol.ADMIN):
        raise Conflicto("MEMBRESIA_EXISTENTE", "La persona ya administra este conjunto")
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


async def desactivar_membresia(
    uow: UnidadDeTrabajo,
    identidad: ProveedorIdentidad,
    contexto: ContextoConjunto,
    membresia_id: UUID,
) -> Membresia:
    membresia, usuario = await _membresia_operativa(uow, contexto, membresia_id)
    if not membresia.activo:
        return membresia
    actualizada = await uow.membresias.cambiar_estado(contexto.conjunto_id, membresia.id, False)
    await _auditar(uow, contexto, "DESACTIVAR_MEMBRESIA", actualizada)
    # Cognito va al final: si falla, la transacción se revierte y la base queda como estaba.
    await deshabilitar_si_sin_membresias(uow, identidad, usuario)
    return actualizada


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
    actualizada = await uow.membresias.cambiar_estado(contexto.conjunto_id, membresia.id, True)
    await _auditar(uow, contexto, "REACTIVAR_MEMBRESIA", actualizada)
    await identidad.habilitar(usuario.cognito_sub)
    return actualizada
