"""Importación de unidades desde un archivo de Excel (.xlsx) o CSV.

Columnas (encabezado obligatorio, en cualquier orden): torre, numero, tipo, coeficiente.
La plantilla de Excel trae el encabezado, la lista de tipos y las unidades ya registradas.
En CSV se aceptan coma o punto y coma como separador; en ambos, coma decimal. La vista
previa valida fila por fila; al confirmar, las altas y los coeficientes pasan por el motor
de configuración y las correcciones de tipo se aplican directamente.
"""

import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from enum import StrEnum

from app.application.configuracion.coeficientes import (
    SEPARADOR_UBICACION,
    etiqueta_unidad,
    parametro_nueva,
    suma_coeficientes,
)
from app.application.configuracion.secciones import coeficiente
from app.core.errores import DatosInvalidos, ErrorDominio
from app.core.hojas import ColumnaPlantilla, filas_de_hoja, libro_plantilla
from app.domain.entidades import Unidad
from app.domain.enums import TipoUnidad

MAX_FILAS = 5000
COLUMNAS = ("torre", "numero", "tipo", "coeficiente")
MAX_LARGO = 40


class AccionFila(StrEnum):
    CREAR = "CREAR"
    ACTUALIZAR = "ACTUALIZAR"
    SIN_CAMBIOS = "SIN_CAMBIOS"
    ERROR = "ERROR"


@dataclass(frozen=True, slots=True)
class FilaImportacion:
    linea: int
    torre: str
    numero: str
    tipo: str
    coeficiente: str
    accion: AccionFila
    errores: tuple[str, ...]
    unidad: Unidad | None = None


@dataclass(frozen=True, slots=True)
class AnalisisImportacion:
    filas: list[FilaImportacion]
    suma_actual: Decimal
    suma_proyectada: Decimal
    errores_generales: list[str] = field(default_factory=list)

    @property
    def valido(self) -> bool:
        return not self.errores_generales and all(f.accion != AccionFila.ERROR for f in self.filas)


def _normalizar(nombre: str) -> str:
    sin_tildes = unicodedata.normalize("NFKD", nombre).encode("ascii", "ignore").decode()
    return sin_tildes.strip().lower()


def _validar_fila(
    valores: dict[str, str], existente: Unidad | None, vistas: set[tuple[str, str]]
) -> tuple[TipoUnidad | None, Decimal | None, list[str]]:
    errores: list[str] = []
    torre, numero = valores["torre"], valores["numero"]
    if not numero:
        errores.append("El número es obligatorio")
    if len(torre) > MAX_LARGO or len(numero) > MAX_LARGO:
        errores.append(f"Torre y número admiten máximo {MAX_LARGO} caracteres")
    if SEPARADOR_UBICACION in torre or SEPARADOR_UBICACION in numero:
        errores.append(f"Torre y número no admiten el carácter «{SEPARADOR_UBICACION}»")
    if (torre, numero) in vistas:
        errores.append(f"La unidad {etiqueta_unidad(torre, numero)} está repetida en el archivo")
    vistas.add((torre, numero))
    tipo: TipoUnidad | None = None
    try:
        tipo = TipoUnidad(valores["tipo"].upper())
    except ValueError:
        errores.append("Tipo inválido; use " + ", ".join(t.value for t in TipoUnidad))
    coef: Decimal | None = None
    try:
        coef = coeficiente("coeficiente", valores["coeficiente"])
    except ErrorDominio as error:
        errores.append(error.mensaje.removeprefix("coeficiente: ").capitalize())
    if existente is not None and not existente.activa:
        errores.append("La unidad existe pero está dada de baja; reactívala primero")
    return tipo, coef, errores


