"""Fase 9: revisión de fraude con IA. Habilitación por el SUPER_ADMIN, revisión en el worker con
un analizador de IA de pruebas, bandeja de señales del consejo y del auditor, fallo de la IA y
límite mensual de costo."""

import json
from datetime import timedelta
from decimal import Decimal

import httpx

from app.api.deps import Dependencias
from app.application.informes import calcular_datos
from app.domain.enums import TipoInforme
from app.domain.puertos_fraude import ErrorIA, RespuestaIA
from app.infrastructure.repositories.postgres import UnidadDeTrabajoPostgres
from app.main import ejecutar_tareas_periodicas, procesar_revision_ia
from tests.api.test_transparencia import FACTURA, Conjunto, _conjunto, _hoy, _registrar
from tests.conftest import Escenario
from tests.dobles import AnalizadorIAEnMemoria

PRECIO_ENTRADA = Decimal("3")
PRECIO_SALIDA = Decimal("15")


def _respuesta(senales: list[dict[str, object]], entrada: int, salida: int) -> RespuestaIA:
    return RespuestaIA(json.dumps({"senales": senales}), entrada, salida, "end_turn")


def _senal_ia(referencia: str) -> dict[str, object]:
    return {
        "tipo": "SOPORTE_NO_COINCIDE",
        "severidad": "ALTA",
        "confianza": 0.83,
        "explicacion": "El valor de la factura no coincide con el egreso registrado.",
        "referencias": [referencia],
    }


async def _habilitar(
    cliente: httpx.AsyncClient, c: Conjunto, limite: str = "5.00"
) -> httpx.Response:
    return await cliente.put(
        f"/api/v1/plataforma/ia/habilitaciones/{c.id}",
        headers=c.super_admin.encabezados(),
        json={"motivo": "Piloto aprobado", "limiteMensualUsd": limite, "frecuencia": "SEMANAL"},
    )


async def _egresos_del_periodo(cliente: httpx.AsyncClient, c: Conjunto) -> list[str]:
    """Dos egresos enviados al consejo con el mismo soporte (la regla lo detecta)."""
    fecha = _hoy() - timedelta(days=3)
    ids = []
    for valor in (300_000, 200_000):
        egreso = await _registrar(cliente, c, valor, FACTURA, fecha)
        enviado = await cliente.post(f"/api/v1/egresos/{egreso}/envio", headers=c.de(c.admin))
        assert enviado.status_code == 200, enviado.text
        ids.append(egreso)
    return ids


async def _solicitar(cliente: httpx.AsyncClient, c: Conjunto) -> httpx.Response:
    return await cliente.post(
        f"/api/v1/plataforma/ia/habilitaciones/{c.id}/revisiones",
        headers=c.super_admin.encabezados(),
        json={
            "desde": (_hoy() - timedelta(days=10)).isoformat(),
            "hasta": (_hoy() - timedelta(days=1)).isoformat(),
        },
    )


async def _revisiones(cliente: httpx.AsyncClient, c: Conjunto) -> list[dict[str, object]]:
    respuesta = await cliente.get(
        f"/api/v1/plataforma/ia/habilitaciones/{c.id}/revisiones",
        headers=c.super_admin.encabezados(),
    )
    assert respuesta.status_code == 200, respuesta.text
    revisiones: list[dict[str, object]] = respuesta.json()
    return revisiones


