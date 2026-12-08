from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import httpx

from app.domain.enums import Rol
from tests.conftest import ZONA_PRUEBAS, Escenario


async def test_sin_politica_publicada_nadie_opera(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    creador = escenario.persona(super_admin=True, mfa=True)
    conjunto = escenario.conjunto(creador)
    guarda = escenario.persona()
    escenario.membresia(guarda, conjunto, Rol.GUARD)
    respuesta = await cliente.get("/api/v1/conjunto", headers=guarda.encabezados(conjunto))
    assert respuesta.status_code == 503
    assert respuesta.json()["codigo"] == "POLITICA_DATOS_NO_PUBLICADA"


async def test_bloquea_hasta_aceptar_la_version_vigente(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    super_admin = escenario.persona(super_admin=True, mfa=True)
    politica = escenario.politica(super_admin)
    conjunto = escenario.conjunto(super_admin)
    guarda = escenario.persona()
    escenario.membresia(guarda, conjunto, Rol.GUARD)

    bloqueada = await cliente.get("/api/v1/conjunto", headers=guarda.encabezados(conjunto))
    assert bloqueada.status_code == 403
    assert bloqueada.json()["codigo"] == "HABEAS_DATA_REQUERIDO"

    vigente = await cliente.get("/api/v1/politica-datos/vigente", headers=guarda.encabezados())
    assert vigente.json()["politica"]["id"] == str(politica)
    assert vigente.json()["aceptada"] is False

    aceptar = await cliente.post(
        "/api/v1/politica-datos/aceptaciones",
        json={"politicaId": str(politica)},
        headers=guarda.encabezados(),
    )
    assert aceptar.status_code == 204
    permitida = await cliente.get("/api/v1/conjunto", headers=guarda.encabezados(conjunto))
    assert permitida.status_code == 200


async def test_nueva_version_exige_aceptar_otra_vez(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    super_admin = escenario.persona(super_admin=True, mfa=True)
    primera = escenario.politica(super_admin)
    escenario.acepta(super_admin, primera)
    assert (
        await cliente.get("/api/v1/plataforma/conjuntos", headers=super_admin.encabezados())
    ).status_code == 200

    publicada = await cliente.post(
        "/api/v1/plataforma/politicas-datos",
        json={"version": "segunda", "texto": "Texto actualizado de la política"},
        headers=super_admin.encabezados(),
    )
    assert publicada.status_code == 201
    respuesta = await cliente.get("/api/v1/plataforma/conjuntos", headers=super_admin.encabezados())
    assert respuesta.json()["codigo"] == "HABEAS_DATA_REQUERIDO"


async def test_no_se_acepta_una_version_que_no_es_la_vigente(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    super_admin = escenario.persona(super_admin=True, mfa=True)
    antigua = escenario.politica(super_admin)
    escenario.politica(super_admin)
    respuesta = await cliente.post(
        "/api/v1/politica-datos/aceptaciones",
        json={"politicaId": str(antigua)},
        headers=super_admin.encabezados(),
    )
    # La publicada después es la vigente; la antigua ya no se puede aceptar.
    assert respuesta.status_code == 409
    assert respuesta.json()["codigo"] == "POLITICA_NO_VIGENTE"


def _hoy_local() -> date:
    return datetime.now(ZoneInfo(ZONA_PRUEBAS)).date()


async def test_publicar_con_la_fecha_de_hoy_rige_desde_ya(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    # El formulario manda solo el día (AAAA-MM-DD); hoy no es una fecha pasada.
    super_admin = escenario.persona(super_admin=True, mfa=True)
    hoy = _hoy_local()
    publicada = await cliente.post(
        "/api/v1/plataforma/politicas-datos",
        json={"version": "hoy", "texto": "Texto de la política", "vigenteDesde": hoy.isoformat()},
        headers=super_admin.encabezados(),
    )
    assert publicada.status_code == 201, publicada.text
    vigente = await cliente.get("/api/v1/politica-datos/vigente", headers=super_admin.encabezados())
    assert vigente.json()["politica"]["id"] == publicada.json()["id"]


async def test_publicar_con_fecha_futura_rige_desde_ese_dia_local(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    super_admin = escenario.persona(super_admin=True, mfa=True)
    manana = _hoy_local() + timedelta(days=1)
    publicada = await cliente.post(
        "/api/v1/plataforma/politicas-datos",
        json={"version": "futura", "texto": "Texto", "vigenteDesde": manana.isoformat()},
        headers=super_admin.encabezados(),
    )
    assert publicada.status_code == 201, publicada.text
    inicio = datetime.fromisoformat(publicada.json()["vigenteDesde"])
    assert inicio == datetime.combine(manana, time.min, tzinfo=ZoneInfo(ZONA_PRUEBAS))


async def test_publicar_con_fecha_pasada_se_rechaza(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    super_admin = escenario.persona(super_admin=True, mfa=True)
    ayer = _hoy_local() - timedelta(days=1)
    respuesta = await cliente.post(
        "/api/v1/plataforma/politicas-datos",
        json={"version": "pasada", "texto": "Texto", "vigenteDesde": ayer.isoformat()},
        headers=super_admin.encabezados(),
    )
    assert respuesta.status_code == 422
    assert respuesta.json()["codigo"] == "VIGENCIA_PASADA"
