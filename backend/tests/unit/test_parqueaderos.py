"""Reglas puras de parqueaderos: liquidación del cobro, sorteo y estado de las celdas."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest

from app.domain.enums import ModoInicioCobro, UnidadCobro
from app.domain.parqueaderos import DatosTarifa, liquidar, sortear

ENTRADA = datetime(2026, 3, 1, 8, 0, tzinfo=UTC)
TARIFA = DatosTarifa(activa=True, minutos_gratis=60, valor_hora=3000, tope_diario=20000)


def _liquidar(
    minutos: float,
    tarifa: DatosTarifa = TARIFA,
    modo: ModoInicioCobro = ModoInicioCobro.DESDE_FIN_TIEMPO_GRATIS,
    unidad: UnidadCobro = UnidadCobro.HORA_O_FRACCION,
    fraccion: int | None = None,
) -> tuple[int, int]:
    resultado = liquidar(
        ENTRADA, ENTRADA + timedelta(minutes=minutos), tarifa, modo, unidad, fraccion
    )
    return resultado.minutos_cobrados, resultado.valor


@pytest.mark.parametrize(
    ("minutos", "esperado"),
    [
        (0, (0, 0)),
        (60, (0, 0)),  # el límite del tiempo gratis no se cobra
        (60.9, (0, 0)),  # los segundos sobrantes no cuentan
        (61, (60, 3000)),  # un minuto de más ya es una hora o fracción
        (120, (60, 3000)),
        (121, (120, 6000)),
    ],
)
def test_hora_o_fraccion_desde_fin_del_tiempo_gratis(
    minutos: float, esperado: tuple[int, int]
) -> None:
    assert _liquidar(minutos) == esperado


def test_desde_el_ingreso_cobra_todo_el_tiempo() -> None:
    assert _liquidar(61, modo=ModoInicioCobro.DESDE_INGRESO) == (120, 6000)
    assert _liquidar(30, modo=ModoInicioCobro.DESDE_INGRESO) == (0, 0)


def test_fraccion_de_minutos_y_minuto_a_minuto() -> None:
    assert _liquidar(76, unidad=UnidadCobro.FRACCION_MINUTOS, fraccion=15) == (30, 1500)
    # 7 minutos a $3.000 la hora = $350.
    assert _liquidar(67, unidad=UnidadCobro.MINUTO) == (7, 350)
    # $3.000 / 60 * 1 = $50 exactos; con $1.000 la hora, un minuto es $16,67 → $17.
    barata = DatosTarifa(activa=True, minutos_gratis=0, valor_hora=1000, tope_diario=None)
    assert _liquidar(1, tarifa=barata, unidad=UnidadCobro.MINUTO) == (1, 17)
    with pytest.raises(ValueError, match="fracción"):
        _liquidar(90, unidad=UnidadCobro.FRACCION_MINUTOS, fraccion=None)


def test_tope_diario_por_cada_dia_o_fraccion() -> None:
    assert _liquidar(12 * 60)[1] == 20000
    # 25 horas: dos días de tope.
    assert _liquidar(25 * 60)[1] == 40000
    sin_tope = DatosTarifa(activa=True, minutos_gratis=60, valor_hora=3000, tope_diario=None)
    assert _liquidar(12 * 60, tarifa=sin_tope)[1] == 33000


def test_tarifa_inactiva_no_cobra_y_salida_anterior_falla() -> None:
    inactiva = DatosTarifa(activa=False, minutos_gratis=0, valor_hora=3000, tope_diario=None)
    assert _liquidar(500, tarifa=inactiva) == (0, 0)
    with pytest.raises(ValueError, match="anterior"):
        liquidar(
            ENTRADA,
            ENTRADA - timedelta(minutes=1),
            TARIFA,
            ModoInicioCobro.DESDE_INGRESO,
            UnidadCobro.MINUTO,
            None,
        )


def test_sorteo_reproducible_e_independiente_del_orden() -> None:
    participantes = [uuid.uuid4() for _ in range(6)]
    celdas = [uuid.uuid4() for _ in range(4)]
    primero = sortear("semilla-publicada", participantes, celdas)
    assert primero == sortear("semilla-publicada", list(reversed(participantes)), celdas)
    assert len(primero) == 4
    assert {c for _, c in primero} == set(celdas)
    assert len({u for u, _ in primero}) == 4
    distintos = {tuple(sortear(f"semilla-{i}", participantes, celdas)) for i in range(20)}
    assert len(distintos) > 1
