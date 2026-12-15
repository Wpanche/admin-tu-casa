"""Libro contable neutro y escritores de los formatos de software contable."""

import csv
import io
import uuid
import zipfile
from datetime import date
from decimal import Decimal

import pytest
from openpyxl import load_workbook

from app.core.hojas import texto_celda
from app.domain.contabilidad import (
    HechoContable,
    Tercero,
    base_e_iva,
    construir_libro,
    iva_proporcional,
)
from app.domain.entidades import Conjunto
from app.domain.enums import (
    CuentaBase,
    EtapaConjunto,
    FormatoContable,
    OrigenMapeo,
    TipoComprobante,
    TipoHechoContable,
)
from app.domain.transparencia import ConfiguracionContable, MapeoContable
from app.infrastructure.contabilidad.csv_generico import EscritorCsv
from app.infrastructure.contabilidad.siigo import EscritorSiigo, lotes
from app.infrastructure.contabilidad.world_office import ENCABEZADOS as ENCABEZADOS_WO

_PROPIETARIO = Tercero("1020304050", "Ana Pérez")


def _base(cuenta: CuentaBase, puc: str) -> MapeoContable:
    return MapeoContable(OrigenMapeo.CUENTA_BASE, cuenta.value, puc, None)


_MAPEOS = [
    _base(CuentaBase.CARTERA, "130505"),
    _base(CuentaBase.SALDO_A_FAVOR, "280505"),
    _base(CuentaBase.BANCOS, "111005"),
    _base(CuentaBase.CAJA, "110505"),
    _base(CuentaBase.INGRESO_PARQUEADERO, "417010"),
    _base(CuentaBase.IVA_POR_PAGAR, "240805"),
    MapeoContable(OrigenMapeo.CANAL_RECAUDO, "WOMPI", "111010", "ADM"),
]

_CONFIGURACION = ConfiguracionContable(
    conjunto_id=uuid.uuid4(),
    formato_exportacion=FormatoContable.SIIGO,
    facturacion_electronica=False,
    concepto_tributario_documento_id=None,
    porcentaje_iva=None,
    gravar_parqueadero=False,
    gravar_zonas_comunes=False,
    facturacion_desde=None,
    comprobante_causacion="CC",
    comprobante_recaudo="RC",
    comprobante_egreso="CE",
    empresa_software="1",
)
_CONJUNTO = Conjunto(
    id=_CONFIGURACION.conjunto_id,
    nombre="Conjunto de prueba",
    nit="900111222-3",
    direccion="Calle 1",
    ciudad="Cali",
    telefono=None,
    email_administracion=None,
    etapa=EtapaConjunto.EN_OPERACION,
    activo=True,
)


def _hecho(tipo: TipoHechoContable, valor: int, **campos: object) -> HechoContable:
    return HechoContable(
        tipo=tipo,
        documento_id=uuid.uuid4(),
        fecha=date(2026, 11, 15),
        referencia=f"{tipo.value} de prueba",
        valor=valor,
        **campos,  # type: ignore[arg-type]
    )


def test_recaudo_por_canal_aplicacion_de_saldo_e_ingreso_gravado() -> None:
    libro = construir_libro(
        "2026-11",
        [
            _hecho(
                TipoHechoContable.RECAUDO,
                300_000,
                tercero=_PROPIETARIO,
                clave="WOMPI",
                aplicado=250_000,
            ),
            _hecho(TipoHechoContable.APLICACION_SALDO, 40_000, tercero=_PROPIETARIO),
            _hecho(TipoHechoContable.PAGO_PARQUEADERO, 11_900, efectivo=True, iva=1_900),
        ],
        _MAPEOS,
    )
    assert libro.faltantes == ()
    assert all(a.cuadrado for a in libro.asientos)
    assert {a.comprobante for a in libro.asientos} == {TipoComprobante.RECAUDO}
    assert sorted(a.numero for a in libro.asientos) == [2026110001, 2026110002, 2026110003]
    lineas = [(x.cuenta, x.debito, x.credito) for a in libro.asientos for x in a.lineas]
    # El canal mapeado reemplaza a bancos y lleva su centro de costo.
    assert ("111010", 300_000, 0) in lineas
    assert ("130505", 0, 250_000) in lineas
    assert ("280505", 0, 50_000) in lineas
    assert ("280505", 40_000, 0) in lineas
    assert ("110505", 11_900, 0) in lineas
    assert ("417010", 0, 10_000) in lineas
    assert ("240805", 0, 1_900) in lineas


