"""Fase 18: integración abierta de domicilios. Las apps firman cada evento (HMAC-SHA256 con marca
de tiempo); un evento con firma inválida, marca vencida o repetido no tiene efectos; la app nunca
recibe datos de la unidad ni del residente; desvincular invalida el identificador; y un conjunto
solo recibe domicilios de las apps que aceptó."""

import hashlib
import hmac
import json
import time
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

import httpx
import psycopg
import pytest

from app.api.deps import Dependencias
from app.application.visitas import anonimizar_visitantes
from app.domain.enums import Rol, TipoResidente
from app.infrastructure.repositories.postgres import UnidadDeTrabajoPostgres
from app.main import ejecutar_tareas_periodicas, enviar_avisos_domicilios
from tests.conftest import ZONA_PRUEBAS, Escenario, Persona
from tests.dobles import AppDomiciliosEnMemoria

_PLATAFORMA = "/api/v1/plataforma/domicilios"
_INTEGRACION = "/api/v1/integraciones/domicilios"


@dataclass
class Comunidad:
    id: UUID
    super_admin: Persona
    admin: Persona
    consejero: Persona
    guarda: Persona
    residentes: dict[str, Persona]
    unidades: dict[str, UUID]

    def de(self, persona: Persona) -> dict[str, str]:
        return persona.encabezados(self.id)

    @property
    def plataforma(self) -> dict[str, str]:
        return self.super_admin.encabezados()


@dataclass
class App:
    id: str
    secreto: str


def _comunidad(escenario: Escenario) -> Comunidad:
    super_admin = escenario.persona(super_admin=True, mfa=True)
    politica = escenario.politica(super_admin)
    escenario.acepta(super_admin, politica)
    conjunto = escenario.conjunto(super_admin)

    def persona(mfa: bool = False) -> Persona:
        return escenario.con_consentimiento(escenario.persona(mfa=mfa), politica)

    unidades = {n: escenario.unidad(conjunto, n) for n in ("101", "102")}
    residentes = {n: persona() for n in unidades}
    for numero, p in residentes.items():
        escenario.membresia(p, conjunto, Rol.RESIDENT, unidades[numero], TipoResidente.PROPIETARIO)
    admin, consejero, guarda = persona(mfa=True), persona(mfa=True), persona()
    escenario.membresia(admin, conjunto, Rol.ADMIN)
    escenario.membresia(guarda, conjunto, Rol.GUARD)
    escenario.consejero(consejero, conjunto, super_admin)
    escenario.en_operacion(conjunto)
    return Comunidad(conjunto, super_admin, admin, consejero, guarda, residentes, unidades)


def _valor(dsn: str, sql: str, parametros: tuple[Any, ...] = ()) -> Any:
    with psycopg.connect(dsn, autocommit=True, options=f"-c TimeZone={ZONA_PRUEBAS}") as c:
        fila = c.execute(sql, parametros).fetchone()
        return fila[0] if fila else None


def _firmar(secreto: str, marca: int, cuerpo: bytes) -> str:
    """Firma del contrato estándar, calculada aquí de forma independiente."""
    mensaje = f"{marca}.".encode() + cuerpo
    return "sha256=" + hmac.new(secreto.encode(), mensaje, hashlib.sha256).hexdigest()


async def _firmado(
    cliente: httpx.AsyncClient,
    ruta: str,
    secreto: str,
    datos: dict[str, Any],
    marca: int | None = None,
    firma: str | None = None,
) -> httpx.Response:
    cuerpo = json.dumps(datos).encode()
    marca = int(time.time()) if marca is None else marca
    return await cliente.post(
        ruta,
        content=cuerpo,
        headers={
            "Content-Type": "application/json",
            "X-TuCasa-Marca": str(marca),
            "X-TuCasa-Firma": firma or _firmar(secreto, marca, cuerpo),
        },
    )