def analizar_archivo(contenido: bytes, unidades: Sequence[Unidad]) -> AnalisisImportacion:
    suma_actual = suma_coeficientes(unidades)
    lector = iter(filas_de_hoja(contenido))
    try:
        encabezado = [_normalizar(c) for c in next(lector)]
    except StopIteration:
        return AnalisisImportacion([], suma_actual, suma_actual, ["El archivo está vacío"])
    faltantes = [c for c in COLUMNAS if c not in encabezado]
    if faltantes:
        return AnalisisImportacion(
            [],
            suma_actual,
            suma_actual,
            [f"Faltan columnas en el encabezado: {', '.join(faltantes)}"],
        )
    posicion = {c: encabezado.index(c) for c in COLUMNAS}
    existentes = {(u.torre_bloque, u.numero): u for u in unidades}
    proyeccion = {u.id: u.coeficiente for u in unidades if u.activa}
    nuevas = Decimal(0)
    vistas: set[tuple[str, str]] = set()
    filas: list[FilaImportacion] = []

    for indice, registro in enumerate(lector, start=2):
        if not any(c.strip() for c in registro):
            continue
        if len(filas) >= MAX_FILAS:
            return AnalisisImportacion(
                [], suma_actual, suma_actual, [f"El archivo supera el máximo de {MAX_FILAS} filas"]
            )
        valores = {
            c: (registro[i].strip() if i < len(registro) else "") for c, i in posicion.items()
        }
        torre, numero = valores["torre"], valores["numero"]
        existente = existentes.get((torre, numero))
        tipo, coef, errores = _validar_fila(valores, existente, vistas)
        accion = AccionFila.ERROR
        if not errores and tipo is not None and coef is not None:
            if existente is None:
                accion = AccionFila.CREAR
                nuevas += coef
            elif existente.coeficiente != coef or existente.tipo != tipo:
                accion = AccionFila.ACTUALIZAR
                proyeccion[existente.id] = coef
            else:
                accion = AccionFila.SIN_CAMBIOS
        filas.append(
            FilaImportacion(
                linea=indice,
                torre=torre,
                numero=numero,
                tipo=valores["tipo"],
                coeficiente=valores["coeficiente"],
                accion=accion,
                errores=tuple(errores),
                unidad=existente,
            )
        )
    if not filas:
        return AnalisisImportacion([], suma_actual, suma_actual, ["El archivo no tiene filas"])
    return AnalisisImportacion(filas, suma_actual, sum(proyeccion.values(), nuevas))


def propuestas_de(
    analisis: AnalisisImportacion,
) -> tuple[list[tuple[str, object]], list[FilaImportacion]]:
    """Convierte un análisis válido en propuestas del motor y correcciones directas de tipo."""
    if not analisis.valido:
        raise DatosInvalidos(
            "IMPORTACION_INVALIDA", "El archivo tiene errores; revisa la vista previa"
        )
    propuestas: list[tuple[str, object]] = []
    correcciones_tipo: list[FilaImportacion] = []
    for fila in analisis.filas:
        tipo = TipoUnidad(fila.tipo.upper())
        coef = coeficiente("coeficiente", fila.coeficiente)
        if fila.accion == AccionFila.CREAR:
            propuestas.append(
                (
                    parametro_nueva(fila.torre, fila.numero),
                    {"tipo": str(tipo), "coeficiente": str(coef)},
                )
            )
        elif fila.accion == AccionFila.ACTUALIZAR and fila.unidad is not None:
            if fila.unidad.coeficiente != coef:
                propuestas.append((f"unidad.{fila.unidad.id}.coeficiente", str(coef)))
            if fila.unidad.tipo != tipo:
                correcciones_tipo.append(fila)
    return propuestas, correcciones_tipo


def plantilla_unidades(unidades: Sequence[Unidad]) -> bytes:
    """Plantilla de Excel para cargar unidades, con las unidades activas ya registradas."""
    columnas = (
        ColumnaPlantilla("torre", "Torre, bloque o interior. Déjala vacía si no aplica."),
        ColumnaPlantilla("numero", "Número de la unidad, tal como aparece en la escritura."),
        ColumnaPlantilla("tipo", "Elige de la lista.", opciones=tuple(t.value for t in TipoUnidad)),
        ColumnaPlantilla(
            "coeficiente",
            "Coeficiente de copropiedad en porcentaje (p. ej. 0,8532). Todos deben sumar 100.",
            ancho=16,
        ),
    )
    instrucciones = (
        "Llena una fila por unidad en la hoja «Datos»; no cambies el encabezado.",
        "Las unidades que ya estaban registradas vienen precargadas: corrige su tipo o su "
        "coeficiente si hace falta. Borrar una fila no da de baja la unidad.",
        "Guarda el archivo como Excel (.xlsx) y súbelo en Configuración → Unidades y "
        "coeficientes. Antes de aplicar verás una vista previa fila por fila.",
    )
    filas = [
        (u.torre_bloque, u.numero, u.tipo.value, format(u.coeficiente, "f"))
        for u in sorted(unidades, key=lambda u: (u.torre_bloque, u.numero))
        if u.activa
    ]
    return libro_plantilla(columnas, instrucciones, filas, MAX_FILAS)
