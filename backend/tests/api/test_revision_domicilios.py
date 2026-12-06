"""Revisión del módulo de domicilios: la portería no deja entrar un domicilio antes de su franja,
los avisos de una app suspendida o desvinculada no salen, los domicilios que quedan adentro salen
de la lista, los eventos en desorden no dejan domicilios fantasma, el webhook valida antes de
leer el secreto y limita el cuerpo, y los eventos viejos se purgan.

Las franjas se calculan desde la hora actual, así que las pruebas no dependen de la hora del día.
"""

import json
import time
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import psycopg
import pytest

from app.api.deps import Dependencias
from app.application import domicilios as domicilios_casos
from app.application.visitas import anonimizar_visitantes
from app.domain.domicilios import HORAS_MAXIMAS_ADENTRO
from app.infrastructure.repositories.postgres import UnidadDeTrabajoPostgres
from app.main import ejecutar_tareas_periodicas, enviar_avisos_domicilios
from tests.api.test_domicilios import (
    _INTEGRACION,
    _PLATAFORMA,
    App,
    Comunidad,
    _comunidad,
    _en_camino,
    _esperados,
    _evento,
    _firmado,
    _firmar,
    _preparada,
    _valor,
    _vincular,
)
from tests.conftest import Escenario
from tests.dobles import AlmacenSecretosEnMemoria, AppDomiciliosEnMemoria


def _cancelado(identificador: str, referencia: str) -> dict[str, Any]:
    return {
        "eventoId": str(uuid.uuid4()),
        "tipo": "pedido.cancelado",
        "datos": {"identificadorEntrega": identificador, "referenciaPedido": referencia},
    }


async def _manual(
    cliente: httpx.AsyncClient, c: Comunidad, numero: str, desde: datetime, horas: int = 2
) -> dict[str, Any]:
    respuesta = await cliente.post(
        "/api/v1/domicilios/esperados",
        headers=c.de(c.residentes[numero]),
        json={
            "unidadId": str(c.unidades[numero]),
            "aplicacion": "Cualquier app",
            "desde": desde.isoformat(),
            "hasta": (desde + timedelta(hours=horas)).isoformat(),
        },
    )
    assert respuesta.status_code == 201, respuesta.text
    cuerpo: dict[str, Any] = respuesta.json()
    return cuerpo


async def _ingreso(
    cliente: httpx.AsyncClient, c: Comunidad, domicilio_id: str, manual: bool = False
) -> httpx.Response:
    datos: dict[str, Any] = {"documentoVerificado": True}
    if manual:
        datos |= {"nombre": "Mensajero", "documento": "99887766"}
    return await cliente.post(
        f"/api/v1/domicilios/esperados/{domicilio_id}/ingreso", headers=c.de(c.guarda), json=datos
    )


def _salientes(dsn: str, app: App) -> list[tuple[str, str, str | None]]:
    with psycopg.connect(dsn, autocommit=True) as conexion:
        filas = conexion.execute(
            "SELECT tipo, estado, error FROM eventos_domicilios "
            "WHERE proveedor_id = %s AND direccion = 'SALIENTE' ORDER BY creado_en",
            (app.id,),
        ).fetchall()
    return [(f[0], f[1], f[2]) for f in filas]


# -- hallazgo 1: franja de un domicilio manual --------------------------------------------


