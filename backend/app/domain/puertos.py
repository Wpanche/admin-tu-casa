"""Puertos del dominio.

Los casos de uso dependen de estas abstracciones; las implementaciones
(PostgreSQL, Cognito) viven en ``app.infrastructure`` y se inyectan desde
``app.api.deps``.
"""

from collections.abc import Sequence
from datetime import datetime
from typing import Protocol
from uuid import UUID

from app.domain.entidades import (
    Conjunto,
    EventoAuditoria,
    Identidad,
    Membresia,
    MembresiaDetallada,
    MiembroConjunto,
    NuevaMembresia,
    NuevaPoliticaDatos,
    NuevoConjunto,
    NuevoUsuario,
    PoliticaDatos,
    Unidad,
    Usuario,
)
from app.domain.enums import Rol


class VerificadorTokens(Protocol):
    def verificar(self, token: str) -> Identidad: ...


class ProveedorIdentidad(Protocol):
    """Operaciones administrativas sobre las cuentas (Cognito)."""

    async def invitar(self, email: str, nombre_completo: str) -> str:
        """Crea la cuenta, envía la invitación y devuelve el ``sub``."""
        ...

    async def eliminar(self, sub: str) -> None:
        """Elimina una cuenta recién creada (compensación si falla el registro local)."""
        ...

    async def reenviar_invitacion(self, sub: str) -> None: ...

    async def agregar_a_grupo(self, sub: str, grupo: str) -> None: ...

    async def restablecer_contrasena(self, sub: str) -> None: ...

    async def restablecer_mfa(self, sub: str) -> None: ...

    async def deshabilitar(self, sub: str) -> None: ...

    async def habilitar(self, sub: str) -> None: ...

    async def cerrar_sesiones(self, sub: str) -> None: ...

    async def mfa_activo(self, sub: str) -> bool: ...

    async def email_verificado(self, sub: str) -> str:
        """Devuelve el email actual y verificado de la cuenta."""
        ...


class RepositorioUsuarios(Protocol):
    async def por_sub(self, sub: str) -> Usuario | None: ...

    async def por_id(self, usuario_id: UUID) -> Usuario | None: ...

    async def por_email(self, email: str) -> Usuario | None: ...

    async def crear(self, nuevo: NuevoUsuario) -> Usuario: ...

    async def actualizar_perfil(
        self,
        usuario_id: UUID,
        nombre_completo: str,
        telefono: str | None,
        documento_identidad: str | None,
    ) -> Usuario: ...

    async def actualizar_email(self, usuario_id: UUID, email: str) -> Usuario: ...

    async def tiene_membresia_de_control(self, usuario_id: UUID) -> bool: ...


class RepositorioPoliticas(Protocol):
    async def vigente(self, ahora: datetime) -> PoliticaDatos | None: ...

    async def por_id(self, politica_id: UUID) -> PoliticaDatos | None: ...

    async def listar(self) -> Sequence[PoliticaDatos]: ...

    async def publicar(self, nueva: NuevaPoliticaDatos) -> PoliticaDatos: ...

    async def acepto(self, usuario_id: UUID, politica_id: UUID) -> bool: ...

    async def registrar_aceptacion(
        self, usuario_id: UUID, politica_id: UUID, ip: str | None, user_agent: str | None
    ) -> None: ...


class RepositorioConjuntos(Protocol):
    async def crear(self, nuevo: NuevoConjunto) -> Conjunto: ...

    async def por_id(self, conjunto_id: UUID) -> Conjunto | None: ...

    async def por_nit(self, nit: str) -> Conjunto | None: ...

    async def listar(self) -> Sequence[Conjunto]: ...


class RepositorioUnidades(Protocol):
    async def listar(
        self, conjunto_id: UUID, solo_ids: frozenset[UUID] | None = None
    ) -> Sequence[Unidad]: ...

    async def por_id(self, conjunto_id: UUID, unidad_id: UUID) -> Unidad | None: ...


class RepositorioMembresias(Protocol):
    async def crear(self, nueva: NuevaMembresia) -> Membresia: ...

    async def activas_de_usuario(self, usuario_id: UUID) -> Sequence[MembresiaDetallada]: ...

    async def activas_en_conjunto(
        self, usuario_id: UUID, conjunto_id: UUID
    ) -> Sequence[Membresia]: ...

    async def por_id(self, conjunto_id: UUID, membresia_id: UUID) -> Membresia | None: ...

    async def miembros(self, conjunto_id: UUID) -> Sequence[MiembroConjunto]: ...

    async def cambiar_estado(
        self, conjunto_id: UUID, membresia_id: UUID, activo: bool
    ) -> Membresia: ...

    async def existe_activa(self, usuario_id: UUID, conjunto_id: UUID, rol: Rol) -> bool: ...

    async def contar_activas_de_usuario(self, usuario_id: UUID) -> int: ...


class RepositorioAuditoria(Protocol):
    async def registrar(self, evento: EventoAuditoria) -> None: ...


class UnidadDeTrabajo(Protocol):
    """Agrupa los repositorios que comparten una transacción."""

    @property
    def usuarios(self) -> RepositorioUsuarios: ...

    @property
    def politicas(self) -> RepositorioPoliticas: ...

    @property
    def conjuntos(self) -> RepositorioConjuntos: ...

    @property
    def unidades(self) -> RepositorioUnidades: ...

    @property
    def membresias(self) -> RepositorioMembresias: ...

    @property
    def auditoria(self) -> RepositorioAuditoria: ...


class Reloj(Protocol):
    def ahora(self) -> datetime: ...
