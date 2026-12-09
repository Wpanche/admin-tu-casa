import io

import pytest
from openpyxl import Workbook, load_workbook

from app.core.errores import DatosInvalidos
from app.core.hojas import ColumnaPlantilla, filas_de_hoja, libro_plantilla


def _xlsx(filas: list[list[object]]) -> bytes:
    libro = Workbook()
    hoja = libro.worksheets[0]
    for fila in filas:
        hoja.append(fila)
    salida = io.BytesIO()
    libro.save(salida)
    return salida.getvalue()


def test_lee_excel_con_numeros_y_vacios() -> None:
    contenido = _xlsx(
        [["torre", "numero", "coeficiente"], [None, 101, 0.8532], [], ["B", "007", 1.0]]
    )
    assert filas_de_hoja(contenido) == [
        ["torre", "numero", "coeficiente"],
        ["", "101", "0.8532"],
        ["", "", ""],
        ["B", "007", "1"],
    ]


def test_lee_csv_con_punto_y_coma_y_windows_1252() -> None:
    contenido = "Torre;Número\nA;101\n".encode("cp1252")
    assert filas_de_hoja(contenido) == [["Torre", "Número"], ["A", "101"]]


def test_excel_danado() -> None:
    with pytest.raises(DatosInvalidos):
        filas_de_hoja(b"PK\x03\x04no es un libro")


def test_plantilla_trae_encabezado_listas_e_instrucciones() -> None:
    columnas = (
        ColumnaPlantilla("codigo", "Código"),
        ColumnaPlantilla("tipo", "Elige", opciones=("CARRO", "MOTO")),
    )
    contenido = libro_plantilla(columnas, ("Llena la hoja Datos.",), [("=A1", "CARRO")])
    libro = load_workbook(io.BytesIO(contenido))
    assert libro.sheetnames == ["Datos", "Listas", "Instrucciones"]
    datos = libro["Datos"]
    assert [c.value for c in datos[1]] == ["codigo", "tipo"]
    # El texto que parece fórmula se neutraliza.
    assert datos["A2"].value == "'=A1"
    assert libro["Listas"].sheet_state == "hidden"
    assert [libro["Listas"].cell(row=i, column=1).value for i in (1, 2)] == ["CARRO", "MOTO"]
    validaciones = datos.data_validations.dataValidation
    assert len(validaciones) == 1
    assert str(validaciones[0].sqref) == "B2:B5001"
    # Lo que devuelve la plantilla se vuelve a leer como filas.
    assert filas_de_hoja(contenido)[0] == ["codigo", "tipo"]
