"""El paz y salvo no se emite si la unidad tiene cargos por facturar."""

from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest

from app.application.certificados import _exigir_paz_y_salvo
from app.core.errores import Conflicto


class _Cuentas:
    def __init__(self, cargos: list[object]) -> None:
        self._cargos = cargos

    async def con_saldo_de_unidad(self, _conjunto: UUID, _unidad: UUID) -> list[object]:
        return []

    async def cargos_parqueadero_pendientes(self, _conjunto: UUID) -> list[object]:
        return self._cargos


class _Convivencia:
    def __init__(self, multas: list[object]) -> None:
        self._multas = multas

    async def multas_pendientes(self, _conjunto: UUID) -> list[object]:
        return self._multas


def _uow(cargos: list[object], multas: list[object]) -> object:
    return SimpleNamespace(cuentas_cobro=_Cuentas(cargos), convivencia=_Convivencia(multas))


async def test_multa_en_firme_sin_facturar_impide_el_paz_y_salvo() -> None:
    unidad = uuid4()
    multa = SimpleNamespace(unidad_id=unidad, valor=50_000)
    with pytest.raises(Conflicto) as error:
        await _exigir_paz_y_salvo(_uow([], [multa]), uuid4(), unidad)  # type: ignore[arg-type]
    assert error.value.codigo == "UNIDAD_CON_CARGOS_POR_FACTURAR"


async def test_cargo_de_parqueadero_sin_facturar_impide_el_paz_y_salvo() -> None:
    unidad = uuid4()
    cargo = SimpleNamespace(unidad_id=unidad, valor=8_000)
    with pytest.raises(Conflicto):
        await _exigir_paz_y_salvo(_uow([cargo], []), uuid4(), unidad)  # type: ignore[arg-type]


async def test_cargos_de_otra_unidad_no_impiden_el_paz_y_salvo() -> None:
    otra = SimpleNamespace(unidad_id=uuid4(), valor=50_000)
    await _exigir_paz_y_salvo(_uow([otra], [otra]), uuid4(), uuid4())  # type: ignore[arg-type]
