"""Sorteo por vehículo: cada celda va a un vehículo de su tipo y el resultado se reproduce."""

from uuid import UUID, uuid4

from app.domain.enums import TipoVehiculo
from app.domain.parqueaderos import VehiculoSorteo, sortear_por_tipo
from app.domain.sorteos import lista_parqueaderos_vehiculos

SEMILLA = "ab" * 32


def _vehiculos(tipo: TipoVehiculo, cuantos: int) -> list[VehiculoSorteo]:
    return [VehiculoSorteo(uuid4(), uuid4(), tipo) for _ in range(cuantos)]


def test_cada_celda_va_a_un_vehiculo_de_su_tipo() -> None:
    carros = _vehiculos(TipoVehiculo.CARRO, 5)
    motos = _vehiculos(TipoVehiculo.MOTO, 2)
    celdas = [uuid4() for _ in range(4)]
    tipos = [TipoVehiculo.CARRO, TipoVehiculo.MOTO, TipoVehiculo.CARRO, TipoVehiculo.BICICLETA]
    resultado = sortear_por_tipo(SEMILLA, carros + motos, celdas, tipos)
    tipo_de = {v.vehiculo_id: v.tipo for v in carros + motos}
    # La celda de bicicleta queda libre: no hay bicicletas inscritas.
    assert [c for _, c in resultado] == celdas[:3]
    assert [tipo_de[v] for v, _ in resultado] == tipos[:3]
    assert len({v for v, _ in resultado}) == 3


def test_el_resultado_no_depende_del_orden_de_entrada() -> None:
    vehiculos = _vehiculos(TipoVehiculo.CARRO, 6) + _vehiculos(TipoVehiculo.MOTO, 3)
    celdas = [uuid4() for _ in range(4)]
    tipos = [TipoVehiculo.MOTO, TipoVehiculo.CARRO, TipoVehiculo.CARRO, TipoVehiculo.MOTO]
    uno = sortear_por_tipo(SEMILLA, vehiculos, celdas, tipos)
    otro = sortear_por_tipo(SEMILLA, list(reversed(vehiculos)), celdas, tipos)
    assert uno == otro
    assert sortear_por_tipo("cd" * 32, vehiculos, celdas, tipos) != uno or len(vehiculos) < 2


def test_la_lista_canonica_lleva_unidad_y_tipo() -> None:
    v = UUID("00000000-0000-4000-8000-000000000002")
    u = UUID("00000000-0000-4000-8000-000000000001")
    c = UUID("00000000-0000-4000-8000-000000000003")
    lista = lista_parqueaderos_vehiculos([(v, u, TipoVehiculo.MOTO)], [c], [TipoVehiculo.MOTO])
    assert lista == f"vehiculo:{v}:{u}:MOTO\ncelda:{c}:MOTO"
