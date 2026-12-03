"""CSV genérico (separado por punto y coma, UTF-8 con BOM para que Excel lo abra bien)."""

import csv
import io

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
                    codigo(configuracion, asiento),
                    asiento.numero,
                    asiento.fecha.isoformat(),
                    asiento.descripcion,
                    linea.cuenta,
                    linea.centro_costo or "",
                    linea.tercero.documento or "",
                    linea.tercero.nombre or "",
                    linea.descripcion,
                    linea.debito,
                    linea.credito,
                )
            )
        return ArchivoContable(
            nombre=f"contabilidad-{libro.periodo}.csv",
            tipo_contenido="text/csv",
            contenido=salida.getvalue().encode("utf-8-sig"),
        )
