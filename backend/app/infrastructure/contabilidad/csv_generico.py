"""CSV genérico (separado por punto y coma, UTF-8 con BOM para que Excel lo abra bien).

Los textos que una hoja de cálculo ejecutaría como fórmula se neutralizan con un apóstrofo.
"""

import csv
import io

from app.core.hojas import texto_celda
from app.domain.contabilidad import LibroContable
from app.domain.entidades import Conjunto
from app.domain.enums import FormatoContable
from app.domain.puertos_transparencia import ArchivoContable
from app.domain.transparencia import ConfiguracionContable
from app.infrastructure.contabilidad.comun import codigo, partidas

_ENCABEZADOS = (
    "Tipo comprobante",
    "Código comprobante",
    "Número",
    "Fecha",
    "Descripción asiento",
    "Cuenta",
    "Centro de costo",
    "Identificación tercero",
    "Nombre tercero",
    "Descripción",
    "Débito",
    "Crédito",
)


class EscritorCsv:
    formato = FormatoContable.CSV_GENERICO
    exige_comprobantes = False
    exige_empresa = False

    def escribir(
        self, libro: LibroContable, configuracion: ConfiguracionContable, conjunto: Conjunto
    ) -> ArchivoContable:
        salida = io.StringIO()
        escritor = csv.writer(salida, delimiter=";", lineterminator="\r\n")
        escritor.writerow(_ENCABEZADOS)
        for asiento, linea in partidas(libro):
            escritor.writerow(
                (
                    asiento.comprobante.value,
                    texto_celda(codigo(configuracion, asiento)),
                    asiento.numero,
                    asiento.fecha.isoformat(),
                    texto_celda(asiento.descripcion),
                    texto_celda(linea.cuenta),
                    texto_celda(linea.centro_costo),
                    texto_celda(linea.tercero.documento),
                    texto_celda(linea.tercero.nombre),
                    texto_celda(linea.descripcion),
                    # Los valores quedan numéricos para que el contador pueda sumarlos.
                    linea.debito,
                    linea.credito,
                )
            )
        return ArchivoContable(
            nombre=f"contabilidad-{libro.periodo}.csv",
            tipo_contenido="text/csv",
            contenido=salida.getvalue().encode("utf-8-sig"),
        )
