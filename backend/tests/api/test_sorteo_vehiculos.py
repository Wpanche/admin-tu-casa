"""Sorteo de parqueaderos por vehículo: cupos por tipo, reglas de entrada y exclusión automática
de las unidades con saldo vencido (README, 6.33)."""

from datetime import UTC, date, datetime, timedelta

import httpx

from tests.api.test_parqueaderos import _conjunto, inscribir_vehiculo
from tests.conftest import Escenario

COMPROMISOS = "/api/v1/parqueaderos/sorteos/compromisos"
INSCRITOS = "/api/v1/parqueaderos/sorteos/inscritos"


def _vigencia() -> str:
    return (datetime.now(UTC) + timedelta(days=365)).date().isoformat()


async def _registrar(
    cliente: httpx.AsyncClient, encabezados: dict[str, str], unidad: object, placa: str, tipo: str
) -> str:
    creado = await cliente.post(
        f"/api/v1/unidades/{unidad}/vehiculos",
        headers=encabezados,
        json={"placa": placa, "tipo": tipo},
    )
    assert creado.status_code == 201, creado.text
    return str(creado.json()["id"])


async def _solicitar(
    cliente: httpx.AsyncClient, encabezados: dict[str, str], vehiculo: str, solicita: bool = True
) -> httpx.Response:
    return await cliente.put(
        f"/api/v1/vehiculos/{vehiculo}/solicitud-parqueadero",
        headers=encabezados,
        json={"solicita": solicita},
    )


