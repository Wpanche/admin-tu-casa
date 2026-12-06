"""Lectura de extractos bancarios (créditos y débitos) y archivos de recaudo (créditos).

- Tabulares (CSV o Excel): la fila de encabezados se busca por nombre de columna. Para
  Bancolombia y Davivienda se reconocen los nombres usuales de sus exportaciones; para un
  formato genérico, quien importa indica qué columna es cada dato. Los nombres reconocidos
  deben validarse con archivos reales de cada banco: si un archivo no los trae, se usa el
  formato genérico con el mapeo de columnas.
- Recaudo referenciado: estándar Asobancaria 2001, registros de ancho fijo (162 posiciones):
  01 encabezado de archivo, 05 encabezado de lote, 06 detalle, 08 control de lote y
  09 control de archivo. El valor del detalle trae 12 enteros y 2 decimales.
"""

import csv
import hashlib
import io
import re
import unicodedata
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from app.core.errores import DatosInvalidos
from app.domain.cartera import LineaExtracto
from app.domain.enums import FormatoExtracto, NaturalezaMovimiento

_MAX_FILAS_ENCABEZADO = 30
_FORMATOS_FECHA = ("%d/%m/%Y", "%Y-%m-%d", "%Y/%m/%d", "%d-%m-%Y", "%Y%m%d", "%d/%m/%y")
_DECIMALES = 2
_MILES = 3


def _normalizar(texto: str) -> str:
    sin_tildes = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", " ", sin_tildes.lower()).strip()


@dataclass(frozen=True, slots=True)
class MapeoColumnas:
    """Nombres de las columnas (como vienen en el archivo) para el formato genérico."""

    fecha: str
    valor: str
    descripcion: str | None = None
    referencia: str | None = None
    debito: str | None = None


# Nombres usuales en las exportaciones de cada banco (normalizados, sin tildes).
_ALIAS_BANCO = {
    "fecha": ("fecha", "fecha movimiento", "fecha transaccion", "fecha de transaccion"),
    "descripcion": ("descripcion", "concepto", "transaccion", "detalle", "descripcion movimiento"),
    "referencia": ("referencia", "referencia 1", "documento", "dcto", "numero documento"),
    "valor": ("valor", "credito", "creditos", "valor credito", "abono", "abonos"),
    "debito": ("debito", "debitos", "valor debito", "cargo", "cargos"),
}


def decodificar(contenido: bytes) -> str:
    for codificacion in ("utf-8-sig", "cp1252"):
        try:
            return contenido.decode(codificacion)
        except UnicodeDecodeError:
            continue
    raise DatosInvalidos("CODIFICACION_INVALIDA", "No se pudo leer el archivo como texto")


def valor_pesos(texto: str) -> int | None:
    """Convierte '1.234.567,89', '1,234,567.89', '$ 1234567' o '-50.000' a pesos enteros."""
    limpio = re.sub(r"[^0-9,.\-]", "", texto.strip())
    if not limpio or limpio in {"-", ".", ","}:
        return None
    negativo = limpio.startswith("-")
    limpio = limpio.lstrip("-")
    if "," in limpio and "." in limpio:
        decimal = "," if limpio.rfind(",") > limpio.rfind(".") else "."
        miles = "." if decimal == "," else ","
        limpio = limpio.replace(miles, "").replace(decimal, ".")
    elif "," in limpio or "." in limpio:
        separador = "," if "," in limpio else "."
        partes = limpio.split(separador)
        if len(partes) == 2 and len(partes[1]) <= _DECIMALES:  # noqa: PLR2004
            limpio = f"{partes[0]}.{partes[1]}"
        elif all(len(p) == _MILES for p in partes[1:]):
            limpio = "".join(partes)
        else:
            return None
    try:
        numero = Decimal(limpio)
    except InvalidOperation:
        return None
    pesos = int(numero.quantize(Decimal(1), rounding=ROUND_HALF_UP))
    return -pesos if negativo else pesos


def fecha_texto(texto: str) -> date | None:
    limpio = texto.strip().split(" ")[0]
    for formato in _FORMATOS_FECHA:
        try:
            return datetime.strptime(limpio, formato).date()
        except ValueError:
            continue
    return None


def _celda(valor: object) -> str:
    if valor is None:
        return ""
    if isinstance(valor, datetime):
        return valor.date().isoformat()
    if isinstance(valor, date):
        return valor.isoformat()
    if isinstance(valor, float) and valor.is_integer():
        return str(int(valor))
    return str(valor).strip()


