"""Un residente solo ve su unidad y su conjunto."""

import httpx
import psycopg
import pytest

from app.domain.enums import Rol, TipoResidente
from tests.conftest import Escenario


async def test_residente_no_accede_a_otra_unidad_ni_a_otro_conjunto(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    super_admin = escenario.persona(super_admin=True, mfa=True)
    politica = escenario.politica(super_admin)
    conjunto_a = escenario.conjunto(super_admin)
    conjunto_b = escenario.conjunto(super_admin)
    propia = escenario.unidad(conjunto_a, "101")
    vecina = escenario.unidad(conjunto_a, "102")
    ajena = escenario.unidad(conjunto_b, "101")

    residente = escenario.persona()
    escenario.acepta(residente, politica)
    escenario.membresia(residente, conjunto_a, Rol.RESIDENT, propia, TipoResidente.PROPIETARIO)

    lista = await cliente.get("/api/v1/unidades", headers=residente.encabezados(conjunto_a))
    assert [u["id"] for u in lista.json()] == [str(propia)]

    ok = await cliente.get(f"/api/v1/unidades/{propia}", headers=residente.encabezados(conjunto_a))
    assert ok.status_code == 200

    otra = await cliente.get(
        f"/api/v1/unidades/{vecina}", headers=residente.encabezados(conjunto_a)
    )
    assert otra.status_code == 404

    cruzada = await cliente.get(
        f"/api/v1/unidades/{ajena}", headers=residente.encabezados(conjunto_a)
    )
    assert cruzada.status_code == 404

    otro_conjunto = await cliente.get("/api/v1/unidades", headers=residente.encabezados(conjunto_b))
    assert otro_conjunto.status_code == 404
    assert otro_conjunto.json()["codigo"] == "CONJUNTO_NO_ENCONTRADO"


async def test_residente_no_gestiona_usuarios(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    super_admin = escenario.persona(super_admin=True, mfa=True)
    politica = escenario.politica(super_admin)
    conjunto = escenario.conjunto(super_admin)
    unidad = escenario.unidad(conjunto, "201")
    residente = escenario.persona()
    escenario.acepta(residente, politica)
    escenario.membresia(residente, conjunto, Rol.RESIDENT, unidad, TipoResidente.PROPIETARIO)
    respuesta = await cliente.get("/api/v1/usuarios", headers=residente.encabezados(conjunto))
    assert respuesta.status_code == 403
    assert respuesta.json()["codigo"] == "ROL_INSUFICIENTE"


async def test_la_base_impide_ligar_una_unidad_de_otro_conjunto(
    escenario: Escenario,
) -> None:
    super_admin = escenario.persona(super_admin=True, mfa=True)
    conjunto_a = escenario.conjunto(super_admin)
    conjunto_b = escenario.conjunto(super_admin)
    unidad_b = escenario.unidad(conjunto_b, "301")
    residente = escenario.persona()
    with pytest.raises(psycopg.errors.ForeignKeyViolation):
        escenario.membresia(
            residente, conjunto_a, Rol.RESIDENT, unidad_b, TipoResidente.PROPIETARIO
        )
