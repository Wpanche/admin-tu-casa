"""Fase 16: la vigilancia antifraude es un complemento oculto. Apagada no existe para ningún rol
del conjunto (404 y ninguna mención en los informes); solo el SUPER_ADMIN la enciende, con
bitácora de solo inserción, pausa por tope mensual y consumo por conjunto. Las señales no se
borran."""

import json
from uuid import uuid4

import httpx
import psycopg
import pytest

from app.api.deps import Dependencias
from app.application.informes import calcular_datos
from app.domain.enums import TipoInforme
from app.infrastructure.repositories.postgres import UnidadDeTrabajoPostgres
from app.main import ejecutar_tareas_periodicas, procesar_revision_ia
from tests.api.test_fraude import (
    PRECIO_ENTRADA,
    PRECIO_SALIDA,
    _egresos_del_periodo,
    _habilitar,
    _respuesta,
    _solicitar,
)
from tests.api.test_transparencia import Conjunto, _conjunto, _hoy
from tests.conftest import Escenario, Persona
from tests.dobles import AnalizadorIAEnMemoria

_RUTA_INFORMES = "/api/v1/transparencia/informes"


def _revisor_fiscal(escenario: Escenario, c: Conjunto) -> Persona:
    revisor = escenario.con_consentimiento(escenario.persona(mfa=True), c.politica)
    escenario.consultar(
        "INSERT INTO membresias (usuario_id, conjunto_id, rol, acta_documento_id) "
        "VALUES (%s, %s, 'REVISOR_FISCAL', %s) RETURNING id",
        (revisor.id, c.id, escenario.documento(c.id, c.super_admin)),
    )
    return revisor


def _todos(c: Conjunto, revisor: Persona) -> list[Persona]:
    return [c.admin, *c.consejeros, c.auditor, c.residente, revisor]


async def _nada_visible(cliente: httpx.AsyncClient, c: Conjunto, revisor: Persona) -> None:
    for persona in _todos(c, revisor):
        for ruta in ("/senales", "/senales/disponibilidad", f"/senales/{uuid4()}"):
            respuesta = await cliente.get(f"/api/v1{ruta}", headers=c.de(persona))
            assert respuesta.status_code == 404, (ruta, respuesta.text)
            assert respuesta.json()["codigo"] == "VIGILANCIA_NO_DISPONIBLE"
        tomar = await cliente.post(f"/api/v1/senales/{uuid4()}/revision", headers=c.de(persona))
        assert tomar.status_code == 404


async def _control_del_informe(dependencias: Dependencias, c: Conjunto) -> dict[str, object]:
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
    return control


async def test_apagada_no_aparece_para_ningun_rol(
    cliente: httpx.AsyncClient, escenario: Escenario, dependencias: Dependencias
) -> None:
    c = await _conjunto(cliente, escenario)
    dependencias.analizador_ia = AnalizadorIAEnMemoria(PRECIO_ENTRADA, PRECIO_SALIDA)
    revisor = _revisor_fiscal(escenario, c)
    # Nunca encendida: 404 en todas las rutas, sin aviso y sin mención en el informe.
    await _nada_visible(cliente, c, revisor)
    assert "revisionFraude" not in await _control_del_informe(dependencias, c)
    # El ADMIN tampoco puede encenderla ni consultar su bitácora.
    for ruta in (f"/plataforma/ia/habilitaciones/{c.id}/bitacora", "/plataforma/ia/consumo"):
        assert (await cliente.get(f"/api/v1{ruta}", headers=c.de(c.admin))).status_code == 403

    # Encendida: la ven el consejo, el auditor y el revisor fiscal. Para el ADMIN y el
    # residente sigue sin existir (el mismo 404 que apagada: no se revela si está encendida).
    assert (await _habilitar(cliente, c)).status_code == 200
    for persona in (c.consejeros[0], c.auditor, revisor):
        respuesta = await cliente.get("/api/v1/senales/disponibilidad", headers=c.de(persona))
        assert respuesta.status_code == 200, respuesta.text
        assert respuesta.json() == {"puedeRevisar": True}
        assert (await cliente.get("/api/v1/senales", headers=c.de(persona))).status_code == 200
    for persona in (c.admin, c.residente):
        for ruta in ("/senales", "/senales/disponibilidad", f"/senales/{uuid4()}"):
            respuesta = await cliente.get(f"/api/v1{ruta}", headers=c.de(persona))
            assert respuesta.status_code == 404, (ruta, respuesta.text)
            assert respuesta.json()["codigo"] == "VIGILANCIA_NO_DISPONIBLE"
    assert "revisionFraude" in await _control_del_informe(dependencias, c)
    # Un informe guardado mientras estaba encendida (con la cifra de la vigilancia).
    datos = {"control": {**await _control_del_informe(dependencias, c), "alertas": {}}}
    escenario.consultar(
        "INSERT INTO informes_transparencia (conjunto_id, tipo, periodo, datos, publicado_en) "
        "VALUES (%s, 'MENSUAL', %s, %s, now()) RETURNING id",
        (c.id, f"{_hoy():%Y-%m}", json.dumps(datos)),
    )
    [informe] = (await cliente.get(_RUTA_INFORMES, headers=c.de(c.residente))).json()
    ruta_informe = f"{_RUTA_INFORMES}/{informe['id']}"
    detalle = await cliente.get(ruta_informe, headers=c.de(c.residente))
    assert "revisionFraude" in detalle.json()["datos"]["control"]

    # Apagada de nuevo: todo vuelve a desaparecer.
    apagada = await cliente.post(
        f"/api/v1/plataforma/ia/habilitaciones/{c.id}/deshabilitacion",
        headers=c.super_admin.encabezados(),
        json={"motivo": "Fin del piloto"},
    )
    assert apagada.status_code == 200, apagada.text
    await _nada_visible(cliente, c, revisor)
    assert "revisionFraude" not in await _control_del_informe(dependencias, c)
    # El informe guardado tampoco la muestra ahora.
    detalle = await cliente.get(ruta_informe, headers=c.de(c.residente))
    assert "revisionFraude" not in detalle.json()["datos"]["control"]


