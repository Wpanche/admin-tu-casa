"""Reglas puras de cartera: reparto exacto, intereses con tope, imputación y estados."""

import random
import uuid
from datetime import date
from decimal import Decimal

import pytest

from app.domain.cartera import (
    AbonoCapital,
    ConceptoCobro,
    DatosConcepto,
    SaldoCuenta,
    base_interes,
    distribuir_mayor_residuo,
    efectiva_anual_a_mensual,
    estado_de_cuenta,
    imputar,
    interes_del_mes,
    lineas_por_concepto,
    tasa_aplicable,
    tope_mensual_ph,
    tramo_de,
)
from app.domain.enums import EstadoCuentaCobro, TipoConcepto


def _coeficientes(valores: list[str]) -> dict[uuid.UUID, Decimal]:
    return {uuid.uuid4(): Decimal(v) for v in valores}


def test_mayor_residuo_suma_exactamente_el_presupuesto() -> None:
    coeficientes = _coeficientes(["33.3333", "33.3333", "33.3334"])
    reparto = distribuir_mayor_residuo(1_000_000, coeficientes)
    assert sum(reparto.values()) == 1_000_000
    assert sorted(reparto.values()) == [333_333, 333_333, 333_334]


@pytest.mark.parametrize("semilla", range(25))
def test_mayor_residuo_suma_exacta_con_coeficientes_aleatorios(semilla: int) -> None:
    azar = random.Random(semilla)  # noqa: S311 (datos de prueba reproducibles)
    cantidad = azar.randint(2, 300)
    crudos = [azar.randint(1, 10_000) for _ in range(cantidad)]
    total_crudo = sum(crudos)
    coeficientes = {
        uuid.uuid4(): (Decimal(c) * 100 / total_crudo).quantize(Decimal("0.0001")) for c in crudos
    }
    presupuesto = azar.randint(0, 900_000_000)
    reparto = distribuir_mayor_residuo(presupuesto, coeficientes)
    assert sum(reparto.values()) == presupuesto
    # Nadie se aleja más de un peso de su parte exacta.
    suma = sum(coeficientes.values())
    for unidad, valor in reparto.items():
        exacto = Decimal(presupuesto) * coeficientes[unidad] / suma
        assert abs(Decimal(valor) - exacto) < 1


def test_mayor_residuo_es_determinista_y_desempata_por_coeficiente() -> None:
    a, b = uuid.uuid4(), uuid.uuid4()
    reparto = distribuir_mayor_residuo(3, {a: Decimal("50"), b: Decimal("50")})
    assert sum(reparto.values()) == 3
    assert reparto == distribuir_mayor_residuo(3, {b: Decimal("50"), a: Decimal("50")})


def test_lineas_incluyen_el_fondo_de_imprevistos_sobre_el_presupuesto_ordinario() -> None:
    conjunto = uuid.uuid4()
    conceptos = [
        ConceptoCobro(
            uuid.uuid4(),
            conjunto,
            DatosConcepto("Administración", TipoConcepto.ORDINARIA, True, 10_000_000, True),
        ),
        ConceptoCobro(
            uuid.uuid4(),
            conjunto,
            DatosConcepto("Fondo de imprevistos", TipoConcepto.FONDO_IMPREVISTOS, True, None, True),
        ),
        ConceptoCobro(
            uuid.uuid4(),
            conjunto,
            DatosConcepto("Cuota fija", TipoConcepto.OTRO, False, 5_000, True),
        ),
        ConceptoCobro(
            uuid.uuid4(),
            conjunto,
            DatosConcepto("Inactivo", TipoConcepto.OTRO, False, 9_999, False),
        ),
    ]
    coeficientes = _coeficientes(["60", "40"])
    lineas = lineas_por_concepto(conceptos, coeficientes, Decimal("1.5"))
    total_fondo = sum(
        linea.valor
        for ls in lineas.values()
        for linea in ls
        if linea.descripcion.startswith("Fondo")
    )
    assert total_fondo == 150_000
    for ls in lineas.values():
        assert [linea.descripcion for linea in ls] == [
            "Administración",
            "Fondo de imprevistos",
            "Cuota fija",
        ]
        assert ls[2].valor == 5_000


