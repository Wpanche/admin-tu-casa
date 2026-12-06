"""Revisión del módulo de egresos, radicación y presupuesto: votación, pagos y radicados."""

from datetime import timedelta

import httpx

from tests.api.test_radicacion import PDF, _factura
from tests.api.test_transparencia import (
    TOPE_URGENTE,
    Conjunto,
    _conjunto,
    _hoy,
    _registrar,
    _votar,
)
from tests.conftest import Escenario
from tests.factura_dian import adjunto, paquete_zip

COMPROBANTE = {"comprobante": ("pago.pdf", b"%PDF-1.4 comprobante", "application/pdf")}


async def _urgente(cliente: httpx.AsyncClient, c: Conjunto, egreso_id: str) -> httpx.Response:
    return await cliente.post(
        f"/api/v1/egresos/{egreso_id}/pago-urgente",
        headers=c.de(c.admin),
        data={"motivo": "Fuga de agua en el tanque", "fechaPago": _hoy().isoformat()},
        files=COMPROBANTE,
    )


async def _aprobado(cliente: httpx.AsyncClient, c: Conjunto, valor: int, soporte: bytes) -> str:
    egreso_id = await _registrar(cliente, c, valor, soporte)
    enviado = await cliente.post(f"/api/v1/egresos/{egreso_id}/envio", headers=c.de(c.admin))
    assert enviado.status_code == 200, enviado.text
    for consejero in c.consejeros:
        assert (await _votar(cliente, c, consejero, egreso_id, "APROBAR")).status_code == 200
    return egreso_id


