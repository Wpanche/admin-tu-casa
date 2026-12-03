import httpx
import psycopg

from tests.conftest import Escenario
from tests.dobles import EmisorTokens


async def test_sin_token_responde_401(cliente: httpx.AsyncClient) -> None:
    respuesta = await cliente.get("/api/v1/me")
    assert respuesta.status_code == 401
    assert respuesta.json()["codigo"] == "TOKEN_REQUERIDO"


async def test_token_invalido_responde_401(cliente: httpx.AsyncClient) -> None:
    respuesta = await cliente.get("/api/v1/me", headers={"Authorization": "Bearer basura"})
    assert respuesta.status_code == 401


async def test_cuenta_no_registrada_responde_403(
    cliente: httpx.AsyncClient, emisor: EmisorTokens
) -> None:
    token = emisor.access_token("sub-sin-registro")
    respuesta = await cliente.get("/api/v1/me", headers={"Authorization": f"Bearer {token}"})
    assert respuesta.status_code == 403
    assert respuesta.json()["codigo"] == "USUARIO_NO_REGISTRADO"


async def test_usuario_desactivado_pierde_acceso_de_inmediato(
    cliente: httpx.AsyncClient, escenario: Escenario, dsn: str
) -> None:
    persona = escenario.persona()
    assert (await cliente.get("/api/v1/me", headers=persona.encabezados())).status_code == 200
    with psycopg.connect(dsn, autocommit=True) as conexion:
        conexion.execute("UPDATE usuarios SET activo = false WHERE id = %s", (persona.id,))
    respuesta = await cliente.get("/api/v1/me", headers=persona.encabezados())
    assert respuesta.status_code == 403
    assert respuesta.json()["codigo"] == "USUARIO_INACTIVO"