async def test_habilitacion_revision_y_bandeja_de_senales(  # noqa: PLR0915
    cliente: httpx.AsyncClient, escenario: Escenario, dependencias: Dependencias
) -> None:
    c = await _conjunto(cliente, escenario)

    # Sin modelo configurado en la plataforma no se puede habilitar.
    estado = await cliente.get("/api/v1/plataforma/ia", headers=c.super_admin.encabezados())
    assert estado.json() == {"configurada": False, "modelo": None}
    sin_modelo = await _habilitar(cliente, c)
    assert sin_modelo.status_code == 409
    assert sin_modelo.json()["codigo"] == "IA_NO_CONFIGURADA"

    analizador = AnalizadorIAEnMemoria(PRECIO_ENTRADA, PRECIO_SALIDA)
    dependencias.analizador_ia = analizador
    # Solo el SUPER_ADMIN habilita; el administrador del conjunto no.
    ajeno = await cliente.put(
        f"/api/v1/plataforma/ia/habilitaciones/{c.id}",
        headers=c.de(c.admin),
        json={"motivo": "Quiero", "limiteMensualUsd": "5", "frecuencia": "SEMANAL"},
    )
    assert ajeno.status_code == 403
    invalida = await cliente.put(
        f"/api/v1/plataforma/ia/habilitaciones/{c.id}",
        headers=c.super_admin.encabezados(),
        json={"motivo": "Piloto", "limiteMensualUsd": "0", "frecuencia": "SEMANAL"},
    )
    assert invalida.status_code == 422
    habilitada = await _habilitar(cliente, c)
    assert habilitada.status_code == 200, habilitada.text
    cuerpo = habilitada.json()
    assert cuerpo["habilitada"] is True
    assert cuerpo["costoMesUsd"] == "0"
    # Los parámetros iniciales vienen de la base de datos, no de la petición.
    assert cuerpo["parametros"]["diasHistorial"] > 0
    auditado = escenario.consultar(
        "SELECT count(*) FROM audit_log WHERE conjunto_id = %s AND accion = 'IA_HABILITADA'",
        (c.id,),
    )
    assert int(auditado) == 1
    avisos_consejo = escenario.consultar(
        "SELECT count(*) FROM envios_correo WHERE conjunto_id = %s AND tipo = 'IA_HABILITADA'",
        (c.id,),
    )
    # Se avisa a quienes revisan las señales: el consejo y el auditor del mes.
    assert int(avisos_consejo) == len(c.consejeros) + 1

    egresos = await _egresos_del_periodo(cliente, c)
    # Un caso por llamada: la primera señala el egreso que recibió; la segunda cita una
    # referencia que no se le envió y se descarta.
    analizador.programadas = [
        _respuesta([_senal_ia("E1")], 4_000, 500),
        _respuesta([_senal_ia("E99")], 3_000, 200),
    ]
    solicitada = await _solicitar(cliente, c)
    assert solicitada.status_code == 201, solicitada.text
    assert solicitada.json()["estado"] == "EN_COLA"
    assert (await _solicitar(cliente, c)).status_code == 409
    assert await procesar_revision_ia(dependencias) == 1
    assert await procesar_revision_ia(dependencias) == 0

    # La IA recibió los soportes y un contexto sin nombres ni correos.
    assert len(analizador.llamadas) == 2
    for llamada in analizador.llamadas:
        assert llamada.documentos[0].contenido == FACTURA
        assert "Jardines del Valle" not in llamada.contexto
        # Ni el NIT del proveedor (puede ser la cédula de una persona natural).
        assert "900555111" not in llamada.contexto
        assert c.admin.email not in llamada.contexto
        assert all(egreso not in llamada.contexto for egreso in egresos)

    # El SUPER_ADMIN ve el estado y el costo, no el contenido de las señales.
    revision = (await _revisiones(cliente, c))[0]
    assert revision["estado"] == "COMPLETADA"
    assert revision["documentosLeidos"] == 2
    assert revision["tokensEntrada"] == 7_000
    assert revision["tokensSalida"] == 700
    esperado = (Decimal(7_000) * PRECIO_ENTRADA + Decimal(700) * PRECIO_SALIDA) / Decimal(10**6)
    assert Decimal(str(revision["costoEstimadoUsd"])) == esperado
    assert revision["modelo"] == analizador.modelo
    assert "explicacion" not in json.dumps(revision)
    senales_contadas = revision["senales"]
    assert isinstance(senales_contadas, int)
    assert senales_contadas >= 2

    # El administrador y el residente no ven las señales (el mismo 404 que con la vigilancia
    # apagada, para no revelar si está encendida); el consejo y el auditor sí.
    for persona in (c.admin, c.residente):
        assert (await cliente.get("/api/v1/senales", headers=c.de(persona))).status_code == 404
    respuesta = await cliente.get("/api/v1/senales", headers=c.de(c.consejeros[0]))
    assert respuesta.status_code == 200, respuesta.text
    senales = respuesta.json()
    assert len(senales) == senales_contadas
    tipos = {s["tipo"] for s in senales}
    assert "SOPORTE_REPETIDO" in tipos
    ia = [s for s in senales if s["origen"] == "IA"]
    assert len(ia) == 1
    assert ia[0]["evidencias"][0]["tipo"] == "EGRESO"
    assert ia[0]["evidencias"][0]["id"] in egresos
    assert ia[0]["confianza"] == "0.83"
    auditor = await cliente.get("/api/v1/senales", headers=c.de(c.auditor))
    assert len(auditor.json()) == senales_contadas

    # Tomar, descartar con motivo y convertir en hallazgo.
    url_ia = f"/api/v1/senales/{ia[0]['id']}"
    tomada = await cliente.post(f"{url_ia}/revision", headers=c.de(c.consejeros[0]))
    assert tomada.status_code == 200, tomada.text
    assert tomada.json()["estado"] == "EN_REVISION"
    assert tomada.json()["revisadaPorNombre"]
    regla = next(s for s in senales if s["origen"] != "IA")
    url_regla = f"/api/v1/senales/{regla['id']}"
    corto = await cliente.post(
        f"{url_regla}/descarte", headers=c.de(c.consejeros[1]), json={"motivo": "no"}
    )
    assert corto.status_code == 422
    descartada = await cliente.post(
        f"{url_regla}/descarte",
        headers=c.de(c.consejeros[1]),
        json={"motivo": "El proveedor emite una factura por cada visita"},
    )
    assert descartada.status_code == 200, descartada.text
    assert descartada.json()["estado"] == "DESCARTADA"
    convertida = await cliente.post(
        f"{url_ia}/hallazgo",
        headers=c.de(c.consejeros[0]),
        json={
            "titulo": "Factura que no coincide con el egreso",
            "descripcion": "Pedir a la administración la factura original.",
            "severidad": "CRITICO",
        },
    )
    assert convertida.status_code == 201, convertida.text
    hallazgo = convertida.json()
    assert hallazgo["rolAutor"] == "CONSEJO"
    assert hallazgo["evidencias"] == ia[0]["evidencias"]
    repetida = await cliente.post(
        f"{url_ia}/hallazgo",
        headers=c.de(c.consejeros[0]),
        json={"titulo": "Otra vez", "descripcion": "Otra vez", "severidad": "OBSERVACION"},
    )
    assert repetida.status_code == 409
    detalle = await cliente.get(url_ia, headers=c.de(c.auditor))
    assert detalle.json()["estado"] == "CONVERTIDA_EN_HALLAZGO"
    assert detalle.json()["hallazgoId"] == hallazgo["id"]
    # El administrador ve el hallazgo (no la señal) para responderlo.
    hallazgos = await cliente.get("/api/v1/auditoria/hallazgos", headers=c.de(c.admin))
    assert [h["id"] for h in hallazgos.json()] == [hallazgo["id"]]

    # Con la vigilancia encendida, el informe de transparencia muestra las cifras.
    async with dependencias.pool.connection() as conexion:
        datos = await calcular_datos(
            UnidadDeTrabajoPostgres(conexion),
            c.id,
            TipoInforme.MENSUAL,
            _hoy().replace(day=1),
            _hoy(),
        )
    control = datos["control"]
    assert isinstance(control, dict)
    assert control["revisionFraude"] == {
        "senalesRevisadas": 2,
        "senalesConvertidas": 1,
    }

    # Deshabilitado, la tarea diaria no encola revisiones y no se pueden pedir.
    deshabilitada = await cliente.post(
        f"/api/v1/plataforma/ia/habilitaciones/{c.id}/deshabilitacion",
        headers=c.super_admin.encabezados(),
        json={"motivo": "Fin del piloto"},
    )
    assert deshabilitada.status_code == 200, deshabilitada.text
    assert deshabilitada.json()["habilitada"] is False
    assert (await _solicitar(cliente, c)).status_code == 409
    tareas = await ejecutar_tareas_periodicas(dependencias)
    assert tareas["revisionesFraude"] == 0


