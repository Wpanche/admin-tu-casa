"""Reglas puras de la suscripción: tramos, cálculo de la factura, periodos y estado."""

from datetime import UTC, date, datetime
from decimal import Decimal
from itertools import pairwise
from uuid import uuid4

import pytest

from app.domain.enums import (
    EstadoFacturaSuscripcion,
    EstadoSuscripcion,
    Periodicidad,
    TipoCondicion,
)
from app.domain.suscripciones import (
    CondicionNegociada,
    FacturaSuscripcion,
    PlanTarifario,
    Tramo,
    estado_segun_facturas,
    fin_de_periodo,
    fin_de_prueba,
    liquidar,
    plan_vigente,
    problema_condicion,
    problema_tramos,
    repartir_en_tramos,
    sumar_meses,
    vigentes_en,
)

_TRAMOS = (Tramo(1, 50, 3_000), Tramo(51, 200, 2_500), Tramo(201, None, 2_000))


def _plan(desde: date = date(2026, 1, 1), minimo: int = 150_000) -> PlanTarifario:
    return PlanTarifario(
        id=uuid4(),
        nombre="Tarifa general",
        vigente_desde=desde,
        valor_minimo_mensual=minimo,
        descuento_pago_anual_pct=Decimal("10.00"),
        dias_prueba=30,
        dias_gracia=15,
        dias_pago=10,
        tramos=_TRAMOS,
        creado_en=datetime(2026, 1, 1, tzinfo=UTC),
    )


def test_tramos_validos_e_invalidos() -> None:
    assert problema_tramos(_TRAMOS) is None
    assert problema_tramos(()) is not None
    assert "empezar en 1" in (problema_tramos((Tramo(2, None, 1),)) or "")
    assert "contiguos" in (problema_tramos((Tramo(1, 10, 1), Tramo(12, None, 1))) or "")
    assert "último" in (problema_tramos((Tramo(1, 10, 1), Tramo(11, 20, 1))) or "")
    assert "Solo el último" in (problema_tramos((Tramo(1, None, 1), Tramo(2, None, 1))) or "")


def test_condiciones_validas() -> None:
    assert problema_condicion(TipoCondicion.DESCUENTO_PCT, Decimal("12.5")) is None
    assert problema_condicion(TipoCondicion.DESCUENTO_PCT, Decimal(100)) is not None
    assert problema_condicion(TipoCondicion.DIAS_GRACIA, Decimal("1.5")) is not None
    assert problema_condicion(TipoCondicion.DIAS_PRUEBA, Decimal(400)) is not None
    assert problema_condicion(TipoCondicion.PRECIO_FIJO_MENSUAL, Decimal(0)) is not None
    assert problema_condicion(TipoCondicion.MINIMO_MENSUAL, Decimal(0)) is None


def test_cobro_escalonado_por_tramos() -> None:
    liquidacion = liquidar(120, _plan(), {}, Periodicidad.MENSUAL)
    # Las primeras 50 a 3.000 y las 70 siguientes a 2.500.
    assert liquidacion.valor_base == 325_000
    assert liquidacion.valor_total == 325_000
    assert [(p.concepto, p.valor) for p in liquidacion.pasos] == [
        ("Viviendas 1 a 50: 50 × $3.000", 150_000),
        ("Viviendas 51 a 120: 70 × $2.500", 175_000),
    ]


def test_reparto_en_tramos_en_los_bordes() -> None:
    assert repartir_en_tramos(_TRAMOS, 0) == ()
    assert [p.viviendas for p in repartir_en_tramos(_TRAMOS, 50)] == [50]
    assert [p.viviendas for p in repartir_en_tramos(_TRAMOS, 51)] == [50, 1]
    assert [(p.desde, p.hasta, p.viviendas) for p in repartir_en_tramos(_TRAMOS, 450)] == [
        (1, 50, 50),
        (51, 200, 150),
        (201, 450, 250),
    ]