async def test_bitacora_de_solo_insercion(
    cliente: httpx.AsyncClient, escenario: Escenario, dependencias: Dependencias
) -> None:
    c = await _conjunto(cliente, escenario)
    dependencias.analizador_ia = AnalizadorIAEnMemoria(PRECIO_ENTRADA, PRECIO_SALIDA)
    assert (await _habilitar(cliente, c)).status_code == 200
    assert (await _habilitar(cliente, c, limite="9.50")).status_code == 200
    apagada = await cliente.post(
        f"/api/v1/plataforma/ia/habilitaciones/{c.id}/deshabilitacion",
        headers=c.super_admin.encabezados(),
        json={"motivo": "Fin del piloto"},
    )
    assert apagada.status_code == 200
    respuesta = await cliente.get(
        f"/api/v1/plataforma/ia/habilitaciones/{c.id}/bitacora",
        headers=c.super_admin.encabezados(),
    )
    assert respuesta.status_code == 200, respuesta.text
    entradas = respuesta.json()
    assert [e["accion"] for e in entradas] == ["APAGADA", "ACTUALIZADA", "ACTIVADA"]
    assert entradas[0]["motivo"] == "Fin del piloto"
    assert entradas[0]["limiteMensualUsd"] is None
    assert entradas[1]["limiteMensualUsd"] == "9.50"
    assert entradas[2]["frecuencia"] == "SEMANAL"
    assert all(e["registradaPorNombre"] for e in entradas)
    assert all(e["registradaEn"] for e in entradas)
    with pytest.raises(psycopg.errors.RaiseException):
        escenario.consultar(
            "DELETE FROM bitacora_vigilancia_ia WHERE conjunto_id = %s RETURNING id", (c.id,)
        )
    with pytest.raises(psycopg.errors.RaiseException):
        escenario.consultar(
            "UPDATE bitacora_vigilancia_ia SET motivo = 'Otro' WHERE conjunto_id = %s RETURNING id",
            (c.id,),
        )


