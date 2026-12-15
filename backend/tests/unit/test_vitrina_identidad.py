"""Reglas puras de los datos nuevos de la página del conjunto, la página de venta y el tablero."""

from datetime import date

import pytest

from app.application.tablero import porcentaje_recaudo
from app.core.errores import DatosInvalidos
from app.domain.suscripciones import limpiar_url_demo
from app.domain.vitrina import (
    MAX_LEMA,
    limpiar_lema,
    limpiar_telefono_contacto,
    limpiar_whatsapp,
    validar_anio_construccion,
)


def test_lema_en_una_linea_y_vacio_lo_quita() -> None:
    assert limpiar_lema("  Vivir  bien,\n cerca de todo ") == "Vivir bien, cerca de todo"
    assert limpiar_lema("   ") is None
    assert limpiar_lema(None) is None
    assert limpiar_lema("a" * MAX_LEMA) == "a" * MAX_LEMA
    with pytest.raises(DatosInvalidos) as error:
        limpiar_lema("a" * (MAX_LEMA + 1))
    assert error.value.codigo == "LEMA_MUY_LARGO"


@pytest.mark.parametrize(
    ("entrada", "esperado"),
    [
        ("300 123 4567", "573001234567"),
        ("300-123-4567", "573001234567"),
        ("+57 (300) 123.4567", "573001234567"),
        ("573001234567", "573001234567"),
        ("+1 305 555 0100", "13055550100"),
        # Un fijo colombiano también recibe el 57.
        ("601 555 0000", "576015550000"),
        ("", None),
        (None, None),
    ],
)
def test_whatsapp_queda_en_solo_digitos_con_indicativo(
    entrada: str | None, esperado: str | None
) -> None:
    assert limpiar_whatsapp(entrada) == esperado


@pytest.mark.parametrize(
    "invalido",
    [
        "abc",
        "300 123 456x",
        "1234567",
        "+57 300 123 4567 999 9",
        "+3001234567",
        "+6015550000",
        "٣٠٠١٢٣٤٥٦٧",
    ],
)
def test_whatsapp_invalido(invalido: str) -> None:
    with pytest.raises(DatosInvalidos) as error:
        limpiar_whatsapp(invalido)
    assert error.value.codigo == "WHATSAPP_INVALIDO"


@pytest.mark.parametrize(
    ("entrada", "esperado"),
    [
        ("601 234 5678", "601 234 5678"),
        ("  +57 (300)  123-4567 ", "+57 (300) 123-4567"),
        ("6012345678 ext. 12", "6012345678 ext. 12"),
        ("601.234.5678 x9", "601.234.5678 x9"),
        ("", None),
        (None, None),
    ],
)
def test_telefono_de_contacto_valido(entrada: str | None, esperado: str | None) -> None:
    assert limpiar_telefono_contacto(entrada) == esperado


@pytest.mark.parametrize(
    "invalido",
    [
        "llámenos ya",
        "123",
        "abc1234567",
        "601 234 5678 o 300",
        "ext 1234567",
        "12 ext 345678",
        "٣٠٠١٢٣٤٥٦٧",
        "+57 300 123 4567 89 012",
    ],
)
def test_telefono_de_contacto_invalido(invalido: str) -> None:
    with pytest.raises(DatosInvalidos) as error:
        limpiar_telefono_contacto(invalido)
    assert error.value.codigo == "TELEFONO_INVALIDO"


def test_anio_de_construccion_entre_1900_y_el_anio_actual() -> None:
    hoy = date(2026, 12, 14)
    assert validar_anio_construccion(None, hoy) is None
    assert validar_anio_construccion(1900, hoy) == 1900
    assert validar_anio_construccion(2026, hoy) == 2026
    for invalido in (1899, 2027):
        with pytest.raises(DatosInvalidos) as error:
            validar_anio_construccion(invalido, hoy)
        assert error.value.codigo == "ANIO_CONSTRUCCION_INVALIDO"


def test_url_de_demostracion_solo_https() -> None:
    assert limpiar_url_demo("  https://calendly.com/tucasa/demo ") == (
        "https://calendly.com/tucasa/demo"
    )
    assert limpiar_url_demo("HTTPS://agenda.example.com/x") == "https://agenda.example.com/x"
    assert limpiar_url_demo("") is None
    assert limpiar_url_demo(None) is None
    for invalida in (
        "http://calendly.com/x",
        "calendly.com/x",
        "https://",
        "https://localhost/x",
        "https://agenda.example.com/una demo",
        "javascript:alert(1)",
        "https://agenda.example.com/" + "x" * 500,
    ):
        with pytest.raises(DatosInvalidos) as error:
            limpiar_url_demo(invalida)
        assert error.value.codigo == "URL_DEMO_INVALIDA", invalida


def test_porcentaje_de_recaudo_del_mes() -> None:
    assert porcentaje_recaudo(0, 0, 0) is None
    assert porcentaje_recaudo(3, 1_500_000, 500_000) == 33.3
    assert porcentaje_recaudo(2, 1_000_000, 1_000_000) == 100.0
    # Cuentas en cero (exoneradas): no hay nada pendiente.
    assert porcentaje_recaudo(1, 0, 0) == 100.0
