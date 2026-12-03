import uuid
from decimal import Decimal

from app.application.importacion import AccionFila, analizar_csv, propuestas_de
from app.domain.entidades import Unidad
from app.domain.enums import TipoUnidad


def _unidad(numero: str, coeficiente: str, activa: bool = True) -> Unidad:
    return Unidad(
        id=uuid.uuid4(),
        conjunto_id=uuid.uuid4(),
        torre_bloque="A",
        numero=numero,
        tipo=TipoUnidad.APARTAMENTO,
        coeficiente=Decimal(coeficiente),
        activa=activa,
    )


def test_punto_y_coma_coma_decimal_y_latin1() -> None:
    existente = _unidad("101", "50.0000")
    contenido = (
        "Torre;Número;Tipo;Coeficiente\nA;101;apartamento;40,5\nA;102;LOCAL;59,5\n"
    ).encode("latin-1")
    analisis = analizar_csv(contenido, [existente])
    assert analisis.valido
    assert [f.accion for f in analisis.filas] == [AccionFila.ACTUALIZAR, AccionFila.CREAR]
    assert analisis.suma_actual == Decimal("50.0000")
    assert analisis.suma_proyectada == Decimal("100.0000")
    propuestas, correcciones = propuestas_de(analisis)
    assert propuestas == [
        (f"unidad.{existente.id}.coeficiente", "40.5000"),
        ("unidad.nueva.A|102", {"tipo": "LOCAL", "coeficiente": "59.5000"}),
    ]
    assert correcciones == []


def test_errores_por_fila() -> None:
    contenido = (
        "﻿torre,numero,tipo,coeficiente\n"
        "A,,CASA,10\n"
        "A,1,BODEGA,10\n"
        "A,2,CASA,-1\n"
        "A,3,CASA,10\n"
        "A,3,CASA,10\n"
        "A,9,CASA,10\n"
    ).encode()
    analisis = analizar_csv(contenido, [_unidad("9", "10", activa=False)])
    assert not analisis.valido
    assert [f.linea for f in analisis.filas if f.accion == AccionFila.ERROR] == [2, 3, 4, 6, 7]
    assert analisis.filas[3].accion == AccionFila.CREAR


def test_encabezado_incompleto() -> None:
    analisis = analizar_csv(b"torre,numero\nA,1\n", [])
    assert analisis.errores_generales == ["Faltan columnas en el encabezado: tipo, coeficiente"]
    assert not analisis.valido