async def test_fallo_de_la_ia_y_limite_mensual(
    cliente: httpx.AsyncClient, escenario: Escenario, dependencias: Dependencias
) -> None:
    c = await _conjunto(cliente, escenario)
    analizador = AnalizadorIAEnMemoria(PRECIO_ENTRADA, PRECIO_SALIDA)
    dependencias.analizador_ia = analizador
    assert (await _habilitar(cliente, c, limite="0.01")).status_code == 200
    await _egresos_del_periodo(cliente, c)

    # La primera llamada gasta más que el límite: la segunda no se hace.
    analizador.programadas = [_respuesta([], 1_000_000, 0)]
    assert (await _solicitar(cliente, c)).status_code == 201
    assert await procesar_revision_ia(dependencias) == 1
    assert len(analizador.llamadas) == 1
    revision = (await _revisiones(cliente, c))[0]
    assert revision["estado"] == "COMPLETADA"
    assert revision["limiteAlcanzado"] is True
    avisos = escenario.consultar(
        "SELECT count(*) FROM envios_correo WHERE tipo = 'REVISION_IA' AND destinatario = %s",
        (c.super_admin.email,),
    )
    assert int(avisos) == 1

    # Con el límite ya consumido no se llama a la IA; las reglas siguen.
    assert (await _solicitar(cliente, c)).status_code == 201
    assert await procesar_revision_ia(dependencias) == 1
    assert len(analizador.llamadas) == 1

    # Con más presupuesto, la IA falla después de sus reintentos: FALLIDA, con las señales de
    # reglas y estadística guardadas y aviso al SUPER_ADMIN.
    assert (await _habilitar(cliente, c, limite="100")).status_code == 200
    analizador.programadas = [ErrorIA("Bedrock no respondió")]
    assert (await _solicitar(cliente, c)).status_code == 201
    assert await procesar_revision_ia(dependencias) == 1
    fallida = (await _revisiones(cliente, c))[0]
    assert fallida["estado"] == "FALLIDA"
    assert fallida["error"] == "Bedrock no respondió"
    senales = fallida["senales"]
    assert isinstance(senales, int)
    assert senales >= 1
    avisos = escenario.consultar(
        "SELECT count(*) FROM envios_correo WHERE tipo = 'REVISION_IA' AND destinatario = %s",
        (c.super_admin.email,),
    )
    # La pausa por tope se avisa una sola vez al mes; la falla sí se avisa.
    assert int(avisos) == 2
    pausas = escenario.consultar(
        "SELECT count(*) FROM bitacora_vigilancia_ia"
        " WHERE conjunto_id = %s AND accion = 'PAUSADA_POR_TOPE'",
        (c.id,),
    )
    assert int(pausas) == 1
