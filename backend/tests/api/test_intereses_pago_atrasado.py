"""Pago con fecha de un mes ya cerrado: la mora de la cuenta se corrige, pero el interés de los
meses cerrados (quizá ya exportados) no se reescribe en la contabilidad: la diferencia se
reconoce como ajuste el día de la aprobación (README, sección 6.4)."""

from collections import defaultdict
from datetime import date, timedelta
from uuid import UUID

import httpx

from app.api.deps import Dependencias
from app.domain.cartera import periodo_de
from app.domain.contabilidad import construir_libro
from app.domain.enums import TipoHechoContable
from tests.api.test_anulaciones_cartera import (
    _hechos,
    _mapeos,
    _meses,
    _ordenados,
    _verificar_saldos_contables,
)
from tests.api.test_cartera import (
    Conjunto,
    _aprobar,
    _asobancaria,
    _comprobante,
    _cuenta_vencida,
    _estado,
    _hoy,
)
from tests.conftest import Escenario


def _intereses(escenario: Escenario, cuenta_id: object) -> dict[str, tuple[int, bool]]:
    filas = escenario.consultar(
        "SELECT COALESCE(json_agg(json_build_object('periodo', periodo, 'valor', valor, "
        "'cerrado', cerrado)), '[]') FROM intereses_mora WHERE cuenta_cobro_id = %s",
        (str(cuenta_id),),
    )
    return {f["periodo"]: (int(f["valor"]), bool(f["cerrado"])) for f in filas}


def _ajustes(escenario: Escenario, cuenta_id: object) -> list[dict[str, object]]:
    filas = escenario.consultar(
        "SELECT COALESCE(json_agg(json_build_object('periodo', periodo, 'fecha', fecha, "
        "'valor', valor, 'pago_id', pago_id) ORDER BY periodo), '[]') "
        "FROM ajustes_interes_mora WHERE cuenta_cobro_id = %s",
        (str(cuenta_id),),
    )
    return [{**f, "fecha": date.fromisoformat(f["fecha"])} for f in filas]


async def _libros_anteriores(
    dependencias: Dependencias, c: Conjunto, meses: list[tuple[str, date, date]]
) -> dict[str, tuple[list[tuple[object, ...]], object]]:
    """Hechos y libro contable de cada mes anterior al actual, para compararlos."""
    resultado = {}
    for periodo, desde, hasta in meses[:-1]:
        hechos = await _hechos(dependencias, c.id, desde, hasta)
        libro = construir_libro(periodo, hechos, _mapeos(hechos))
        resultado[periodo] = (_ordenados(hechos), libro)
    return resultado


async def _verificar_pago_atrasado(
    cliente: httpx.AsyncClient,
    escenario: Escenario,
    dependencias: Dependencias,
    c: Conjunto,
    cuenta: dict[str, object],
    antes: dict[str, tuple[int, bool]],
    libros: dict[str, tuple[list[tuple[object, ...]], object]],
    meses: list[tuple[str, date, date]],
) -> UUID:
    """Comprueba lo común tras imputar un pago con fecha en un mes cerrado. Devuelve el pago
    que originó los ajustes."""
    hoy = _hoy()
    actual = periodo_de(hoy)
    despues = _intereses(escenario, cuenta["id"])
    [final] = (await _estado(cliente, c, c.unidad))["cuentas"]  # type: ignore[misc]
    # La cuenta queda con el interés corregido (menor: el abono fue antes).
    assert final["valorInteresMora"] < cuenta["valorInteresMora"]
    assert sum(v for v, _ in despues.values()) == final["valorInteresMora"]

    ajustes = _ajustes(escenario, cuenta["id"])
    assert ajustes, "la corrección de los meses cerrados debe quedar como ajuste"
    por_mes: dict[str, int] = defaultdict(int)
    for ajuste in ajustes:
        assert ajuste["fecha"] == hoy
        assert str(ajuste["periodo"]) < actual
        por_mes[str(ajuste["periodo"])] += int(str(ajuste["valor"]))
    pagos = {ajuste["pago_id"] for ajuste in ajustes}
    assert len(pagos) == 1
    for periodo, (valor, cerrado) in antes.items():
        if periodo >= actual:
            continue
        assert cerrado
        # El mes cerrado, sin los ajustes posteriores, conserva lo que se liquidó en su momento.
        assert despues.get(periodo, (0, True))[0] - por_mes.get(periodo, 0) == valor
    assert sum(por_mes.values()) < 0

    # El libro de cada mes anterior (quizá exportado) se reconstruye idéntico.
    for periodo, (hechos, libro) in (await _libros_anteriores(dependencias, c, meses)).items():
        assert hechos == libros[periodo][0], f"cambió el libro de {periodo}"
        assert libro == libros[periodo][1], f"cambió el libro de {periodo}"
    # La corrección entra en el mes de la aprobación, como interés negativo de la cuenta.
    _, desde, hasta = meses[-1]
    interes_del_mes = sum(
        h.valor
        for h in await _hechos(dependencias, c.id, desde, hasta)
        if h.tipo == TipoHechoContable.INTERES and h.documento_id == UUID(str(cuenta["id"]))
    )
    assert interes_del_mes == sum(por_mes.values()) + despues.get(actual, (0, False))[0]
    # El interés contable de todos los meses cuadra con el de la cuenta.
    total_contable = 0
    for _, desde, hasta in meses:
        total_contable += sum(
            h.valor
            for h in await _hechos(dependencias, c.id, desde, hasta)
            if h.tipo == TipoHechoContable.INTERES and h.documento_id == UUID(str(cuenta["id"]))
        )
    assert total_contable == final["valorInteresMora"]
    await _verificar_saldos_contables(cliente, c, dependencias, meses)
    return UUID(str(pagos.pop()))