async def test_domicilio_manual_no_entra_antes_de_su_franja(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    c = _comunidad(escenario)
    futuro = await _manual(cliente, c, "101", datetime.now(UTC) + timedelta(hours=3))

    # La portería no lo ve todavía; el residente sí (puede cancelarlo).
    assert await _esperados(cliente, c, c.guarda) == []
    assert [d["id"] for d in await _esperados(cliente, c, c.residentes["101"])] == [futuro["id"]]
    antes = await _ingreso(cliente, c, futuro["id"], manual=True)
    assert antes.status_code == 409
    assert antes.json()["codigo"] == "DOMICILIO_FUERA_DE_FRANJA"

    # Uno cuya franja ya empezó sí aparece y entra.
    vigente = await _manual(cliente, c, "102", datetime.now(UTC) - timedelta(minutes=5))
    assert [d["id"] for d in await _esperados(cliente, c, c.guarda)] == [vigente["id"]]
    assert (await _ingreso(cliente, c, vigente["id"], manual=True)).status_code == 200


# -- hallazgo 2: apps suspendidas ---------------------------------------------------------


async def test_avisos_de_una_app_suspendida_se_cierran_sin_enviarse(
    cliente: httpx.AsyncClient,
    escenario: Escenario,
    dependencias: Dependencias,
    app_domicilios: AppDomiciliosEnMemoria,
    dsn: str,
) -> None:
    c, app = await _preparada(cliente, escenario)
    _, identificador = await _vincular(cliente, c, "101", app)
    await _evento(cliente, app, _en_camino(identificador, "PED-1"))
    [esperado] = await _esperados(cliente, c, c.guarda)
    assert (await _ingreso(cliente, c, esperado["id"])).status_code == 200
    suspension = await cliente.post(f"{_PLATAFORMA}/apps/{app.id}/suspension", headers=c.plataforma)
    assert suspension.status_code == 200

    assert await enviar_avisos_domicilios(dependencias) == 0
    assert app_domicilios.recibidas == []
    assert _salientes(dsn, app) == [("domicilio.ingreso", "FALLIDO", "APP_SUSPENDIDA")]
    # Reactivada, no recibe el aviso viejo.
    await cliente.post(f"{_PLATAFORMA}/apps/{app.id}/activacion", headers=c.plataforma)
    assert await enviar_avisos_domicilios(dependencias) == 0
    assert app_domicilios.recibidas == []


# -- hallazgo 3: domicilios que quedan adentro --------------------------------------------


async def test_domicilio_adentro_sale_de_la_lista_y_se_anonimiza(
    cliente: httpx.AsyncClient,
    escenario: Escenario,
    dependencias: Dependencias,
    dsn: str,
) -> None:
    c, app = await _preparada(cliente, escenario)
    _, identificador = await _vincular(cliente, c, "101", app)
    await _evento(cliente, app, _en_camino(identificador, "PED-1"))
    [esperado] = await _esperados(cliente, c, c.guarda)
    ingreso = await _ingreso(cliente, c, esperado["id"])
    registro = ingreso.json()["registroAccesoId"]
    assert [d["estado"] for d in await _esperados(cliente, c, c.residentes["101"])] == ["INGRESO"]

    # Entró hace más de 24 horas y nadie marcó la salida: deja la lista de inmediato.
    with psycopg.connect(dsn, autocommit=True) as conexion:
        conexion.execute(
            "UPDATE registros_acceso SET hora_entrada = now() - make_interval(hours => %s) "
            "WHERE id = %s",
            (HORAS_MAXIMAS_ADENTRO + 1, registro),
        )
    assert await _esperados(cliente, c, c.residentes["101"]) == []
    resultado = await ejecutar_tareas_periodicas(dependencias)
    assert resultado["domiciliosVencidos"] >= 1
    assert (
        _valor(dsn, "SELECT estado FROM domicilios_esperados WHERE id = %s", (esperado["id"],))
        == "SALIDA"
    )
    # El cierre automático no avisa a la app: la salida real no se conoce.
    assert [t for t, _, _ in _salientes(dsn, app)] == ["domicilio.ingreso"]

    # Uno que sigue adentro también se anonimiza al cumplirse la retención.
    await _evento(cliente, app, _en_camino(identificador, "PED-2"))
    [otro] = await _esperados(cliente, c, c.guarda)
    await _ingreso(cliente, c, otro["id"])
    with psycopg.connect(dsn, autocommit=True) as conexion:
        conexion.execute(
            "UPDATE domicilios_esperados SET creado_en = now() - interval '10 years' WHERE id = %s",
            (otro["id"],),
        )
    async with dependencias.pool.connection() as asincrona, asincrona.transaction():
        await anonimizar_visitantes(UnidadDeTrabajoPostgres(asincrona), datetime.now(UTC))
    assert (
        _valor(
            dsn,
            "SELECT count(*) FROM domicilios_esperados WHERE id = %s AND estado = 'INGRESO' "
            "AND anonimizado_en IS NOT NULL AND domiciliario_documento IS NULL",
            (otro["id"],),
        )
        == 1
    )


# -- hallazgo 4: desvincular --------------------------------------------------------------


async def test_desvincular_cancela_los_esperados_y_corta_los_avisos(
    cliente: httpx.AsyncClient,
    escenario: Escenario,
    dependencias: Dependencias,
    app_domicilios: AppDomiciliosEnMemoria,
    dsn: str,
) -> None:
    c, app = await _preparada(cliente, escenario)
    residente = c.residentes["101"]
    vinculacion, identificador = await _vincular(cliente, c, "101", app)
    await _evento(cliente, app, _en_camino(identificador, "PED-A"))
    await _evento(cliente, app, _en_camino(identificador, "PED-B"))
    adentro = next(
        d for d in await _esperados(cliente, c, c.guarda) if d["comercio"] and d["placa"]
    )
    assert (await _ingreso(cliente, c, adentro["id"])).status_code == 200

    revocada = await cliente.post(
        f"/api/v1/domicilios/vinculaciones/{vinculacion}/revocacion", headers=c.de(residente)
    )
    assert revocada.status_code == 204
    # El esperado que quedaba deja la lista de portería; el que está adentro sigue ahí.
    assert [d["id"] for d in await _esperados(cliente, c, c.guarda)] == [adentro["id"]]
    assert (
        _valor(
            dsn,
            "SELECT count(*) FROM domicilios_esperados "
            "WHERE vinculacion_id = %s AND estado = 'CANCELADO'",
            (vinculacion,),
        )
        == 1
    )
    # El aviso de entrada pendiente se descarta y la salida ya no se encola.
    salida = await cliente.post(
        f"/api/v1/domicilios/esperados/{adentro['id']}/salida", headers=c.de(c.guarda)
    )
    assert salida.status_code == 200, salida.text
    assert await enviar_avisos_domicilios(dependencias) == 0
    assert app_domicilios.recibidas == []
    assert _salientes(dsn, app) == [("domicilio.ingreso", "FALLIDO", "VINCULACION_REVOCADA")]


# -- hallazgo 7: eventos en desorden y reenvíos -------------------------------------------


async def test_cancelado_antes_que_en_camino_no_deja_domicilio_fantasma(
    cliente: httpx.AsyncClient, escenario: Escenario, dsn: str
) -> None:
    c, app = await _preparada(cliente, escenario)
    _, identificador = await _vincular(cliente, c, "101", app)

    assert (await _evento(cliente, app, _cancelado(identificador, "PED-9")))["resultado"] == (
        "PROCESADO"
    )
    tarde = await _evento(cliente, app, _en_camino(identificador, "PED-9"))
    assert tarde == {"resultado": "RECHAZADO", "motivo": "PEDIDO_CANCELADO"}
    assert await _esperados(cliente, c, c.guarda) == []
    assert (
        _valor(dsn, "SELECT count(*) FROM domicilios_esperados WHERE conjunto_id = %s", (c.id,))
        == 0
    )


async def test_reenviar_en_camino_actualiza_mientras_sigue_esperado(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    c, app = await _preparada(cliente, escenario)
    _, identificador = await _vincular(cliente, c, "101", app)
    await _evento(cliente, app, _en_camino(identificador, "PED-1"))

    corregido = _en_camino(identificador, "PED-1")
    corregido["datos"] |= {
        "domiciliario": {"nombre": "Otro domiciliario", "documento": "55.443.322"},
        "placa": "XYZ98A",
    }
    assert await _evento(cliente, app, corregido) == {"resultado": "PROCESADO", "motivo": None}
    [esperado] = await _esperados(cliente, c, c.guarda)
    assert (esperado["domiciliarioNombre"], esperado["domiciliarioDocumento"]) == (
        "Otro domiciliario",
        "55443322",
    )
    assert esperado["placa"] == "XYZ98A"

    # Ya adentro, otro anuncio del mismo pedido es un pedido repetido.
    assert (await _ingreso(cliente, c, esperado["id"])).status_code == 200
    repetido = await _evento(cliente, app, _en_camino(identificador, "PED-1"))
    assert repetido == {"resultado": "RECHAZADO", "motivo": "PEDIDO_REPETIDO"}


# -- hallazgo 8: webhook ------------------------------------------------------------------


@pytest.fixture
def lecturas_secreto(
    secretos: AlmacenSecretosEnMemoria, monkeypatch: pytest.MonkeyPatch
) -> list[str]:
    """Registra cada lectura del secreto de firma en el almacén (Secrets Manager)."""
    leidas: list[str] = []
    leer = secretos.leer

    async def contar(referencia: str) -> dict[str, str]:
        leidas.append(referencia)
        return await leer(referencia)

    monkeypatch.setattr(secretos, "leer", contar)
    return leidas


async def test_webhook_valida_encabezados_antes_del_secreto_y_lo_guarda_poco(
    cliente: httpx.AsyncClient, escenario: Escenario, lecturas_secreto: list[str]
) -> None:
    c, app = await _preparada(cliente, escenario)
    _, identificador = await _vincular(cliente, c, "101", app)
    lecturas_secreto.clear()
    ruta = f"{_INTEGRACION}/{app.id}/eventos"
    datos = _en_camino(identificador, "PED-1")

    sin_firma = await cliente.post(ruta, json=datos)
    vencida = await _firmado(cliente, ruta, app.secreto, datos, marca=int(time.time()) - 3600)
    assert (sin_firma.status_code, vencida.status_code) == (401, 401)
    assert lecturas_secreto == []

    # El canje del código ya leyó el secreto: los eventos siguientes usan la caché.
    await _evento(cliente, app, datos)
    await _evento(cliente, app, _en_camino(identificador, "PED-2"))
    assert lecturas_secreto == []

    # Al rotarlo, el nuevo vale de inmediato y el anterior no.
    rotado = await cliente.post(f"{_PLATAFORMA}/apps/{app.id}/secreto", headers=c.plataforma)
    nuevo = App(app.id, rotado.json()["secreto"])
    viejo = await _firmado(cliente, ruta, app.secreto, _en_camino(identificador, "PED-3"))
    assert viejo.status_code == 401
    assert (await _evento(cliente, nuevo, _en_camino(identificador, "PED-3")))["resultado"] == (
        "PROCESADO"
    )
    await _evento(cliente, nuevo, _en_camino(identificador, "PED-4"))
    assert len(lecturas_secreto) == 1


async def _trozos(cuerpo: bytes) -> AsyncIterator[bytes]:
    for inicio in range(0, len(cuerpo), 8192):
        yield cuerpo[inicio : inicio + 8192]


async def test_webhook_rechaza_cuerpos_grandes(
    cliente: httpx.AsyncClient, escenario: Escenario, lecturas_secreto: list[str]
) -> None:
    _, app = await _preparada(cliente, escenario)
    lecturas_secreto.clear()
    ruta = f"{_INTEGRACION}/{app.id}/eventos"
    datos = {"eventoId": "x", "tipo": "pedido.cancelado", "relleno": "a" * 70_000}
    grande = await _firmado(cliente, ruta, app.secreto, datos)
    assert grande.status_code == 413
    assert grande.json()["codigo"] == "CUERPO_DEMASIADO_GRANDE"

    # Sin Content-Length (por partes) también se corta al pasar del máximo.
    cuerpo = json.dumps(datos).encode()
    marca = int(time.time())
    por_partes = await cliente.post(
        ruta,
        content=_trozos(cuerpo),
        headers={
            "Content-Type": "application/json",
            "X-TuCasa-Marca": str(marca),
            "X-TuCasa-Firma": _firmar(app.secreto, marca, cuerpo),
        },
    )
    assert por_partes.status_code == 413
    canje = await _firmado(
        cliente, f"{_INTEGRACION}/{app.id}/vinculaciones", app.secreto, {"codigo": "x" * 70_000}
    )
    assert canje.status_code == 413
    assert lecturas_secreto == []


# -- hallazgo 11: purga y cancelación auditada --------------------------------------------


async def test_eventos_viejos_se_purgan(
    cliente: httpx.AsyncClient, escenario: Escenario, dependencias: Dependencias, dsn: str
) -> None:
    c, app = await _preparada(cliente, escenario)
    _, identificador = await _vincular(cliente, c, "101", app)
    await _evento(cliente, app, _en_camino(identificador, "PED-1"))
    await _evento(cliente, app, _cancelado(identificador, "PED-2"))
    [esperado] = await _esperados(cliente, c, c.guarda)
    await _ingreso(cliente, c, esperado["id"])
    with psycopg.connect(dsn, autocommit=True) as conexion:
        # Un día más que el plazo vigente de la plataforma (90 por defecto, migración 0036).
        conexion.execute("INSERT INTO retencion_plataforma DEFAULT VALUES ON CONFLICT DO NOTHING")
        fila = conexion.execute(
            "SELECT dias_eventos_domicilios FROM retencion_plataforma"
        ).fetchone()
        assert fila is not None and fila[0] == 90
        dias = int(fila[0]) + 1
        conexion.execute(
            "UPDATE eventos_domicilios SET actualizado_en = now() - make_interval(days => %s) "
            "WHERE proveedor_id = %s",
            (dias, app.id),
        )
        conexion.execute(
            "UPDATE pedidos_domicilios_cancelados "
            "SET cancelado_en = now() - make_interval(days => %s) WHERE proveedor_id = %s",
            (dias, app.id),
        )

    resultado = await ejecutar_tareas_periodicas(dependencias)
    assert resultado["eventosDomiciliosPurgados"] >= 3

    def contar(sql: str) -> int:
        return int(_valor(dsn, sql, (app.id,)))

    # Solo queda el aviso de entrada que sigue pendiente de envío.
    assert (
        contar(
            "SELECT count(*) FROM eventos_domicilios WHERE proveedor_id = %s AND estado <> "
            "'PENDIENTE_ENVIO'"
        )
        == 0
    )
    assert contar("SELECT count(*) FROM eventos_domicilios WHERE proveedor_id = %s") == 1
    assert contar("SELECT count(*) FROM pedidos_domicilios_cancelados WHERE proveedor_id = %s") == 0


async def test_cancelacion_del_residente_queda_auditada(
    cliente: httpx.AsyncClient, escenario: Escenario, dsn: str
) -> None:
    c, app = await _preparada(cliente, escenario)
    _, identificador = await _vincular(cliente, c, "101", app)
    await _evento(cliente, app, _en_camino(identificador, "PED-1"))
    [esperado] = await _esperados(cliente, c, c.residentes["101"])
    cancelado = await cliente.post(
        f"/api/v1/domicilios/esperados/{esperado['id']}/cancelacion",
        headers=c.de(c.residentes["101"]),
    )
    assert cancelado.status_code == 200
    assert (
        _valor(
            dsn,
            "SELECT datos ->> 'appId' FROM audit_log "
            "WHERE accion = 'DOMICILIO_CANCELADO' AND entidad_id = %s",
            (esperado["id"],),
        )
        == app.id
    )
    # El contrato no tiene aviso de cancelación hacia la app: no se encola nada.
    assert _salientes(dsn, app) == []


async def test_cache_de_secretos_vence_y_se_invalida() -> None:
    secretos = AlmacenSecretosEnMemoria()
    referencia = await secretos.guardar("domicilios/prueba", {"secretoFirma": "uno"})
    reloj = [0.0]
    cache = domicilios_casos.CacheSecretosFirma(secretos, 60, lambda: reloj[0])
    assert await cache.leer(referencia) == "uno"
    secretos.secretos[referencia]["secretoFirma"] = "dos"
    assert await cache.leer(referencia) == "uno"
    reloj[0] = 61
    assert await cache.leer(referencia) == "dos"
    secretos.secretos[referencia]["secretoFirma"] = "tres"
    cache.invalidar(referencia)
    assert await cache.leer(referencia) == "tres"
