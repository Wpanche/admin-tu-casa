"""Fase 7: informes de transparencia con cifras agregadas para los propietarios."""

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import httpx
import pytest

from app.api.deps import Dependencias
from app.main import ejecutar_tareas_periodicas
from tests.api.test_contabilidad import _operaciones_del_mes
from tests.conftest import Escenario
from tests.dobles import AlmacenEnMemoria, EnviadorEnMemoria
from tests.pdf_texto import normalizado, texto_pdf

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

    # El fondo se informa con su saldo al cierre del periodo: lo movido después no cuenta.
    for fecha, valor in ((en_el_mes.date(), 150_000), (datetime.now(_ZONA).date(), 90_000)):
        escenario.consultar(
            "INSERT INTO movimientos_fondo (conjunto_id, tipo, valor, fecha, descripcion, "
            "registrado_en) VALUES (%s, 'AJUSTE', %s, %s, 'Ajuste de prueba', now()) "
            "RETURNING id",
            (d.conjunto, valor, fecha),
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
    assert datos["cartera"]["fondoImprevistos"] == 150_000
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


async def test_tarea_mensual_publica_y_envia_el_informe_sin_datos_identificables(
    cliente: httpx.AsyncClient,
    escenario: Escenario,
    dependencias: Dependencias,
    enviador: EnviadorEnMemoria,
    almacen: AlmacenEnMemoria,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    d = await _operaciones_del_mes(cliente, escenario)
    escenario.en_operacion(d.conjunto)
    # Nombres y unidad fáciles de reconocer si se filtraran en el informe.
    identificables = {
        d.propietario.id: "Zuleima Arboleda Quintana",
        d.admin.id: "Hermenegildo Paz Restrepo",
    }
    for usuario, nombre in identificables.items():
        escenario.consultar(
            "UPDATE usuarios SET nombre_completo = %s WHERE id = %s RETURNING id",
            (nombre, usuario),
        )
    escenario.consultar(
        "UPDATE unidades SET torre_bloque = 'Guayacán', numero = '1507' WHERE conjunto_id = %s "
        "RETURNING id",
        (d.conjunto,),
    )
    # La tarea corre el día 1: el propietario ya lo era desde antes.
    escenario.consultar(
        "UPDATE membresias SET fecha_inicio = fecha_inicio - 60 WHERE conjunto_id = %s "
        "RETURNING id",
        (d.conjunto,),
    )

    # La tarea publica el mes anterior mientras falte, no solo el día 1 (si ese día no corrió,
    # lo publica el siguiente), y una sola vez.
    primero = datetime.now(_ZONA).date().replace(day=1)
    monkeypatch.setattr(dependencias, "hoy", lambda: primero + timedelta(days=1))
    resultado = await ejecutar_tareas_periodicas(dependencias)
    assert resultado["informesTransparencia"] == 1
    monkeypatch.setattr(dependencias, "hoy", lambda: primero)
    assert (await ejecutar_tareas_periodicas(dependencias))["informesTransparencia"] == 0
    assert (await ejecutar_tareas_periodicas(dependencias))["informesTransparencia"] == 0

    [informe] = (await cliente.get(_RUTA, headers=d.de(d.propietario))).json()
    assert (informe["tipo"], informe["periodo"]) == ("MENSUAL", d.periodo)
    assert informe["enviadoAPropietarios"] is True
    enviados = [
        (destinatario, adjuntos)
        for (destinatario, asunto, _), adjuntos in zip(
            enviador.enviados, enviador.adjuntos, strict=True
        )
        if asunto.endswith(f"Informe de transparencia {d.periodo}")
    ]
    assert enviados == [(d.propietario.email, [f"informe-transparencia-{d.periodo}.pdf"])]

    detalle = await cliente.get(f"{_RUTA}/{informe['id']}", headers=d.de(d.propietario))
    assert detalle.json()["datos"]["recaudo"]["facturado"] == 300_000
    descarga = await cliente.get(f"{_RUTA}/{informe['id']}/pdf", headers=d.de(d.propietario))
    assert descarga.status_code == 200, descarga.text
    llave = descarga.json()["url"].removeprefix("https://almacen-de-pruebas.invalid/")
    texto = normalizado(texto_pdf(almacen.objetos[llave.split("?", 1)[0]][0]))
    assert f"Informe de transparencia {d.periodo}" in texto
    assert "Vigilancia" in texto

    prohibidos = [
        *(parte for nombre in identificables.values() for parte in nombre.split()),
        "Guayacán",
        "1507",
        "1020304050",
        "900777888",
        "Persona de prueba",
        d.propietario.email,
        d.admin.email,
    ]
    for contenido in (texto, detalle.text):
        assert [p for p in prohibidos if p in contenido] == []
