"""Novedades de interés común en la pantalla de inicio."""

import httpx
import pytest

from app.api.deps import Dependencias
from tests.api.test_asambleas import _convocatoria, _copropiedad, _Reloj
from tests.conftest import Escenario


@pytest.fixture
def reloj(dependencias: Dependencias, monkeypatch: pytest.MonkeyPatch) -> _Reloj:
    fijo = _Reloj()
    monkeypatch.setattr(dependencias, "reloj", fijo)
    return fijo


async def test_novedades_segun_quien_las_ve(
    cliente: httpx.AsyncClient, escenario: Escenario, reloj: _Reloj
) -> None:
    c = _copropiedad(escenario)
    admin = c.de(c.admin)
    publicado = await cliente.post(
        "/api/v1/comunicados",
        headers=admin,
        data={"titulo": "Corte de agua", "contenido": "Mañana de 8 a 12", "categoria": "GENERAL"},
    )
    assert publicado.status_code == 201, publicado.text
    convocada = await cliente.post("/api/v1/asambleas", headers=admin, json=_convocatoria(reloj))
    asamblea_id = convocada.json()["id"]
    await cliente.post(f"/api/v1/asambleas/{asamblea_id}/eleccion-consejo", headers=admin)

    # El propietario ve primero la invitación a postularse; luego la asamblea y el comunicado.
    propietario = (
        await cliente.get("/api/v1/novedades", headers=c.de(c.propietarios["101"]))
    ).json()
    assert [(n["tipo"], n["destacada"]) for n in propietario] == [
        ("POSTULACION_CONSEJO", True),
        ("ASAMBLEA", False),
        ("COMUNICADO", False),
    ]
    assert propietario[0]["ruta"] == f"/asambleas/{asamblea_id}"
    assert propietario[2]["titulo"] == "Corte de agua"

    # El arrendatario no participa en las asambleas: solo ve el comunicado.
    arrendatario = (await cliente.get("/api/v1/novedades", headers=c.de(c.arrendatario))).json()
    assert [n["tipo"] for n in arrendatario] == ["COMUNICADO"]

    # Preparada la elección ya no se invita a postularse; instalada, la asamblea se destaca.
    await cliente.post(
        f"/api/v1/asambleas/{asamblea_id}/postulaciones",
        headers=c.de(c.propietarios["101"]),
        json={},
    )
    preparada = await cliente.post(
        f"/api/v1/asambleas/{asamblea_id}/eleccion-consejo/votacion",
        headers=admin,
        json={"puestos": 1},
    )
    assert preparada.status_code == 201, preparada.text
    await cliente.post(f"/api/v1/asambleas/{asamblea_id}/inicio", headers=admin)
    propietario = (
        await cliente.get("/api/v1/novedades", headers=c.de(c.propietarios["102"]))
    ).json()
    assert [(n["tipo"], n["destacada"]) for n in propietario] == [
        ("ASAMBLEA", True),
        ("COMUNICADO", False),
    ]
    assert propietario[0]["titulo"].startswith("En curso:")
