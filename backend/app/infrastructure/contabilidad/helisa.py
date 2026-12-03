"""Helisa PH: importación de movimiento contable (un mes por archivo).

Cada partida lleva su naturaleza (D o C) y el valor positivo; el tipo de movimiento ``F``
indica contabilidad local (fiscal).
"""

from app.domain.contabilidad import LibroContable
from app.domain.entidades import Conjunto
from app.domain.enums import FormatoContable
from app.domain.puertos_transparencia import ArchivoContable
from app.domain.transparencia import ConfiguracionContable
from app.infrastructure.contabilidad.comun import codigo, identificacion, nombre_tercero, partidas
from app.infrastructure.contabilidad.excel97 import TIPO_XLS, Celda, hoja_xls

ENCABEZADOS = (
    "Tipo Doc.",
    "No. Doc.",
    "Fecha",
    "Cuenta Contable",
    "Concepto",
    "Centro",
    "Naturaleza",
    "Valor",
    "Id. Tercero",
    "Nombre Tercero",
    "Cuenta Bancaria",
    "Tipo de Mov.",
)
_MOVIMIENTO_LOCAL = "F"


class EscritorHelisa:
    formato = FormatoContable.HELISA
    exige_comprobantes = True
    exige_empresa = False

    def escribir(
        self, libro: LibroContable, configuracion: ConfiguracionContable, conjunto: Conjunto
    ) -> ArchivoContable:
        filas: list[list[Celda]] = []
        for asiento, linea in partidas(libro):
            debito = linea.debito > 0
            filas.append(
                [
                    codigo(configuracion, asiento),
                    asiento.numero,
                    asiento.fecha,
                    linea.cuenta,
                    linea.descripcion[:100],
                    linea.centro_costo,
                    "D" if debito else "C",
                    linea.debito if debito else linea.credito,
                    identificacion(linea, conjunto),
                    nombre_tercero(linea, conjunto)[:100],
                    None,
                    _MOVIMIENTO_LOCAL,
                ]
            )
        return ArchivoContable(
            nombre=f"helisa-{libro.periodo}.xls",
            tipo_contenido=TIPO_XLS,
            contenido=hoja_xls("Movimiento", ENCABEZADOS, filas),
        )