async def _crear_app(cliente: httpx.AsyncClient, c: Comunidad, nombre: str) -> App:
    respuesta = await cliente.post(
        f"{_PLATAFORMA}/apps",
        headers=c.plataforma,
        json={"nombre": nombre, "urlEventos": f"https://{nombre.lower()}.example.com/tucasa"},
    )
    assert respuesta.status_code == 201, respuesta.text
    cuerpo = respuesta.json()
    assert cuerpo["app"]["secretoPista"] == f"…{cuerpo['secreto'][-4:]}"
    return App(cuerpo["app"]["id"], cuerpo["secreto"])


async def _configurar(cliente: httpx.AsyncClient, c: Comunidad, cambios: dict[str, Any]) -> None:
    """La administración propone y el consejo aprueba (unanimidad)."""
    propuesta = await cliente.post(
        "/api/v1/configuracion/cambios",
        headers=c.de(c.admin),
        json={
            "motivo": "Apps de domicilios",
            "cambios": [{"parametro": k, "valor": v} for k, v in cambios.items()],
        },
    )
    assert propuesta.status_code == 201, propuesta.text
    voto = await cliente.post(
        f"/api/v1/configuracion/solicitudes/{propuesta.json()['id']}/votos",
        headers=c.de(c.consejero),
        json={"voto": "APROBADA"},
    )
    assert voto.status_code == 200, voto.text
    assert voto.json()["estado"] == "APROBADA"


async def _codigo(
    cliente: httpx.AsyncClient, c: Comunidad, numero: str, app: App
) -> tuple[str, str]:
    respuesta = await cliente.post(
        "/api/v1/domicilios/vinculaciones",
        headers=c.de(c.residentes[numero]),
        json={"unidadId": str(c.unidades[numero]), "appId": app.id, "consentimiento": True},
    )
    assert respuesta.status_code == 201, respuesta.text
    cuerpo = respuesta.json()
    assert cuerpo["vinculacion"]["estado"] == "PENDIENTE"
    return cuerpo["vinculacion"]["id"], cuerpo["codigo"]


async def _vincular(
    cliente: httpx.AsyncClient, c: Comunidad, numero: str, app: App
) -> tuple[str, str]:
    """Vinculación completa: el residente pide el código y la app lo canjea."""
    vinculacion, codigo = await _codigo(cliente, c, numero, app)
    canje = await _firmado(
        cliente, f"{_INTEGRACION}/{app.id}/vinculaciones", app.secreto, {"codigo": codigo}
    )
    assert canje.status_code == 200, canje.text
    return vinculacion, canje.json()["identificadorEntrega"]


def _en_camino(identificador: str, referencia: str, evento: str | None = None) -> dict[str, Any]:
    llegada = datetime.now(UTC) + timedelta(minutes=20)
    return {
        "eventoId": evento or str(uuid.uuid4()),
        "tipo": "pedido.en_camino",
        "datos": {
            "identificadorEntrega": identificador,
            "referenciaPedido": referencia,
            "comercio": "Panadería del parque",
            "domiciliario": {"nombre": "Domiciliario de prueba", "documento": "1.020.304"},
            "placa": "abc-12d",
            "llegadaEstimada": llegada.isoformat(),
        },
    }


async def _evento(cliente: httpx.AsyncClient, app: App, datos: dict[str, Any]) -> dict[str, Any]:
    respuesta = await _firmado(cliente, f"{_INTEGRACION}/{app.id}/eventos", app.secreto, datos)
    assert respuesta.status_code == 200, respuesta.text
    cuerpo: dict[str, Any] = respuesta.json()
    return cuerpo


async def _esperados(
    cliente: httpx.AsyncClient, c: Comunidad, persona: Persona
) -> list[dict[str, Any]]:
    respuesta = await cliente.get("/api/v1/domicilios/esperados", headers=c.de(persona))
    assert respuesta.status_code == 200, respuesta.text
    lista: list[dict[str, Any]] = respuesta.json()
    return lista


async def _preparada(
    cliente: httpx.AsyncClient, escenario: Escenario, nombre: str = "Rapidito"
) -> tuple[Comunidad, App]:
    c = _comunidad(escenario)
    app = await _crear_app(cliente, c, f"{nombre}{uuid.uuid4().hex[:6]}")
    await _configurar(cliente, c, {"domicilios.apps_aceptadas": [app.id]})
    return c, app


