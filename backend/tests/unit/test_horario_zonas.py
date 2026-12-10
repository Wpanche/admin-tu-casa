"""Horarios de zonas y franjas de reserva que pasan la medianoche."""

from datetime import date, time

import pytest

from app.domain.comunidad import dentro_del_horario, duracion_minutos, fecha_fin


@pytest.mark.parametrize(
    ("inicio", "fin", "minutos"),
    [
        (time(10), time(12), 120),
        (time(22), time(2), 240),
        (time(6), time(3), 21 * 60),
        (time(6), time(6), 24 * 60),
        (time(23, 30), time(0), 30),
    ],
)
def test_duracion(inicio: time, fin: time, minutos: int) -> None:
    assert duracion_minutos(inicio, fin) == minutos


@pytest.mark.parametrize(
    ("inicio", "fin", "cabe"),
    [
        (time(10), time(12), True),
        (time(22), time(2), True),
        (time(1), time(3), True),
        (time(6), time(3), True),
        (time(5), time(7), False),  # empieza antes de abrir
        (time(2), time(4), False),  # termina después de cerrar
        (time(3), time(5), False),  # zona cerrada
    ],
)
def test_horario_que_cierra_al_dia_siguiente(inicio: time, fin: time, cabe: bool) -> None:
    assert dentro_del_horario(time(6), time(3), inicio, fin) is cabe


def test_horario_del_mismo_dia_no_admite_pasar_la_medianoche() -> None:
    assert dentro_del_horario(time(8), time(22), time(20), time(22))
    assert not dentro_del_horario(time(8), time(22), time(21), time(1))
    assert not dentro_del_horario(time(8), time(22), time(7), time(9))


def test_zona_abierta_todo_el_dia() -> None:
    assert dentro_del_horario(time(0), time(0), time(22), time(4))


def test_fecha_fin() -> None:
    assert fecha_fin(date(2026, 12, 31), time(22), time(2)) == date(2027, 1, 1)
    assert fecha_fin(date(2026, 12, 31), time(10), time(12)) == date(2026, 12, 31)
