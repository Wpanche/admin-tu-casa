"""Lectores de extractos y eventos de entrega de SES."""

import json
from datetime import date

import pytest

from app.application.eventos_correo import interpretar
from app.application.lectores_extracto import (
    MapeoColumnas,
    filas_csv,
    huellas,
    leer_asobancaria,
    leer_tabular,
    valor_pesos,
)
from app.core.errores import DatosInvalidos
from app.domain.enums import EstadoCorreo, FormatoExtracto


@pytest.mark.parametrize(
    ("texto", "esperado"),
    [
        ("1.234.567,89", 1_234_568),
        ("1,234,567.49", 1_234_567),
        ("$ 150.000", 150_000),
        ("150000", 150_000),
        ("-80.000,00", -80_000),
        ("12,5", 13),
        ("", None),
        ("1.23.4", None),
    ],
)
def test_valor_pesos(texto: str, esperado: int | None) -> None:
    assert valor_pesos(texto) == esperado


def test_tabular_toma_solo_creditos_y_busca_encabezado() -> None:
    contenido = (
        "Extracto de cuenta\n\nFECHA;DESCRIPCIÓN;REFERENCIA;DÉBITO;CRÉDITO\n"
        "01/12/2026;CUOTA ;ABC;;200.000,00\n"
        "02/12/2026;COMISION;;9.900,00;\n"
        "sin fecha;;;;1000\n"
    ).encode("cp1252")
    lineas = leer_tabular(filas_csv(contenido), None)
    assert [(linea.fecha, linea.valor) for linea in lineas] == [(date(2026, 12, 1), 200_000)]


def test_tabular_generico_con_mapeo() -> None:
    contenido = b"Dia,Monto,Detalle\n2026-12-05,50000,Pago 101\n"
    mapeo = MapeoColumnas(fecha="Dia", valor="Monto", descripcion="Detalle")
    lineas = leer_tabular(filas_csv(contenido), mapeo)
    assert lineas[0].descripcion == "Pago 101"
    with pytest.raises(DatosInvalidos):
        leer_tabular(filas_csv(contenido), None)


def _asobancaria(valor_centavos: int, control: int) -> bytes:
    registros = [
        f"01{'900123456'.zfill(10)}20261201007",
        "05" + "1".zfill(13) + "0001",
        f"06{'0000187'.zfill(48)}{valor_centavos:014d}0101000123000456",
        f"09{1:09d}{control:018d}",
    ]
    return "\n".join(r.ljust(162) for r in registros).encode()


def test_asobancaria_valida_control() -> None:
    archivo = leer_asobancaria(_asobancaria(60_600_050, 60_600_050))
    assert archivo.nit == "900123456"
    linea = archivo.lineas[0]
    assert (linea.valor, linea.referencia_unidad, linea.fecha) == (
        606_001,
        "187",
        date(2026, 12, 1),
    )
    with pytest.raises(DatosInvalidos):
        leer_asobancaria(_asobancaria(60_600_050, 1))


def test_huellas_distinguen_lineas_repetidas_del_mismo_archivo() -> None:
    contenido = b"Fecha;Valor\n01/12/2026;1000\n01/12/2026;1000\n"
    lineas = leer_tabular(filas_csv(contenido), None)
    primera, segunda = huellas(FormatoExtracto.BANCOLOMBIA, lineas)
    assert primera != segunda
    assert huellas(FormatoExtracto.BANCOLOMBIA, lineas[:1]) == [primera]


def test_evento_ses_por_sns() -> None:
    evento = {
        "eventType": "Bounce",
        "mail": {"messageId": "abc"},
        "bounce": {
            "bounceType": "Permanent",
            "bouncedRecipients": [{"diagnosticCode": "550 usuario no existe"}],
        },
    }
    cuerpo = json.dumps({"Type": "Notification", "Message": json.dumps(evento)})
    assert interpretar(cuerpo) == ("abc", EstadoCorreo.REBOTADO, "Permanent: 550 usuario no existe")
    assert interpretar(json.dumps({"eventType": "Open", "mail": {"messageId": "x"}})) is None
    assert interpretar("no es json") is None