async def test_pago_con_fecha_en_mes_cerrado_ajusta_en_el_mes_de_aprobacion(
    cliente: httpx.AsyncClient, escenario: Escenario, dependencias: Dependencias
) -> None:
    c, cuenta = await _cuenta_vencida(cliente, escenario, dependencias, 75)
    hoy = _hoy()
    meses = _meses(hoy - timedelta(days=90), hoy)
    antes = _intereses(escenario, cuenta["id"])
    assert any(cerrado for _, cerrado in antes.values()), "debe haber meses cerrados"
    libros = await _libros_anteriores(dependencias, c, meses)

    vencimiento = date.fromisoformat(str(cuenta["fechaVencimiento"]))
    pago = await _comprobante(
        cliente,
        c,
        int(str(cuenta["valorCapital"])),
        fecha=vencimiento + timedelta(days=10),
        referencia="TRF-ATRASADA",
    )
    await _aprobar(cliente, c, pago["id"])
    origen = await _verificar_pago_atrasado(
        cliente, escenario, dependencias, c, cuenta, antes, libros, meses
    )
    assert origen == UUID(str(pago["id"]))


async def test_recaudo_bancario_con_fecha_en_mes_cerrado_ajusta_sin_reescribir(
    cliente: httpx.AsyncClient, escenario: Escenario, dependencias: Dependencias
) -> None:
    """El extracto de recaudo conciliado tarde sigue el mismo camino que la aprobación."""
    c, cuenta = await _cuenta_vencida(cliente, escenario, dependencias, 75)
    hoy = _hoy()
    meses = _meses(hoy - timedelta(days=90), hoy)
    antes = _intereses(escenario, cuenta["id"])
    libros = await _libros_anteriores(dependencias, c, meses)

    nit = str(escenario.consultar("SELECT nit FROM conjuntos WHERE id = %s", (c.id,)))
    referencia = str(
        escenario.consultar("SELECT referencia_pago FROM unidades WHERE id = %s", (c.unidad,))
    )
    vencimiento = date.fromisoformat(str(cuenta["fechaVencimiento"]))
    archivo = _asobancaria(
        nit, referencia, int(str(cuenta["valorCapital"])), vencimiento + timedelta(days=10)
    )
    respuesta = await cliente.post(
        "/api/v1/cartera/extractos",
        headers=c.admin.encabezados(c.id),
        data={"formato": "RECAUDO_REFERENCIADO", "banco": "Banco de pruebas"},
        files={"archivo": ("recaudo.txt", archivo, "text/plain")},
    )
    assert respuesta.status_code == 201, respuesta.text
    assert respuesta.json()["importacion"]["conciliadas"] == 1
    origen = await _verificar_pago_atrasado(
        cliente, escenario, dependencias, c, cuenta, antes, libros, meses
    )
    canal = escenario.consultar("SELECT canal FROM pagos_cuota WHERE id = %s", (origen,))
    assert canal == "RECAUDO_BANCARIO"


async def test_pago_del_mes_en_curso_no_registra_ajustes(
    cliente: httpx.AsyncClient, escenario: Escenario, dependencias: Dependencias
) -> None:
    """Sin meses cerrados que corregir, la imputación sigue como antes: no hay ajustes y los
    meses cerrados conservan su interés."""
    c, cuenta = await _cuenta_vencida(cliente, escenario, dependencias, 75)
    hoy = _hoy()
    actual = periodo_de(hoy)
    antes = _intereses(escenario, cuenta["id"])
    pago = await _comprobante(cliente, c, int(str(cuenta["valorCapital"])), fecha=hoy)
    await _aprobar(cliente, c, pago["id"])

    despues = _intereses(escenario, cuenta["id"])
    for periodo, interes in antes.items():
        if periodo < actual:
            assert despues[periodo] == interes
    assert _ajustes(escenario, cuenta["id"]) == []
    [final] = (await _estado(cliente, c, c.unidad))["cuentas"]  # type: ignore[misc]
    assert sum(v for v, _ in despues.values()) == final["valorInteresMora"]
    await _verificar_saldos_contables(
        cliente, c, dependencias, _meses(hoy - timedelta(days=90), hoy)
    )
