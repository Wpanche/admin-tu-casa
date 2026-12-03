"""Rotación del sorteo de propietarios auditores: nadie repite hasta que todos los inscritos
elegibles tuvieron turno, nadie audita dos meses seguidos y el orden sale de la semilla."""

from dataclasses import replace
from itertools import pairwise
from uuid import UUID, uuid4

import pytest

from app.domain.transparencia import Candidato, desempate, ordenar_candidatos


def _periodo(indice: int) -> str:
    return f"{2027 + indice // 12}-{indice % 12 + 1:02d}"


def _simular(candidatos: list[Candidato], meses: int, semillas: list[str]) -> list[UUID]:
    """Sortea mes a mes: el primero de la lista audita y suma un turno cumplido."""
    estado = {c.usuario_id: c for c in candidatos}
    auditores: list[UUID] = []
    for indice in range(meses):
        periodo = _periodo(indice)
        anterior = _periodo(indice - 1) if indice else "2026-12"
        elegido = ordenar_candidatos(list(estado.values()), semillas[indice], anterior)[0]
        usuario = elegido.candidato.usuario_id
        estado[usuario] = replace(
            estado[usuario], turnos=estado[usuario].turnos + 1, ultimo_periodo=periodo
        )
        auditores.append(usuario)
    return auditores


def _candidatos(cantidad: int) -> list[Candidato]:
    return [Candidato(uuid4(), uuid4(), 0, None) for _ in range(cantidad)]


@pytest.mark.parametrize("inscritos", [2, 3, 5, 8])
def test_nadie_repite_hasta_que_todos_tuvieron_turno(inscritos: int) -> None:
    candidatos = _candidatos(inscritos)
    semillas = [uuid4().hex for _ in range(inscritos * 3)]
    auditores = _simular(candidatos, inscritos * 3, semillas)
    for ronda in range(3):
        turnos = auditores[ronda * inscritos : (ronda + 1) * inscritos]
        assert sorted(turnos) == sorted(c.usuario_id for c in candidatos), ronda
    # Nadie audita dos meses seguidos.
    assert all(a != b for a, b in pairwise(auditores))


def test_primero_quien_menos_turnos_tiene_y_luego_quien_lleva_mas_sin_auditar() -> None:
    nuevo = Candidato(uuid4(), uuid4(), 0, None)
    antiguo = Candidato(uuid4(), uuid4(), 1, "2027-01")
    reciente = Candidato(uuid4(), uuid4(), 1, "2027-03")
    veterano = Candidato(uuid4(), uuid4(), 4, "2026-06")
    for semilla in (uuid4().hex for _ in range(20)):
        orden = ordenar_candidatos([veterano, reciente, antiguo, nuevo], semilla, "2027-04")
        assert [o.candidato for o in orden] == [nuevo, antiguo, reciente, veterano]


def test_quien_audito_el_mes_anterior_no_repite_salvo_que_sea_el_unico() -> None:
    otro = Candidato(uuid4(), uuid4(), 3, "2026-01")
    anterior = Candidato(uuid4(), uuid4(), 0, "2027-04")
    orden = ordenar_candidatos([anterior, otro], uuid4().hex, "2027-04")
    assert [o.candidato for o in orden] == [otro]
    unico = ordenar_candidatos([anterior], uuid4().hex, "2027-04")
    assert [o.candidato for o in unico] == [anterior]


def test_se_reproduce_con_la_semilla() -> None:
    candidatos = _candidatos(6)
    semilla = uuid4().hex
    orden = ordenar_candidatos(candidatos, semilla, "2027-04")
    # El mismo resultado con la misma semilla, sin importar el orden en que lleguen.
    assert ordenar_candidatos(list(reversed(candidatos)), semilla, "2027-04") == orden
    # Cualquiera lo verifica: el desempate publicado es SHA-256 de semilla:usuario.
    assert [o.desempate for o in orden] == [
        desempate(semilla, o.candidato.usuario_id) for o in orden
    ]
    assert [o.desempate for o in orden] == sorted(o.desempate for o in orden)
    # Con otra semilla el orden entre empatados cambia (con 6 candidatos, casi seguro).
    otros = {
        tuple(o.candidato.usuario_id for o in ordenar_candidatos(candidatos, s, "2027-04"))
        for s in (uuid4().hex for _ in range(10))
    }
    assert len(otros) > 1
    # Toda la rotación también se reproduce con las mismas semillas.
    semillas = [uuid4().hex for _ in range(12)]
    assert _simular(candidatos, 12, semillas) == _simular(candidatos, 12, semillas)