def _revisar_avisos(
    app_domicilios: AppDomiciliosEnMemoria,
    app: App,
    nombre: str,
    identificador: str,
    prohibidos: list[str],
) -> None:
    """Los avisos llegan firmados a la URL de la app y sin ningún dato de la unidad."""
    tipos = []
    for peticion in app_domicilios.recibidas:
        assert str(peticion.url) == f"https://{nombre.lower()}.example.com/tucasa"
        marca = int(peticion.headers["X-TuCasa-Marca"])
        assert peticion.headers["X-TuCasa-Firma"] == _firmar(app.secreto, marca, peticion.content)
        cuerpo = json.loads(peticion.content)
        assert set(cuerpo) == {"eventoId", "tipo", "ocurridoEn", "datos"}
        assert cuerpo["datos"] == {
            "identificadorEntrega": identificador,
            "referenciaPedido": "PED-1",
        }
        texto = peticion.content.decode()
        for dato in prohibidos:
            assert dato not in texto
        tipos.append(cuerpo["tipo"])
    assert tipos == ["domicilio.ingreso", "domicilio.salida"]


# -- plataforma ---------------------------------------------------------------------------


async def test_alta_de_apps_solo_super_admin_y_secreto_una_vez(
    cliente: httpx.AsyncClient, escenario: Escenario, dsn: str
) -> None:
    c = _comunidad(escenario)
    denegado = await cliente.post(
        f"{_PLATAFORMA}/apps",
        headers=c.admin.encabezados(),
        json={"nombre": "Otra", "urlEventos": "https://otra.example.com/eventos"},
    )
    assert denegado.status_code == 403
    sin_https = await cliente.post(
        f"{_PLATAFORMA}/apps",
        headers=c.plataforma,
        json={"nombre": "Insegura", "urlEventos": "http://insegura.example.com/eventos"},
    )
    assert sin_https.status_code == 422

    app = await _crear_app(cliente, c, f"Rapidito{uuid.uuid4().hex[:6]}")
    # El secreto no queda en la base: solo su referencia en Secrets Manager.
    referencia = _valor(
        dsn, "SELECT secreto_ref FROM proveedores_domicilios WHERE id = %s", (app.id,)
    )
    assert app.secreto not in referencia
    listado = await cliente.get(f"{_PLATAFORMA}/apps", headers=c.plataforma)
    assert app.secreto not in listado.text
    assert any(a["id"] == app.id for a in listado.json())

    rotado = await cliente.post(f"{_PLATAFORMA}/apps/{app.id}/secreto", headers=c.plataforma)
    assert rotado.status_code == 200
    nuevo = rotado.json()["secreto"]
    assert nuevo != app.secreto
    # Con el secreto anterior la app ya no se autentica.
    viejo = await _firmado(
        cliente, f"{_INTEGRACION}/{app.id}/vinculaciones", app.secreto, {"codigo": "ABCDEFGH"}
    )
    assert viejo.status_code == 401


# -- flujo completo -----------------------------------------------------------------------