async def test_pausa_por_tope_y_consumo(
    cliente: httpx.AsyncClient, escenario: Escenario, dependencias: Dependencias
) -> None:
    c = await _conjunto(cliente, escenario)
    analizador = AnalizadorIAEnMemoria(PRECIO_ENTRADA, PRECIO_SALIDA)
    dependencias.analizador_ia = analizador
    assert (await _habilitar(cliente, c, limite="0.01")).status_code == 200
    await _egresos_del_periodo(cliente, c)
    analizador.programadas = [_respuesta([], 1_000_000, 0)]
    assert (await _solicitar(cliente, c)).status_code == 201
    assert await procesar_revision_ia(dependencias) == 1

    # Consumo del mes por conjunto, para cobrar el complemento.
    respuesta = await cliente.get(
        "/api/v1/plataforma/ia/consumo?meses=2", headers=c.super_admin.encabezados()
    )
    assert respuesta.status_code == 200, respuesta.text
    [consumo] = [f for f in respuesta.json() if f["conjuntoId"] == str(c.id)]
    assert consumo["mes"] == f"{_hoy():%Y-%m}"
    assert consumo["revisiones"] == 1
    assert consumo["tokensEntrada"] == 1_000_000
    assert consumo["costoUsd"] == "3.000000"
    invalido = await cliente.get(
        "/api/v1/plataforma/ia/consumo?meses=0", headers=c.super_admin.encabezados()
    )
    assert invalido.status_code == 422

    # En pausa, la tarea diaria no encola revisiones y no vuelve a avisar.
    for _ in range(2):
        assert (await ejecutar_tareas_periodicas(dependencias))["revisionesFraude"] == 0
    pausas = escenario.consultar(
        "SELECT count(*) FROM bitacora_vigilancia_ia "
        "WHERE conjunto_id = %s AND accion = 'PAUSADA_POR_TOPE' AND mes = %s",
        (c.id, f"{_hoy():%Y-%m}"),
    )
    assert int(pausas) == 1
    avisos = escenario.consultar(
        "SELECT count(*) FROM envios_correo WHERE tipo = 'REVISION_IA' AND destinatario = %s",
        (c.super_admin.email,),
    )
    assert int(avisos) == 1
    # El conjunto no recibe ningún aviso de la pausa.
    al_conjunto = escenario.consultar(
        "SELECT count(*) FROM envios_correo WHERE conjunto_id = %s AND tipo = 'REVISION_IA'",
        (c.id,),
    )
    assert int(al_conjunto) == 0


async def test_las_senales_no_se_borran(
    cliente: httpx.AsyncClient, escenario: Escenario, dependencias: Dependencias
) -> None:
    c = await _conjunto(cliente, escenario)
    dependencias.analizador_ia = AnalizadorIAEnMemoria(PRECIO_ENTRADA, PRECIO_SALIDA)
    assert (await _habilitar(cliente, c)).status_code == 200
    # Sin modelo, la revisión corre solo reglas y estadística.
    dependencias.analizador_ia = None
    await _egresos_del_periodo(cliente, c)
    assert (await _solicitar(cliente, c)).status_code == 201
    assert await procesar_revision_ia(dependencias) == 1
    [senal, *_] = (await cliente.get("/api/v1/senales", headers=c.de(c.auditor))).json()
    with pytest.raises(psycopg.errors.RaiseException):
        escenario.consultar("DELETE FROM senales_riesgo WHERE id = %s RETURNING id", (senal["id"],))
    descartada = await cliente.post(
        f"/api/v1/senales/{senal['id']}/descarte",
        headers=c.de(c.auditor),
        json={"motivo": "El proveedor emitió dos facturas con el mismo archivo por error"},
    )
    assert descartada.status_code == 200, descartada.text
    assert descartada.json()["revisadaPorNombre"]
    # Cerrada con respuesta y quién la revisó, ya no cambia.
    with pytest.raises(psycopg.errors.RaiseException):
        escenario.consultar(
            "UPDATE senales_riesgo SET motivo_descarte = 'Otro' WHERE id = %s RETURNING id",
            (senal["id"],),
        )


async def test_proveedor_vinculado_se_compara_en_la_base(
    cliente: httpx.AsyncClient, escenario: Escenario, dependencias: Dependencias
) -> None:
    """El NIT del proveedor coincide con el documento de quien administra: la base lo marca sin
    que ningún documento salga de ella."""
    c = await _conjunto(cliente, escenario)
    nit = escenario.consultar("SELECT nit FROM proveedores WHERE id = %s", (c.proveedor,))
    documento = str(nit).split("-")[0]
    escenario.consultar(
        "UPDATE usuarios SET documento_identidad = %s WHERE id = %s RETURNING id",
        (documento, c.admin.id),
    )
    hoy = _hoy()
    async with dependencias.pool.connection() as conexion:
        datos = await UnidadDeTrabajoPostgres(conexion).fraude.datos(
            c.id, hoy.replace(day=1), hoy, hoy.replace(day=1), hoy, hoy.replace(day=1)
        )
    assert {str(p) for p in datos.proveedores_vinculados} == {c.proveedor}
