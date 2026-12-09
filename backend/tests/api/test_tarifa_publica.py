"""La página de venta lee la tarifa vigente y el contacto que registró el SUPER_ADMIN."""

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import httpx

from tests.api.test_suscripciones import _EMISOR, _tarifa
from tests.conftest import ZONA_PRUEBAS, Escenario


async def test_sin_tarifa_la_pagina_no_inventa_precios(cliente: httpx.AsyncClient) -> None:
    respuesta = await cliente.get("/api/v1/publico/tarifa")
    assert respuesta.status_code == 200, respuesta.text
    assert respuesta.json() == {"plan": None, "contacto": None}
    cotizacion = await cliente.get("/api/v1/publico/tarifa/cotizacion", params={"viviendas": 80})
    assert cotizacion.status_code == 404
    assert cotizacion.json()["codigo"] == "SIN_TARIFA"


async def test_muestra_la_tarifa_vigente_y_cotiza_con_el_calculo_de_la_factura(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    hoy = datetime.now(ZoneInfo(ZONA_PRUEBAS)).date()
    sa = escenario.persona(super_admin=True, mfa=True)
    escenario.acepta(sa, escenario.politica(sa))
    encabezados = sa.encabezados()
    for tarifa in (
        _tarifa(hoy, nombre="Tarifa vigente"),
        # Una versión futura no se publica hasta su fecha.
        _tarifa(hoy + timedelta(days=30), nombre="Tarifa futura", valorMinimoMensual=1),
    ):
        r = await cliente.post("/api/v1/plataforma/tarifas", headers=encabezados, json=tarifa)
        assert r.status_code == 201, r.text
    r = await cliente.put(
        "/api/v1/plataforma/datos-facturacion",
        headers=encabezados,
        json={**_EMISOR, "telefono": "6015550000"},
    )
    assert r.status_code == 200, r.text

    publica = (await cliente.get("/api/v1/publico/tarifa")).json()
    plan = publica["plan"]
    assert plan["nombre"] == "Tarifa vigente"
    assert plan["valorMinimoMensual"] == 100_000
    assert [t["valorPorVivienda"] for t in plan["tramos"]] == [40_000, 30_000]
    # Nada interno: ni ids, ni días de gracia, ni quién la creó.
    assert not {"id", "diasGracia", "diasPago", "creadoEn"} & set(plan)
    assert publica["contacto"] == {
        "nombre": _EMISOR["razonSocial"],
        "ciudad": _EMISOR["ciudad"],
        "telefono": "6015550000",
        "email": _EMISOR["email"],
    }

    # 80 viviendas: 50 × 40.000 + 30 × 30.000 = 2.900.000; anual con 10 % de descuento.
    c = (await cliente.get("/api/v1/publico/tarifa/cotizacion", params={"viviendas": 80})).json()
    assert c["mensual"]["valorTotal"] == 2_900_000
    assert c["anual"]["valorTotal"] == 2_900_000 * 12 * 9 // 10
    assert len(c["mensual"]["pasos"]) == 2
    # Pocas viviendas: se cobra el mínimo mensual.
    c = (await cliente.get("/api/v1/publico/tarifa/cotizacion", params={"viviendas": 2})).json()
    assert c["mensual"]["valorTotal"] == 100_000

    for invalida in (0, -1, 100_001):
        r = await cliente.get("/api/v1/publico/tarifa/cotizacion", params={"viviendas": invalida})
        assert r.status_code == 422
