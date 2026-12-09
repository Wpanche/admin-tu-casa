import io
import uuid
from decimal import Decimal

from app.application.importacion import (
    AccionFila,
    analizar_archivo,
    plantilla_unidades,
    propuestas_de,
)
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
    analisis = analizar_archivo(contenido, [existente])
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
    analisis = analizar_archivo(contenido, [_unidad("9", "10", activa=False)])
    assert not analisis.valido
    assert [f.linea for f in analisis.filas if f.accion == AccionFila.ERROR] == [2, 3, 4, 6, 7]
    assert analisis.filas[3].accion == AccionFila.CREAR


def test_encabezado_incompleto() -> None:
    analisis = analizar_archivo(b"torre,numero\nA,1\n", [])
    assert analisis.errores_generales == ["Faltan columnas en el encabezado: tipo, coeficiente"]
    assert not analisis.valido


def test_excel_de_la_plantilla_con_unidades_registradas() -> None:
    from openpyxl import load_workbook  # noqa: PLC0415

    existente = _unidad("101", "40.0000")
    contenido = plantilla_unidades([existente, _unidad("999", "1", activa=False)])
    libro = load_workbook(io.BytesIO(contenido))
    hoja = libro["Datos"]
    assert [c.value for c in hoja[2]] == ["A", "101", "APARTAMENTO", "40.0000"]
    assert hoja.max_row == 2
    hoja.append(["A", "102", "LOCAL", 60])
    salida = io.BytesIO()
    libro.save(salida)
    analisis = analizar_archivo(salida.getvalue(), [existente])
    assert analisis.valido
    assert [f.accion for f in analisis.filas] == [AccionFila.SIN_CAMBIOS, AccionFila.CREAR]
    assert analisis.suma_proyectada == Decimal("100.0000")
