"""Calendario laboral de Colombia: festivos y días hábiles.

Los festivos se calculan para cada año, sin fechas guardadas:

- Fijos (Ley 51 de 1983 y Ley 35 de 1939): 1 de enero, 1 de mayo, 20 de julio, 7 de agosto,
  8 y 25 de diciembre.
- Trasladables al lunes siguiente (Ley 51 de 1983, «Ley Emiliani»): 6 de enero (Reyes),
  19 de marzo (San José), 29 de junio (San Pedro y San Pablo), 15 de agosto (Asunción),
  12 de octubre (Día de la Raza), 1 de noviembre (Todos los Santos) y 11 de noviembre
  (Independencia de Cartagena). Si caen en lunes se quedan en ese lunes.
- Según la Pascua (domingo de Resurrección, algoritmo gregoriano anónimo de Meeus/Jones/
  Butcher): Jueves y Viernes Santo (sin traslado), y la Ascensión (+39 días), el Corpus
  Christi (+60) y el Sagrado Corazón (+68), trasladados al lunes siguiente (+43, +64 y +71).

Un día hábil es de lunes a viernes y no festivo. Los plazos de la Ley 1581 de 2012 (consultas y
reclamos de los titulares) se cuentan en días hábiles desde el día siguiente a la radicación.
"""

from datetime import date, timedelta
from functools import lru_cache

_LUNES = 0
_SABADO = 5

# (mes, día) de los festivos que no se trasladan.
_FIJOS = ((1, 1), (5, 1), (7, 20), (8, 7), (12, 8), (12, 25))
# (mes, día) de los festivos que se trasladan al lunes siguiente.
_TRASLADABLES = ((1, 6), (3, 19), (6, 29), (8, 15), (10, 12), (11, 1), (11, 11))
# Días después del domingo de Pascua: sin traslado y ya trasladados al lunes.
_PASCUA_FIJOS = (-3, -2)
_PASCUA_LUNES = (43, 64, 71)


def domingo_de_pascua(anio: int) -> date:
    """Domingo de Resurrección del calendario gregoriano (Meeus/Jones/Butcher)."""
    a = anio % 19
    b, c = divmod(anio, 100)
    d, e = divmod(b, 4)
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    m = (32 + 2 * e + 2 * i - h - k) % 7
    n = (a + 11 * h + 22 * m) // 451
    mes, dia = divmod(h + m - 7 * n + 114, 31)
    return date(anio, mes, dia + 1)


def _lunes_siguiente(fecha: date) -> date:
    """El mismo día si es lunes; si no, el lunes siguiente."""
    return fecha + timedelta(days=(_LUNES - fecha.weekday()) % 7)


@lru_cache(maxsize=64)
def festivos(anio: int) -> frozenset[date]:
    """Festivos nacionales de Colombia en el año."""
    pascua = domingo_de_pascua(anio)
    dias = {date(anio, mes, dia) for mes, dia in _FIJOS}
    dias.update(_lunes_siguiente(date(anio, mes, dia)) for mes, dia in _TRASLADABLES)
    dias.update(pascua + timedelta(days=n) for n in (*_PASCUA_FIJOS, *_PASCUA_LUNES))
    return frozenset(dias)


def es_habil(fecha: date) -> bool:
    return fecha.weekday() < _SABADO and fecha not in festivos(fecha.year)


def sumar_dias_habiles(desde: date, dias: int) -> date:
    """Fecha del día hábil número ``dias`` contado desde el día siguiente a ``desde``."""
    if dias < 0:
        raise ValueError("Los días hábiles a sumar no pueden ser negativos")
    fecha = desde
    contados = 0
    while contados < dias:
        fecha += timedelta(days=1)
        if es_habil(fecha):
            contados += 1
    return fecha


def dias_habiles_entre(desde: date, hasta: date) -> int:
    """Días hábiles después de ``desde`` y hasta ``hasta`` inclusive (negativo si ``hasta`` es
    anterior: cuántos hábiles han pasado desde ``hasta``)."""
    if hasta < desde:
        return -dias_habiles_entre(hasta, desde)
    return sum(1 for n in range(1, (hasta - desde).days + 1) if es_habil(desde + timedelta(days=n)))
