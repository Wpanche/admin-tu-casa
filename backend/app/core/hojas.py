"""Hojas de cálculo: celdas seguras al exportar, lectura de archivos de carga (Excel o CSV)
y plantillas de Excel para llenar."""

import csv
import io
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal

from app.core.errores import DatosInvalidos

# Excel, LibreOffice y Google Sheets interpretan como fórmula un texto que empieza así.
_INICIO_FORMULA = ("=", "+", "-", "@", "\t", "\r")


def texto_celda(valor: str | None) -> str:
    """Neutraliza la inyección de fórmulas: antepone un apóstrofo al texto que una hoja de
    cálculo ejecutaría. Solo para celdas de texto; los valores numéricos se escriben como
    números para que sigan sumándose."""
    if not valor:
        return ""
    return f"'{valor}" if valor.startswith(_INICIO_FORMULA) else valor


# -- lectura y plantillas de hojas de carga ------------------------------------------------

_FIRMA_XLSX = b"PK\x03\x04"
_TIPO_XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
_HOJA_DATOS = "Datos"
_HOJA_LISTAS = "Listas"
_HOJA_INSTRUCCIONES = "Instrucciones"
_ANCHO_MINIMO = 14


def tipo_xlsx() -> str:
    return _TIPO_XLSX


def _texto_de(valor: object) -> str:
    if valor is None:
        return ""
    if isinstance(valor, datetime):
        return valor.date().isoformat()
    if isinstance(valor, date):
        return valor.isoformat()
    if isinstance(valor, bool):
        return "SI" if valor else "NO"
    if isinstance(valor, float):
        return str(int(valor)) if valor.is_integer() else format(Decimal(repr(valor)), "f")
    return str(valor).strip()


def _decodificar(contenido: bytes) -> str:
    try:
        return contenido.decode("utf-8-sig")
    except UnicodeDecodeError:
        # Excel en Windows guarda los CSV en Windows-1252.
        return contenido.decode("cp1252", errors="replace")


def _filas_csv(contenido: bytes) -> list[list[str]]:
    texto = _decodificar(contenido)
    primera = texto.split("\n", 1)[0]
    separador = ";" if primera.count(";") > primera.count(",") else ","
    lector = csv.reader(io.StringIO(texto), delimiter=separador)
    return [[c.strip() for c in fila] for fila in lector]


def _filas_xlsx(contenido: bytes) -> list[list[str]]:
    from openpyxl import load_workbook  # noqa: PLC0415 - solo se carga al leer Excel

    try:
        libro = load_workbook(io.BytesIO(contenido), read_only=True, data_only=True)
    except Exception as error:
        raise DatosInvalidos("EXCEL_INVALIDO", "No se pudo leer el archivo de Excel") from error
    try:
        hoja = libro[_HOJA_DATOS] if _HOJA_DATOS in libro.sheetnames else libro.worksheets[0]
        filas = [[_texto_de(c) for c in fila] for fila in hoja.iter_rows(values_only=True)]
    finally:
        libro.close()
    while filas and not any(filas[-1]):
        filas.pop()
    return filas


def filas_de_hoja(contenido: bytes) -> list[list[str]]:
    """Filas de texto de un archivo de carga: Excel (.xlsx, hoja «Datos» o la primera) o CSV
    (coma o punto y coma). La primera fila es el encabezado."""
    if contenido.startswith(_FIRMA_XLSX):
        return _filas_xlsx(contenido)
    return _filas_csv(contenido)


@dataclass(frozen=True, slots=True)
class ColumnaPlantilla:
    """Columna de una plantilla de carga. `opciones` crea una lista desplegable en Excel."""

    nombre: str
    ayuda: str
    opciones: tuple[str, ...] = ()
    texto: bool = True
    ancho: int = _ANCHO_MINIMO


def libro_plantilla(
    columnas: Sequence[ColumnaPlantilla],
    instrucciones: Sequence[str],
    filas: Sequence[Sequence[str]] = (),
    max_filas: int = 5000,
) -> bytes:
    """Libro de Excel listo para llenar: hoja «Datos» con encabezado fijo, listas
    desplegables y celdas de texto (para que Excel no borre ceros a la izquierda), y una hoja
    «Instrucciones». `filas` precarga datos reales (p. ej. las unidades ya registradas)."""
    from openpyxl import Workbook  # noqa: PLC0415 - solo se carga al generar Excel
    from openpyxl.styles import Font, PatternFill  # noqa: PLC0415
    from openpyxl.utils import get_column_letter  # noqa: PLC0415
    from openpyxl.worksheet.datavalidation import DataValidation  # noqa: PLC0415

    libro = Workbook()
    datos = libro.worksheets[0]
    datos.title = _HOJA_DATOS
    listas = libro.create_sheet(_HOJA_LISTAS)
    listas.sheet_state = "hidden"
    guia = libro.create_sheet(_HOJA_INSTRUCCIONES)

    negrita = Font(bold=True)
    relleno = PatternFill("solid", fgColor="E8F0E8")
    ultima = max_filas + 1
    columna_lista = 0
    for indice, columna in enumerate(columnas, start=1):
        letra = get_column_letter(indice)
        celda = datos.cell(row=1, column=indice, value=columna.nombre)
        celda.font = negrita
        celda.fill = relleno
        datos.column_dimensions[letra].width = max(columna.ancho, len(columna.nombre) + 4)
        if columna.texto:
            # Formato de texto en toda la columna: Excel no quita ceros a la izquierda.
            datos.column_dimensions[letra].number_format = "@"
        if columna.opciones:
            columna_lista += 1
            letra_lista = get_column_letter(columna_lista)
            for posicion, opcion in enumerate(columna.opciones, start=1):
                listas.cell(row=posicion, column=columna_lista, value=texto_celda(opcion))
            validacion = DataValidation(
                type="list",
                formula1=f"={_HOJA_LISTAS}!${letra_lista}$1:${letra_lista}${len(columna.opciones)}",
                allow_blank=True,
                showErrorMessage=True,
                errorTitle="Valor no válido",
                error="Elige un valor de la lista.",
            )
            datos.add_data_validation(validacion)
            validacion.add(f"{letra}2:{letra}{ultima}")
    for numero_fila, fila in enumerate(filas, start=2):
        for indice, valor in enumerate(fila, start=1):
            celda = datos.cell(row=numero_fila, column=indice, value=texto_celda(valor) or None)
            if columnas[indice - 1].texto:
                celda.number_format = "@"
    datos.freeze_panes = "A2"

    guia.column_dimensions["A"].width = 24
    guia.column_dimensions["B"].width = 90
    guia.cell(row=1, column=1, value="Cómo llenar esta plantilla").font = negrita
    fila_guia = 2
    for texto in instrucciones:
        guia.cell(row=fila_guia, column=1, value=texto_celda(texto))
        fila_guia += 1
    fila_guia += 1
    guia.cell(row=fila_guia, column=1, value="Columna").font = negrita
    guia.cell(row=fila_guia, column=2, value="Qué escribir").font = negrita
    for columna in columnas:
        fila_guia += 1
        guia.cell(row=fila_guia, column=1, value=columna.nombre)
        guia.cell(row=fila_guia, column=2, value=texto_celda(columna.ayuda))

    salida = io.BytesIO()
    libro.save(salida)
    return salida.getvalue()
