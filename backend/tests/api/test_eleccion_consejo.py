"""Postulaciones y elección del consejo en la asamblea, y el cambio de consejo que sale de ella."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

import httpx
import pytest

from app.api.deps import Dependencias
from app.domain.asambleas import ConteoOpcion, Votacion, resultado_eleccion
from app.domain.enums import EstadoVotacion, MayoriaVotacion, TipoVotacion
from tests.api.test_asambleas import _convocatoria, _copropiedad, _Reloj
from tests.conftest import Escenario

PDF = b"%PDF-1.7\n% acta de prueba\n"


@pytest.fixture
def reloj(dependencias: Dependencias, monkeypatch: pytest.MonkeyPatch) -> _Reloj:
    fijo = _Reloj()
    monkeypatch.setattr(dependencias, "reloj", fijo)
    return fijo


def _eleccion(pesos: list[int], puestos: int, *, sin_quorum: bool = False) -> Votacion:
    return Votacion(
        id=uuid4(),
        asamblea_id=uuid4(),
        orden=1,
        enunciado="Elección",
        opciones=tuple(f"P{i}" for i in range(len(pesos))),
        mayoria=MayoriaVotacion.SIMPLE,
        estado=EstadoVotacion.CERRADA,
        abierta_en=None,
        cerrada_en=None,
        presentes_apertura=None,
        peso_apertura=None,
        presentes_cierre=None,
        peso_cierre=None,
        conteo=tuple(ConteoOpcion(1 if p else 0, Decimal(p)) for p in pesos),
        sin_quorum_al_cierre=sin_quorum,
        tipo=TipoVotacion.ELECCION_CONSEJO,
        puestos=puestos,
        candidatos=tuple(uuid4() for _ in pesos),
    )


def test_resultado_de_la_eleccion() -> None:
    # Los de más peso, de mayor a menor.
    r = resultado_eleccion(_eleccion([10, 40, 30, 20], 2))
    assert (r.elegidos, r.empatados, r.puestos_libres) == ((1, 2), (), 0)
    # Empate en el último puesto que cabe completo: quedan los dos.
    r = resultado_eleccion(_eleccion([40, 20, 20, 5], 3))
    assert (r.elegidos, r.empatados, r.puestos_libres) == ((0, 1, 2), (), 0)
    # Empate que no cabe: ninguno de los empatados queda elegido.
    r = resultado_eleccion(_eleccion([40, 20, 20, 5], 2))
    assert (r.elegidos, r.empatados, r.puestos_libres) == ((0,), (1, 2), 1)
    # Sin votos no se elige a nadie; sin quórum al cierre, tampoco.
    r = resultado_eleccion(_eleccion([30, 0, 0], 3))
    assert (r.elegidos, r.puestos_libres) == ((0,), 2)
    r = resultado_eleccion(_eleccion([30, 20, 10], 2, sin_quorum=True))
    assert (r.elegidos, r.puestos_libres) == ((), 2)


async def test_postulaciones_eleccion_y_cambio_de_consejo(  # noqa: PLR0915
    cliente: httpx.AsyncClient, escenario: Escenario, reloj: _Reloj
) -> None:
    c = _copropiedad(escenario)
    admin = c.de(c.admin)
    p = {n: c.de(persona) for n, persona in c.propietarios.items()}
    ids = {n: str(persona.id) for n, persona in c.propietarios.items()}
    convocada = await cliente.post("/api/v1/asambleas", headers=admin, json=_convocatoria(reloj))
    assert convocada.status_code == 201, convocada.text
    url = f"/api/v1/asambleas/{convocada.json()['id']}"
    assert convocada.json()["eligeConsejo"] is False

    # Sin anunciar la elección no hay postulaciones; solo la administración la anuncia.
    antes = await cliente.post(f"{url}/postulaciones", headers=p["101"], json={})
    assert antes.json()["codigo"] == "NO_ELIGE_CONSEJO"
    consejero = await cliente.post(f"{url}/eleccion-consejo", headers=c.de(c.consejero))
    assert consejero.status_code == 403
    anunciada = await cliente.post(f"{url}/eleccion-consejo", headers=admin)
    assert anunciada.status_code == 200, anunciada.text
    assert anunciada.json()["eligeConsejo"] is True

    # Los propietarios se postulan; el arrendatario no.
    propia = await cliente.post(
        f"{url}/postulaciones",
        headers=p["101"],
        json={"presentacion": "  Quiero  aportar  a la convivencia "},
    )
    assert propia.status_code == 201, propia.text
    assert (propia.json()["presentacion"], propia.json()["porLaMesa"]) == (
        "Quiero aportar a la convivencia",
        False,
    )
    reloj.avanzar(seconds=1)
    repetida = await cliente.post(f"{url}/postulaciones", headers=p["101"], json={})
    assert repetida.json()["codigo"] == "YA_POSTULADO"
    arrendatario = await cliente.post(f"{url}/postulaciones", headers=c.de(c.arrendatario), json={})
    assert arrendatario.json()["codigo"] == "NO_ES_PROPIETARIO"

    # La mesa postula a quien se lo pide; cada postulante se retira (otro propietario no).
    mesa = await cliente.post(
        f"{url}/postulaciones-mesa", headers=admin, json={"usuarioId": ids["102"]}
    )
    assert mesa.status_code == 201, mesa.text
    assert mesa.json()["porLaMesa"] is True
    reloj.avanzar(seconds=1)
    no_admin = await cliente.post(
        f"{url}/postulaciones-mesa", headers=p["104"], json={"usuarioId": ids["104"]}
    )
    assert no_admin.status_code == 403
    de_103 = (await cliente.post(f"{url}/postulaciones", headers=p["103"], json={})).json()
    ajena = await cliente.delete(f"{url}/postulaciones/{de_103['id']}", headers=p["104"])
    assert ajena.status_code == 403
    retiro = await cliente.delete(f"{url}/postulaciones/{de_103['id']}", headers=p["103"])
    assert retiro.status_code == 204

    vista_104 = (await cliente.get(url, headers=p["104"])).json()
    assert [x["usuarioId"] for x in vista_104["postulaciones"]] == [ids["101"], ids["102"]]
    assert (vista_104["puedePostularse"], vista_104["miPostulacionId"]) == (True, None)
    assert vista_104["elegibles"] == []
    vista_101 = (await cliente.get(url, headers=p["101"])).json()
    assert (vista_101["puedePostularse"], vista_101["miPostulacionId"]) == (
        False,
        propia.json()["id"],
    )
    elegibles = (await cliente.get(url, headers=admin)).json()["elegibles"]
    assert sorted(e["id"] for e in elegibles) == sorted([ids["103"], ids["104"]])

    # La elección necesita al menos tantos postulantes como puestos.
    eleccion_url = f"{url}/eleccion-consejo/votacion"
    pocos = await cliente.post(eleccion_url, headers=admin, json={"puestos": 3})
    assert pocos.json()["codigo"] == "POSTULANTES_INSUFICIENTES"
    await cliente.post(f"{url}/postulaciones", headers=p["103"], json={})
    preparada = await cliente.post(eleccion_url, headers=admin, json={"puestos": 2})
    assert preparada.status_code == 201, preparada.text
    eleccion = preparada.json()
    assert (eleccion["tipo"], eleccion["estado"]) == ("ELECCION_CONSEJO", "PREPARADA")
    assert eleccion["opciones"] == [
        "Persona de prueba (T1 101)",
        "Persona de prueba (T1 102)",
        "Persona de prueba (T1 103)",
    ]
    assert eleccion["eleccion"] == {
        "puestos": 2,
        "elegidos": [],
        "empatados": [],
        "puestosLibres": 2,
    }
    # Preparada la elección, se cierran las postulaciones.
    tarde = await cliente.post(f"{url}/postulaciones", headers=p["104"], json={})
    assert tarde.json()["codigo"] == "POSTULACIONES_CERRADAS"
    otra = await cliente.post(eleccion_url, headers=admin, json={"puestos": 1})
    assert otra.json()["codigo"] == "POSTULACIONES_CERRADAS"

    # En la reunión: 101, 102 y 103 desde la app; la 104 en el salón.
    assert (await cliente.post(f"{url}/inicio", headers=admin)).status_code == 200
    for n in ("101", "102", "103"):
        assert (await cliente.post(f"{url}/mi-asistencia", headers=p[n])).status_code == 201
    await cliente.post(
        f"{url}/asistencias",
        headers=admin,
        json={"unidadId": str(c.unidades["104"]), "representacion": "PROPIETARIO"},
    )
    reloj.avanzar(minutes=31)
    votacion = f"{url}/votaciones/{eleccion['id']}"
    assert (await cliente.post(f"{votacion}/apertura", headers=admin)).status_code == 200

    # Cada unidad marca hasta dos postulantes; con el mismo peso por cada uno.
    votos = f"{votacion}/votos"
    tres = await cliente.post(votos, headers=p["101"], json={"opciones": [0, 1, 2]})
    assert tres.json()["codigo"] == "DEMASIADAS_OPCIONES"
    vacio = await cliente.post(votos, headers=p["101"], json={"opciones": []})
    assert vacio.json()["codigo"] == "OPCION_REQUERIDA"
    assert (await cliente.post(votos, headers=p["101"], json={"opciones": [0, 1]})).json() == {
        "votos": 1
    }
    otra_vez = await cliente.post(votos, headers=p["101"], json={"opciones": [2]})
    assert otra_vez.json()["codigo"] == "YA_VOTASTE"
    await cliente.post(votos, headers=p["102"], json={"opciones": [1]})
    await cliente.post(votos, headers=p["103"], json={"opcion": 2})
    mesa_voto = await cliente.post(
        f"{votacion}/votos-mesa",
        headers=admin,
        json={"unidadId": str(c.unidades["104"]), "opciones": [2]},
    )
    assert mesa_voto.status_code == 201, mesa_voto.text

    en_vivo = (await cliente.get(url, headers=p["101"])).json()["votaciones"][0]
    assert en_vivo["misOpciones"] == {str(c.unidades["101"]): [0, 1]}
    assert en_vivo["votosEmitidos"] == 4
    cerrada = await cliente.post(f"{votacion}/cierre", headers=admin)
    assert cerrada.status_code == 200, cerrada.text
    resultado = cerrada.json()
    # 101: 30; 102: 30 + 30 = 60; 103: 25 + 15 = 40.
    assert [x["peso"] for x in resultado["conteo"]] == [30, 60, 40]
    assert resultado["eleccion"]["elegidos"] == [1, 2]
    assert (await cliente.post(f"{url}/cierre", headers=admin)).status_code == 200

    # La administración ve el resultado al registrar el cambio de consejo y lo cita.
    vista = (await cliente.get("/api/v1/consejo", headers=admin)).json()
    assert len(vista["elecciones"]) == 1
    elegidos = vista["elecciones"][0]
    assert [e["id"] for e in elegidos["elegidos"]] == [ids["102"], ids["103"]]
    assert elegidos["votacionId"] == eleccion["id"]
    # El consejo ve el resultado, pero no la lista para registrar el cambio.
    assert (await cliente.get("/api/v1/consejo", headers=c.de(c.consejero))).json()[
        "elecciones"
    ] == []

    fecha = (datetime.now(UTC) - timedelta(days=1)).date()

    async def proponer(eleccion_id: str) -> httpx.Response:
        return await cliente.post(
            "/api/v1/consejo/cambios",
            headers=admin,
            files={"acta": ("acta.pdf", PDF, "application/pdf")},
            data={
                "fechaAsamblea": fecha.isoformat(),
                "periodoHasta": (fecha + timedelta(days=365)).isoformat(),
                "entrantes": [ids["102"], ids["103"]],
                "eleccionId": eleccion_id,
            },
        )

    inexistente = await proponer(str(uuid4()))
    assert inexistente.json()["codigo"] == "ELECCION_NO_ENCONTRADA"
    cambio = await proponer(eleccion["id"])
    assert cambio.status_code == 201, cambio.text
    titulo = cambio.json()["eleccion"]["asambleaTitulo"]
    assert titulo == "Asamblea extraordinaria de copropietarios"
    pendiente = (await cliente.get("/api/v1/consejo", headers=c.de(c.consejero))).json()
    assert [e["id"] for e in pendiente["pendiente"]["eleccion"]["elegidos"]] == [
        ids["102"],
        ids["103"],
    ]
