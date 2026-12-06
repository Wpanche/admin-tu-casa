"""Sección ADMINISTRADORES: quién administra el conjunto.

Parámetros:
    administrador.agregar.<email>      nombre completo de la persona a invitar
    administrador.<membresía>.retirar  verdadero
"""

from collections.abc import Mapping, Sequence
from uuid import UUID

from email_validator import EmailNotValidError, validate_email

from app.application.configuracion.secciones import (
    ContextoCambio,
    Parametro,
    booleano,
    invalido,
    texto,
    uuid_de,
)
from app.application.cuentas import deshabilitar_si_sin_membresias
from app.application.usuarios import agregar_administrador
from app.core.errores import Conflicto, NoEncontrado
from app.domain.entidades import Cambio, Conjunto, EventoAuditoria
from app.domain.enums import Rol, SeccionConfiguracion
from app.domain.puertos import ProveedorIdentidad, UnidadDeTrabajo

_PREFIJO = "administrador."
_AGREGAR = "administrador.agregar."


def _email(parametro: str) -> str:
    try:
        return validate_email(
            parametro.removeprefix(_AGREGAR), check_deliverability=False
        ).normalized.lower()
    except EmailNotValidError as error:
        raise invalido(parametro, "correo inválido") from error


class SeccionAdministradores:
    seccion = SeccionConfiguracion.ADMINISTRADORES
    prefijo = _PREFIJO

    def __init__(self, identidad: ProveedorIdentidad) -> None:
        self._identidad = identidad

    async def preparar(
        self, uow: UnidadDeTrabajo, contexto: ContextoCambio, propuestas: Mapping[str, object]
    ) -> list[Cambio]:
        conjunto_id = contexto.conjunto.id
        actuales = {
            m.membresia.id: m for m in await uow.membresias.buscar(conjunto_id, rol=Rol.ADMIN)
        }
        correos_actuales = {m.usuario.email.lower() for m in actuales.values()}
        retirados: set[UUID] = set()
        agregados = 0
        cambios: list[Cambio] = []
        for parametro, valor in propuestas.items():
            if parametro.startswith(_AGREGAR):
                email = _email(parametro)
                nombre = texto(parametro, valor, obligatorio=True)
                if email in correos_actuales:
                    raise Conflicto("MEMBRESIA_EXISTENTE", f"{email} ya administra este conjunto")
                agregados += 1
                cambios.append(
                    Cambio(
                        self.seccion,
                        f"{_AGREGAR}{email}",
                        f"Nuevo administrador: {email}",
                        None,
                        nombre,
                    )
                )
                continue
            identificador, _, accion = parametro.removeprefix(_PREFIJO).partition(".")
            miembro = actuales.get(uuid_de(parametro, identificador))
            if accion != "retirar":
                raise invalido(parametro, "parámetro desconocido")
            if miembro is None:
                raise invalido(parametro, "no es un administrador activo de este conjunto")
            if not booleano(parametro, valor):
                continue
            retirados.add(miembro.membresia.id)
            cambios.append(
                Cambio(
                    self.seccion,
                    parametro,
                    f"Retirar administrador: {miembro.usuario.nombre_completo}",
                    miembro.usuario.email,
                    None,
                )
            )
        if len(actuales) - len(retirados) + agregados < 1:
            raise Conflicto("SIN_ADMINISTRADOR", "El conjunto debe tener al menos un administrador")
        return cambios

    async def aplicar(
        self, uow: UnidadDeTrabajo, contexto: ContextoCambio, cambios: Sequence[Cambio]
    ) -> None:
        conjunto_id = contexto.conjunto.id
        proponente = await uow.usuarios.por_id(contexto.usuario_id)
        if proponente is None:
            raise NoEncontrado("USUARIO_NO_ENCONTRADO", "El usuario no existe")
        for cambio in cambios:
            if cambio.parametro.startswith(_AGREGAR):
                await agregar_administrador(
                    uow,
                    self._identidad,
                    contexto.efectos,
                    proponente,
                    conjunto_id,
                    _email(cambio.parametro),
                    str(cambio.nuevo),
                )
                continue
            membresia_id = UUID(cambio.parametro.removeprefix(_PREFIJO).partition(".")[0])
            membresia = await uow.membresias.por_id(conjunto_id, membresia_id)
            if membresia is None or not membresia.activo:
                continue
            await uow.membresias.cambiar_estado(conjunto_id, membresia_id, False)
            usuario = await uow.usuarios.por_id(membresia.usuario_id)
            if usuario is not None:
                await deshabilitar_si_sin_membresias(
                    uow, self._identidad, contexto.efectos, usuario
                )
            await uow.auditoria.registrar(
                EventoAuditoria(
                    accion="RETIRAR_ADMINISTRADOR",
                    entidad="membresia",
                    entidad_id=str(membresia_id),
                    usuario_id=contexto.usuario_id,
                    conjunto_id=conjunto_id,
                )
            )

    async def validar_estado_final(self, uow: UnidadDeTrabajo, contexto: ContextoCambio) -> None:
        if not await uow.membresias.buscar(contexto.conjunto.id, rol=Rol.ADMIN):
            raise Conflicto("SIN_ADMINISTRADOR", "El conjunto debe tener al menos un administrador")

    async def instantanea(self, uow: UnidadDeTrabajo, conjunto: Conjunto) -> list[Parametro]:
        return [
            Parametro(
                f"{_PREFIJO}{m.membresia.id}",
                "Administrador",
                f"{m.usuario.nombre_completo} <{m.usuario.email}>",
            )
            for m in await uow.membresias.buscar(conjunto.id, rol=Rol.ADMIN)
        ]
