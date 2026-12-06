"""Cuentas en el proveedor de identidad y su estado en la base.

``usuarios.activo`` sigue al estado de la cuenta: se apaga cuando la persona se queda sin
membresías (y su cuenta se deshabilita) y se enciende cuando vuelve a ser invitada. Así la
persona pierde el acceso de inmediato, sin esperar a que venza su token.
"""

from functools import partial

from app.application.efectos import EfectosDiferidos
from app.core.errores import Conflicto
from app.domain.entidades import NuevoUsuario, Usuario
from app.domain.puertos import ProveedorIdentidad, UnidadDeTrabajo

CUENTA_EXISTENTE = "CUENTA_EXISTENTE"


async def _rehabilitar(
    uow: UnidadDeTrabajo,
    identidad: ProveedorIdentidad,
    efectos: EfectosDiferidos,
    usuario: Usuario,
) -> Usuario:
    """La cuenta ya existe: si estaba deshabilitada, se habilita al final del caso de uso."""
    estado = await identidad.estado_cuenta(usuario.cognito_sub)
    if not estado.habilitada:
        efectos.al_confirmar(partial(identidad.habilitar, usuario.cognito_sub))
    if not usuario.activo:
        usuario = await uow.usuarios.cambiar_activo(usuario.id, True)
    return usuario


async def registrar_cuenta(
    uow: UnidadDeTrabajo,
    identidad: ProveedorIdentidad,
    efectos: EfectosDiferidos,
    email: str,
    nombre_completo: str,
) -> Usuario:
    """Devuelve el usuario con ese correo, creando su cuenta si no existe.

    Debe llamarse después de validar todo lo demás del caso de uso: la cuenta nueva se crea de
    inmediato en el proveedor de identidad y solo se elimina si el caso de uso falla.
    """
    existente = await uow.usuarios.por_email(email)
    if existente is not None:
        return await _rehabilitar(uow, identidad, efectos, existente)
    try:
        sub = await identidad.invitar(email, nombre_completo)
    except Conflicto as error:
        if error.codigo != CUENTA_EXISTENTE:
            raise
        # La cuenta existe en el proveedor pero no en la base (un registro anterior que no
        # terminó): se recupera en lugar de dejarla huérfana.
        sub = await identidad.sub_por_email(email)
        por_sub = await uow.usuarios.por_sub(sub)
        if por_sub is not None:
            return await _rehabilitar(uow, identidad, efectos, por_sub)
        usuario = await uow.usuarios.crear(
            NuevoUsuario(cognito_sub=sub, email=email, nombre_completo=nombre_completo)
        )
        return await _rehabilitar(uow, identidad, efectos, usuario)
    efectos.al_revertir(partial(identidad.eliminar, sub))
    return await uow.usuarios.crear(
        NuevoUsuario(cognito_sub=sub, email=email, nombre_completo=nombre_completo)
    )


async def deshabilitar_si_sin_membresias(
    uow: UnidadDeTrabajo,
    identidad: ProveedorIdentidad,
    efectos: EfectosDiferidos,
    usuario: Usuario,
) -> None:
    """Sin otras membresías activas, la cuenta se deshabilita y se cierran sus sesiones.

    La base se marca de inmediato; el proveedor de identidad, al final del caso de uso.
    """
    if await uow.membresias.contar_activas_de_usuario(usuario.id) > 0:
        return
    await uow.usuarios.cambiar_activo(usuario.id, False)
    # Sus dispositivos dejan de recibir avisos: si la cuenta se habilita de nuevo, la app vuelve
    # a suscribirse al entrar.
    await uow.suscripciones_push.eliminar_de_usuario(usuario.id)
    efectos.al_confirmar(partial(identidad.deshabilitar, usuario.cognito_sub))
    efectos.al_confirmar(partial(identidad.cerrar_sesiones, usuario.cognito_sub))
