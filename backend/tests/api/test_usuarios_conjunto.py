from uuid import UUID

import httpx

from app.domain.enums import Rol, TipoResidente
from tests.conftest import Escenario, Persona
from tests.dobles import ProveedorIdentidadEnMemoria


def _conjunto_con_admin(escenario: Escenario, *, mfa: bool = True) -> tuple[Persona, UUID, UUID]:
    super_admin = escenario.persona(super_admin=True, mfa=True)
    politica = escenario.politica(super_admin)
    conjunto = escenario.conjunto(super_admin)
    admin = escenario.persona(mfa=mfa)
    escenario.acepta(admin, politica)
    escenario.membresia(admin, conjunto, Rol.ADMIN)
    return admin, conjunto, politica


async def test_admin_sin_mfa_no_gestiona_usuarios(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    admin, conjunto, _ = _conjunto_con_admin(escenario, mfa=False)
    respuesta = await cliente.get("/api/v1/usuarios", headers=admin.encabezados(conjunto))
    assert respuesta.status_code == 403
    assert respuesta.json()["codigo"] == "MFA_REQUERIDO"


async def test_desactivar_residente_deshabilita_su_cuenta_y_cierra_sesiones(
    cliente: httpx.AsyncClient, escenario: Escenario, identidad: ProveedorIdentidadEnMemoria
) -> None:
    admin, conjunto, politica = _conjunto_con_admin(escenario)
    unidad = escenario.unidad(conjunto, "401")
    residente = escenario.persona()
    escenario.acepta(residente, politica)
    membresia = escenario.membresia(
        residente, conjunto, Rol.RESIDENT, unidad, TipoResidente.PROPIETARIO
    )

    lista = await cliente.get("/api/v1/usuarios", headers=admin.encabezados(conjunto))
    assert {m["membresiaId"] for m in lista.json()} >= {str(membresia)}

    respuesta = await cliente.post(
        f"/api/v1/usuarios/{membresia}/desactivar", headers=admin.encabezados(conjunto)
    )
    assert respuesta.status_code == 204
    assert identidad.cuentas[residente.sub].habilitada is False
    assert ("cerrar_sesiones", residente.sub) in identidad.llamadas

    sin_acceso = await cliente.get("/api/v1/unidades", headers=residente.encabezados(conjunto))
    assert sin_acceso.status_code == 404

    reactivada = await cliente.post(
        f"/api/v1/usuarios/{membresia}/reactivar", headers=admin.encabezados(conjunto)
    )
    assert reactivada.status_code == 204
    assert identidad.cuentas[residente.sub].habilitada is True


async def test_admin_no_gestiona_otros_administradores(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    admin, conjunto, _ = _conjunto_con_admin(escenario)
    otro_admin = escenario.persona(mfa=True)
    membresia = escenario.membresia(otro_admin, conjunto, Rol.ADMIN)
    respuesta = await cliente.post(
        f"/api/v1/usuarios/{membresia}/desactivar", headers=admin.encabezados(conjunto)
    )
    assert respuesta.status_code == 403
    assert respuesta.json()["codigo"] == "ROL_NO_GESTIONABLE"


async def test_no_restablece_mfa_de_una_cuenta_con_rol_de_control(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    admin, conjunto, _ = _conjunto_con_admin(escenario)
    guarda = escenario.persona(mfa=True)
    membresia = escenario.membresia(guarda, conjunto, Rol.GUARD)
    escenario.membresia(guarda, escenario.conjunto(admin), Rol.ADMIN)
    respuesta = await cliente.post(
        f"/api/v1/usuarios/{membresia}/restablecer-mfa", headers=admin.encabezados(conjunto)
    )
    assert respuesta.status_code == 403
    assert respuesta.json()["codigo"] == "CUENTA_DE_CONTROL"
