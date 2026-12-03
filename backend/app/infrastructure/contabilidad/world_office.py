"""World Office: plantilla «Nota de contabilidad - encabezados y detalles contables».

Una fila por partida con los 48 encabezados de la plantilla oficial; los del encabezado del
documento se repiten en cada fila del mismo comprobante.
"""

from app.domain.contabilidad import LibroContable
from app.domain.entidades import Conjunto
from app.domain.enums import FormatoContable
from app.domain.puertos_transparencia import ArchivoContable
from app.domain.transparencia import ConfiguracionContable
from app.infrastructure.contabilidad.comun import codigo, identificacion, partidas
from app.infrastructure.contabilidad.excel97 import TIPO_XLS, Celda, hoja_xls

_ENCABEZADO = (
    "Encab: Empresa",
    "Encab: Tipo Documento",
    "Encab: Prefijo",
    "Encab: Documento Número",
    "Encab: Fecha",
    "Encab: Tercero Interno",
    "Encab: Tercero Externo",
    "Encab: Nota",
    "Encab: Verificado",
    "Encab: Anulado",
    "Encab: Sucursal",
    "Encab: Clasificación",
    *(f"Encab: Personalizado {n}" for n in range(1, 16)),
)
_DETALLE = (
    "Detalle Con: IdCuentaContable",
    "Detalle Con: Nota",
    "Detalle Con: Tercero_Externo",
    "Detalle Con: Cheque",
    "Detalle Con: Débito",
    "Detalle Con: Crédito",
    "Detalle Con: Vencimiento",
    "Detalle Con: Centro costos",
    "Detalle Con: Activo Fijo",
    "Detalle Con: Tipo_Base",
    "Detalle Con: Porcentaje_Retención",
    "Detalle Con: BaseRetención",
    "Detalle Con: PagoRetención",
    "Detalle Con: IVAalCosto",
    "Detalle Con: Sucursal",
    "Detalle Con: Importación",
    "Detalle Con: Caja Menor",
    "Detalle Con: Excluir NIIF",
    "Detalle Con: ImpoConsumoCosto",
    "Detalle Con: No Deducible",
    "Detalle Con: Código Centro Costos",
)
ENCABEZADOS = (*_ENCABEZADO, *_DETALLE)
# World Office marca los booleanos con -1 (sí) y 0 (no).
_NO = 0


class EscritorWorldOffice:
    formato = FormatoContable.WORLD_OFFICE
    exige_comprobantes = True
    exige_empresa = True

    def escribir(
        self, libro: LibroContable, configuracion: ConfiguracionContable, conjunto: Conjunto
    ) -> ArchivoContable:
        nit_conjunto = conjunto.nit.split("-", 1)[0]
        filas: list[list[Celda]] = []
        for asiento, linea in partidas(libro):
            principal = next((x for x in asiento.lineas if x.tercero.documento is not None), linea)
            encabezado: list[Celda] = [
                configuracion.empresa_software,
                codigo(configuracion, asiento),
                None,
                asiento.numero,
                asiento.fecha,
                nit_conjunto,
                identificacion(principal, conjunto),
                asiento.descripcion[:250],
                _NO,
                _NO,
                None,
                None,
                *([None] * 15),
            ]
            detalle: list[Celda] = [None] * len(_DETALLE)
            detalle[0] = linea.cuenta
            detalle[1] = linea.descripcion[:250]
            detalle[2] = identificacion(linea, conjunto)
            detalle[4] = linea.debito
            detalle[5] = linea.credito
            detalle[7] = linea.centro_costo
            filas.append([*encabezado, *detalle])
        return ArchivoContable(
            nombre=f"world-office-{libro.periodo}.xls",
            tipo_contenido=TIPO_XLS,
            contenido=hoja_xls("Hoja1", ENCABEZADOS, filas),
        )