def test_cuenta_de_cobro_consolida_la_cartera_y_reporta_faltantes() -> None:
    cuenta = uuid.uuid4()
    hechos = [
        HechoContable(
            TipoHechoContable.CAUSACION,
            cuenta,
            date(2026, 11, 1),
            "Cuenta de cobro 2026-7",
            valor,
            _PROPIETARIO,
            clave=clave,
            nombre_clave=nombre,
        )
        for valor, clave, nombre in (
            (200_000, "c-1", "Cuota de administración"),
            (15_000, None, None),
        )
    ]
    incompleto = construir_libro("2026-11", hechos, _MAPEOS)
    assert [f.descripcion for f in incompleto.faltantes] == [
        "Concepto de cobro Cuota de administración"
    ]
    libro = construir_libro(
        "2026-11",
        hechos,
        [*_MAPEOS, MapeoContable(OrigenMapeo.CONCEPTO_COBRO, "c-1", "417005", None)],
    )
    [asiento] = libro.asientos
    assert asiento.cuadrado
    cartera = [x for x in asiento.lineas if x.cuenta == "130505"]
    assert [(x.debito, x.tercero.documento) for x in cartera] == [(215_000, "1020304050")]


@pytest.mark.parametrize(
    ("total", "porcentaje", "esperado"),
    [(119_000, "19", (100_000, 19_000)), (10_000, "19", (8_403, 1_597)), (5_000, "0", (5_000, 0))],
)
def test_base_e_iva(total: int, porcentaje: str, esperado: tuple[int, int]) -> None:
    assert base_e_iva(total, Decimal(porcentaje)) == esperado


def test_siigo_parte_en_lotes_sin_partir_comprobantes() -> None:
    hechos = [
        _hecho(TipoHechoContable.RECAUDO, 1_000, tercero=_PROPIETARIO, aplicado=1_000)
        for _ in range(300)
    ]
    libro = construir_libro("2026-11", hechos, _MAPEOS)
    grupos = lotes(libro.asientos, 499)
    assert [sum(len(a.lineas) for a in g) for g in grupos] == [498, 102]
    archivo = EscritorSiigo().escribir(libro, _CONFIGURACION, _CONJUNTO)
    assert archivo.nombre == "siigo-2026-11.zip"
    with zipfile.ZipFile(io.BytesIO(archivo.contenido)) as comprimido:
        nombres = comprimido.namelist()
        assert nombres == ["siigo-2026-11-01.xlsx", "siigo-2026-11-02.xlsx"]
        hoja = load_workbook(io.BytesIO(comprimido.read(nombres[0]))).worksheets[0]
    primera = next(hoja.iter_rows(min_row=2, values_only=True))
    assert (primera[0], primera[5], primera[6]) == ("RC", "111005", "1020304050")


def test_partidas_sin_tercero_quedan_a_nombre_del_conjunto_sin_dv() -> None:
    libro = construir_libro(
        "2026-11", [_hecho(TipoHechoContable.PAGO_PARQUEADERO, 8_000, efectivo=True)], _MAPEOS
    )
    archivo = EscritorSiigo().escribir(libro, _CONFIGURACION, _CONJUNTO)
    hoja = load_workbook(io.BytesIO(archivo.contenido)).worksheets[0]
    identificaciones = {f[6] for f in hoja.iter_rows(min_row=2, values_only=True)}
    assert identificaciones == {"900111222"}


def test_world_office_conserva_los_48_encabezados_de_la_plantilla() -> None:
    assert len(ENCABEZADOS_WO) == 48
    assert ENCABEZADOS_WO[0] == "Encab: Empresa"
    assert ENCABEZADOS_WO[-1] == "Detalle Con: Código Centro Costos"


@pytest.mark.parametrize(
    ("valor", "esperado"),
    [
        ('=HYPERLINK("http://x")', '\'=HYPERLINK("http://x")'),
        ("+57 300", "'+57 300"),
        ("-1+1", "'-1+1"),
        ("@SUM(A1)", "'@SUM(A1)"),
        ("\tcmd", "'\tcmd"),
        ("\rcmd", "'\rcmd"),
        ("Ana Pérez", "Ana Pérez"),
        ("", ""),
        (None, ""),
    ],
)
def test_texto_celda_neutraliza_formulas(valor: str | None, esperado: str) -> None:
    assert texto_celda(valor) == esperado


