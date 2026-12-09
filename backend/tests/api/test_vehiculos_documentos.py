"""Vehículos con documentos por tipo y revisión de la administración (README, 6.32)."""

from datetime import date, timedelta

import httpx

from app.domain.enums import Rol, TipoResidente
from tests.api.test_registros import PDF, PNG, _base, _residente
from tests.conftest import Escenario


async def _requisito(
    cliente: httpx.AsyncClient, encabezados: dict[str, str], **datos: object
) -> str:
    respuesta = await cliente.post("/api/v1/vehiculos/requisitos", headers=encabezados, json=datos)
    assert respuesta.status_code == 201, respuesta.text
    return str(respuesta.json()["id"])


async def test_la_administracion_define_los_documentos_por_tipo(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    admin, conjunto, politica, unidad = _base(escenario)
    residente = _residente(escenario, conjunto, politica, unidad, TipoResidente.PROPIETARIO)
    del_admin = admin.encabezados(conjunto)

    soat = await _requisito(
        cliente, del_admin, tipoVehiculo="CARRO", nombre="SOAT", pideVencimiento=True
    )
    await _requisito(cliente, del_admin, tipoVehiculo="MOTO", nombre="Licencia de tránsito")
    repetido = await cliente.post(
        "/api/v1/vehiculos/requisitos",
        headers=del_admin,
        json={"tipoVehiculo": "CARRO", "nombre": " soat "},
    )
    assert repetido.json()["codigo"] == "REQUISITO_REPETIDO"

    del_residente = await cliente.post(
        "/api/v1/vehiculos/requisitos",
        headers=residente.encabezados(conjunto),
        json={"tipoVehiculo": "CARRO", "nombre": "Otro"},
    )
    assert del_residente.status_code == 403

    carros = await cliente.get(
        "/api/v1/vehiculos/requisitos?tipo=CARRO", headers=residente.encabezados(conjunto)
    )
    assert [(r["nombre"], r["pideVencimiento"]) for r in carros.json()] == [("SOAT", True)]

    editado = await cliente.put(
        f"/api/v1/vehiculos/requisitos/{soat}",
        headers=del_admin,
        json={"nombre": "SOAT vigente", "pideVencimiento": True},
    )
    assert editado.json()["nombre"] == "SOAT vigente"
    retirado = await cliente.delete(f"/api/v1/vehiculos/requisitos/{soat}", headers=del_admin)
    assert retirado.status_code == 204
    todos = await cliente.get("/api/v1/vehiculos/requisitos", headers=del_admin)
    assert [r["tipoVehiculo"] for r in todos.json()] == ["MOTO"]


async def test_el_vehiculo_se_aprueba_con_los_documentos_completos(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    admin, conjunto, politica, unidad = _base(escenario)
    residente = _residente(escenario, conjunto, politica, unidad, TipoResidente.PROPIETARIO)
    del_admin = admin.encabezados(conjunto)
    del_residente = residente.encabezados(conjunto)
    licencia = await _requisito(cliente, del_admin, tipoVehiculo="CARRO", nombre="Licencia")
    soat = await _requisito(
        cliente, del_admin, tipoVehiculo="CARRO", nombre="SOAT", pideVencimiento=True
    )
    de_moto = await _requisito(cliente, del_admin, tipoVehiculo="MOTO", nombre="Tarjeta")

    creado = await cliente.post(
        f"/api/v1/unidades/{unidad}/vehiculos",
        headers=del_residente,
        json={"placa": "ABC123", "tipo": "CARRO"},
    )
    vehiculo = creado.json()
    assert vehiculo["estado"] == "PENDIENTE"
    url = f"/api/v1/vehiculos/{vehiculo['id']}"

    incompleto = await cliente.post(f"{url}/aprobacion", headers=del_admin)
    assert incompleto.json()["codigo"] == "DOCUMENTOS_INCOMPLETOS"
    assert "Licencia" in incompleto.json()["mensaje"]

    otro_tipo = await cliente.post(
        f"{url}/documentos",
        headers=del_residente,
        data={"requisitoId": de_moto},
        files={"archivo": ("tarjeta.pdf", PDF, "application/pdf")},
    )
    assert otro_tipo.json()["codigo"] == "REQUISITO_OTRO_TIPO"
    sin_fecha = await cliente.post(
        f"{url}/documentos",
        headers=del_residente,
        data={"requisitoId": soat},
        files={"archivo": ("soat.pdf", PDF, "application/pdf")},
    )
    assert sin_fecha.json()["codigo"] == "VENCIMIENTO_REQUERIDO"
    vencido = await cliente.post(
        f"{url}/documentos",
        headers=del_residente,
        data={"requisitoId": soat, "venceEn": (date.today() - timedelta(days=1)).isoformat()},
        files={"archivo": ("soat.pdf", PDF, "application/pdf")},
    )
    assert vencido.json()["codigo"] == "DOCUMENTO_VENCIDO"

    for requisito, extra in ((licencia, {}), (licencia, {}), (soat, {"venceEn": "2030-01-31"})):
        subido = await cliente.post(
            f"{url}/documentos",
            headers=del_residente,
            data={"requisitoId": requisito, **extra},
            files={"archivo": ("doc.png", PNG, "image/png")},
        )
        assert subido.status_code == 201, subido.text
    documentos = await cliente.get(f"{url}/documentos", headers=del_admin)
    assert len(documentos.json()) == 3
    assert documentos.json()[2]["venceEn"] == "2030-01-31"
    descarga = await cliente.get(
        f"{url}/documentos/{documentos.json()[0]['id']}/descarga", headers=del_admin
    )
    assert descarga.json()["url"].startswith("https://almacen-de-pruebas.invalid/")

    del_residente_aprueba = await cliente.post(f"{url}/aprobacion", headers=del_residente)
    assert del_residente_aprueba.status_code == 403
    pendientes = await cliente.get("/api/v1/vehiculos?estado=PENDIENTE", headers=del_admin)
    assert [v["placa"] for v in pendientes.json()] == ["ABC123"]

    aprobado = await cliente.post(f"{url}/aprobacion", headers=del_admin)
    assert aprobado.status_code == 200, aprobado.text
    assert aprobado.json()["estado"] == "APROBADO"
    assert aprobado.json()["revisadoEn"] is not None

    # Quitar un documento de un vehículo aprobado lo devuelve a revisión.
    quitado = await cliente.delete(
        f"{url}/documentos/{documentos.json()[0]['id']}", headers=del_residente
    )
    assert quitado.status_code == 204
    actual = await cliente.get(f"/api/v1/vehiculos?unidad_id={unidad}", headers=del_residente)
    assert actual.json()[0]["estado"] == "PENDIENTE"
    assert actual.json()[0]["revisadoEn"] is None
    auditoria = escenario.consultar(
        "SELECT string_agg(accion, ',') FROM audit_log WHERE entidad_id = %s",
        (vehiculo["id"],),
    )
    assert "APROBAR_VEHICULO" in auditoria.split(",")


async def test_el_rechazo_pide_motivo_y_cambiar_la_placa_vuelve_a_revision(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    admin, conjunto, politica, unidad = _base(escenario)
    residente = _residente(escenario, conjunto, politica, unidad, TipoResidente.PROPIETARIO)
    del_admin = admin.encabezados(conjunto)
    creado = await cliente.post(
        f"/api/v1/unidades/{unidad}/vehiculos",
        headers=residente.encabezados(conjunto),
        json={"placa": "XYZ98A", "tipo": "MOTO"},
    )
    url = f"/api/v1/vehiculos/{creado.json()['id']}"

    sin_motivo = await cliente.post(f"{url}/rechazo", headers=del_admin, json={"motivo": "no"})
    assert sin_motivo.status_code == 422
    rechazado = await cliente.post(
        f"{url}/rechazo", headers=del_admin, json={"motivo": "La tarjeta no es legible"}
    )
    assert rechazado.json()["estado"] == "RECHAZADO"
    assert rechazado.json()["motivoRechazo"] == "La tarjeta no es legible"

    # Sin requisitos configurados para motos, se puede aprobar de una vez.
    aprobado = await cliente.post(f"{url}/aprobacion", headers=del_admin)
    assert aprobado.json()["estado"] == "APROBADO"
    editado = await cliente.put(
        url,
        headers=residente.encabezados(conjunto),
        json={"placa": "XYZ98B", "tipo": "MOTO"},
    )
    assert editado.json()["estado"] == "PENDIENTE"
    assert editado.json()["motivoRechazo"] is None

    guarda = escenario.persona()
    escenario.acepta(guarda, politica)
    escenario.membresia(guarda, conjunto, Rol.GUARD)
    sin_documentos = await cliente.get(f"{url}/documentos", headers=guarda.encabezados(conjunto))
    assert sin_documentos.status_code == 404
