"""Hoja de Excel 97-2003 (.xls), el formato que importan World Office y Helisa."""

import io
from collections.abc import Sequence
from datetime import date

import xlwt

from app.infrastructure.contabilidad.comun import FORMATO_FECHA

TIPO_XLS = "application/vnd.ms-excel"
type Celda = str | int | date | None


def hoja_xls(
    nombre_hoja: str, encabezados: Sequence[str], filas: Sequence[Sequence[Celda]]
) -> bytes:
    libro = xlwt.Workbook(encoding="utf-8")
    hoja = libro.add_sheet(nombre_hoja)
    estilo_fecha = xlwt.easyxf(num_format_str=FORMATO_FECHA)
    for columna, titulo in enumerate(encabezados):
        hoja.write(0, columna, titulo)
    for numero, fila in enumerate(filas, start=1):
        for columna, valor in enumerate(fila):
            if valor is None:
                continue
            if isinstance(valor, date):
                hoja.write(numero, columna, valor, estilo_fecha)
            else:
                hoja.write(numero, columna, valor)
    salida = io.BytesIO()
    libro.save(salida)
    return salida.getvalue()
