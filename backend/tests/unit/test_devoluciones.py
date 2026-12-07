"""Política de devolución de reservas: validación de los tramos y cálculo del valor."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest

from app.domain.comunidad import TramoDevolucion, calcular_devolucion, errores_tramos
from app.domain.enums import EstadoDevolucion

ZONA = ZoneInfo("America/Bogota")
INICIO = datetime(2026, 12, 20, 18, 0, tzinfo=ZONA)
POLITICA = (
    TramoDevolucion(0, 0),
    TramoDevolucion(24, 50),
    TramoDevolucion(72, 100),
)


def test_la_politica_por_defecto_devuelve_todo() -> None:
    calculo = calcular_devolucion(
        150_000, [TramoDevolucion(0, 100)], INICIO, INICIO - timedelta(minutes=1)
    )
    assert calculo.valor == 150_000
    assert calculo.estado == EstadoDevolucion.PENDIENTE


@pytest.mark.parametrize(
    ("anticipacion", "porcentaje", "valor"),
    [
        (timedelta(hours=72), 100, 150_000),  # el límite del tramo cuenta
        (timedelta(hours=71, minutes=59), 50, 75_000),
        (timedelta(hours=24), 50, 75_000),
        (timedelta(hours=23, minutes=59, seconds=59), 0, 0),
        (timedelta(seconds=1), 0, 0),
    ],
)
def test_aplica_el_tramo_de_mas_horas_que_alcanza(
    anticipacion: timedelta, porcentaje: int, valor: int
) -> None:
    calculo = calcular_devolucion(150_000, POLITICA, INICIO, INICIO - anticipacion)
    assert calculo.tramo.porcentaje == porcentaje
    assert calculo.valor == valor
    assert calculo.estado == (
        EstadoDevolucion.PENDIENTE if valor else EstadoDevolucion.SIN_DEVOLUCION
    )


def test_el_orden_de_los_tramos_no_importa() -> None:
    desordenada = (POLITICA[2], POLITICA[0], POLITICA[1])
    calculo = calcular_devolucion(150_000, desordenada, INICIO, INICIO - timedelta(hours=30))
    assert calculo.tramo == TramoDevolucion(24, 50)


def test_redondea_a_pesos_la_mitad_hacia_arriba() -> None:
    tramos = [TramoDevolucion(0, 33)]
    # 33 % de 150.001 = 49.500,33 → 49.500; de 150.003 = 49.500,99 → 49.501
    assert calcular_devolucion(150_001, tramos, INICIO, INICIO - timedelta(hours=1)).valor == 49_500
    assert calcular_devolucion(150_003, tramos, INICIO, INICIO - timedelta(hours=1)).valor == 49_501
    # 50 % de 99.999 = 49.999,5 → 50.000
    mitad = [TramoDevolucion(0, 50)]
    assert calcular_devolucion(99_999, mitad, INICIO, INICIO - timedelta(hours=1)).valor == 50_000


def test_las_horas_se_miden_en_la_zona_horaria_de_la_reserva() -> None:
    # 23:00 UTC del día anterior son las 18:00 de Bogotá: faltan exactamente 24 horas.
    cancelada = datetime(2026, 12, 19, 23, 0, tzinfo=UTC)
    calculo = calcular_devolucion(150_000, POLITICA, INICIO, cancelada)
    assert calculo.horas_anticipacion == Decimal("24.00")
    assert calculo.tramo == TramoDevolucion(24, 50)


def test_horas_de_anticipacion_truncadas_a_dos_decimales() -> None:
    calculo = calcular_devolucion(
        100_000, POLITICA, INICIO, INICIO - timedelta(hours=30, minutes=20)
    )
    assert calculo.horas_anticipacion == Decimal("30.33")


def test_sin_tramo_aplicable_es_un_error() -> None:
    with pytest.raises(ValueError, match="Ningún tramo"):
        calcular_devolucion(100_000, [TramoDevolucion(24, 50)], INICIO, INICIO - timedelta(hours=2))


def test_politica_valida() -> None:
    assert errores_tramos(POLITICA) == []
    assert errores_tramos([TramoDevolucion(0, 100)]) == []


@pytest.mark.parametrize(
    ("tramos", "mensaje"),
    [
        ([], "al menos un tramo"),
        ([TramoDevolucion(24, 50)], "desde 0 horas"),
        ([TramoDevolucion(0, 100), TramoDevolucion(0, 50)], "mismas horas"),
        ([TramoDevolucion(0, 101)], "porcentaje"),
        ([TramoDevolucion(0, -1)], "porcentaje"),
        ([TramoDevolucion(0, 0), TramoDevolucion(9000, 100)], "horas mínimas"),
        ([TramoDevolucion(-1, 0), TramoDevolucion(0, 10)], "horas mínimas"),
    ],
)
def test_politica_invalida(tramos: list[TramoDevolucion], mensaje: str) -> None:
    assert any(mensaje in error for error in errores_tramos(tramos))