def test_tope_mensual_es_uno_y_medio_del_bancario_corriente_sin_superar_la_usura() -> None:
    tope = tope_mensual_ph(Decimal("18.89"), Decimal("28.34"))
    # 1,5 × 18,89 % = 28,335 % EA → mensual equivalente.
    assert tope == efectiva_anual_a_mensual(Decimal("28.335"))
    assert Decimal("2.09") < tope < Decimal("2.11")
    # Si la usura certificada fuera menor, manda la usura.
    assert tope_mensual_ph(Decimal("20"), Decimal("25")) == efectiva_anual_a_mensual(Decimal("25"))


def test_tasa_aplicable_nunca_supera_el_tope_y_sin_referencia_no_hay_interes() -> None:
    assert tasa_aplicable(Decimal("2.5"), Decimal("2.07")) == Decimal("2.07")
    assert tasa_aplicable(Decimal("1.5"), Decimal("2.07")) == Decimal("1.5")
    assert tasa_aplicable(Decimal("1.5"), None) == 0
    assert tasa_aplicable(None, Decimal("2.07")) == 0


def test_interes_solo_sobre_capital_vencido_y_descuenta_abonos() -> None:
    vencimiento = date(2026, 3, 10)
    sin_abonos = base_interes(100_000, vencimiento, [], date(2026, 3, 1), date(2026, 3, 31))
    assert sin_abonos.dias_mora == 21
    assert sin_abonos.capital_dias == 2_100_000
    con_abono = base_interes(
        100_000,
        vencimiento,
        [AbonoCapital(date(2026, 3, 21), 60_000)],
        date(2026, 3, 1),
        date(2026, 3, 31),
    )
    # 10 días con 100.000 y 11 días con 40.000.
    assert con_abono.capital_dias == 10 * 100_000 + 11 * 40_000
    assert interes_del_mes(con_abono, Decimal("2"), 31) == round(1_440_000 * 0.02 / 31)
    pagada = base_interes(
        100_000,
        vencimiento,
        [AbonoCapital(date(2026, 3, 5), 100_000)],
        date(2026, 3, 1),
        date(2026, 3, 31),
    )
    assert pagada.dias_mora == 0
    assert interes_del_mes(pagada, Decimal("2"), 31) == 0


def test_imputa_intereses_antes_que_capital_y_la_cuenta_mas_antigua_primero() -> None:
    vieja, nueva = uuid.uuid4(), uuid.uuid4()
    cuentas = [
        SaldoCuenta(nueva, "2026-04", date(2026, 4, 10), 0, 200_000),
        SaldoCuenta(vieja, "2026-03", date(2026, 3, 10), 3_000, 200_000),
    ]
    resultado = imputar(250_000, cuentas)
    assert resultado.sobrante == 0
    assert [
        (a.cuenta_cobro_id, a.monto_interes, a.monto_capital) for a in resultado.aplicaciones
    ] == [
        (vieja, 3_000, 200_000),
        (nueva, 0, 47_000),
    ]


def test_el_excedente_queda_como_saldo_a_favor() -> None:
    cuenta = uuid.uuid4()
    resultado = imputar(150_000, [SaldoCuenta(cuenta, "2026-03", date(2026, 3, 10), 0, 100_000)])
    assert resultado.sobrante == 50_000
    assert imputar(10, []).sobrante == 10
    with pytest.raises(ValueError):
        imputar(0, [])


def test_transiciones_de_estado_de_la_cuenta() -> None:
    vence = date(2026, 3, 10)
    assert estado_de_cuenta(100, 0, vence, date(2026, 3, 1)) == EstadoCuentaCobro.PENDIENTE
    assert estado_de_cuenta(60, 40, vence, date(2026, 3, 1)) == EstadoCuentaCobro.PAGO_PARCIAL
    assert estado_de_cuenta(60, 40, vence, date(2026, 3, 11)) == EstadoCuentaCobro.VENCIDA
    assert estado_de_cuenta(100, 0, vence, date(2026, 3, 10)) == EstadoCuentaCobro.PENDIENTE
    assert estado_de_cuenta(0, 100, vence, date(2026, 4, 1)) == EstadoCuentaCobro.PAGADA


def test_tramos_de_edad() -> None:
    assert tramo_de(0) is None
    assert tramo_de(1) == "1-30"
    assert tramo_de(45) == "31-60"
    assert tramo_de(90) == "61-90"
    assert tramo_de(400) == "91+"