def filas_csv(contenido: bytes) -> list[list[str]]:
    texto = decodificar(contenido)
    muestra = texto[:4096]
    separador = max((";", ",", "\t", "|"), key=muestra.count)
    return [
        [c.strip() for c in fila] for fila in csv.reader(io.StringIO(texto), delimiter=separador)
    ]


def filas_excel(contenido: bytes) -> list[list[str]]:
    from openpyxl import load_workbook  # noqa: PLC0415 - solo se carga al leer Excel

    try:
        libro = load_workbook(io.BytesIO(contenido), read_only=True, data_only=True)
    except Exception as error:
        raise DatosInvalidos("EXCEL_INVALIDO", "No se pudo leer el archivo de Excel") from error
    try:
        hoja = libro.worksheets[0]
        return [[_celda(c) for c in fila] for fila in hoja.iter_rows(values_only=True)]
    finally:
        libro.close()


def _indices(encabezado: Sequence[str], alias: dict[str, tuple[str, ...]]) -> dict[str, int]:
    normalizados = [_normalizar(c) for c in encabezado]
    indices: dict[str, int] = {}
    for campo, nombres in alias.items():
        for nombre in nombres:
            if nombre in normalizados:
                indices[campo] = normalizados.index(nombre)
                break
    return indices


def _alias_de(mapeo: MapeoColumnas | None) -> dict[str, tuple[str, ...]]:
    if mapeo is None:
        return _ALIAS_BANCO
    campos = {
        "fecha": mapeo.fecha,
        "valor": mapeo.valor,
        "descripcion": mapeo.descripcion,
        "referencia": mapeo.referencia,
        "debito": mapeo.debito,
    }
    return {campo: (_normalizar(nombre),) for campo, nombre in campos.items() if nombre}


def leer_tabular(
    filas: Sequence[Sequence[str]], mapeo: MapeoColumnas | None
) -> list[LineaExtracto]:
    """Movimientos de una tabla. Si el archivo trae columna de débitos, un valor en ella es
    una salida; si trae una sola columna de valor, un valor negativo es una salida. Las filas
    sin fecha o con valor cero se ignoran."""
    alias = _alias_de(mapeo)
    inicio = None
    indices: dict[str, int] = {}
    for posicion, fila in enumerate(filas[:_MAX_FILAS_ENCABEZADO]):
        indices = _indices(fila, alias)
        if "fecha" in indices and "valor" in indices:
            inicio = posicion + 1
            break
    if inicio is None:
        raise DatosInvalidos(
            "ENCABEZADOS_NO_RECONOCIDOS",
            "No se encontraron las columnas de fecha y valor; usa el formato genérico e indica "
            "los nombres de las columnas",
        )

    def campo(fila: Sequence[str], nombre: str) -> str:
        indice = indices.get(nombre)
        return fila[indice].strip() if indice is not None and indice < len(fila) else ""

    lineas: list[LineaExtracto] = []
    for fila in filas[inicio:]:
        fecha = fecha_texto(campo(fila, "fecha"))
        if fecha is None:
            continue
        valor = valor_pesos(campo(fila, "valor")) or 0
        debito = abs(valor_pesos(campo(fila, "debito")) or 0) if "debito" in indices else 0
        if debito > 0:
            naturaleza, monto = NaturalezaMovimiento.DEBITO, debito
        elif valor < 0:
            naturaleza, monto = NaturalezaMovimiento.DEBITO, -valor
        elif valor > 0:
            naturaleza, monto = NaturalezaMovimiento.CREDITO, valor
        else:
            continue
        lineas.append(
            LineaExtracto(
                fecha=fecha,
                valor=monto,
                descripcion=campo(fila, "descripcion")[:300],
                referencia=campo(fila, "referencia")[:100] or None,
                referencia_unidad=None,
                naturaleza=naturaleza,
            )
        )
    return lineas


# -- Asobancaria 2001 -------------------------------------------------------------------------

_ANCHO_ASOBANCARIA = 162


@dataclass(frozen=True, slots=True)
class ArchivoRecaudo:
    nit: str
    fecha_recaudo: date
    lineas: list[LineaExtracto]


def _entero(texto: str, campo: str) -> int:
    if not texto.isdigit():
        raise DatosInvalidos("ARCHIVO_RECAUDO_INVALIDO", f"Valor no numérico en {campo}")
    return int(texto)