async def test_flujo_integrado_sin_datos_de_la_unidad_para_la_app(
    cliente: httpx.AsyncClient,
    escenario: Escenario,
    dependencias: Dependencias,
    app_domicilios: AppDomiciliosEnMemoria,
    dsn: str,
) -> None:
    c, app = await _preparada(cliente, escenario)
    residente = c.residentes["101"]
    vinculacion, codigo = await _codigo(cliente, c, "101", app)
    assert len(codigo) == 8

    canje = await _firmado(
        cliente, f"{_INTEGRACION}/{app.id}/vinculaciones", app.secreto, {"codigo": codigo}
    )
    assert canje.status_code == 200
    identificador = canje.json()["identificadorEntrega"]
    # La respuesta del canje solo trae el identificador opaco.
    assert set(canje.json()) == {"identificadorEntrega"}
    # El código es de un solo uso.
    otra_vez = await _firmado(
        cliente, f"{_INTEGRACION}/{app.id}/vinculaciones", app.secreto, {"codigo": codigo}
    )
    assert otra_vez.status_code == 404
    mias = await cliente.get("/api/v1/domicilios/vinculaciones", headers=c.de(residente))
    assert [(v["id"], v["estado"]) for v in mias.json()] == [(vinculacion, "VINCULADA")]

    resultado = await _evento(cliente, app, _en_camino(identificador, "PED-1"))
    assert resultado == {"resultado": "PROCESADO", "motivo": None}
    # Aviso al residente (sin push activo, por correo).
    assert (
        _valor(
            dsn,
            "SELECT count(*) FROM envios_correo "
            "WHERE destinatario = %s AND tipo = 'DOMICILIO_EN_CAMINO'",
            (residente.email,),
        )
        == 1
    )

    [esperado] = await _esperados(cliente, c, c.guarda)
    etiqueta = esperado["unidadEtiqueta"]
    assert etiqueta.endswith("101")
    assert esperado["aplicacion"].startswith("Rapidito")
    assert esperado["domiciliarioDocumento"] == "1020304"
    assert esperado["placa"] == "ABC12D"
    # El residente lo ve, sin el documento del domiciliario; el vecino no.
    [visto] = await _esperados(cliente, c, residente)
    assert visto["domiciliarioDocumento"] is None
    assert await _esperados(cliente, c, c.residentes["102"]) == []

    ruta = f"/api/v1/domicilios/esperados/{esperado['id']}"
    sin_cedula = await cliente.post(
        f"{ruta}/ingreso", headers=c.de(c.guarda), json={"documentoVerificado": False}
    )
    assert sin_cedula.status_code == 422
    residente_no = await cliente.post(
        f"{ruta}/ingreso", headers=c.de(residente), json={"documentoVerificado": True}
    )
    assert residente_no.status_code == 403
    ingreso = await cliente.post(
        f"{ruta}/ingreso", headers=c.de(c.guarda), json={"documentoVerificado": True}
    )
    assert ingreso.status_code == 200, ingreso.text
    assert ingreso.json()["estado"] == "INGRESO"
    registro = ingreso.json()["registroAccesoId"]
    assert (
        _valor(
            dsn,
            "SELECT tipo || '/' || metodo_validacion FROM registros_acceso WHERE id = %s",
            (registro,),
        )
        == "DOMICILIO/DOMICILIO_ESPERADO"
    )
    # Quien vive en la unidad se entera de que el domicilio entró (solo push y campana).
    assert (
        _valor(
            dsn,
            "SELECT count(*) FROM notificaciones n JOIN usuarios u ON u.id = n.usuario_id "
            "WHERE u.email = %s AND n.tipo = 'INGRESO_DOMICILIO'",
            (residente.email,),
        )
        == 1
    )

    salida = await cliente.post(f"{ruta}/salida", headers=c.de(c.guarda))
    assert salida.status_code == 200, salida.text
    assert salida.json()["estado"] == "SALIDA"
    assert await _esperados(cliente, c, c.guarda) == []

    assert await enviar_avisos_domicilios(dependencias) == 2
    _revisar_avisos(
        app_domicilios,
        app,
        esperado["aplicacion"],
        identificador,
        [etiqueta, str(c.unidades["101"]), residente.email, str(residente.id)],
    )
    # Ya enviados: no se repiten.
    assert await enviar_avisos_domicilios(dependencias) == 0


# -- seguridad de los eventos -------------------------------------------------------------


