"""Fase 13: presupuesto anual aprobado por la asamblea, cuotas por unidad y ejecución."""

from datetime import timedelta

import httpx

from tests.api.test_transparencia import Conjunto, _conjunto, _hoy, _registrar
from tests.conftest import Escenario

ACTA = b"%PDF-1.4 acta de la asamblea"


async def _aprobar(
    cliente: httpx.AsyncClient, c: Conjunto, anio: int, **cambios: object
) -> httpx.Response:
    datos = {"fechaAsamblea": _hoy().isoformat(), "observaciones": "Asamblea ordinaria"}
    datos.update({k: str(v) for k, v in cambios.items() if k != "acta"})
    contenido = cambios.get("acta", ACTA)
    return await cliente.post(
        f"/api/v1/presupuestos/{anio}/aprobaciones",
        headers=c.de(c.admin),
        data=datos,
        files={"acta": ("acta.pdf", contenido, "application/pdf")},
    )


async def _pagar_urgente(cliente: httpx.AsyncClient, c: Conjunto, valor: int) -> None:
    egreso_id = await _registrar(cliente, c, valor, f"%PDF-1.4 factura {valor}".encode())
    pagado = await cliente.post(
        f"/api/v1/egresos/{egreso_id}/pago-urgente",
        headers=c.de(c.admin),
        data={"motivo": "Daño en la bomba de agua", "fechaPago": _hoy().isoformat()},
        files={"comprobante": ("pago.pdf", b"%PDF-1.4 comprobante", "application/pdf")},
    )
    assert pagado.status_code == 200, pagado.text


