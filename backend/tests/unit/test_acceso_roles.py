"""Acceso por roles: suscripción suspendida y caché del estado de MFA."""

from datetime import date
from types import SimpleNamespace
from uuid import uuid4

import pytest

from app.api.deps import VerificadorMfa, _con_suscripcion
from app.core.errores import AccesoDenegado
from app.domain.entidades import ContextoConjunto, Usuario
from app.domain.enums import EstadoSuscripcion, Rol


class _Suscripciones:
    def __init__(self, estado: EstadoSuscripcion | None) -> None:
        self._estado = estado

    async def estado_de(self, _conjunto_id: object) -> EstadoSuscripcion | None:
        return self._estado


def _uow(estado: EstadoSuscripcion | None) -> object:
    return SimpleNamespace(suscripciones=_Suscripciones(estado))


def _contexto(*roles: Rol) -> ContextoConjunto:
    usuario = Usuario(
        id=uuid4(),
        cognito_sub="sub",
        email="persona@pruebas.example.com",
        nombre_completo="Persona de prueba",
        telefono=None,
        documento_identidad=None,
        activo=True,
    )
    return ContextoConjunto(
        usuario=usuario, conjunto_id=uuid4(), roles=frozenset(roles), unidad_ids=frozenset()
    )


async def test_suspendida_un_admin_con_otro_rol_escribe_sin_el_rol_de_admin() -> None:
    contexto = _contexto(Rol.ADMIN, Rol.GUARD)
    efectivo = await _con_suscripcion(
        _uow(EstadoSuscripcion.SUSPENDIDA),
        contexto,
        contexto.roles,
        escritura=True,
        hoy=date.today(),  # type: ignore[arg-type]
    )
    assert efectivo.roles == frozenset({Rol.GUARD})
    assert not efectivo.tiene_rol(Rol.ADMIN)


async def test_suspendida_solo_admin_no_escribe_pero_lee() -> None:
    contexto = _contexto(Rol.ADMIN)
    uow = _uow(EstadoSuscripcion.SUSPENDIDA)
    with pytest.raises(AccesoDenegado) as error:
        await _con_suscripcion(uow, contexto, contexto.roles, True, date.today())  # type: ignore[arg-type]
    assert error.value.codigo == "SUSCRIPCION_SUSPENDIDA"
    lectura = await _con_suscripcion(uow, contexto, contexto.roles, False, date.today())  # type: ignore[arg-type]
    assert lectura.roles == frozenset({Rol.ADMIN})


async def test_activa_conserva_todos_los_roles() -> None:
    contexto = _contexto(Rol.ADMIN, Rol.GUARD)
    efectivo = await _con_suscripcion(
        _uow(EstadoSuscripcion.ACTIVA),
        contexto,
        contexto.roles,
        escritura=True,
        hoy=date.today(),  # type: ignore[arg-type]
    )
    assert efectivo is contexto


class _Proveedor:
    def __init__(self) -> None:
        self.mfa = False
        self.consultas = 0

    async def mfa_activo(self, _sub: str) -> bool:
        self.consultas += 1
        return self.mfa


async def test_mfa_recien_activado_no_espera_la_cache() -> None:
    proveedor = _Proveedor()
    verificador = VerificadorMfa(proveedor, 60)  # type: ignore[arg-type]
    assert await verificador.activo("sub") is False
    proveedor.mfa = True
    assert await verificador.activo("sub") is True
    # La respuesta positiva sí queda en caché.
    assert await verificador.activo("sub") is True
    assert proveedor.consultas == 2


async def test_mfa_restablecido_se_olvida() -> None:
    proveedor = _Proveedor()
    proveedor.mfa = True
    verificador = VerificadorMfa(proveedor, 60)  # type: ignore[arg-type]
    assert await verificador.activo("sub") is True
    proveedor.mfa = False
    verificador.olvidar("sub")
    assert await verificador.activo("sub") is False
