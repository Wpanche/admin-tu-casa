"""La página de venta lee la tarifa vigente y el contacto que registró el SUPER_ADMIN."""

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import httpx

from tests.api.test_suscripciones import _EMISOR, _tarifa
from tests.conftest import ZONA_PRUEBAS, Escenario, Persona


async def test_sin_tarifa_la_pagina_no_inventa_precios(cliente: httpx.AsyncClient) -> None:
    respuesta = await cliente.get("/api/v1/publico/tarifa")
    assert respuesta.status_code == 200, respuesta.text
    assert respuesta.json() == {"plan": None, "contacto": None, "resumenPlataforma": None}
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
        "whatsapp": None,
        "urlDemo": None,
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


def _conjunto_suscrito(
    escenario: Escenario, sa: Persona, estado: str, viviendas: int, activo: bool = True
) -> None:
    conjunto = escenario.conjunto(sa)
    for i in range(viviendas):
        escenario.unidad(conjunto, f"{i + 1:03d}")
    # Locales y parqueaderos no son viviendas.
    escenario.consultar(
        "INSERT INTO unidades (conjunto_id, numero, tipo, coeficiente) "
        "VALUES (%s, 'L1', 'LOCAL', 1) RETURNING id",
        (conjunto,),
    )
    cancelada = estado == "CANCELADA"
    escenario.consultar(
        "INSERT INTO suscripciones (conjunto_id, estado, periodicidad, fecha_inicio, "
        "creada_por_id, creada_en, cancelada_en, motivo_cancelacion) "
        "VALUES (%s, %s, 'MENSUAL', current_date, %s, now(), "
        "CASE WHEN %s THEN now() END, CASE WHEN %s THEN 'Se retiró' END) RETURNING id",
        (conjunto, estado, sa.id, cancelada, cancelada),
    )
    if not activo:
        escenario.consultar(
            "UPDATE conjuntos SET activo = false WHERE id = %s RETURNING id", (conjunto,)
        )


async def test_whatsapp_demo_y_cifras_reales_de_la_plataforma(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    sa = escenario.persona(super_admin=True, mfa=True)
    politica = escenario.politica(sa)
    escenario.acepta(sa, politica)
    encabezados = sa.encabezados()
    otra = escenario.con_consentimiento(escenario.persona(mfa=True), politica)
    url = "/api/v1/plataforma/presencia-comercial"

    assert (await cliente.get(url, headers=otra.encabezados())).status_code == 403
    assert (await cliente.put(url, headers=otra.encabezados(), json={})).status_code == 403
    inicial = await cliente.get(url, headers=encabezados)
    assert inicial.json() == {"whatsapp": None, "urlDemo": None, "mostrarCifrasPublicas": False}

    for cuerpo, codigo in (
        ({"urlDemo": "http://agenda.example.com/tucasa"}, "URL_DEMO_INVALIDA"),
        ({"whatsapp": "llámanos"}, "WHATSAPP_INVALIDO"),
    ):
        r = await cliente.put(url, headers=encabezados, json=cuerpo)
        assert (r.status_code, r.json()["codigo"]) == (422, codigo), r.text

    r = await cliente.put(
        url,
        headers=encabezados,
        json={
            "whatsapp": "+57 300 123 4567",
            "urlDemo": " https://agenda.example.com/tucasa ",
            "mostrarCifrasPublicas": True,
        },
    )
    assert r.status_code == 200, r.text
    assert r.json() == {
        "whatsapp": "573001234567",
        "urlDemo": "https://agenda.example.com/tucasa",
        "mostrarCifrasPublicas": True,
    }
    assert (
        escenario.consultar(
            "SELECT count(*) FROM audit_log WHERE accion = 'PRESENCIA_COMERCIAL_PLATAFORMA' "
            "AND usuario_id = %s",
            (sa.id,),
        )
        == 1
    )

    # Sin datos de contacto de tuCasa no hay a quién escribir.
    publica = (await cliente.get("/api/v1/publico/tarifa")).json()
    assert publica["contacto"] is None
    r = await cliente.put("/api/v1/plataforma/datos-facturacion", headers=encabezados, json=_EMISOR)
    assert r.status_code == 200, r.text
    contacto = (await cliente.get("/api/v1/publico/tarifa")).json()["contacto"]
    assert (contacto["whatsapp"], contacto["urlDemo"]) == (
        "573001234567",
        "https://agenda.example.com/tucasa",
    )

    # Con menos de tres conjuntos no se muestran cifras, aunque estén habilitadas.
    _conjunto_suscrito(escenario, sa, "ACTIVA", 3)
    _conjunto_suscrito(escenario, sa, "PRUEBA", 2)
    assert (await cliente.get("/api/v1/publico/tarifa")).json()["resumenPlataforma"] is None
    _conjunto_suscrito(escenario, sa, "EN_MORA", 1)
    # Los cancelados, los inactivos y los que no tienen suscripción no cuentan.
    _conjunto_suscrito(escenario, sa, "CANCELADA", 5)
    _conjunto_suscrito(escenario, sa, "ACTIVA", 7, activo=False)
    escenario.unidad(escenario.conjunto(sa), "101")
    publica = (await cliente.get("/api/v1/publico/tarifa")).json()
    assert publica["resumenPlataforma"] == {"conjuntosActivos": 3, "viviendasGestionadas": 6}

    # Si el SUPER_ADMIN las retira, desaparecen; el WhatsApp sigue.
    r = await cliente.put(
        url,
        headers=encabezados,
        json={"whatsapp": "573001234567", "urlDemo": None, "mostrarCifrasPublicas": False},
    )
    assert r.status_code == 200, r.text
    publica = (await cliente.get("/api/v1/publico/tarifa")).json()
    assert publica["resumenPlataforma"] is None
    assert publica["contacto"]["whatsapp"] == "573001234567"
