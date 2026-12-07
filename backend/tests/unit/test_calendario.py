"""Festivos de Colombia y días hábiles (plazos de la Ley 1581 de 2012)."""

from datetime import date

import pytest

from app.domain.calendario import (
    dias_habiles_entre,
    domingo_de_pascua,
    es_habil,
    festivos,
    sumar_dias_habiles,
)


@pytest.mark.parametrize(
    ("anio", "pascua"),
    [
        (2019, date(2019, 4, 21)),
        (2024, date(2024, 3, 31)),
        (2025, date(2025, 4, 20)),
        (2026, date(2026, 4, 5)),
        (2027, date(2027, 3, 28)),
        (2038, date(2038, 4, 25)),
    ],
)
def test_domingo_de_pascua(anio: int, pascua: date) -> None:
    assert domingo_de_pascua(anio) == pascua


def test_festivos_2026() -> None:
    assert festivos(2026) == {
        date(2026, 1, 1),
        date(2026, 1, 12),  # Reyes (6 de enero, martes) al lunes
        date(2026, 3, 23),  # San José (19 de marzo, jueves) al lunes
        date(2026, 4, 2),  # Jueves Santo
        date(2026, 4, 3),  # Viernes Santo
        date(2026, 5, 1),
        date(2026, 5, 18),  # Ascensión
        date(2026, 6, 8),  # Corpus Christi
        date(2026, 6, 15),  # Sagrado Corazón
        date(2026, 6, 29),  # San Pedro y San Pablo (ya es lunes)
        date(2026, 7, 20),
        date(2026, 8, 7),
        date(2026, 8, 17),  # Asunción (15 de agosto, sábado) al lunes
        date(2026, 10, 12),  # Día de la Raza (ya es lunes)
        date(2026, 11, 2),  # Todos los Santos (1 de noviembre, domingo) al lunes
        date(2026, 11, 16),  # Independencia de Cartagena (11 de noviembre, miércoles)
        date(2026, 12, 8),
        date(2026, 12, 25),
    }


def test_festivos_que_coinciden_en_2025() -> None:
    """En 2025 San Pedro (29 de junio, domingo) y el Sagrado Corazón caen el mismo lunes."""
    dias = festivos(2025)
    assert len(dias) == 17
    assert {date(2025, 6, 2), date(2025, 6, 23), date(2025, 6, 30)} <= dias
    assert {date(2025, 4, 17), date(2025, 4, 18), date(2025, 1, 6), date(2025, 3, 24)} <= dias


def test_dias_habiles() -> None:
    assert es_habil(date(2026, 12, 7))  # lunes
    assert not es_habil(date(2026, 12, 8))  # festivo
    assert not es_habil(date(2026, 12, 12))  # sábado
    assert not es_habil(date(2026, 12, 13))  # domingo


def test_sumar_dias_habiles_salta_fines_de_semana_y_festivos() -> None:
    # Consulta radicada el miércoles 2 de diciembre de 2026: el 8 es festivo.
    assert sumar_dias_habiles(date(2026, 12, 2), 10) == date(2026, 12, 17)
    # Semana Santa de 2026: jueves y viernes no cuentan.
    assert sumar_dias_habiles(date(2026, 3, 31), 3) == date(2026, 4, 7)
    # Radicada un sábado: el plazo cuenta desde el lunes.
    assert sumar_dias_habiles(date(2026, 12, 12), 1) == date(2026, 12, 14)
    # Cruce de año: 25 de diciembre y 1 de enero.
    assert sumar_dias_habiles(date(2026, 12, 24), 3) == date(2026, 12, 30)
    assert sumar_dias_habiles(date(2026, 12, 31), 1) == date(2027, 1, 4)
    assert sumar_dias_habiles(date(2026, 12, 2), 0) == date(2026, 12, 2)
    with pytest.raises(ValueError, match="negativos"):
        sumar_dias_habiles(date(2026, 12, 2), -1)


def test_dias_habiles_entre() -> None:
    desde = date(2026, 12, 2)
    assert dias_habiles_entre(desde, sumar_dias_habiles(desde, 10)) == 10
    assert dias_habiles_entre(desde, desde) == 0
    assert dias_habiles_entre(date(2026, 12, 17), desde) == -10
