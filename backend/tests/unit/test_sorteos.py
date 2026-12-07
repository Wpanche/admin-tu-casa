"""Compromiso previo (hash) de los sorteos: formato público y verificable."""

import hashlib
from uuid import UUID

from app.domain.sorteos import coincide, huella, lista_parqueaderos
from app.domain.transparencia import Candidato, lista_auditores

A = UUID("00000000-0000-4000-8000-00000000000a")
B = UUID("00000000-0000-4000-8000-00000000000b")
C1 = UUID("00000000-0000-4000-8000-0000000000c1")
C2 = UUID("00000000-0000-4000-8000-0000000000c2")


def test_la_huella_es_el_sha256_de_la_semilla_y_la_lista() -> None:
    lista = "vivienda:x\ncelda:y"
    esperado = hashlib.sha256(b"semilla\nvivienda:x\ncelda:y").hexdigest()
    assert huella("semilla", lista) == esperado
    assert coincide(esperado, "semilla", lista)
    # Cambiar la semilla o la lista rompe el compromiso.
    assert not coincide(esperado, "otra", lista)
    assert not coincide(esperado, "semilla", lista + "\ncelda:z")


def test_lista_de_parqueaderos_ordena_viviendas_y_respeta_el_orden_de_celdas() -> None:
    lista = lista_parqueaderos([B, A], [C2, C1])
    assert lista.split("\n") == [f"vivienda:{A}", f"vivienda:{B}", f"celda:{C2}", f"celda:{C1}"]
    assert lista == lista_parqueaderos([A, B], [C2, C1])


def test_lista_de_auditores_incluye_lo_que_decide_el_orden() -> None:
    candidatos = [
        Candidato(usuario_id=B, unidad_id=C1, turnos=2, ultimo_periodo="2026-10"),
        Candidato(usuario_id=A, unidad_id=C2, turnos=0, ultimo_periodo=None),
    ]
    assert lista_auditores("2026-12", candidatos).split("\n") == [
        "periodo:2026-12",
        f"candidato:{A}|{C2}|0|-",
        f"candidato:{B}|{C1}|2|2026-10",
    ]
    assert lista_auditores("2026-12", candidatos) == lista_auditores(
        "2026-12", list(reversed(candidatos))
    )