def test_agregar_una_vivienda_nunca_baja_el_total() -> None:
    totales = [liquidar(n, _plan(), {}, Periodicidad.MENSUAL).valor_base for n in range(0, 401)]
    assert all(b >= a for a, b in pairwise(totales))
    # Un solo tramo: un renglón con el valor por vivienda.
    assert liquidar(30, _plan(), {}, Periodicidad.MENSUAL).pasos[0].concepto == (
        "30 viviendas × $3.000 por vivienda"
    )


def test_minimo_mensual_y_descuento_negociado() -> None:
    liquidacion = liquidar(
        20,
        _plan(),
        {TipoCondicion.DESCUENTO_PCT: Decimal(10)},
        Periodicidad.MENSUAL,
    )
    # 20 × 3.000 = 60.000 → mínimo 150.000 → −10 % = 135.000
    assert liquidacion.valor_base == 60_000
    assert [p.valor for p in liquidacion.pasos] == [60_000, 90_000, -15_000]
    assert liquidacion.valor_total == 135_000


def test_precio_fijo_y_minimo_negociados_reemplazan_la_tarifa() -> None:
    liquidacion = liquidar(
        500,
        _plan(),
        {
            TipoCondicion.PRECIO_FIJO_MENSUAL: Decimal(400_000),
            TipoCondicion.MINIMO_MENSUAL: Decimal(450_000),
        },
        Periodicidad.MENSUAL,
    )
    assert liquidacion.valor_total == 450_000
    assert all(p.negociado for p in liquidacion.pasos)


def test_pago_anual_con_descuento_de_la_tarifa_o_negociado() -> None:
    base = liquidar(120, _plan(), {}, Periodicidad.ANUAL)
    # 325.000 × 12 = 3.900.000 − 10 % = 3.510.000
    assert base.valor_total == 3_510_000
    assert [p.valor for p in base.pasos] == [150_000, 175_000, 3_575_000, -390_000]
    negociado = liquidar(
        120,
        _plan(),
        {
            TipoCondicion.PRECIO_POR_VIVIENDA: Decimal(2_000),
            TipoCondicion.DESCUENTO_ANUAL_PCT: Decimal(20),
        },
        Periodicidad.ANUAL,
    )
    # 120 × 2.000 = 240.000 × 12 = 2.880.000 − 20 % = 2.304.000
    assert negociado.valor_total == 2_304_000


def test_version_vigente_de_la_tarifa() -> None:
    vieja, nueva = _plan(date(2026, 1, 1)), _plan(date(2026, 7, 1), minimo=200_000)
    assert plan_vigente([vieja, nueva], date(2026, 6, 30)) is vieja
    assert plan_vigente([vieja, nueva], date(2026, 7, 1)) is nueva
    assert plan_vigente([vieja, nueva], date(2025, 12, 31)) is None


@pytest.mark.parametrize(
    ("inicio", "ancla", "periodicidad", "fin"),
    [
        (date(2026, 1, 15), date(2026, 1, 15), Periodicidad.MENSUAL, date(2026, 2, 14)),
        (date(2026, 1, 31), date(2026, 1, 31), Periodicidad.MENSUAL, date(2026, 2, 27)),
        (date(2026, 2, 28), date(2026, 1, 31), Periodicidad.MENSUAL, date(2026, 3, 30)),
        (date(2026, 3, 1), date(2026, 3, 1), Periodicidad.ANUAL, date(2027, 2, 28)),
    ],
)
def test_periodos_anclados_al_inicio_del_cobro(
    inicio: date, ancla: date, periodicidad: Periodicidad, fin: date
) -> None:
    assert fin_de_periodo(inicio, periodicidad, ancla) == fin


def test_sumar_meses_y_fin_de_prueba() -> None:
    assert sumar_meses(date(2026, 1, 31), 1) == date(2026, 2, 28)
    assert sumar_meses(date(2026, 11, 30), 3) == date(2027, 2, 28)
    assert fin_de_prueba(date(2026, 1, 1), 30) == date(2026, 1, 30)
    assert fin_de_prueba(date(2026, 1, 1), 0) is None


