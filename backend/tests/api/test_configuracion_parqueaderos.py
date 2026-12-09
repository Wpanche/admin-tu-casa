"""Secciones PARQUEADEROS y RECAUDO del motor de configuración."""

import io
from typing import Any
from uuid import UUID

import httpx
from openpyxl import load_workbook

from app.domain.enums import Rol, TipoResidente
from tests.conftest import Escenario, Persona
from tests.dobles import AlmacenSecretosEnMemoria

SECRETOS_PRUEBAS = {
    "llavePrivada": "prv_test_abcdefghij1234",
    "secretoEventos": "test_events_abcdefghij",
    "secretoIntegridad": "test_integrity_abcdefghij",
}


def _base(escenario: Escenario) -> tuple[Persona, Persona, UUID, UUID]:
    super_admin = escenario.persona(super_admin=True, mfa=True)
    politica = escenario.politica(super_admin)
    conjunto = escenario.conjunto(super_admin)
    admin = escenario.persona(mfa=True)
    escenario.acepta(admin, politica)
    escenario.membresia(admin, conjunto, Rol.ADMIN)
    return super_admin, admin, conjunto, politica


async def _proponer(
    cliente: httpx.AsyncClient, admin: Persona, conjunto: UUID, cambios: dict[str, object]
) -> httpx.Response:
    return await cliente.post(
        "/api/v1/configuracion/cambios",
        headers=admin.encabezados(conjunto),
        json={
            "motivo": "Parqueaderos y recaudo",
            "cambios": [{"parametro": k, "valor": v} for k, v in cambios.items()],
        },
    )


async def _valores(
    cliente: httpx.AsyncClient, admin: Persona, conjunto: UUID, seccion: str
) -> dict[str, Any]:
    vigente = await cliente.get("/api/v1/configuracion", headers=admin.encabezados(conjunto))
    datos = next(s for s in vigente.json()["secciones"] if s["seccion"] == seccion)
    return {p["parametro"]: p["valor"] for p in datos["parametros"]}


def _celda(categoria: str, zona: str = "Sótano 1", tipo: str = "CARRO") -> dict[str, object]:
    return {"zona": zona, "tipoVehiculo": tipo, "categoria": categoria}


async def test_modalidad_celdas_y_tarifas(cliente: httpx.AsyncClient, escenario: Escenario) -> None:
    _, admin, conjunto, _ = _base(escenario)
    valores = await _valores(cliente, admin, conjunto, "PARQUEADEROS")
    assert valores["parqueaderos.modalidad"] == "SIN_PARQUEADERO"
    assert valores["parqueaderos.horas_max_visitante"] == 4
    assert valores["parqueaderos.minutos_vigencia_aviso_llegada"] == 30
    assert valores["parqueaderos.tarifa.CARRO"] is None

    # Sin modalidad no se pueden crear celdas.
    sin_modalidad = await _proponer(
        cliente, admin, conjunto, {"parqueaderos.celda.nueva.V-01": _celda("VISITANTE")}
    )
    assert sin_modalidad.status_code == 422

    # La modalidad PRIVADO no admite celdas comunales.
    comunal = await _proponer(
        cliente,
        admin,
        conjunto,
        {
            "parqueaderos.modalidad": "PRIVADO",
            "parqueaderos.celda.nueva.C-01": _celda("COMUNAL"),
        },
    )
    assert comunal.status_code == 422

    creadas = await _proponer(
        cliente,
        admin,
        conjunto,
        {
            "parqueaderos.modalidad": "MIXTO",
            "parqueaderos.celda.nueva.v-01": _celda("VISITANTE"),
            "parqueaderos.celda.nueva.C-01": _celda("COMUNAL"),
            "parqueaderos.celda.nueva.M-01": _celda("MOVILIDAD_REDUCIDA"),
            "parqueaderos.celda.nueva.P-01": _celda("PRIVADO", tipo="MOTO"),
        },
    )
    assert creadas.status_code == 201, creadas.text
    valores = await _valores(cliente, admin, conjunto, "PARQUEADEROS")
    celdas = {
        v["codigo"]: (k, v) for k, v in valores.items() if k.startswith("parqueaderos.celda.")
    }
    assert set(celdas) == {"V-01", "C-01", "M-01", "P-01"}

    repetida = await _proponer(
        cliente, admin, conjunto, {"parqueaderos.celda.nueva.V-01": _celda("VISITANTE")}
    )
    assert repetida.status_code == 409

    # Pasar a PRIVADO exige retirar antes la celda comunal.
    parametro_comunal, comunal_actual = celdas["C-01"]
    a_privado = await _proponer(cliente, admin, conjunto, {"parqueaderos.modalidad": "PRIVADO"})
    assert a_privado.status_code == 422
    retirada = await _proponer(
        cliente,
        admin,
        conjunto,
        {
            "parqueaderos.modalidad": "PRIVADO",
            parametro_comunal: {**comunal_actual, "activo": False},
        },
    )
    assert retirada.status_code == 201, retirada.text

    # El cobro necesita al menos una tarifa activa y la fracción si se cobra por fracciones.
    sin_tarifa = await _proponer(cliente, admin, conjunto, {"parqueaderos.cobro_activo": True})
    assert sin_tarifa.status_code == 422
    sin_fraccion = await _proponer(
        cliente, admin, conjunto, {"parqueaderos.unidad_cobro": "FRACCION_MINUTOS"}
    )
    assert sin_fraccion.status_code == 422
    tarifa = {"activa": True, "minutosGratis": 120, "valorHora": 3000, "topeDiario": 25000}
    cobro = await _proponer(
        cliente,
        admin,
        conjunto,
        {
            "parqueaderos.cobro_activo": True,
            "parqueaderos.tarifa.CARRO": tarifa,
            "parqueaderos.metodos_permitidos": ["WOMPI", "EFECTIVO", "EFECTIVO"],
        },
    )
    assert cobro.status_code == 201, cobro.text
    valores = await _valores(cliente, admin, conjunto, "PARQUEADEROS")
    assert valores["parqueaderos.tarifa.CARRO"] == tarifa
    assert valores["parqueaderos.metodos_permitidos"] == ["EFECTIVO", "WOMPI"]
    assert valores["parqueaderos.cobro_activo"] is True

    versiones = escenario.consultar(
        "SELECT count(*) FROM tarifas_parqueadero_visitante WHERE conjunto_id = %s", (conjunto,)
    )
    assert versiones == 1


