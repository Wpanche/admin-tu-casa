"""Perfil del usuario autenticado."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from uuid import UUID

from app.core.errores import Conflicto
from app.domain.entidades import MembresiaDetallada, Usuario
from app.domain.puertos import ProveedorIdentidad, UnidadDeTrabajo


@dataclass(frozen=True, slots=True)
class Perfil:
    usuario: Usuario
    membresias: Sequence[MembresiaDetallada]
    # Sin membresías vigentes: último día del arriendo que terminó, para explicarle a quien
    # entra por qué ya no tiene acceso (``None`` si no aplica).
    arriendo_terminado_el: date | None = None
    # Conjuntos donde tiene un poder vigente para alguna asamblea (entra aunque no sea
    # propietario; ``asambleas.listar`` usa la misma regla).
    conjuntos_con_poder: frozenset[UUID] = frozenset()


async def consultar_perfil(uow: UnidadDeTrabajo, usuario: Usuario) -> Perfil:
    membresias = await uow.membresias.activas_de_usuario(usuario.id)
    fin = None if membresias else await uow.membresias.fin_de_arriendo_terminado(usuario.id)
    con_poder = (
        await uow.asambleas.conjuntos_con_poder_de(usuario.id) if membresias else frozenset()
    )
    # Solo los conjuntos a los que todavía pertenece: sin membresía no entra a ninguno.
    vigentes = {d.membresia.conjunto_id for d in membresias}
    return Perfil(
        usuario=usuario,
        membresias=membresias,
        arriendo_terminado_el=fin,
        conjuntos_con_poder=frozenset(c for c in con_poder if c in vigentes),
    )


def _limpiar(valor: str | None) -> str | None:
    if valor is None:
        return None
    valor = valor.strip()
    return valor or None


def _digitos(valor: str | None) -> str:
    return "".join(c for c in (valor or "") if c.isdigit())


async def actualizar_perfil(
    uow: UnidadDeTrabajo,
    usuario: Usuario,
    nombre_completo: str,
    telefono: str | None,
    documento_identidad: str | None,
) -> Usuario:
    documento = _limpiar(documento_identidad)
    actual = _digitos(usuario.documento_identidad)
    # El sorteo de auditores descarta a los proveedores por este documento: quien está inscrito
    # o tiene un turno no lo cambia (sí lo registra si no lo tenía).
    if (
        actual
        and _digitos(documento) != actual
        and await uow.auditores.compromiso_vigente(usuario.id)
    ):
        raise Conflicto(
            "DOCUMENTO_BLOQUEADO_AUDITORIA",
            "No puedes cambiar tu documento mientras estés inscrito como auditor o tengas un "
            "turno de auditoría; retírate de la lista o espera a que termine el turno",
        )
    return await uow.usuarios.actualizar_perfil(
        usuario.id, nombre_completo.strip(), _limpiar(telefono), documento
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