def _vencida(vencimiento: date) -> FacturaSuscripcion:
    return FacturaSuscripcion(
        id=uuid4(),
        numero=1,
        suscripcion_id=uuid4(),
        conjunto_id=uuid4(),
        conjunto_nombre="Conjunto",
        periodo_desde=date(2026, 1, 1),
        periodo_hasta=date(2026, 1, 31),
        periodicidad=Periodicidad.MENSUAL,
        cantidad_viviendas=10,
        valor_base=1,
        pasos=(),
        valor_total=1,
        valor_pagado=0,
        fecha_emision=date(2026, 1, 1),
        fecha_vencimiento=vencimiento,
        estado=EstadoFacturaSuscripcion.VENCIDA,
        emitida_en=datetime(2026, 1, 1, tzinfo=UTC),
        anulada_en=None,
        motivo_anulacion=None,
    )


def test_estado_segun_facturas_vencidas() -> None:
    activa = EstadoSuscripcion.ACTIVA
    vencida = [_vencida(date(2026, 1, 10))]
    assert estado_segun_facturas(activa, [], date(2026, 2, 1), 15) == EstadoSuscripcion.ACTIVA
    assert estado_segun_facturas(activa, vencida, date(2026, 1, 25), 15) == (
        EstadoSuscripcion.EN_MORA
    )
    assert estado_segun_facturas(activa, vencida, date(2026, 1, 26), 15) == (
        EstadoSuscripcion.SUSPENDIDA
    )
    assert estado_segun_facturas(EstadoSuscripcion.SUSPENDIDA, [], date(2026, 2, 1), 15) == (
        EstadoSuscripcion.ACTIVA
    )
    assert estado_segun_facturas(EstadoSuscripcion.PRUEBA, vencida, date(2026, 3, 1), 0) == (
        EstadoSuscripcion.PRUEBA
    )


def _condicion(
    tipo: TipoCondicion, valor: int, desde: date, hasta: date | None
) -> CondicionNegociada:
    return CondicionNegociada(
        id=uuid4(),
        suscripcion_id=uuid4(),
        tipo=tipo,
        valor=Decimal(valor),
        vigente_desde=desde,
        vigente_hasta=hasta,
        motivo="Negociación",
        aprobada_por_nombre="Plataforma",
        registrada_en=datetime(2026, 1, 1, tzinfo=UTC),
    )


def test_factura_anual_con_minimo_y_solo_las_condiciones_vigentes() -> None:
    condiciones = [
        _condicion(TipoCondicion.DESCUENTO_PCT, 10, date(2026, 1, 1), None),
        # Vencida y futura: no aplican en la fecha de la factura.
        _condicion(TipoCondicion.PRECIO_POR_VIVIENDA, 1_000, date(2025, 1, 1), date(2025, 12, 31)),
        _condicion(TipoCondicion.DESCUENTO_ANUAL_PCT, 30, date(2026, 7, 1), None),
    ]
    vigentes = vigentes_en(condiciones, date(2026, 3, 1))
    assert vigentes == {TipoCondicion.DESCUENTO_PCT: Decimal(10)}
    liquidacion = liquidar(20, _plan(), vigentes, Periodicidad.ANUAL)
    # 20 × 3.000 = 60.000 → mínimo 150.000 → −10 % = 135.000 → × 12 = 1.620.000 → −10 % anual.
    assert [(p.valor, p.negociado) for p in liquidacion.pasos] == [
        (60_000, False),
        (90_000, False),
        (-15_000, True),
        (1_485_000, False),
        (-162_000, False),
    ]
    assert liquidacion.valor_total == 1_458_000
    assert liquidacion.valor_total == sum(p.valor for p in liquidacion.pasos)
    assert [p.concepto for p in liquidacion.pasos] == [
        "20 viviendas × $3.000 por vivienda",
        "Ajuste al valor mínimo mensual",
        "Descuento negociado del 10 %",
        "Valor mensual × 12 meses",
        "Descuento por pago anual del 10 %",
    ]
    # Desde julio rige el descuento anual negociado en lugar del de la tarifa.
    julio = liquidar(20, _plan(), vigentes_en(condiciones, date(2026, 7, 1)), Periodicidad.ANUAL)
    assert julio.pasos[-1].valor == -486_000
    assert julio.pasos[-1].negociado is True