async def test_firma_invalida_marca_vencida_y_evento_repetido_sin_efectos(
    cliente: httpx.AsyncClient, escenario: Escenario, dsn: str
) -> None:
    c, app = await _preparada(cliente, escenario)
    _, identificador = await _vincular(cliente, c, "101", app)
    datos = _en_camino(identificador, "PED-2")
    ruta = f"{_INTEGRACION}/{app.id}/eventos"

    def contar() -> tuple[int, int]:
        return (
            _valor(
                dsn, "SELECT count(*) FROM eventos_domicilios WHERE proveedor_id = %s", (app.id,)
            ),
            _valor(
                dsn, "SELECT count(*) FROM domicilios_esperados WHERE conjunto_id = %s", (c.id,)
            ),
        )

    otra_firma = await _firmado(cliente, ruta, "otro-secreto", datos)
    assert otra_firma.status_code == 401
    assert otra_firma.json()["codigo"] == "FIRMA_INVALIDA"
    alterada = await _firmado(
        cliente, ruta, app.secreto, datos, firma=_firmar(app.secreto, int(time.time()), b"{}")
    )
    assert alterada.status_code == 401
    vencida = await _firmado(cliente, ruta, app.secreto, datos, marca=int(time.time()) - 6 * 60)
    assert vencida.status_code == 401
    assert vencida.json()["codigo"] == "MARCA_VENCIDA"
    futura = await _firmado(cliente, ruta, app.secreto, datos, marca=int(time.time()) + 6 * 60)
    assert futura.status_code == 401
    sin_firma = await cliente.post(ruta, json=datos)
    assert sin_firma.status_code == 401
    assert contar() == (0, 0)

    assert (await _evento(cliente, app, datos))["resultado"] == "PROCESADO"
    assert contar() == (1, 1)
    # El mismo evento otra vez (firma nueva): se reconoce y no hace nada.
    assert (await _evento(cliente, app, datos))["resultado"] == "EVENTO_REPETIDO"
    assert contar() == (1, 1)
    # Otro evento con el mismo pedido no duplica el domicilio: mientras sigue esperado, solo
    # actualiza sus datos (revisión del módulo).
    repetido = await _evento(cliente, app, _en_camino(identificador, "PED-2"))
    assert repetido == {"resultado": "PROCESADO", "motivo": None}
    assert contar() == (2, 1)
    # Los eventos guardados no llevan datos del domiciliario.
    assert (
        _valor(
            dsn,
            "SELECT count(*) FROM eventos_domicilios WHERE proveedor_id = %s AND cuerpo::text ~ %s",
            (app.id, "Domiciliario|1020304"),
        )
        == 0
    )