async def test_la_unidad_inscribe_vehiculos_hasta_el_cupo_de_cada_tipo(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    c = await _conjunto(
        cliente,
        escenario,
        {"parqueaderos.cupo_sorteo_moto": 3, "parqueaderos.cupo_sorteo_bicicleta": 0},
    )
    residente = c.residente.encabezados(c.id)
    carro = await _registrar(cliente, residente, c.unidad, "CUP101", "CARRO")
    otro_carro = await _registrar(cliente, residente, c.unidad, "CUP102", "CARRO")
    moto = await _registrar(cliente, residente, c.unidad, "CUP10A", "MOTO")
    bici = await _registrar(cliente, residente, c.unidad, "BICI01", "BICICLETA")

    inscrito = await _solicitar(cliente, residente, carro)
    assert inscrito.status_code == 200, inscrito.text
    assert inscrito.json()["solicitaParqueadero"] is True
    # 1 carro por unidad (valor por defecto): el segundo no entra hasta retirar el primero.
    segundo = await _solicitar(cliente, residente, otro_carro)
    assert (segundo.status_code, segundo.json()["codigo"]) == (422, "CUPO_SORTEO")
    assert "hasta 1 carro" in segundo.json()["mensaje"]
    assert (await _solicitar(cliente, residente, moto)).status_code == 200
    sin_cupo = await _solicitar(cliente, residente, bici)
    assert (sin_cupo.status_code, sin_cupo.json()["codigo"]) == (422, "CUPO_SORTEO")

    assert (await _solicitar(cliente, residente, carro, solicita=False)).status_code == 200
    assert (await _solicitar(cliente, residente, otro_carro)).status_code == 200

    # Otra unidad no inscribe vehículos ajenos.
    ajeno = await _solicitar(cliente, c.vecino.encabezados(c.id), moto, solicita=False)
    assert ajeno.status_code == 404

    # Cambiar el tipo lo saca del sorteo: cuenta en otro cupo y la unidad decide de nuevo.
    cambiado = await cliente.put(
        f"/api/v1/vehiculos/{moto}",
        headers=residente,
        json={"placa": "CUP10A", "tipo": "CARRO"},
    )
    assert cambiado.status_code == 200, cambiado.text
    assert cambiado.json()["solicitaParqueadero"] is False

    acciones = escenario.consultar(
        "SELECT string_agg(accion, ',' ORDER BY creado_en) FROM audit_log "
        "WHERE conjunto_id = %s AND accion LIKE '%%VEHICULO_SORTEO'",
        (c.id,),
    ).split(",")
    assert acciones.count("INSCRIBIR_VEHICULO_SORTEO") == 3
    assert acciones.count("RETIRAR_VEHICULO_SORTEO") == 1


async def test_la_lista_la_arma_el_sistema_con_las_reglas(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    c = await _conjunto(cliente, escenario, {"parqueaderos.excluir_morosos_sorteo": True})
    admin = c.admin.encabezados(c.id)
    residente = c.residente.encabezados(c.id)
    vecino = c.vecino.encabezados(c.id)

    # 101: un carro aprobado y una moto sin revisar. 102: un carro aprobado, pero la unidad
    # tiene saldo vencido.
    al_dia = await inscribir_vehiculo(cliente, admin, c.unidad, "LIS101")
    moto = await _registrar(cliente, residente, c.unidad, "LIS10A", "MOTO")
    assert (await _solicitar(cliente, residente, moto)).status_code == 200
    moroso = await inscribir_vehiculo(cliente, admin, c.unidad_vecino, "LIS102")
    hoy = date.today()
    escenario.consultar(
        "INSERT INTO cuentas_cobro (conjunto_id, unidad_id, periodo, anio, numero, "
        "fecha_emision, fecha_vencimiento, valor_capital, estado, creada_en) VALUES "
        "(%s, %s, %s, %s, 901, %s, %s, 150000, 'PENDIENTE', now()) RETURNING id",
        (
            c.id,
            c.unidad_vecino,
            "2020-01",
            2020,
            hoy - timedelta(days=60),
            hoy - timedelta(days=30),
        ),
    )

    # Solo la administración ve la lista, con el motivo de cada exclusión.
    assert (await cliente.get(INSCRITOS, headers=vecino)).status_code == 403
    lista = await cliente.get(INSCRITOS, headers=admin)
    assert lista.status_code == 200, lista.text
    motivos = {i["vehiculoId"]: i["motivo"] for i in lista.json()}
    assert motivos == {al_dia: None, moto: "POR_REVISAR", moroso: "SALDO_VENCIDO"}

    # Un documento pedido y sin cargar también deja fuera al vehículo aprobado.
    requisito = await cliente.post(
        "/api/v1/vehiculos/requisitos",
        headers=admin,
        json={"tipoVehiculo": "CARRO", "nombre": "Tarjeta de propiedad"},
    )
    assert requisito.status_code == 201, requisito.text
    [fila] = [
        i for i in (await cliente.get(INSCRITOS, headers=admin)).json() if i["vehiculoId"] == al_dia
    ]
    assert (fila["motivo"], fila["detalle"]) == ("DOCUMENTOS_INCOMPLETOS", "Tarjeta de propiedad")
    sin_nadie = await cliente.post(
        COMPROMISOS,
        headers=admin,
        json={"celdaIds": [str(c.celdas["C-01"])], "vigenciaHasta": _vigencia()},
    )
    assert (sin_nadie.status_code, sin_nadie.json()["codigo"]) == (422, "SIN_PARTICIPANTES")
    retirado = await cliente.delete(
        f"/api/v1/vehiculos/requisitos/{requisito.json()['id']}", headers=admin
    )
    assert retirado.status_code == 204, retirado.text

    # El compromiso solo lleva los vehículos que cumplen y del tipo de las celdas elegidas.
    publicado = await cliente.post(
        COMPROMISOS,
        headers=admin,
        json={"celdaIds": [str(c.celdas["C-01"])], "vigenciaHasta": _vigencia()},
    )
    assert publicado.status_code == 201, publicado.text
    assert publicado.json()["participantes"] == [al_dia]
    sorteo = await cliente.post(f"{COMPROMISOS}/{publicado.json()['id']}/ejecucion", headers=admin)
    assert sorteo.status_code == 201, sorteo.text
    [pareja] = sorteo.json()["resultado"]
    assert (pareja["vehiculoId"], pareja["unidadId"]) == (al_dia, str(c.unidad))
    mi_parqueadero = await cliente.get("/api/v1/parqueaderos/mio", headers=residente)
    assert mi_parqueadero.status_code == 200, mi_parqueadero.text