def test_csv_neutraliza_formulas_y_deja_los_valores_numericos() -> None:
    malicioso = Tercero("=1+1", '=HYPERLINK("http://evil","x")')
    libro = construir_libro(
        "2026-11",
        [_hecho(TipoHechoContable.RECAUDO, 1_000, tercero=malicioso, aplicado=1_000)],
        _MAPEOS,
    )
    archivo = EscritorCsv().escribir(libro, _CONFIGURACION, _CONJUNTO)
    filas = list(csv.reader(io.StringIO(archivo.contenido.decode("utf-8-sig")), delimiter=";"))
    datos = filas[1:]
    assert all(not c.startswith(("=", "+", "-", "@")) for fila in datos for c in fila)
    tercero = next(f for f in datos if f[7])
    assert tercero[7] == "'=1+1"
    assert tercero[8].startswith("'=HYPERLINK")
    # Débito y crédito siguen siendo números (sin apóstrofo) que cuadran.
    assert sum(int(f[10]) for f in datos) == sum(int(f[11]) for f in datos) == 1_000


def test_siigo_no_escribe_formulas() -> None:
    malicioso = Tercero("=1+1", "Ana")
    libro = construir_libro(
        "2026-11",
        [_hecho(TipoHechoContable.RECAUDO, 1_000, tercero=malicioso, aplicado=1_000)],
        _MAPEOS,
    )
    archivo = EscritorSiigo().escribir(libro, _CONFIGURACION, _CONJUNTO)
    hoja = load_workbook(io.BytesIO(archivo.contenido)).worksheets[0]
    celdas = [c for fila in hoja.iter_rows(min_row=2) for c in fila]
    assert all(c.data_type != "f" for c in celdas)
    assert "'=1+1" in {c.value for c in celdas}


def test_parqueadero_gravado_cargado_a_la_unidad_separa_el_iva_en_la_causacion() -> None:
    cuenta = uuid.uuid4()
    libro = construir_libro(
        "2026-11",
        [
            HechoContable(
                TipoHechoContable.CAUSACION,
                cuenta,
                date(2026, 11, 1),
                "Cuenta de cobro 2026-8",
                11_900,
                _PROPIETARIO,
                iva=1_900,
            )
        ],
        _MAPEOS,
    )
    [asiento] = libro.asientos
    assert asiento.cuadrado
    lineas = {(x.cuenta, x.debito, x.credito) for x in asiento.lineas}
    assert lineas == {("130505", 11_900, 0), ("417010", 0, 10_000), ("240805", 0, 1_900)}


def test_devolucion_de_reserva_reversa_el_ingreso_y_el_iva_en_un_egreso() -> None:
    libro = construir_libro(
        "2026-11",
        [_hecho(TipoHechoContable.REEMBOLSO_RESERVA, 119_000, tercero=_PROPIETARIO, iva=19_000)],
        [*_MAPEOS, _base(CuentaBase.INGRESO_ZONAS, "417015")],
    )
    assert libro.faltantes == ()
    [asiento] = libro.asientos
    assert asiento.comprobante == TipoComprobante.EGRESO
    assert asiento.cuadrado
    assert asiento.descripcion.startswith("Devolución")
    lineas = {(x.cuenta, x.debito, x.credito) for x in asiento.lineas}
    assert lineas == {("417015", 100_000, 0), ("240805", 19_000, 0), ("111005", 0, 119_000)}


def test_devolucion_parcial_reversa_solo_lo_devuelto_y_su_parte_del_iva() -> None:
    # Se recaudaron 119.000 (100.000 + 19.000 de IVA) y se devuelve el 50 % en efectivo: el
    # asiento reversa 59.500 (50.000 de ingreso y 9.500 de IVA); lo retenido sigue como
    # ingreso del mes del recaudo.
    libro = construir_libro(
        "2026-11",
        [
            _hecho(
                TipoHechoContable.REEMBOLSO_RESERVA,
                59_500,
                tercero=_PROPIETARIO,
                iva=19_000,
                valor_recaudado=119_000,
                efectivo=True,
            )
        ],
        [*_MAPEOS, _base(CuentaBase.INGRESO_ZONAS, "417015")],
    )
    [asiento] = libro.asientos
    assert asiento.comprobante == TipoComprobante.EGRESO
    assert asiento.cuadrado
    lineas = {(x.cuenta, x.debito, x.credito) for x in asiento.lineas}
    assert lineas == {("417015", 50_000, 0), ("240805", 9_500, 0), ("110505", 0, 59_500)}