async def test_el_tope_urgente_cubre_lo_pagado_al_mismo_proveedor(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    c = await _conjunto(cliente, escenario)
    mitad = TOPE_URGENTE // 2 + 1
    primero = await _registrar(cliente, c, mitad, b"%PDF-1.4 primera mitad")
    assert (await _urgente(cliente, c, primero)).status_code == 200
    segundo = await _registrar(cliente, c, mitad, b"%PDF-1.4 segunda mitad")
    partido = await _urgente(cliente, c, segundo)
    assert partido.status_code == 409
    assert partido.json()["codigo"] == "SUPERA_TOPE_URGENTE"


async def test_el_pago_ordinario_no_es_anterior_a_la_aprobacion(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    c = await _conjunto(cliente, escenario)
    egreso_id = await _aprobado(cliente, c, 200_000, b"%PDF-1.4 factura ordinaria")
    url = f"/api/v1/egresos/{egreso_id}/pago"
    antes = await cliente.post(
        url,
        headers=c.de(c.admin),
        data={"fechaPago": (_hoy() - timedelta(days=3)).isoformat()},
        files=COMPROBANTE,
    )
    assert antes.status_code == 422, antes.text
    assert antes.json()["codigo"] == "PAGO_ANTES_DE_APROBAR"
    hoy = await cliente.post(
        url, headers=c.de(c.admin), data={"fechaPago": _hoy().isoformat()}, files=COMPROBANTE
    )
    assert hoy.status_code == 200, hoy.text


async def test_quien_registra_o_paga_no_vota_su_egreso(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    c = await _conjunto(cliente, escenario)
    # La administradora también es consejera.
    escenario.consejero(c.admin, c.id, c.super_admin)
    egreso_id = await _registrar(cliente, c, 200_000)
    enviado = await cliente.post(f"/api/v1/egresos/{egreso_id}/envio", headers=c.de(c.admin))
    assert enviado.status_code == 200, enviado.text
    propio = await _votar(cliente, c, c.admin, egreso_id, "APROBAR")
    assert propio.status_code == 403
    assert propio.json()["codigo"] == "VOTO_INTERESADO"
    voto = await _votar(cliente, c, c.consejeros[0], egreso_id, "APROBAR")
    assert voto.json()["escrutinio"]["habilitados"] == 2

    urgente = await _registrar(cliente, c, 100_000, b"%PDF-1.4 urgente propio")
    assert (await _urgente(cliente, c, urgente)).status_code == 200
    ratifica = await _votar(cliente, c, c.admin, urgente, "APROBAR")
    assert ratifica.json()["codigo"] == "VOTO_INTERESADO"


async def test_el_urgente_pasa_al_consejo_vigente_si_cambia_completo(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    c = await _conjunto(cliente, escenario)
    egreso_id = await _registrar(cliente, c, 100_000)
    assert (await _urgente(cliente, c, egreso_id)).status_code == 200
    for consejero in c.consejeros:
        escenario.consultar(
            "UPDATE membresias SET activo = false WHERE usuario_id = %s AND conjunto_id = %s "
            "RETURNING id",
            (consejero.id, c.id),
        )
    nuevo = escenario.con_consentimiento(escenario.persona(mfa=True), c.politica)
    escenario.consejero(nuevo, c.id, c.super_admin)
    vista = await cliente.get(f"/api/v1/egresos/{egreso_id}", headers=c.de(nuevo))
    assert vista.json()["puedoVotar"] is True
    ratificado = await _votar(cliente, c, nuevo, egreso_id, "APROBAR")
    assert ratificado.status_code == 200, ratificado.text
    assert ratificado.json()["egreso"]["estado"] == "RATIFICADO"


async def test_el_debito_se_compara_con_el_neto_de_retenciones(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    c = await _conjunto(cliente, escenario)
    egreso_id = await _aprobado(cliente, c, 600_000, b"%PDF-1.4 factura con retencion")
    extracto = (
        "Fecha;Descripción;Referencia;Débito;Crédito\n"
        f"{_hoy():%d/%m/%Y};PAGO PROVEEDOR JARDINES;;576.000,00;\n"
    ).encode()
    importado = await cliente.post(
        "/api/v1/cartera/extractos",
        headers=c.de(c.admin),
        data={"formato": "BANCOLOMBIA", "banco": "Bancolombia"},
        files={"archivo": ("extracto.csv", extracto, "text/csv")},
    )
    assert importado.status_code == 201, importado.text
    [debito] = (await cliente.get("/api/v1/egresos/debitos", headers=c.de(c.admin))).json()

    async def pagar(retenciones: int) -> httpx.Response:
        return await cliente.post(
            f"/api/v1/egresos/{egreso_id}/pago",
            headers=c.de(c.admin),
            data={
                "fechaPago": _hoy().isoformat(),
                "movimientoId": debito["id"],
                "retenciones": str(retenciones),
            },
            files=COMPROBANTE,
        )

    assert (await pagar(0)).json()["codigo"] == "VALOR_NO_COINCIDE"
    assert (await pagar(600_000)).json()["codigo"] == "RETENCIONES_INVALIDAS"
    pagado = await pagar(24_000)
    assert pagado.status_code == 200, pagado.text
    assert pagado.json()["egreso"]["retenciones"] == 24_000
    assert pagado.json()["egreso"]["movimientoBancarioId"] == debito["id"]


async def test_el_egreso_rechazado_devuelve_el_radicado_a_la_bandeja(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    c = await _conjunto(cliente, escenario)
    nit = str(escenario.consultar("SELECT nit FROM conjuntos WHERE id = %s", (c.id,)))
    admin = c.de(c.admin)
    radicado = await cliente.post(
        "/api/v1/radicados",
        headers=admin,
        data={"tipo": "FACTURA_ELECTRONICA"},
        files={"factura": ("f.zip", paquete_zip(adjunto(_factura(nit)), PDF), "application/zip")},
    )
    assert radicado.status_code == 201, radicado.text
    radicado_id = radicado.json()["id"]
    convertido = await cliente.post(
        f"/api/v1/radicados/{radicado_id}/egreso",
        headers=admin,
        json={"categoriaId": c.categoria, "medioPago": "TRANSFERENCIA"},
    )
    assert convertido.status_code == 201, convertido.text
    egreso_id = convertido.json()["egreso"]["id"]
    assert (await cliente.post(f"/api/v1/egresos/{egreso_id}/envio", headers=admin)).is_success
    rechazo = await _votar(cliente, c, c.consejeros[0], egreso_id, "RECHAZAR", "Sobrecosto")
    assert rechazo.json()["egreso"]["estado"] == "RECHAZADO"
    pendientes = await cliente.get(
        "/api/v1/radicados", headers=admin, params={"estado": "RADICADO"}
    )
    assert [r["id"] for r in pendientes.json()] == [radicado_id]
    devuelto = await cliente.post(
        f"/api/v1/radicados/{radicado_id}/devolucion",
        headers=admin,
        json={"motivo": "El consejo rechazó el valor"},
    )
    assert devuelto.status_code == 200, devuelto.text


async def test_un_nit_es_un_solo_proveedor_con_o_sin_digito_de_verificacion(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    c = await _conjunto(cliente, escenario)  # Ya registra 900555111-2.
    for variante in ("900555111", "0900555111-7"):
        repetido = await cliente.post(
            "/api/v1/proveedores",
            headers=c.de(c.admin),
            json={"nombre": "Jardines del Valle bis", "nit": variante},
        )
        assert repetido.status_code == 409, repetido.text