def leer_asobancaria(contenido: bytes) -> ArchivoRecaudo:
    registros = [r.rstrip("\r") for r in decodificar(contenido).split("\n") if r.strip()]
    if not registros or not registros[0].startswith("01"):
        raise DatosInvalidos("ARCHIVO_RECAUDO_INVALIDO", "Falta el registro de encabezado (01)")
    encabezado = registros[0]
    nit = encabezado[2:12].lstrip("0")
    fecha = fecha_texto(encabezado[12:20])
    if fecha is None:
        raise DatosInvalidos("ARCHIVO_RECAUDO_INVALIDO", "Fecha de recaudo inválida")
    lineas: list[LineaExtracto] = []
    total_detalle = 0
    control: tuple[int, int] | None = None
    for numero, registro in enumerate(registros, start=1):
        if len(registro) > _ANCHO_ASOBANCARIA:
            raise DatosInvalidos(
                "ARCHIVO_RECAUDO_INVALIDO",
                f"Línea {numero}: más de {_ANCHO_ASOBANCARIA} posiciones",
            )
        tipo = registro[:2]
        if tipo == "06":
            referencia = registro[2:50].strip().lstrip("0")
            centavos = _entero(registro[50:64], f"el valor de la línea {numero}")
            total_detalle += centavos
            pesos = int((Decimal(centavos) / 100).quantize(Decimal(1), rounding=ROUND_HALF_UP))
            operacion = registro[68:74].strip()
            autorizacion = registro[74:80].strip()
            if pesos <= 0:
                continue
            lineas.append(
                LineaExtracto(
                    fecha=fecha,
                    valor=pesos,
                    descripcion=f"Recaudo referenciado {referencia}".strip(),
                    referencia=" ".join(x for x in (operacion, autorizacion) if x) or None,
                    referencia_unidad=referencia or None,
                )
            )
        elif tipo == "09":
            control = (
                _entero(registro[2:11], "el total de registros"),
                _entero(registro[11:29], "el valor total"),
            )
    if control is None:
        raise DatosInvalidos(
            "ARCHIVO_RECAUDO_INCOMPLETO",
            "El archivo no trae el registro de control (09); puede estar incompleto",
        )
    detalles = sum(1 for r in registros if r.startswith("06"))
    if control != (detalles, total_detalle):
        raise DatosInvalidos(
            "ARCHIVO_RECAUDO_INCONSISTENTE",
            "Los totales de control no coinciden con los registros de detalle",
        )
    return ArchivoRecaudo(nit=nit, fecha_recaudo=fecha, lineas=lineas)


def leer(
    formato: FormatoExtracto, contenido: bytes, mapeo: MapeoColumnas | None
) -> list[LineaExtracto]:
    if formato == FormatoExtracto.RECAUDO_REFERENCIADO:
        return leer_asobancaria(contenido).lineas
    if formato == FormatoExtracto.GENERICO_CSV and mapeo is None:
        raise DatosInvalidos("MAPEO_REQUERIDO", "Indica las columnas de fecha y valor")
    filas = filas_excel(contenido) if es_excel(contenido) else filas_csv(contenido)
    return leer_tabular(filas, mapeo if formato == FormatoExtracto.GENERICO_CSV else None)


def es_excel(contenido: bytes) -> bool:
    return contenido.startswith(b"PK\x03\x04")


def huellas(formato: FormatoExtracto, lineas: Sequence[LineaExtracto]) -> list[str]:
    """Huella por línea: dos líneas idénticas en el mismo archivo se distinguen por su orden,
    y la misma línea en otro archivo (extractos traslapados) se reconoce como repetida. Los
    débitos llevan su naturaleza en la huella; los créditos conservan la huella de siempre."""
    vistas: Counter[tuple[object, ...]] = Counter()
    resultado = []
    for linea in lineas:
        clave: tuple[object, ...] = (
            formato.value,
            linea.fecha,
            linea.valor,
            linea.descripcion,
            linea.referencia,
        )
        if linea.naturaleza == NaturalezaMovimiento.DEBITO:
            clave = (*clave, linea.naturaleza.value)
        vistas[clave] += 1
        texto = "|".join(str(p) for p in (*clave, vistas[clave]))
        resultado.append(hashlib.sha256(texto.encode()).hexdigest())
    return resultado


def referencia_en(texto: str, referencias: dict[str, object]) -> str | None:
    """Referencia de unidad que aparece como número completo dentro del texto."""
    for token in re.findall(r"\d+", texto):
        candidato = str(token).lstrip("0")
        if candidato in referencias:
            return candidato
    return None