def test_devolucion_sin_iva_no_toca_el_iva() -> None:
    libro = construir_libro(
        "2026-11",
        [
            _hecho(
                TipoHechoContable.REEMBOLSO_RESERVA,
                30_000,
                tercero=_PROPIETARIO,
                valor_recaudado=150_000,
            )
        ],
        [*_MAPEOS, _base(CuentaBase.INGRESO_ZONAS, "417015")],
    )
    [asiento] = libro.asientos
    lineas = {(x.cuenta, x.debito, x.credito) for x in asiento.lineas}
    assert lineas == {("417015", 30_000, 0), ("111005", 0, 30_000)}


@pytest.mark.parametrize(
    ("iva", "devuelto", "recaudado", "esperado"),
    [
        (19_000, 119_000, 119_000, 19_000),  # completa: todo el IVA
        (19_000, 59_500, 119_000, 9_500),
        (1_900, 3_333, 11_900, 532),  # 532,15 → 532
        (1_901, 5_950, 11_900, 951),  # 950,5 → 951 (la mitad hacia arriba)
        (19_000, 0, 119_000, 0),
        (0, 50_000, 100_000, 0),
    ],
)
def test_iva_proporcional(iva: int, devuelto: int, recaudado: int, esperado: int) -> None:
    assert iva_proporcional(iva, devuelto, recaudado) == esperado


def test_anulacion_de_un_pago_reversa_el_recaudo_contra_el_canal() -> None:
    libro = construir_libro(
        "2026-11",
        [
            _hecho(
                TipoHechoContable.ANULACION_RECAUDO,
                300_000,
                tercero=_PROPIETARIO,
                clave="WOMPI",
                aplicado=250_000,
            ),
            _hecho(TipoHechoContable.REVERSO_APLICACION, 80_000, tercero=_PROPIETARIO),
        ],
        _MAPEOS,
    )
    assert libro.faltantes == ()
    assert all(a.cuadrado for a in libro.asientos)
    assert {a.comprobante for a in libro.asientos} == {TipoComprobante.RECAUDO}
    lineas = {(x.cuenta, x.debito, x.credito) for a in libro.asientos for x in a.lineas}
    # Lo abonado vuelve a cartera, lo que era saldo a favor sale de él y el canal devuelve todo.
    assert lineas == {
        ("130505", 250_000, 0),
        ("280505", 50_000, 0),
        ("111010", 0, 300_000),
        # Lo pagado a una cuenta anulada pasa de cartera a saldo a favor.
        ("130505", 80_000, 0),
        ("280505", 0, 80_000),
    }


def test_anulacion_de_una_cuenta_reversa_su_causacion_y_sus_intereses() -> None:
    mapeos = [*_MAPEOS, _base(CuentaBase.INGRESO_INTERESES, "421005")]
    cuenta = uuid.uuid4()
    libro = construir_libro(
        "2026-11",
        [
            HechoContable(
                TipoHechoContable.ANULACION_CAUSACION,
                cuenta,
                date(2026, 11, 20),
                "Cuenta de cobro 2026-8",
                11_900,
                _PROPIETARIO,
                iva=1_900,
            ),
            _hecho(TipoHechoContable.ANULACION_INTERES, 7_000, tercero=_PROPIETARIO),
            # Un ajuste a la baja de intereses de un mes cerrado.
            _hecho(TipoHechoContable.INTERES, -3_000, tercero=_PROPIETARIO),
        ],
        mapeos,
    )
    assert libro.faltantes == ()
    assert all(a.cuadrado for a in libro.asientos)
    assert {a.comprobante for a in libro.asientos} == {TipoComprobante.CAUSACION}
    lineas = [(x.cuenta, x.debito, x.credito) for a in libro.asientos for x in a.lineas]
    assert ("417010", 10_000, 0) in lineas
    assert ("240805", 1_900, 0) in lineas
    assert ("130505", 0, 11_900) in lineas
    assert ("421005", 7_000, 0) in lineas
    assert ("130505", 0, 7_000) in lineas
    assert ("421005", 3_000, 0) in lineas
    assert ("130505", 0, 3_000) in lineas
    assert all(x.debito >= 0 and x.credito >= 0 for a in libro.asientos for x in a.lineas)