async def test_presupuesto_aprobado_cuotas_y_ejecucion(  # noqa: PLR0915
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    c = await _conjunto(cliente, escenario)
    anio = _hoy().year
    url = f"/api/v1/presupuestos/{anio}"

    # El borrador toma el presupuesto de las categorías de egreso.
    vista = (await cliente.get(url, headers=c.de(c.admin))).json()
    assert [(g["nombre"], g["valor"]) for g in vista["borrador"]["gastos"]] == [
        ("Mantenimiento", 24_000_000)
    ]
    assert vista["borrador"]["cuotaMensual"] == 2_000_000
    assert vista["versiones"] == []
    assert vista["borradorDifiere"] is True
    assert vista["cuotaVigente"] == 0

    # Otros ingresos reducen lo que se reparte en cuotas.
    repetido = await cliente.put(
        f"{url}/ingresos",
        headers=c.de(c.admin),
        json={"ingresos": [{"nombre": "Arriendo", "valor": 1}, {"nombre": "arriendo", "valor": 2}]},
    )
    assert repetido.status_code == 422
    ajeno = await cliente.put(f"{url}/ingresos", headers=c.de(c.auditor), json={"ingresos": []})
    assert ajeno.status_code == 403
    ingresos = await cliente.put(
        f"{url}/ingresos",
        headers=c.de(c.admin),
        json={"ingresos": [{"nombre": "Parqueadero de visitantes", "valor": 1_200_000}]},
    )
    assert ingresos.status_code == 200, ingresos.text
    assert ingresos.json()["borrador"]["cuotaMensual"] == 1_900_000
    assert ingresos.json()["borrador"]["fondoMensual"] == 19_000

    # Sin aprobación, el propietario no ve ni el borrador ni la ejecución.
    propia = (await cliente.get(url, headers=c.de(c.residente))).json()
    assert propia["borrador"] is None
    assert propia["cuotaVigente"] is None
    sin_aprobar = await cliente.get(f"{url}/ejecucion", headers=c.de(c.residente))
    assert sin_aprobar.status_code == 404

    # La aprobación exige una asamblea ya celebrada y el acta en PDF.
    futura = await _aprobar(cliente, c, anio, fechaAsamblea=_hoy() + timedelta(days=1))
    assert futura.status_code == 422
    sin_pdf = await _aprobar(cliente, c, anio, acta=b"no es un pdf")
    assert sin_pdf.status_code == 422
    consejero = await cliente.post(
        f"{url}/aprobaciones",
        headers=c.de(c.consejeros[0]),
        data={"fechaAsamblea": _hoy().isoformat()},
        files={"acta": ("acta.pdf", ACTA, "application/pdf")},
    )
    assert consejero.status_code == 403
    aprobado = await _aprobar(cliente, c, anio)
    assert aprobado.status_code == 201, aprobado.text
    version = aprobado.json()["versiones"][0]
    assert version["version"] == 1
    assert version["proyecto"]["cuotaMensual"] == 1_900_000
    assert aprobado.json()["borradorDifiere"] is False
    igual = await _aprobar(cliente, c, anio)
    assert igual.status_code == 409
    acta = await cliente.get(f"{url}/versiones/1/acta", headers=c.de(c.residente))
    assert acta.status_code == 200, acta.text

    # Cuota por unidad según coeficiente (una sola unidad con el 100 %).
    cuotas = await cliente.get(f"{url}/cuotas", headers=c.de(c.consejeros[0]))
    assert cuotas.status_code == 200, cuotas.text
    [cuota] = cuotas.json()["cuotas"]
    assert (cuota["ordinaria"], cuota["fondo"], cuota["total"]) == (1_900_000, 19_000, 1_919_000)
    assert cuota["diferencia"] == 1_919_000
    assert (await cliente.get(f"{url}/cuotas", headers=c.de(c.residente))).status_code == 403

    # Ejecución: lo pagado, lo aprobado sin pagar y lo que está en votación.
    await _pagar_urgente(cliente, c, 400_000)
    en_votacion = await _registrar(cliente, c, 250_000, b"%PDF-1.4 factura en votacion")
    assert (
        await cliente.post(f"/api/v1/egresos/{en_votacion}/envio", headers=c.de(c.admin))
    ).status_code == 200
    ejecucion = await cliente.get(f"{url}/ejecucion", headers=c.de(c.residente))
    assert ejecucion.status_code == 200, ejecucion.text
    datos = ejecucion.json()
    assert datos["version"] == 1
    assert datos["corte"] == _hoy().month
    [linea] = datos["lineas"]
    assert linea["presupuestoAnual"] == 24_000_000
    assert linea["presupuestoALaFecha"] == 2_000_000 * _hoy().month
    assert linea["ejecutado"] == 400_000
    assert linea["pagadoPorMes"][_hoy().month - 1] == 400_000
    assert linea["enTramite"] == 250_000
    assert linea["estado"] == "EN_RANGO"
    assert [i["mes"] for i in datos["ingresos"]] == list(range(1, _hoy().month + 1))
    assert datos["ingresos"][0]["presupuestado"] == 1_919_000

    # Reforma: la asamblea baja el presupuesto; el siguiente pago lo supera y alerta.
    escenario.consultar(
        "UPDATE presupuestos_egreso SET valor = 600000 WHERE categoria_id = %s RETURNING 1",
        (c.categoria,),
    )
    # Con más ingresos que gastos no hay cuota que aprobar.
    cubre = await _aprobar(cliente, c, anio)
    assert cubre.status_code == 409
    assert cubre.json()["codigo"] == "INGRESOS_CUBREN_GASTOS"
    sin_ingresos = await cliente.put(
        f"{url}/ingresos", headers=c.de(c.admin), json={"ingresos": []}
    )
    assert sin_ingresos.status_code == 200, sin_ingresos.text
    reforma = await _aprobar(cliente, c, anio)
    assert reforma.status_code == 201, reforma.text
    assert [v["version"] for v in reforma.json()["versiones"]] == [2, 1]
    # Los dos urgentes van al mismo proveedor: el tope cubre su suma.
    escenario.consultar(
        "UPDATE configuracion_egresos SET tope_urgente = 1000000 WHERE conjunto_id = %s "
        "RETURNING 1",
        (c.id,),
    )
    await _pagar_urgente(cliente, c, 300_000)
    alertas = (await cliente.get("/api/v1/alertas", headers=c.de(c.consejeros[0]))).json()
    excedidas = [a for a in alertas if a["tipo"] == "PRESUPUESTO_EXCEDIDO"]
    assert len(excedidas) == 1
    assert "Mantenimiento" in excedidas[0]["descripcion"]
    assert excedidas[0]["valor"] == 100_000
    final = (await cliente.get(f"{url}/ejecucion", headers=c.de(c.admin))).json()
    assert final["version"] == 2
    assert final["lineas"][0]["estado"] == "EXCEDIDO"
    assert final["lineas"][0]["disponible"] == -100_000
