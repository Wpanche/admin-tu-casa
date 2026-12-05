"""Perfil del usuario autenticado."""

from collections.abc import Sequence
from dataclasses import dataclass

from app.core.errores import Conflicto
from app.domain.entidades import MembresiaDetallada, Usuario
from app.domain.puertos import ProveedorIdentidad, UnidadDeTrabajo


@dataclass(frozen=True, slots=True)
class Perfil:
    usuario: Usuario
    membresias: Sequence[MembresiaDetallada]


async def consultar_perfil(uow: UnidadDeTrabajo, usuario: Usuario) -> Perfil:
    return Perfil(usuario=usuario, membresias=await uow.membresias.activas_de_usuario(usuario.id))


def _limpiar(valor: str | None) -> str | None:
    if valor is None:
        return None
    valor = valor.strip()
    return valor or None


async def actualizar_perfil(
    uow: UnidadDeTrabajo,
    usuario: Usuario,
    nombre_completo: str,
    telefono: str | None,
    documento_identidad: str | None,
) -> Usuario:
    return await uow.usuarios.actualizar_perfil(
        usuario.id, nombre_completo.strip(), _limpiar(telefono), _limpiar(documento_identidad)
    )


async def sincronizar_email(
    uow: UnidadDeTrabajo, identidad_proveedor: ProveedorIdentidad, usuario: Usuario
) -> Usuario:
    """Copia el email verificado desde Cognito, que es la fuente de verdad."""
    email = await identidad_proveedor.email_verificado(usuario.cognito_sub)
    if email.lower() == usuario.email.lower():
        return usuario
    otro = await uow.usuarios.por_email(email)
    if otro is not None and otro.id != usuario.id:
        raise Conflicto("EMAIL_EN_USO", "Ese correo ya pertenece a otra cuenta de tuCasa")
    return await uow.usuarios.actualizar_email(usuario.id, email)
