"""Utilidades compartidas por los escritores contables."""

from collections.abc import Iterator
from datetime import date

from app.domain.contabilidad import Asiento, LibroContable, LineaAsiento
from app.domain.entidades import Conjunto
from app.domain.transparencia import ConfiguracionContable

FORMATO_FECHA = "dd/mm/yyyy"
_EXCEL_EPOCA = date(1899, 12, 30)


def partidas(libro: LibroContable) -> Iterator[tuple[Asiento, LineaAsiento]]:
    for asiento in libro.asientos:
        for linea in asiento.lineas:
            yield asiento, linea


def codigo(configuracion: ConfiguracionContable, asiento: Asiento) -> str:
    """Código del comprobante en el software; si no se configuró, el nombre del tipo."""
    return configuracion.comprobante(asiento.comprobante) or asiento.comprobante.value


def identificacion(linea: LineaAsiento, conjunto: Conjunto) -> str:
    """Tercero de la partida sin dígito de verificación. Las partidas sin tercero (bancos,
    caja e ingresos) se registran a nombre del propio conjunto."""
    return linea.tercero.documento_sin_dv or conjunto.nit.split("-", 1)[0]


def nombre_tercero(linea: LineaAsiento, conjunto: Conjunto) -> str:
    return linea.tercero.nombre or conjunto.nombre


def serial_excel(fecha: date) -> int:
    return (fecha - _EXCEL_EPOCA).days
