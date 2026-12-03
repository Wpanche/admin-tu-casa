"""Fase 7: informes de transparencia con cifras agregadas para los propietarios."""

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import httpx

from tests.api.test_contabilidad import _operaciones_del_mes
from tests.conftest import Escenario

_ZONA = ZoneInfo("America/Bogota")
_RUTA = "/api/v1/transparencia/informes"


async def test_informe_mensual_agregado_solo_para_propietarios_y_control(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    d = await _operaciones_del_mes(cliente, escenario)
    escenario.en_operacion(d.conjunto)
    politica = escenario.consultar(
        "SELECT politica_id FROM aceptaciones_politica WHERE usuario_id = %s", (d.admin.id,)
    )
    unidad = escenario.consultar(
        "SELECT unidad_id FROM membresias WHERE usuario_id = %s", (d.propietario.id,)
    )
    super_admin = escenario.persona(super_admin=True)
    consejero = escenario.con_consentimiento(escenario.persona(mfa=True), politica)
    escenario.consejero(consejero, d.conjunto, super_admin)
    arrendatario = escenario.con_consentimiento(escenario.persona(), politica)
    escenario.consultar(
        "INSERT INTO membresias (usuario_id, conjunto_id, unidad_id, rol, tipo_residente, "
        "reside_en_unidad, fecha_fin) VALUES (%s, %s, %s, 'RESIDENT', 'ARRENDATARIO', true, "
        "current_date + 365) RETURNING id",
        (arrendatario.id, d.conjunto, unidad),
    )
    familiar = escenario.con_consentimiento(escenario.persona(), politica)
    hogar = escenario.consultar(
        "SELECT id FROM membresias WHERE usuario_id = %s", (d.propietario.id,)
    )
    escenario.consultar(
        "INSERT INTO membresias (usuario_id, conjunto_id, unidad_id, rol, tipo_residente, "
        "reside_en_unidad, hogar_de_id, ve_finanzas) VALUES (%s, %s, %s, 'RESIDENT', "
        "'FAMILIAR', true, %s, true) RETURNING id",
        (familiar.id, d.conjunto, unidad, hogar),
    )
    en_el_mes = datetime.fromisoformat(f"{d.periodo}-10T10:00:00").replace(tzinfo=_ZONA)
    escenario.consultar(
        "INSERT INTO alertas_control (conjunto_id, tipo, entidad_id, descripcion, fecha, "
        "creada_en) VALUES (%s, 'DEBITO_SIN_EGRESO', gen_random_uuid(), 'Débito sin egreso', "
        "%s, now()) RETURNING id",
        (d.conjunto, en_el_mes.date()),
    )
    escenario.consultar(
        "INSERT INTO hallazgos_auditoria (conjunto_id, numero, autor_id, rol_autor, titulo, "
        "descripcion, severidad, estado, fecha_limite_respuesta, publicado_a_propietarios, "
        "publicado_en, creado_en) VALUES (%s, 1, %s, 'AUDITOR', 'Pagos sin soporte', "
        "'Detalle del hallazgo', 'ALERTA', 'ABIERTO', %s, true, %s, %s) RETURNING id",
        (d.conjunto, consejero.id, en_el_mes.date() + timedelta(days=15), en_el_mes, en_el_mes),
    )

    # Solo la administración publica, y solo periodos cerrados.
    ajeno = await cliente.post(
        _RUTA, headers=d.de(consejero), json={"tipo": "MENSUAL", "periodo": d.periodo}
    )
    assert ajeno.status_code == 403
    abierto = await cliente.post(
        _RUTA,
        headers=d.de(d.admin),
        json={"tipo": "MENSUAL", "periodo": f"{datetime.now(_ZONA):%Y-%m}"},
    )
    assert abierto.json()["codigo"] == "PERIODO_ABIERTO"
    publicado = await cliente.post(
        _RUTA, headers=d.de(d.admin), json={"tipo": "MENSUAL", "periodo": d.periodo}
    )
    assert publicado.status_code == 201, publicado.text
    assert publicado.json()["enviadoAPropietarios"] is True
    repetido = await cliente.post(
        _RUTA, headers=d.de(d.admin), json={"tipo": "MENSUAL", "periodo": d.periodo}
    )
    assert repetido.json()["codigo"] == "INFORME_YA_PUBLICADO"
    informe_id = publicado.json()["id"]

    # Lo ven los propietarios y el consejo; los arrendatarios y familiares, no.
    for persona in (d.propietario, consejero):
        lista = await cliente.get(_RUTA, headers=d.de(persona))
        assert lista.status_code == 200, lista.text
        assert [i["id"] for i in lista.json()] == [informe_id]
    for persona in (arrendatario, familiar):
        assert (await cliente.get(_RUTA, headers=d.de(persona))).status_code == 403
        pdf = await cliente.get(f"{_RUTA}/{informe_id}/pdf", headers=d.de(persona))
        assert pdf.status_code == 403

    detalle = await cliente.get(f"{_RUTA}/{informe_id}", headers=d.de(d.propietario))
    assert detalle.status_code == 200, detalle.text
    datos = detalle.json()["datos"]
    assert datos["recaudo"]["facturado"] == 300_000
    assert datos["cartera"]["unidades"] == 1
    assert datos["egresos"]["total"] == 400_000
    assert datos["egresos"]["categorias"][0]["categoria"] == "Vigilancia"
    assert datos["egresos"]["aprobacion"] == {"APROBADO_CONSEJO": 1}
    assert datos["control"]["alertas"] == {"DEBITO_SIN_EGRESO": 1}
    assert datos["control"]["hallazgosPublicados"][0]["titulo"] == "Pagos sin soporte"
    # Sin datos personales: ni el documento del propietario ni el NIT del proveedor.
    assert "1020304050" not in detalle.text
    assert "900777888" not in detalle.text

    pdf = await cliente.get(f"{_RUTA}/{informe_id}/pdf", headers=d.de(d.propietario))
    assert pdf.status_code == 200, pdf.text
    destinatarios = escenario.consultar(
        "SELECT array_agg(destinatario::text) FROM envios_correo "
        "WHERE conjunto_id = %s AND tipo = 'INFORME_TRANSPARENCIA'",
        (d.conjunto,),
    )
    assert destinatarios == [d.propietario.email]


async def test_informe_anual_de_asamblea_solo_con_el_anio_cerrado(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    d = await _operaciones_del_mes(cliente, escenario)
    escenario.en_operacion(d.conjunto)
    anio = datetime.now(_ZONA).year
    abierto = await cliente.post(
        _RUTA, headers=d.de(d.admin), json={"tipo": "ANUAL_ASAMBLEA", "periodo": str(anio)}
    )
    assert abierto.json()["codigo"] == "PERIODO_ABIERTO"
    anual = await cliente.post(
        _RUTA, headers=d.de(d.admin), json={"tipo": "ANUAL_ASAMBLEA", "periodo": str(anio - 1)}
    )
    assert anual.status_code == 201, anual.text
    detalle = await cliente.get(f"{_RUTA}/{anual.json()['id']}", headers=d.de(d.propietario))
    meses = detalle.json()["datos"]["recaudo"]["meses"]
    assert [m["periodo"] for m in meses] == [f"{anio - 1}-{mes:02d}" for mes in range(1, 13)]