async def test_celda_unidad_privada_debe_ser_parqueadero(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    _, admin, conjunto, _ = _base(escenario)
    apartamento = escenario.unidad(conjunto, "101")
    parqueadero = escenario.consultar(
        "INSERT INTO unidades (conjunto_id, torre_bloque, numero, tipo, coeficiente) "
        "VALUES (%s, 'P', '12', 'PARQUEADERO', 0.5) RETURNING id",
        (conjunto,),
    )
    con_apartamento = await _proponer(
        cliente,
        admin,
        conjunto,
        {
            "parqueaderos.modalidad": "PRIVADO",
            "parqueaderos.celda.nueva.P-12": {
                **_celda("PRIVADO"),
                "unidadPrivadaId": str(apartamento),
            },
        },
    )
    assert con_apartamento.status_code == 422
    correcta = await _proponer(
        cliente,
        admin,
        conjunto,
        {
            "parqueaderos.modalidad": "PRIVADO",
            "parqueaderos.celda.nueva.P-12": {
                **_celda("PRIVADO"),
                "unidadPrivadaId": str(parqueadero),
            },
        },
    )
    assert correcta.status_code == 201, correcta.text


async def test_recaudo_guarda_secretos_solo_en_el_almacen(
    cliente: httpx.AsyncClient, escenario: Escenario, secretos: AlmacenSecretosEnMemoria
) -> None:
    _, admin, conjunto, _ = _base(escenario)

    # La llave pública debe corresponder al modo.
    modo_errado = await _proponer(
        cliente,
        admin,
        conjunto,
        {"recaudo.wompi_llave_publica": "pub_prod_abcdefghij"},
    )
    assert modo_errado.status_code == 422
    # Wompi activo exige llaves.
    sin_llaves = await _proponer(cliente, admin, conjunto, {"recaudo.wompi_activo": True})
    assert sin_llaves.status_code == 422
    assert secretos.secretos == {}

    activado = await _proponer(
        cliente,
        admin,
        conjunto,
        {
            "recaudo.wompi_activo": True,
            "recaudo.wompi_llave_publica": "pub_test_abcdefghij",
            "recaudo.wompi_secretos": SECRETOS_PRUEBAS,
            "recaudo.canales_cuotas": ["WOMPI"],
        },
    )
    assert activado.status_code == 201, activado.text
    assert "prv_test_abcdefghij1234" not in activado.text
    assert len(secretos.secretos) == 1
    referencia, guardado = next(iter(secretos.secretos.items()))
    assert guardado == SECRETOS_PRUEBAS
    assert str(conjunto) in referencia

    valores = await _valores(cliente, admin, conjunto, "RECAUDO")
    assert valores["recaudo.wompi_secretos"] == {"pista": "prv_test_…1234"}
    assert valores["recaudo.wompi_activo"] is True
    vigente = await cliente.get("/api/v1/configuracion", headers=admin.encabezados(conjunto))
    assert "test_events_" not in vigente.text

    # Pasar a producción sin cambiar las llaves no es válido.
    a_produccion = await _proponer(cliente, admin, conjunto, {"recaudo.wompi_modo": "PRODUCCION"})
    assert a_produccion.status_code == 422

    breb_incompleta = await _proponer(cliente, admin, conjunto, {"recaudo.breb_activo": True})
    assert breb_incompleta.status_code == 422
    llave_invalida = await _proponer(
        cliente,
        admin,
        conjunto,
        {
            "recaudo.breb_activo": True,
            "recaudo.breb_tipo_llave": "CELULAR",
            "recaudo.breb_llave": "12345",
            "recaudo.breb_banco": "Banco de pruebas",
            "recaudo.breb_titular": "Conjunto de pruebas",
        },
    )
    assert llave_invalida.status_code == 422
    breb = await _proponer(
        cliente,
        admin,
        conjunto,
        {
            "recaudo.breb_activo": True,
            "recaudo.breb_tipo_llave": "CELULAR",
            "recaudo.breb_llave": "3001234567",
            "recaudo.breb_banco": "Banco de pruebas",
            "recaudo.breb_titular": "Conjunto de pruebas",
        },
    )
    assert breb.status_code == 201, breb.text


async def test_en_operacion_recaudo_espera_al_consejo(
    cliente: httpx.AsyncClient, escenario: Escenario, secretos: AlmacenSecretosEnMemoria
) -> None:
    super_admin, admin, conjunto, politica = _base(escenario)
    consejero = escenario.persona()
    escenario.acepta(consejero, politica)
    escenario.consejero(consejero, conjunto, super_admin)
    escenario.en_operacion(conjunto)

    solicitud = await _proponer(
        cliente,
        admin,
        conjunto,
        {
            "recaudo.wompi_activo": True,
            "recaudo.wompi_llave_publica": "pub_test_abcdefghij",
            "recaudo.wompi_secretos": SECRETOS_PRUEBAS,
        },
    )
    assert solicitud.status_code == 201, solicitud.text
    assert solicitud.json()["estado"] == "PENDIENTE"
    # El secreto se guarda al proponer, pero la configuración vigente no cambia.
    assert len(secretos.secretos) == 1
    valores = await _valores(cliente, admin, conjunto, "RECAUDO")
    assert valores["recaudo.wompi_activo"] is False
    assert valores["recaudo.wompi_secretos"] is None

    votos = f"/api/v1/configuracion/solicitudes/{solicitud.json()['id']}/votos"
    aprobada = await cliente.post(
        votos, headers=consejero.encabezados(conjunto), json={"voto": "APROBADA"}
    )
    assert aprobada.json()["estado"] == "APROBADA", aprobada.text
    valores = await _valores(cliente, admin, conjunto, "RECAUDO")
    assert valores["recaudo.wompi_activo"] is True
    assert valores["recaudo.wompi_secretos"] == {"pista": "prv_test_…1234"}


_BREB = {
    "recaudo.breb_activo": True,
    "recaudo.breb_tipo_llave": "CELULAR",
    "recaudo.breb_llave": "3001234567",
    "recaudo.breb_banco": "Banco de pruebas",
    "recaudo.breb_titular": "Conjunto de pruebas",
}


async def _medios(cliente: httpx.AsyncClient, persona: Persona, conjunto: UUID) -> dict[str, Any]:
    respuesta = await cliente.get(
        "/api/v1/cartera/medios-pago", headers=persona.encabezados(conjunto)
    )
    assert respuesta.status_code == 200, respuesta.text
    medios: dict[str, Any] = respuesta.json()
    return medios


async def test_en_operacion_llave_breb_y_canales_esperan_al_consejo(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    super_admin, admin, conjunto, politica = _base(escenario)
    unidad = escenario.unidad(conjunto, "101")
    residente = escenario.con_consentimiento(escenario.persona(), politica)
    escenario.membresia(residente, conjunto, Rol.RESIDENT, unidad, TipoResidente.PROPIETARIO)
    consejero = escenario.con_consentimiento(escenario.persona(), politica)
    escenario.consejero(consejero, conjunto, super_admin)
    inicial = await _proponer(
        cliente,
        admin,
        conjunto,
        {**_BREB, "recaudo.canales_cuotas": ["COMPROBANTE", "LLAVE_BRE_B"]},
    )
    assert inicial.status_code == 201, inicial.text
    escenario.en_operacion(conjunto)
    anterior = {"canales": ["LLAVE_BRE_B", "COMPROBANTE"], "llave": "3001234567"}

    async def vigente() -> dict[str, Any]:
        valores = await _valores(cliente, admin, conjunto, "RECAUDO")
        medios = await _medios(cliente, residente, conjunto)
        return {
            "llave": valores["recaudo.breb_llave"],
            "titular": valores["recaudo.breb_titular"],
            "canales": sorted(valores["recaudo.canales_cuotas"]),
            "medios": (sorted(medios["canales"]), medios["llave"], medios["titular"]),
        }

    antes = await vigente()
    assert antes["llave"] == anterior["llave"]
    assert antes["medios"] == (sorted(anterior["canales"]), "3001234567", "Conjunto de pruebas")

    # Cambiar la llave Bre-B y quitar ese canal: queda pendiente y rige lo anterior.
    cambio = await _proponer(
        cliente,
        admin,
        conjunto,
        {
            "recaudo.breb_llave": "3109876543",
            "recaudo.breb_titular": "Otro titular",
            "recaudo.canales_cuotas": ["COMPROBANTE"],
        },
    )
    assert cambio.status_code == 201, cambio.text
    assert cambio.json()["estado"] == "PENDIENTE"
    assert await vigente() == antes

    # El ADMIN no puede aprobar su propia solicitud ni proponer otra sobre los mismos parámetros.
    votos = f"/api/v1/configuracion/solicitudes/{cambio.json()['id']}/votos"
    propio = await cliente.post(
        votos, headers=admin.encabezados(conjunto), json={"voto": "APROBADA"}
    )
    assert propio.status_code == 403
    assert propio.json()["codigo"] == "ROL_INSUFICIENTE"
    otra = await _proponer(cliente, admin, conjunto, {"recaudo.breb_llave": "3201112233"})
    assert otra.json()["codigo"] == "PARAMETRO_EN_APROBACION"
    assert await vigente() == antes

    # Un rechazo del consejo deja la configuración anterior.
    rechazo = await cliente.post(
        votos,
        headers=consejero.encabezados(conjunto),
        json={"voto": "RECHAZADA", "comentario": "La llave no es del conjunto"},
    )
    assert rechazo.json()["estado"] == "RECHAZADA", rechazo.text
    assert await vigente() == antes

    # Solo con la aprobación del consejo cambian la llave y los canales.
    canales = await _proponer(
        cliente,
        admin,
        conjunto,
        {"recaudo.breb_llave": "3109876543", "recaudo.canales_cuotas": ["COMPROBANTE"]},
    )
    assert canales.json()["estado"] == "PENDIENTE", canales.text
    assert await vigente() == antes
    aprobada = await cliente.post(
        f"/api/v1/configuracion/solicitudes/{canales.json()['id']}/votos",
        headers=consejero.encabezados(conjunto),
        json={"voto": "APROBADA"},
    )
    assert aprobada.json()["estado"] == "APROBADA", aprobada.text
    despues = await vigente()
    assert despues["llave"] == "3109876543"
    assert despues["canales"] == ["COMPROBANTE"]
    # Sin el canal Bre-B, los residentes ya no ven la llave.
    assert despues["medios"] == (["COMPROBANTE"], None, None)


async def test_plantilla_y_lectura_de_celdas_en_excel(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    _, admin, conjunto, _ = _base(escenario)
    encabezados = admin.encabezados(conjunto)

    plantilla = await cliente.get(
        "/api/v1/parqueaderos/celdas/plantilla",
        headers=encabezados,
        params={"modalidad": "PRIVADO"},
    )
    assert plantilla.status_code == 200, plantilla.text
    libro = load_workbook(io.BytesIO(plantilla.content))
    assert [c.value for c in libro["Datos"][1]] == [
        "codigo",
        "zona",
        "tipo_vehiculo",
        "categoria",
        "unidad_privada",
    ]
    listas = libro["Listas"]
    # Solo las categorías que admite la modalidad PRIVADO.
    assert [listas.cell(row=i, column=2).value for i in (1, 2, 3)] == [
        "PRIVADO",
        "VISITANTE",
        "MOVILIDAD_REDUCIDA",
    ]
    libro["Datos"].append(["s1-001", "Sótano 1", "CARRO", "VISITANTE", None])
    salida = io.BytesIO()
    libro.save(salida)

    lectura = await cliente.post(
        "/api/v1/parqueaderos/celdas/lectura",
        headers=encabezados,
        files={"archivo": ("celdas.xlsx", salida.getvalue(), "application/octet-stream")},
    )
    assert lectura.status_code == 200, lectura.text
    assert lectura.json()["filas"] == [
        ["codigo", "zona", "tipo_vehiculo", "categoria", "unidad_privada"],
        ["s1-001", "Sótano 1", "CARRO", "VISITANTE", ""],
    ]

    invalida = await cliente.get(
        "/api/v1/parqueaderos/celdas/plantilla",
        headers=encabezados,
        params={"modalidad": "OTRA"},
    )
    assert invalida.status_code == 422
