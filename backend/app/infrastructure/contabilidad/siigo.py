"""Siigo Nube: plantilla «Subir desde Excel comprobantes contables».

Una fila por partida, máximo 500 filas por archivo: si el mes tiene más, se generan varios
archivos (sin partir ningún comprobante) y se entregan en un ZIP.
"""

import io
import zipfile
from collections.abc import Sequence
from datetime import date

from openpyxl import Workbook

from app.core.hojas import texto_celda
from app.domain.contabilidad import Asiento, LibroContable
from app.domain.entidades import Conjunto
from app.domain.enums import FormatoContable
from app.domain.puertos_transparencia import ArchivoContable
from app.domain.transparencia import ConfiguracionContable
from app.infrastructure.contabilidad.comun import FORMATO_FECHA, codigo, identificacion

MAXIMO_FILAS = 500
_TIPO_XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
_ENCABEZADOS = (
    "Tipo de comprobante",
    "Consecutivo comprobante",
    "Fecha de elaboración",
    "Sigla moneda",
    "Tasa de cambio",
    "Código cuenta contable",
    "Identificación tercero",
    "Sucursal",
    "Código producto",
    "Código de bodega",
    "Acción",
    "Cantidad producto",
    "Prefijo",
    "Consecutivo",
    "No. cuota",
    "Fecha vencimiento",
    "Código impuesto",
    "Código grupo activo fijo",
    "Código activo fijo",
    "Descripción",
    "Código centro/subcentro de costos",
    "Débito",
    "Crédito",
    "Observaciones",
    "Base gravable libro compras/ventas",
    "Base exenta libro compras/ventas",
    "Mes de cierre",
)
_COL_FECHA = 3


def lotes(asientos: Sequence[Asiento], maximo: int) -> list[list[Asiento]]:
    """Agrupa los asientos en lotes de máximo ``maximo`` partidas sin partir ninguno."""
    resultado: list[list[Asiento]] = [[]]
    filas = 0
    for asiento in asientos:
        tamano = len(asiento.lineas)
        if tamano > maximo:
            raise ValueError(f"El comprobante {asiento.numero} supera {maximo} partidas")
        if filas + tamano > maximo:
            resultado.append([])
            filas = 0
        resultado[-1].append(asiento)
        filas += tamano
    return resultado


class EscritorSiigo:
    formato = FormatoContable.SIIGO
    exige_comprobantes = True
    exige_empresa = False

    def _libro_excel(
        self, asientos: Sequence[Asiento], configuracion: ConfiguracionContable, conjunto: Conjunto
    ) -> bytes:
        libro = Workbook()
        hoja = libro.worksheets[0]
        hoja.append(_ENCABEZADOS)
        for asiento in asientos:
            for linea in asiento.lineas:
                fila: list[str | int | date | None] = [None] * len(_ENCABEZADOS)
                # openpyxl escribe como fórmula todo texto que empiece por «=».
                fila[0] = texto_celda(codigo(configuracion, asiento))
                fila[1] = asiento.numero
                fila[2] = asiento.fecha
                fila[5] = texto_celda(linea.cuenta)
                fila[6] = texto_celda(identificacion(linea, conjunto))
                fila[19] = texto_celda(linea.descripcion[:100])
                fila[20] = texto_celda(linea.centro_costo) or None
                fila[21] = linea.debito
                fila[22] = linea.credito
                hoja.append(fila)
                hoja.cell(row=hoja.max_row, column=_COL_FECHA).number_format = FORMATO_FECHA
        salida = io.BytesIO()
        libro.save(salida)
        return salida.getvalue()

    def escribir(
        self, libro: LibroContable, configuracion: ConfiguracionContable, conjunto: Conjunto
    ) -> ArchivoContable:
        grupos = lotes(libro.asientos, MAXIMO_FILAS - 1)
        if len(grupos) == 1:
            return ArchivoContable(
                nombre=f"siigo-{libro.periodo}.xlsx",
                tipo_contenido=_TIPO_XLSX,
                contenido=self._libro_excel(grupos[0], configuracion, conjunto),
            )
        salida = io.BytesIO()
        with zipfile.ZipFile(salida, "w", zipfile.ZIP_DEFLATED) as comprimido:
            for indice, grupo in enumerate(grupos, start=1):
                comprimido.writestr(
                    f"siigo-{libro.periodo}-{indice:02d}.xlsx",
                    self._libro_excel(grupo, configuracion, conjunto),
                )
        return ArchivoContable(
            nombre=f"siigo-{libro.periodo}.zip",
            tipo_contenido="application/zip",
            contenido=salida.getvalue(),
        )