async def test_app_suspendida_o_desconocida_no_se_autentica(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    c, app = await _preparada(cliente, escenario)
    _, identificador = await _vincular(cliente, c, "101", app)
    suspension = await cliente.post(f"{_PLATAFORMA}/apps/{app.id}/suspension", headers=c.plataforma)
    assert suspension.json()["estado"] == "SUSPENDIDO"
    respuesta = await _firmado(
        cliente, f"{_INTEGRACION}/{app.id}/eventos", app.secreto, _en_camino(identificador, "P")
    )
    assert respuesta.status_code == 401
    desconocida = await _firmado(
        cliente,
        f"{_INTEGRACION}/{uuid.uuid4()}/eventos",
        app.secreto,
        _en_camino(identificador, "P"),
    )
    assert desconocida.status_code == 401
    # Suspendida tampoco aparece para vincular.
    apps = await cliente.get("/api/v1/domicilios/apps", headers=c.de(c.residentes["101"]))
    assert apps.json() == []


# -- vinculación --------------------------------------------------------------------------


async def test_desvincular_invalida_el_identificador(
    cliente: httpx.AsyncClient, escenario: Escenario, dsn: str
) -> None:
    c, app = await _preparada(cliente, escenario)
    residente = c.residentes["101"]
    vinculacion, identificador = await _vincular(cliente, c, "101", app)
    ajeno = await cliente.post(
        f"/api/v1/domicilios/vinculaciones/{vinculacion}/revocacion",
        headers=c.de(c.residentes["102"]),
    )
    assert ajeno.status_code == 404
    revocada = await cliente.post(
        f"/api/v1/domicilios/vinculaciones/{vinculacion}/revocacion", headers=c.de(residente)
    )
    assert revocada.status_code == 204
    mias = await cliente.get("/api/v1/domicilios/vinculaciones", headers=c.de(residente))
    assert mias.json() == []

    resultado = await _evento(cliente, app, _en_camino(identificador, "PED-3"))
    assert resultado == {"resultado": "RECHAZADO", "motivo": "IDENTIFICADOR_DESCONOCIDO"}
    assert (
        _valor(dsn, "SELECT count(*) FROM domicilios_esperados WHERE conjunto_id = %s", (c.id,))
        == 0
    )


async def test_vinculacion_exige_consentimiento_y_residencia(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    c, app = await _preparada(cliente, escenario)
    sin_consentimiento = await cliente.post(
        "/api/v1/domicilios/vinculaciones",
        headers=c.de(c.residentes["101"]),
        json={"unidadId": str(c.unidades["101"]), "appId": app.id, "consentimiento": False},
    )
    assert sin_consentimiento.status_code == 422
    otra_unidad = await cliente.post(
        "/api/v1/domicilios/vinculaciones",
        headers=c.de(c.residentes["101"]),
        json={"unidadId": str(c.unidades["102"]), "appId": app.id, "consentimiento": True},
    )
    assert otra_unidad.status_code == 404
    await _vincular(cliente, c, "101", app)
    repetida = await cliente.post(
        "/api/v1/domicilios/vinculaciones",
        headers=c.de(c.residentes["101"]),
        json={"unidadId": str(c.unidades["101"]), "appId": app.id, "consentimiento": True},
    )
    assert repetida.status_code == 409


async def test_app_no_aceptada_por_el_conjunto_no_crea_domicilios(
    cliente: httpx.AsyncClient, escenario: Escenario, dsn: str
) -> None:
    c, aceptada = await _preparada(cliente, escenario)
    otra = await _crear_app(cliente, c, f"Veloz{uuid.uuid4().hex[:6]}")

    # El residente no puede vincular una app que el conjunto no aceptó.
    no_aceptada = await cliente.post(
        "/api/v1/domicilios/vinculaciones",
        headers=c.de(c.residentes["101"]),
        json={"unidadId": str(c.unidades["101"]), "appId": otra.id, "consentimiento": True},
    )
    assert no_aceptada.status_code == 404
    apps = await cliente.get("/api/v1/domicilios/apps", headers=c.de(c.residentes["101"]))
    assert [a["id"] for a in apps.json()] == [aceptada.id]
    del_admin = await cliente.get("/api/v1/domicilios/apps", headers=c.de(c.admin))
    aceptacion = {a["id"]: a["aceptada"] for a in del_admin.json()}
    assert (aceptacion[aceptada.id], aceptacion[otra.id]) == (True, False)

    # Si el conjunto deja de aceptarla, sus eventos ya no crean domicilios.
    _, identificador = await _vincular(cliente, c, "101", aceptada)
    await _configurar(cliente, c, {"domicilios.apps_aceptadas": []})
    resultado = await _evento(cliente, aceptada, _en_camino(identificador, "PED-4"))
    assert resultado == {"resultado": "RECHAZADO", "motivo": "APP_NO_ACEPTADA"}
    assert (
        _valor(dsn, "SELECT count(*) FROM domicilios_esperados WHERE conjunto_id = %s", (c.id,))
        == 0
    )
    # Ni se puede canjear un código pendiente.
    await _configurar(cliente, c, {"domicilios.apps_aceptadas": [aceptada.id]})
    _, codigo = await _codigo(cliente, c, "102", aceptada)
    await _configurar(cliente, c, {"domicilios.apps_aceptadas": []})
    canje = await _firmado(
        cliente, f"{_INTEGRACION}/{aceptada.id}/vinculaciones", aceptada.secreto, {"codigo": codigo}
    )
    assert canje.status_code == 404


async def test_configuracion_rechaza_apps_inexistentes(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    c = _comunidad(escenario)
    propuesta = await cliente.post(
        "/api/v1/configuracion/cambios",
        headers=c.de(c.admin),
        json={
            "motivo": "Apps de domicilios",
            "cambios": [{"parametro": "domicilios.apps_aceptadas", "valor": [str(uuid.uuid4())]}],
        },
    )
    assert propuesta.status_code == 422
    margen = await cliente.post(
        "/api/v1/configuracion/cambios",
        headers=c.de(c.admin),
        json={
            "motivo": "Margen",
            "cambios": [{"parametro": "domicilios.margen_minutos", "valor": 500}],
        },
    )
    assert margen.status_code == 422


# -- cancelación, vencimiento y espera manual ---------------------------------------------


async def test_cancelacion_y_vencimiento(
    cliente: httpx.AsyncClient, escenario: Escenario, dependencias: Dependencias, dsn: str
) -> None:
    c, app = await _preparada(cliente, escenario)
    vinculacion, identificador = await _vincular(cliente, c, "101", app)
    await _evento(cliente, app, _en_camino(identificador, "PED-5"))
    cancelado = await _evento(
        cliente,
        app,
        {
            "eventoId": str(uuid.uuid4()),
            "tipo": "pedido.cancelado",
            "datos": {"identificadorEntrega": identificador, "referenciaPedido": "PED-5"},
        },
    )
    assert cancelado["resultado"] == "PROCESADO"
    assert await _esperados(cliente, c, c.guarda) == []

    await _evento(cliente, app, _en_camino(identificador, "PED-6"))
    with psycopg.connect(dsn, autocommit=True) as conexion:
        conexion.execute(
            "UPDATE domicilios_esperados SET vence_en = now() - interval '1 minute', "
            "desde = now() - interval '2 hours' WHERE vinculacion_id = %s AND estado = 'ESPERADO'",
            (vinculacion,),
        )
    resultado = await ejecutar_tareas_periodicas(dependencias)
    assert resultado["domiciliosVencidos"] >= 1
    assert (
        _valor(
            dsn,
            "SELECT estado FROM domicilios_esperados "
            "WHERE referencia_pedido = 'PED-6' AND vinculacion_id = %s",
            (vinculacion,),
        )
        == "VENCIDO"
    )


async def test_espero_un_domicilio_manual(
    cliente: httpx.AsyncClient,
    escenario: Escenario,
    dependencias: Dependencias,
    app_domicilios: AppDomiciliosEnMemoria,
    dsn: str,
) -> None:
    c = _comunidad(escenario)
    residente = c.residentes["102"]
    ahora = datetime.now(UTC)
    franja = {
        "unidadId": str(c.unidades["102"]),
        "aplicacion": "Cualquier app",
        "desde": ahora.isoformat(),
        "hasta": (ahora + timedelta(hours=1)).isoformat(),
    }
    larga = await cliente.post(
        "/api/v1/domicilios/esperados",
        headers=c.de(residente),
        json={**franja, "hasta": (ahora + timedelta(hours=13)).isoformat()},
    )
    assert larga.status_code == 422
    ajena = await cliente.post(
        "/api/v1/domicilios/esperados",
        headers=c.de(residente),
        json={**franja, "unidadId": str(c.unidades["101"])},
    )
    assert ajena.status_code == 404
    creado = await cliente.post(
        "/api/v1/domicilios/esperados", headers=c.de(residente), json=franja
    )
    assert creado.status_code == 201, creado.text
    assert creado.json()["origen"] == "MANUAL"

    [esperado] = await _esperados(cliente, c, c.guarda)
    assert esperado["aplicacion"] == "Cualquier app"
    ruta = f"/api/v1/domicilios/esperados/{esperado['id']}/ingreso"
    sin_datos = await cliente.post(ruta, headers=c.de(c.guarda), json={"documentoVerificado": True})
    assert sin_datos.status_code == 422
    ingreso = await cliente.post(
        ruta,
        headers=c.de(c.guarda),
        json={"documentoVerificado": True, "nombre": "Mensajero", "documento": "99887766"},
    )
    assert ingreso.status_code == 200, ingreso.text
    registro = ingreso.json()["registroAccesoId"]
    # La salida desde la lista general de accesos también cierra el domicilio.
    salida = await cliente.post(
        f"/api/v1/porteria/accesos/{registro}/salida", headers=c.de(c.guarda)
    )
    assert salida.status_code == 200, salida.text
    assert (
        _valor(dsn, "SELECT estado FROM domicilios_esperados WHERE id = %s", (esperado["id"],))
        == "SALIDA"
    )
    # Sin app integrada no hay a quién avisar.
    assert await enviar_avisos_domicilios(dependencias) == 0
    assert app_domicilios.recibidas == []

    # Fuera de la retención, los datos del domiciliario se anonimizan como los de visitantes.
    with psycopg.connect(dsn, autocommit=True) as conexion:
        conexion.execute(
            "UPDATE domicilios_esperados SET creado_en = now() - interval '10 years' WHERE id = %s",
            (esperado["id"],),
        )
    async with dependencias.pool.connection() as asincrona, asincrona.transaction():
        await anonimizar_visitantes(UnidadDeTrabajoPostgres(asincrona), datetime.now(UTC))
    assert (
        _valor(
            dsn,
            "SELECT count(*) FROM domicilios_esperados "
            "WHERE id = %s AND anonimizado_en IS NOT NULL",
            (esperado["id"],),
        )
        == 1
    )


async def test_cancelacion_manual_por_el_residente(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    c = _comunidad(escenario)
    ahora = datetime.now(UTC)
    creado = await cliente.post(
        "/api/v1/domicilios/esperados",
        headers=c.de(c.residentes["101"]),
        json={
            "unidadId": str(c.unidades["101"]),
            "desde": ahora.isoformat(),
            "hasta": (ahora + timedelta(hours=2)).isoformat(),
        },
    )
    ruta = f"/api/v1/domicilios/esperados/{creado.json()['id']}/cancelacion"
    vecino = await cliente.post(ruta, headers=c.de(c.residentes["102"]))
    assert vecino.status_code == 404
    cancelado = await cliente.post(ruta, headers=c.de(c.residentes["101"]))
    assert cancelado.status_code == 200
    assert cancelado.json()["estado"] == "CANCELADO"
    assert await _esperados(cliente, c, c.guarda) == []


# -- reintentos de los avisos salientes ---------------------------------------------------


@pytest.mark.parametrize("estado_app", [500, 503])
async def test_avisos_salientes_con_reintentos_hasta_fallido(
    cliente: httpx.AsyncClient,
    escenario: Escenario,
    dependencias: Dependencias,
    app_domicilios: AppDomiciliosEnMemoria,
    dsn: str,
    estado_app: int,
) -> None:
    c, app = await _preparada(cliente, escenario)
    _, identificador = await _vincular(cliente, c, "101", app)
    await _evento(cliente, app, _en_camino(identificador, "PED-7"))
    [esperado] = await _esperados(cliente, c, c.guarda)
    await cliente.post(
        f"/api/v1/domicilios/esperados/{esperado['id']}/ingreso",
        headers=c.de(c.guarda),
        json={"documentoVerificado": True},
    )
    app_domicilios.estado = estado_app

    def estado() -> tuple[str, int]:
        with psycopg.connect(dsn, autocommit=True) as conexion:
            fila = conexion.execute(
                "SELECT estado, intentos FROM eventos_domicilios "
                "WHERE proveedor_id = %s AND direccion = 'SALIENTE'",
                (app.id,),
            ).fetchone()
            assert fila is not None
            return fila[0], fila[1]

    def adelantar() -> None:
        with psycopg.connect(dsn, autocommit=True) as conexion:
            conexion.execute(
                "UPDATE eventos_domicilios SET proximo_intento = now() WHERE proveedor_id = %s",
                (app.id,),
            )

    await enviar_avisos_domicilios(dependencias)
    assert estado() == ("PENDIENTE_ENVIO", 1)
    # Espera antes de reintentar: sin adelantar el reloj no se vuelve a enviar.
    await enviar_avisos_domicilios(dependencias)
    assert estado() == ("PENDIENTE_ENVIO", 1)
    adelantar()
    await enviar_avisos_domicilios(dependencias)
    assert estado() == ("PENDIENTE_ENVIO", 2)
    adelantar()
    await enviar_avisos_domicilios(dependencias)
    assert estado() == ("FALLIDO", 3)

    eventos = await cliente.get(f"{_PLATAFORMA}/eventos?appId={app.id}", headers=c.plataforma)
    saliente = next(e for e in eventos.json() if e["direccion"] == "SALIENTE")
    assert saliente["estado"] == "FALLIDO"
    assert str(estado_app) in saliente["error"]
