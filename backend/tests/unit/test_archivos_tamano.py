"""El mensaje del tamaño máximo de un archivo dice el límite real."""

import pytest

from app.application.archivos import tamano_legible


@pytest.mark.parametrize(
    ("cantidad", "esperado"),
    [
        (10_000_000, "10 MB"),
        (1_500_000, "1,5 MB"),
        (1_000_000, "1 MB"),
        (200_000, "200 KB"),
        (500, "1 KB"),
    ],
)
def test_tamano_legible(cantidad: int, esperado: str) -> None:
    assert tamano_legible(cantidad) == esperado
