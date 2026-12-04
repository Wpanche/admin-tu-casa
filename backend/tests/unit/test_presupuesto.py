"""Fase 13: reparto mensual, cuota ordinaria y estado de cada rubro en la ejecución."""

from datetime import date
from decimal import Decimal
from random import Random
from uuid import uuid4

from app.domain.presupuesto import (
    MESES,
    EstadoRubro,
    IngresoPresupuesto,
    MovimientosCategoria,
    Proyecto,
    RubroGasto,
    ejecutar,
    mes_de_corte,
    repartir_en_meses,
)


def test_reparto_mensual_suma_exactamente_el_valor_anual() -> None:
    azar = Random(13)  # noqa: S311 (datos de prueba reproducibles)
    for valor in [0, 1, 11, 12, 13, 24_000_001, *(azar.randrange(10**10) for _ in range(200))]:
        meses = repartir_en_meses(valor)
        assert len(meses) == MESES
        assert sum(meses) == valor
        assert max(meses) - min(meses) <= 1


def test_cuota_mensual_cubre_el_anio_y_descuenta_otros_ingresos() -> None:
    rubro = RubroGasto(uuid4(), "Vigilancia", 24_000_005)
    proyecto = Proyecto(
        gastos=(rubro,),
        ingresos=(IngresoPresupuesto("Parqueadero de visitantes", 5),),
        porcentaje_fondo=Decimal("1.50"),
    )
    assert proyecto.a_repartir == 24_000_000
    assert proyecto.cuota_mensual == 2_000_000
    assert proyecto.fondo_mensual == 30_000
    # Si no es exacta, se redondea hacia arriba: doce cuotas nunca quedan cortas.
    impar = Proyecto((RubroGasto(uuid4(), "Aseo", 1_000_001),), (), Decimal(1))
    assert impar.cuota_mensual * MESES >= impar.a_repartir
    assert (impar.cuota_mensual - 1) * MESES < impar.a_repartir
    cubierto = Proyecto((rubro,), (IngresoPresupuesto("Arriendo", 30_000_000),), Decimal(1))
    assert (cubierto.a_repartir, cubierto.cuota_mensual, cubierto.fondo_mensual) == (0, 0, 0)


def test_mes_de_corte() -> None:
    hoy = date(2026, 7, 15)
    assert mes_de_corte(2025, hoy) == MESES
    assert mes_de_corte(2026, hoy) == 7
    assert mes_de_corte(2027, hoy) == 0


def test_estado_de_cada_rubro() -> None:
    aseo, vigilancia, jardin, obras = uuid4(), uuid4(), uuid4(), uuid4()
    gastos = (
        RubroGasto(aseo, "Aseo", 1_200_000),
        RubroGasto(vigilancia, "Vigilancia", 1_200_000),
        RubroGasto(jardin, "Jardinería", 1_200_000),
    )
    movimientos = {
        # A marzo se presupuestan 300.000: 250.000 pagados va en rango.
        aseo: MovimientosCategoria("Aseo", {1: 100_000, 3: 150_000}),
        # 400.000 pagados a marzo va por encima, aunque no supere el año.
        vigilancia: MovimientosCategoria("Vigilancia", {2: 400_000}),
        # Lo aprobado sin pagar también cuenta para exceder el año.
        jardin: MovimientosCategoria("Jardinería", {1: 200_000}, comprometido=1_100_000),
        obras: MovimientosCategoria("Obras", {3: 50_000}),
    }
    lineas = {linea.nombre: linea for linea in ejecutar(gastos, movimientos, corte=3)}
    assert lineas["Aseo"].estado == EstadoRubro.EN_RANGO
    assert lineas["Aseo"].presupuesto_a_la_fecha == 300_000
    assert lineas["Aseo"].pagado_por_mes[:3] == (100_000, 0, 150_000)
    assert lineas["Aseo"].porcentaje_anual == Decimal("20.83")
    assert lineas["Vigilancia"].estado == EstadoRubro.POR_ENCIMA
    assert lineas["Vigilancia"].desviacion == 100_000
    assert lineas["Jardinería"].estado == EstadoRubro.EXCEDIDO
    assert lineas["Jardinería"].disponible == -100_000
    # Una categoría con pagos y sin presupuesto aparece al final.
    assert list(lineas)[-1] == "Obras"
    assert lineas["Obras"].estado == EstadoRubro.SIN_PRESUPUESTO
    assert lineas["Obras"].porcentaje_anual is None


def test_categorias_sin_movimiento_ni_presupuesto_no_aparecen() -> None:
    otra = uuid4()
    lineas = ejecutar((), {otra: MovimientosCategoria("Sin uso", {})}, corte=12)
    assert lineas == ()
