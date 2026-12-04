"""Quórum y mayorías de las asambleas (Ley 675, arts. 41, 45 y 46)."""

from datetime import UTC, datetime
from decimal import Decimal
from uuid import uuid4

from app.domain.asambleas import (
    Asistencia,
    ConteoOpcion,
    UnidadAsamblea,
    Votacion,
    peso_de,
    quorum,
    resultado,
)
from app.domain.enums import (
    Convocatoria,
    EstadoVotacion,
    MayoriaVotacion,
    Representacion,
    SistemaVotacion,
)

AHORA = datetime(2026, 3, 15, 19, 0, tzinfo=UTC)


def _unidades(*coeficientes: str) -> list[UnidadAsamblea]:
    return [
        UnidadAsamblea(id=uuid4(), etiqueta=str(101 + i), coeficiente=Decimal(c))
        for i, c in enumerate(coeficientes)
    ]


def _presentes(unidades: list[UnidadAsamblea]) -> list[Asistencia]:
    return [
        Asistencia(
            id=uuid4(),
            asamblea_id=uuid4(),
            unidad_id=u.id,
            unidad_etiqueta=u.etiqueta,
            representacion=Representacion.PROPIETARIO,
            poder_id=None,
            usuario_id=None,
            asistente_nombre=None,
            coeficiente=u.coeficiente,
            llegada_en=AHORA,
            retiro_en=None,
        )
        for u in unidades
    ]


def _votacion(mayoria: MayoriaVotacion, *pesos: str) -> Votacion:
    return Votacion(
        id=uuid4(),
        asamblea_id=uuid4(),
        orden=1,
        enunciado="¿Se aprueba?",
        opciones=tuple(f"Opción {i}" for i in range(len(pesos))),
        mayoria=mayoria,
        estado=EstadoVotacion.CERRADA,
        abierta_en=AHORA,
        cerrada_en=AHORA,
        presentes_apertura=None,
        peso_apertura=None,
        presentes_cierre=None,
        peso_cierre=None,
        conteo=tuple(ConteoOpcion(unidades=1, peso=Decimal(p)) for p in pesos),
    )


def test_quorum_deliberatorio_exige_mas_de_la_mitad_del_coeficiente() -> None:
    unidades = _unidades("25", "25", "25", "25")
    mitad = quorum(_presentes(unidades[:2]), unidades)
    assert mitad.porcentaje == Decimal("50.00")
    assert not mitad.deliberatorio
    assert not mitad.permite_decidir(Convocatoria.PRIMERA)
    tres = quorum(_presentes(unidades[:3]), unidades)
    assert tres.deliberatorio
    assert tres.permite_decidir(Convocatoria.PRIMERA)


def test_el_quorum_se_mide_por_coeficiente_aunque_se_vote_por_unidad() -> None:
    unidades = _unidades("60", "20", "20")
    q = quorum(_presentes(unidades[:1]), unidades)
    # Una de tres unidades, pero con el 60 % del coeficiente: hay quórum.
    assert q.deliberatorio
    assert q.peso_presente(SistemaVotacion.UNIDAD) == Decimal(1)
    assert q.peso_total(SistemaVotacion.UNIDAD) == Decimal(3)
    assert q.peso_presente(SistemaVotacion.COEFICIENTE) == Decimal(60)
    assert peso_de(SistemaVotacion.UNIDAD, Decimal("60")) == Decimal(1)


def test_segunda_convocatoria_decide_con_un_numero_plural() -> None:
    unidades = _unidades("10", "10", "80")
    una = quorum(_presentes(unidades[:1]), unidades)
    dos = quorum(_presentes(unidades[:2]), unidades)
    assert not una.permite_decidir(Convocatoria.SEGUNDA)
    assert dos.permite_decidir(Convocatoria.SEGUNDA)
    assert not dos.deliberatorio


def test_mayoria_simple_es_mas_de_la_mitad_de_lo_representado() -> None:
    adoptada = resultado(_votacion(MayoriaVotacion.SIMPLE, "35", "25"), Decimal(60), Decimal(100))
    assert (adoptada.opcion_ganadora, adoptada.decision_adoptada) == (0, True)
    # Con abstenciones, ganar no basta: 30 de 60 presentes no supera la mitad.
    mitad = resultado(_votacion(MayoriaVotacion.SIMPLE, "30", "20"), Decimal(60), Decimal(100))
    assert (mitad.opcion_ganadora, mitad.decision_adoptada) == (0, False)
    assert mitad.umbral == Decimal(30)


def test_mayoria_calificada_es_el_70_por_ciento_del_total() -> None:
    justa = resultado(
        _votacion(MayoriaVotacion.CALIFICADA_70, "70", "10"), Decimal(80), Decimal(100)
    )
    assert justa.decision_adoptada
    corta = resultado(
        _votacion(MayoriaVotacion.CALIFICADA_70, "69.9999", "10"), Decimal(80), Decimal(100)
    )
    assert (corta.opcion_ganadora, corta.decision_adoptada) == (0, False)
    assert corta.base == Decimal(100)


def test_empate_o_sin_votos_no_adopta_decision() -> None:
    empate = resultado(_votacion(MayoriaVotacion.SIMPLE, "40", "40"), Decimal(80), Decimal(100))
    assert (empate.opcion_ganadora, empate.decision_adoptada) == (None, False)
    vacia = resultado(_votacion(MayoriaVotacion.SIMPLE, "0", "0"), Decimal(0), Decimal(100))
    assert (vacia.opcion_ganadora, vacia.decision_adoptada) == (None, False)
