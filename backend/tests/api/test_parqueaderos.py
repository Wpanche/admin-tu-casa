"""Parqueaderos: mapa de portería, salida con cobro, caja, Wompi, mi parqueadero y sorteo."""

import asyncio
import hashlib
import json
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

import httpx

from app.api.deps import Dependencias
from app.domain.contabilidad import HechoContable
from app.domain.enums import Rol, TipoHechoContable, TipoResidente
from app.domain.puertos import EstadoTransaccion, UnidadDeTrabajo
from app.main import ejecutar_tareas_periodicas, en_transaccion, procesar_avisos_push
from tests.api.test_contabilidad import cuenta_factus
from tests.conftest import Escenario, Persona
from tests.dobles import (
    AlmacenSecretosEnMemoria,
    CanalPushEnMemoria,
    PasarelaWompiEnMemoria,
    ProveedorFacturacionEnMemoria,
    evento_wompi,
)

SECRETOS = {
    "llavePrivada": "prv_test_parqueaderos1234",
    "secretoEventos": "test_events_parqueaderos",
    "secretoIntegridad": "test_integrity_parqueaderos",
}
TARIFA_CARRO = {"activa": True, "minutosGratis": 60, "valorHora": 3000, "topeDiario": 20000}


@dataclass
class Conjunto:
    id: UUID
    admin: Persona
    guarda: Persona
    otro_guarda: Persona
    residente: Persona
    unidad: UUID
    vecino: Persona
    unidad_vecino: UUID
    celdas: dict[str, UUID]


async def _proponer(
    cliente: httpx.AsyncClient, admin: Persona, conjunto: UUID, cambios: dict[str, object]
) -> None:
    respuesta = await cliente.post(
        "/api/v1/configuracion/cambios",
        headers=admin.encabezados(conjunto),
        json={
            "motivo": "Parqueaderos",
            "cambios": [{"parametro": k, "valor": v} for k, v in cambios.items()],
        },
    )
    assert respuesta.status_code == 201, respuesta.text


def _celda(categoria: str) -> dict[str, object]:
    return {"zona": "Sótano", "tipoVehiculo": "CARRO", "categoria": categoria}


async def _conjunto(
    cliente: httpx.AsyncClient, escenario: Escenario, cambios: dict[str, object] | None = None
) -> Conjunto:
    super_admin = escenario.persona(super_admin=True, mfa=True)
    politica = escenario.politica(super_admin)
    conjunto = escenario.conjunto(super_admin)
    escenario.consultar(
        "UPDATE conjuntos SET email_administracion = 'administracion@conjunto.invalid' "
        "WHERE id = %s RETURNING id",
        (conjunto,),
    )

    def persona(rol: Rol, unidad: UUID | None = None, mfa: bool = False) -> Persona:
        p = escenario.con_consentimiento(escenario.persona(mfa=mfa), politica)
        tipo = TipoResidente.PROPIETARIO if rol == Rol.RESIDENT else None
        escenario.membresia(p, conjunto, rol, unidad, tipo)
        return p

    unidad = escenario.unidad(conjunto, "101")
    unidad_vecino = escenario.unidad(conjunto, "102")
    admin = persona(Rol.ADMIN, mfa=True)
    await _proponer(
        cliente,
        admin,
        conjunto,
        {
            "parqueaderos.modalidad": "MIXTO",
            "parqueaderos.celda.nueva.V-01": _celda("VISITANTE"),
            "parqueaderos.celda.nueva.V-02": _celda("VISITANTE"),
            "parqueaderos.celda.nueva.C-01": _celda("COMUNAL"),
            "parqueaderos.celda.nueva.C-02": _celda("COMUNAL"),
            "parqueaderos.cobro_activo": True,
            "parqueaderos.tarifa.CARRO": TARIFA_CARRO,
            "parqueaderos.metodos_permitidos": [
                "EFECTIVO",
                "WOMPI",
                "LLAVE_BRE_B",
                "CARGO_A_UNIDAD",
            ],
            "recaudo.wompi_activo": True,
            "recaudo.wompi_llave_publica": "pub_test_parqueaderos",
            "recaudo.wompi_secretos": SECRETOS,
            "recaudo.breb_activo": True,
            "recaudo.breb_tipo_llave": "CELULAR",
            "recaudo.breb_llave": "3001234567",
            "recaudo.breb_banco": "Banco de pruebas",
            "recaudo.breb_titular": "Conjunto de pruebas",
            **(cambios or {}),
        },
    )
    filas = escenario.consultar(
        "SELECT json_object_agg(codigo, id) FROM parqueaderos WHERE conjunto_id = %s",
        (conjunto,),
    )
    return Conjunto(
        id=conjunto,
        admin=admin,
        guarda=persona(Rol.GUARD),
        otro_guarda=persona(Rol.GUARD),
        residente=persona(Rol.RESIDENT, unidad),
        unidad=unidad,
        vecino=persona(Rol.RESIDENT, unidad_vecino),
        unidad_vecino=unidad_vecino,
        celdas={k: UUID(v) for k, v in filas.items()},
    )


def _ingreso(escenario: Escenario, c: Conjunto, placa: str = "ABC123") -> UUID:
    return UUID(
        str(
            escenario.consultar(
                "INSERT INTO registros_acceso (conjunto_id, unidad_id, guarda_id, tipo, "
                "nombre_persona, placa, metodo_validacion, documento_verificado) "
                "VALUES (%s, %s, %s, 'VISITANTE', 'Visitante', %s, 'PROTOCOLO_CONJUNTO', true) "
                "RETURNING id",
                (c.id, c.unidad, c.guarda.id, placa),
            )
        )
    )


def _atrasar(escenario: Escenario, ocupacion_id: str, minutos: int) -> None:
    """Simula que el vehículo entró hace ``minutos``."""
    escenario.consultar(
        "WITH o AS (UPDATE ocupaciones_parqueadero SET inicio = inicio - make_interval("
        "mins => %s), fin_previsto = fin_previsto - make_interval(mins => %s) WHERE id = %s "
        "RETURNING registro_acceso_id) UPDATE registros_acceso SET hora_entrada = hora_entrada"
        " - make_interval(mins => %s) WHERE id = (SELECT registro_acceso_id FROM o) RETURNING id",
        (minutos, minutos, ocupacion_id, minutos),
    )


async def _estacionar(
    cliente: httpx.AsyncClient, escenario: Escenario, c: Conjunto, celda: str, placa: str
) -> dict[str, Any]:
    registro = _ingreso(escenario, c, placa)
    respuesta = await cliente.post(
        "/api/v1/parqueaderos/visitantes",
        headers=c.guarda.encabezados(c.id),
        json={
            "registroAccesoId": str(registro),
            "parqueaderoId": str(c.celdas[celda]),
            "tipoVehiculo": "CARRO",
            "placa": placa,
        },
    )
    assert respuesta.status_code == 201, respuesta.text
    datos: dict[str, Any] = respuesta.json()
    return datos


@dataclass
class Oyente:
    """Pantalla escuchando el flujo de eventos (SSE) en segundo plano."""

    conectado: asyncio.Event
    tarea: asyncio.Task[str]


def _escuchar(
    cliente_en_vivo: httpx.AsyncClient,
    persona: Persona,
    conjunto: UUID,
    hasta: str | None = None,
) -> Oyente:
    """Abre el flujo y lo lee hasta recibir ``hasta`` (o hasta que el servidor lo cierre).

    ``conectado`` se activa con el comentario ``: conectado``: desde ahí la suscripción ya
    está registrada en el servidor y ningún evento se pierde.
    """
    conectado = asyncio.Event()

    async def leer() -> str:
        texto = ""
        async with cliente_en_vivo.stream(
            "GET", "/api/v1/eventos", headers=persona.encabezados(conjunto)
        ) as respuesta:
            assert respuesta.status_code == 200
            assert respuesta.headers["content-type"].startswith("text/event-stream")
            async for parte in respuesta.aiter_text():
                texto += parte
                if ": conectado" in texto:
                    conectado.set()
                if hasta is not None and hasta in texto:
                    break
        conectado.set()
        return texto

    return Oyente(conectado=conectado, tarea=asyncio.create_task(leer()))


async def _conectados(*oyentes: Oyente) -> None:
    await asyncio.wait_for(asyncio.gather(*(o.conectado.wait() for o in oyentes)), 10)


async def _mapa(cliente: httpx.AsyncClient, c: Conjunto) -> dict[str, dict[str, Any]]:
    respuesta = await cliente.get("/api/v1/parqueaderos/mapa", headers=c.guarda.encabezados(c.id))
    assert respuesta.status_code == 200, respuesta.text
    return {celda["celda"]["codigo"]: celda for celda in respuesta.json()["celdas"]}


async def _cerrar_caja_y_reportar(cliente: httpx.AsyncClient, c: Conjunto) -> None:
    """Cierre del turno con faltante, recepción por otro guarda y reporte de recaudo."""
    guarda = c.guarda.encabezados(c.id)
    mi_turno = await cliente.get("/api/v1/caja/turno", headers=guarda)
    assert mi_turno.json()["efectivoRecibido"] == 6000
    sin_explicacion = await cliente.post(
        "/api/v1/caja/turno/cierre", headers=guarda, json={"efectivoEntregado": 5000}
    )
    assert sin_explicacion.status_code == 422
    cerrado = await cliente.post(
        "/api/v1/caja/turno/cierre",
        headers=guarda,
        json={"efectivoEntregado": 5000, "observaciones": "Faltante de mil pesos"},
    )
    assert cerrado.status_code == 200, cerrado.text
    assert cerrado.json()["diferencia"] == -1000

    turno_id = cerrado.json()["id"]
    propio = await cliente.post(f"/api/v1/caja/turnos/{turno_id}/recepcion", headers=guarda)
    assert propio.status_code == 409
    recibido = await cliente.post(
        f"/api/v1/caja/turnos/{turno_id}/recepcion", headers=c.otro_guarda.encabezados(c.id)
    )
    assert recibido.status_code == 200, recibido.text
    assert recibido.json()["recibidoPorNombre"]

    ahora = datetime.now(UTC)
    periodo = {"desde": (ahora - timedelta(days=1)).isoformat(), "hasta": ahora.isoformat()}
    admin = c.admin.encabezados(c.id)
    recaudo = await cliente.get("/api/v1/recaudo/parqueaderos", headers=admin, params=periodo)
    assert recaudo.status_code == 200, recaudo.text
    assert recaudo.json()["totalEfectivo"] == 6000
    assert len(recaudo.json()["lineas"]) == 1
    csv = await cliente.get("/api/v1/recaudo/parqueaderos.csv", headers=admin, params=periodo)
    assert csv.status_code == 200
    assert "ABC123" in csv.text and "6000" in csv.text
    prohibido = await cliente.get("/api/v1/recaudo/parqueaderos", headers=guarda, params=periodo)
    assert prohibido.status_code == 403


async def test_visitante_paga_en_efectivo_y_cierra_caja(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    c = await _conjunto(cliente, escenario)
    guarda = c.guarda.encabezados(c.id)

    mapa = await _mapa(cliente, c)
    assert mapa["V-01"]["estado"] == "LIBRE"
    sugeridas = await cliente.get(
        "/api/v1/parqueaderos/sugerencias", headers=guarda, params={"tipoVehiculo": "CARRO"}
    )
    # Primero las de visitantes; las comunales sin asignar también sirven.
    assert [s["codigo"] for s in sugeridas.json()][:2] == ["V-01", "V-02"]

    ocupacion = await _estacionar(cliente, escenario, c, "V-01", "ABC123")
    mapa = await _mapa(cliente, c)
    assert mapa["V-01"]["estado"] == "OCUPADA_VISITANTE"
    assert mapa["V-01"]["enCurso"]["valor"] == 0
    assert mapa["V-01"]["enCurso"]["minutosGratisRestantes"] == 60

    # La salida peatonal no se registra mientras el vehículo esté en el parqueadero.
    peatonal = await cliente.post(
        f"/api/v1/porteria/accesos/{ocupacion['registroAccesoId']}/salida", headers=guarda
    )
    assert peatonal.status_code == 409, peatonal.text

    _atrasar(escenario, ocupacion["id"], 150)
    mapa = await _mapa(cliente, c)
    assert mapa["V-01"]["enCurso"]["valor"] == 6000
    assert mapa["V-01"]["ocupacion"]["excedida"] is False

    salida = await cliente.post(
        f"/api/v1/parqueaderos/ocupaciones/{ocupacion['id']}/salida", headers=guarda
    )
    assert salida.status_code == 200, salida.text
    cobro = salida.json()["cobro"]
    # 150 min - 60 gratis = 90 → 2 horas o fracción a $3.000.
    assert (cobro["minutosCobrados"], cobro["valorFinal"], cobro["estado"]) == (
        120,
        6000,
        "PENDIENTE",
    )
    assert salida.json()["cerrada"] is False
    assert set(salida.json()["metodos"]) == {"EFECTIVO", "WOMPI", "LLAVE_BRE_B", "CARGO_A_UNIDAD"}

    sin_turno = await cliente.post(
        f"/api/v1/parqueaderos/cobros/{cobro['id']}/efectivo", headers=guarda
    )
    assert sin_turno.status_code == 409
    assert sin_turno.json()["codigo"] == "TURNO_CERRADO"
    turno = await cliente.post("/api/v1/caja/turno", headers=guarda)
    assert turno.status_code == 201, turno.text

    pagado = await cliente.post(
        f"/api/v1/parqueaderos/cobros/{cobro['id']}/efectivo", headers=guarda
    )
    assert pagado.status_code == 200, pagado.text
    assert pagado.json()["cerrada"] is True
    assert pagado.json()["cobro"]["estado"] == "PAGADO"
    assert (await _mapa(cliente, c))["V-01"]["estado"] == "LIBRE"
    hora_salida = escenario.consultar(
        "SELECT hora_salida FROM registros_acceso WHERE id = %s",
        (ocupacion["registroAccesoId"],),
    )
    assert hora_salida is not None

    repetido = await cliente.post(
        f"/api/v1/parqueaderos/cobros/{cobro['id']}/efectivo", headers=guarda
    )
    assert repetido.status_code == 409

    # Comprobante público, sin sesión.
    comprobante = await cliente.get(f"/api/v1/publico/comprobantes/{cobro['tokenComprobante']}")
    assert comprobante.status_code == 200
    assert comprobante.json()["valorFinal"] == 6000
    assert comprobante.json()["pagos"][0]["metodo"] == "EFECTIVO"

    await _cerrar_caja_y_reportar(cliente, c)


async def test_dentro_del_tiempo_gratis_sale_sin_cobro_y_exoneracion(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    c = await _conjunto(cliente, escenario)
    guarda = c.guarda.encabezados(c.id)

    gratis = await _estacionar(cliente, escenario, c, "V-01", "AAA111")
    salida = await cliente.post(
        f"/api/v1/parqueaderos/ocupaciones/{gratis['id']}/salida", headers=guarda
    )
    assert salida.json()["cerrada"] is True
    # Con valor cero el cobro queda saldado para dejar registro.
    assert salida.json()["cobro"]["estado"] == "PAGADO"
    assert salida.json()["cobro"]["valorFinal"] == 0

    otra = await _estacionar(cliente, escenario, c, "V-02", "BBB222")
    _atrasar(escenario, otra["id"], 90)
    salida = await cliente.post(
        f"/api/v1/parqueaderos/ocupaciones/{otra['id']}/salida", headers=guarda
    )
    cobro_id = salida.json()["cobro"]["id"]
    # El guarda no exonera si el conjunto no lo autoriza.
    no_autorizado = await cliente.post(
        f"/api/v1/parqueaderos/cobros/{cobro_id}/exoneracion",
        headers=guarda,
        json={"motivo": "Visita de mantenimiento"},
    )
    assert no_autorizado.status_code == 403
    # C13: ni siquiera la administración exonera sin un motivo; la salida sigue abierta.
    for cuerpo in ({}, {"motivo": ""}, {"motivo": "   "}):
        sin_motivo = await cliente.post(
            f"/api/v1/parqueaderos/cobros/{cobro_id}/exoneracion",
            headers=c.admin.encabezados(c.id),
            json=cuerpo,
        )
        assert sin_motivo.status_code == 422, cuerpo
    pendiente = await cliente.get(
        f"/api/v1/parqueaderos/ocupaciones/{otra['id']}/salida", headers=guarda
    )
    assert pendiente.json()["cerrada"] is False
    assert pendiente.json()["cobro"]["estado"] == "PENDIENTE"
    exonerado = await cliente.post(
        f"/api/v1/parqueaderos/cobros/{cobro_id}/exoneracion",
        headers=c.admin.encabezados(c.id),
        json={"motivo": "Visita de mantenimiento"},
    )
    assert exonerado.status_code == 200, exonerado.text
    assert exonerado.json()["cobro"]["estado"] == "EXONERADO"
    assert exonerado.json()["cerrada"] is True
    auditado = escenario.consultar(
        "SELECT count(*) FROM audit_log WHERE accion = 'EXONERAR_COBRO_PARQUEADERO' "
        "AND conjunto_id = %s",
        (c.id,),
    )
    assert auditado == 1


async def test_cargo_a_unidad_y_llave_bre_b(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    c = await _conjunto(cliente, escenario)
    guarda = c.guarda.encabezados(c.id)

    primera = await _estacionar(cliente, escenario, c, "V-01", "CCC333")
    _atrasar(escenario, primera["id"], 130)
    salida = await cliente.post(
        f"/api/v1/parqueaderos/ocupaciones/{primera['id']}/salida", headers=guarda
    )
    cargo = await cliente.post(
        f"/api/v1/parqueaderos/cobros/{salida.json()['cobro']['id']}/cargo-unidad",
        headers=guarda,
    )
    assert cargo.status_code == 200, cargo.text
    assert cargo.json()["cobro"]["estado"] == "CARGADO_A_UNIDAD"
    assert cargo.json()["cerrada"] is True

    segunda = await _estacionar(cliente, escenario, c, "V-02", "DDD444")
    _atrasar(escenario, segunda["id"], 130)
    salida = await cliente.post(
        f"/api/v1/parqueaderos/ocupaciones/{segunda['id']}/salida", headers=guarda
    )
    llave = await cliente.get("/api/v1/parqueaderos/llave", headers=guarda)
    assert llave.json()["llave"] == "3001234567"
    transferencia = await cliente.post(
        f"/api/v1/parqueaderos/cobros/{salida.json()['cobro']['id']}/llave",
        headers=guarda,
        json={"referenciaTransferencia": "M123456"},
    )
    assert transferencia.status_code == 200, transferencia.text
    assert transferencia.json()["pagos"][0]["estado"] == "POR_CONCILIAR"
    assert transferencia.json()["cerrada"] is True
    pago = transferencia.json()["pagos"][0]
    await _conciliar_llave_con_extracto(cliente, c, pago)


async def _conciliar_llave_con_extracto(
    cliente: httpx.AsyncClient, c: Conjunto, pago: dict[str, Any]
) -> None:
    """El ADMIN cruza la transferencia del guarda con el extracto bancario importado."""
    admin = c.admin.encabezados(c.id)
    hoy = datetime.now(ZoneInfo("America/Bogota")).date()
    monto = f"{pago['monto']:,}".replace(",", ".")
    extracto = (
        "Fecha;Descripción;Referencia;Débito;Crédito\n"
        f"{hoy:%d/%m/%Y};TRANSFERENCIA BRE-B OTRA;X999;;{monto},00\n"
        f"{hoy:%d/%m/%Y};TRANSFERENCIA BRE-B m 123456;;;{monto},00\n"
    ).encode()
    importado = await cliente.post(
        "/api/v1/cartera/extractos",
        headers=admin,
        data={"formato": "BANCOLOMBIA", "banco": "Bancolombia"},
        files={"archivo": ("extracto.csv", extracto, "text/csv")},
    )
    assert importado.status_code == 201, importado.text

    ruta = "/api/v1/cartera/conciliacion-parqueadero"
    assert (await cliente.get(ruta, headers=c.guarda.encabezados(c.id))).status_code == 403
    bandeja = (await cliente.get(ruta, headers=admin)).json()
    assert [p["linea"]["pago"]["id"] for p in bandeja] == [pago["id"]]
    # Solo coincide el movimiento con la referencia que registró el guarda.
    sugeridos = bandeja[0]["sugeridos"]
    assert [m["descripcion"] for m in sugeridos] == ["TRANSFERENCIA BRE-B m 123456"]
    movimientos = (await cliente.get("/api/v1/cartera/movimientos", headers=admin)).json()
    otro = next(m for m in movimientos if m["descripcion"] == "TRANSFERENCIA BRE-B OTRA")

    conciliado = await cliente.post(
        f"{ruta}/{pago['id']}", headers=admin, json={"movimientoId": sugeridos[0]["id"]}
    )
    assert conciliado.status_code == 200, conciliado.text
    assert conciliado.json()["estado"] == "APROBADO"
    assert conciliado.json()["movimientoBancarioId"] == sugeridos[0]["id"]
    assert (await cliente.get(ruta, headers=admin)).json() == []
    movimientos = (
        await cliente.get("/api/v1/cartera/movimientos?pendientes=false", headers=admin)
    ).json()
    ligado = next(m for m in movimientos if m["id"] == sugeridos[0]["id"])
    assert (ligado["conciliado"], ligado["pagoParqueaderoId"]) == (True, pago["id"])

    repetido = await cliente.post(
        f"{ruta}/{pago['id']}", headers=admin, json={"movimientoId": otro["id"]}
    )
    assert (repetido.status_code, repetido.json()["codigo"]) == (409, "PAGO_YA_CONCILIADO")


async def test_nequi_con_webhook_firmado(
    cliente: httpx.AsyncClient,
    cliente_en_vivo: httpx.AsyncClient,
    escenario: Escenario,
    wompi: PasarelaWompiEnMemoria,
    secretos: AlmacenSecretosEnMemoria,
) -> None:
    c = await _conjunto(cliente, escenario)
    guarda = c.guarda.encabezados(c.id)
    ocupacion = await _estacionar(cliente, escenario, c, "V-01", "EEE555")
    _atrasar(escenario, ocupacion["id"], 70)
    salida = await cliente.post(
        f"/api/v1/parqueaderos/ocupaciones/{ocupacion['id']}/salida", headers=guarda
    )
    cobro = salida.json()["cobro"]
    assert cobro["valorFinal"] == 3000

    invalido = await cliente.post(
        f"/api/v1/parqueaderos/cobros/{cobro['id']}/nequi",
        headers=guarda,
        json={"celular": "2001234567"},
    )
    assert invalido.status_code == 422
    pago = await cliente.post(
        f"/api/v1/parqueaderos/cobros/{cobro['id']}/nequi",
        headers=guarda,
        json={"celular": "300 123 4567"},
    )
    assert pago.status_code == 201, pago.text
    assert pago.json()["estado"] == "PENDIENTE"
    referencia, centavos, celular, _ = wompi.cobros_nequi[0]
    assert (centavos, celular) == (300000, "3001234567")

    transaccion = wompi.resolver(pago.json()["wompiTransaccionId"], EstadoTransaccion.APPROVED)
    url = f"/api/v1/webhooks/wompi/{c.id}"
    falso = evento_wompi(transaccion, "test_events_otro")
    assert (await cliente.post(url, json=falso)).status_code == 403

    # C12: la tablet de portería está escuchando y se entera del pago al instante.
    tablet = _escuchar(cliente_en_vivo, c.guarda, c.id, hasta="event: COBRO_PARQUEADERO")
    await _conectados(tablet)
    evento = evento_wompi(transaccion, SECRETOS["secretoEventos"])
    aplicado = await cliente.post(url, json=evento)
    assert aplicado.status_code == 200, aplicado.text
    assert aplicado.json()["resultado"] == "APLICADO"
    eventos = await tablet.tarea
    assert "event: COBRO_PARQUEADERO" in eventos
    assert cobro["id"] in eventos
    repetido = await cliente.post(url, json=evento)
    assert repetido.json()["resultado"] == "EVENTO_REPETIDO"

    estado = await cliente.get(
        f"/api/v1/parqueaderos/ocupaciones/{ocupacion['id']}/salida", headers=guarda
    )
    assert estado.json()["cobro"]["estado"] == "PAGADO"
    assert estado.json()["cerrada"] is True
    assert estado.json()["pagos"][0]["referencia"] == referencia
    assert (await _mapa(cliente, c))["V-01"]["estado"] == "LIBRE"


async def test_anfitrion_paga_desde_la_app(
    cliente: httpx.AsyncClient, escenario: Escenario, wompi: PasarelaWompiEnMemoria
) -> None:
    c = await _conjunto(cliente, escenario)
    residente = c.residente.encabezados(c.id)
    ocupacion = await _estacionar(cliente, escenario, c, "V-01", "FFF666")
    _atrasar(escenario, ocupacion["id"], 125)

    mio = await cliente.get("/api/v1/parqueaderos/mio", headers=residente)
    assert mio.status_code == 200, mio.text
    assert mio.json()["metodosWompi"] is True
    assert mio.json()["visitantes"][0]["celda"]["codigo"] == "V-01"
    assert mio.json()["visitantes"][0]["enCurso"]["valor"] == 6000

    ajeno = await cliente.post(
        f"/api/v1/parqueaderos/mio/visitantes/{ocupacion['id']}/cobro",
        headers=c.vecino.encabezados(c.id),
    )
    assert ajeno.status_code == 404
    cobro = await cliente.post(
        f"/api/v1/parqueaderos/mio/visitantes/{ocupacion['id']}/cobro", headers=residente
    )
    assert cobro.status_code == 200, cobro.text
    assert cobro.json()["enSalida"] is False
    # «Mis pagos»: el anfitrión ve el cobro pendiente de su visitante; el vecino no.
    mis_cobros = await cliente.get("/api/v1/parqueaderos/mio/cobros", headers=residente)
    assert mis_cobros.status_code == 200, mis_cobros.text
    assert [(x["id"], x["estado"]) for x in mis_cobros.json()] == [
        (cobro.json()["id"], "PENDIENTE")
    ]
    vecino = await cliente.get(
        "/api/v1/parqueaderos/mio/cobros", headers=c.vecino.encabezados(c.id)
    )
    assert vecino.json() == []
    enlace = await cliente.post(
        f"/api/v1/parqueaderos/cobros/{cobro.json()['id']}/enlace", headers=residente
    )
    assert enlace.status_code == 201, enlace.text
    pago = enlace.json()["pago"]
    wompi.pagar_en_checkout(pago["referencia"], pago["monto"] * 100, EstadoTransaccion.APPROVED)

    consultado = await cliente.get(f"/api/v1/parqueaderos/pagos/{pago['id']}", headers=residente)
    assert consultado.json()["estado"] == "APROBADO"
    # El visitante sigue adentro hasta que el guarda registre la salida.
    assert (await _mapa(cliente, c))["V-01"]["estado"] == "OCUPADA_VISITANTE"
    salida = await cliente.post(
        f"/api/v1/parqueaderos/ocupaciones/{ocupacion['id']}/salida",
        headers=c.guarda.encabezados(c.id),
    )
    assert salida.json()["cerrada"] is True
    assert salida.json()["cobro"]["estado"] == "PAGADO"
    mis_cobros = await cliente.get("/api/v1/parqueaderos/mio/cobros", headers=residente)
    assert [x["estado"] for x in mis_cobros.json()] == ["PAGADO"]


async def _propietario_ausente_no_usa_la_celda(
    cliente: httpx.AsyncClient, escenario: Escenario, c: Conjunto
) -> None:
    """El propietario que no vive en la unidad no ve, no presta ni avisa su llegada a la celda."""
    duenio = escenario.persona()
    escenario.acepta(
        duenio,
        escenario.consultar(
            "SELECT id FROM politicas_datos ORDER BY vigente_desde DESC, id LIMIT 1", ()
        ),
    )
    escenario.consultar(
        "INSERT INTO membresias (usuario_id, conjunto_id, unidad_id, rol, tipo_residente, "
        "reside_en_unidad) VALUES (%s, %s, %s, 'RESIDENT', 'PROPIETARIO', false) RETURNING id",
        (duenio.id, c.id, c.unidad),
    )
    encabezados = duenio.encabezados(c.id)
    mio = await cliente.get("/api/v1/parqueaderos/mio", headers=encabezados)
    assert mio.json()["celdas"] == []
    hasta = (datetime.now(UTC) + timedelta(hours=3)).isoformat()
    prestamo = await cliente.post(
        f"/api/v1/parqueaderos/mio/{c.celdas['C-01']}/prestamo",
        headers=encabezados,
        json={"hasta": hasta},
    )
    assert prestamo.status_code == 404


async def _suscribir_push(cliente: httpx.AsyncClient, persona: Persona, nombre: str) -> None:
    suscrito = await cliente.post(
        "/api/v1/push/suscripciones",
        headers=persona.encabezados(),
        json={
            "endpoint": f"https://push-de-pruebas.invalid/suscripcion/{nombre}",
            "keys": {"p256dh": "B" * 87, "auth": "a" * 22},
        },
    )
    assert suscrito.status_code == 204, suscrito.text


async def _celda_en_camino_no_recibe_visitantes(
    cliente: httpx.AsyncClient, escenario: Escenario, c: Conjunto, push: CanalPushEnMemoria
) -> None:
    """C8: con el aviso "Voy llegando" vigente la celda no se asigna a visitantes; portería
    recibió la alerta y el residente la confirmación (por correo: no tiene push) al liberarse."""
    alertas = [json.loads(contenido)["notification"] for _, contenido in push.enviados]
    assert [a["title"] for a in alertas] == ["Libera la celda C-01"]
    registro = _ingreso(escenario, c, "JJJ999")
    rechazada = await cliente.post(
        "/api/v1/parqueaderos/visitantes",
        headers=c.guarda.encabezados(c.id),
        json={
            "registroAccesoId": str(registro),
            "parqueaderoId": str(c.celdas["C-01"]),
            "tipoVehiculo": "CARRO",
            "placa": "JJJ999",
        },
    )
    assert (rechazada.status_code, rechazada.json()["codigo"]) == (409, "RESIDENTE_EN_CAMINO")
    confirmaciones = escenario.consultar(
        "SELECT array_agg(destinatario::text) FROM envios_correo "
        "WHERE tipo = 'PARQUEADERO_LIBERADO' AND conjunto_id = %s",
        (c.id,),
    )
    assert confirmaciones == [c.residente.email]


async def test_mi_parqueadero_voy_llegando_y_prestamo(
    cliente: httpx.AsyncClient,
    escenario: Escenario,
    dependencias: Dependencias,
    push: CanalPushEnMemoria,
) -> None:
    c = await _conjunto(cliente, escenario, {"parqueaderos.permite_prestamo": True})
    admin = c.admin.encabezados(c.id)
    residente = c.residente.encabezados(c.id)
    guarda = c.guarda.encabezados(c.id)
    vehiculo = escenario.consultar(
        "INSERT INTO vehiculos (conjunto_id, unidad_id, placa, tipo) "
        "VALUES (%s, %s, 'RES123', 'CARRO') RETURNING id",
        (c.id, c.unidad),
    )

    asignada = await cliente.put(
        f"/api/v1/parqueaderos/celdas/{c.celdas['C-01']}/asignacion",
        headers=admin,
        json={"unidadId": str(c.unidad), "vehiculoId": str(vehiculo)},
    )
    assert asignada.status_code == 200, asignada.text
    assert asignada.json()["origen"] == "ASIGNACION_ADMIN"

    mio = await cliente.get("/api/v1/parqueaderos/mio", headers=residente)
    assert [m["celda"]["codigo"] for m in mio.json()["celdas"]] == ["C-01"]
    await _propietario_ausente_no_usa_la_celda(cliente, escenario, c)
    assert mio.json()["celdas"][0]["estado"] == "LIBRE"

    entrada = await cliente.post(
        "/api/v1/parqueaderos/residentes/entrada", headers=guarda, json={"placa": "RES123"}
    )
    assert entrada.status_code == 201, entrada.text
    assert (await _mapa(cliente, c))["C-01"]["estado"] == "OCUPADA_RESIDENTE"
    salida = await cliente.post(
        "/api/v1/parqueaderos/residentes/salida", headers=guarda, json={"placa": "RES123"}
    )
    assert salida.status_code == 200, salida.text

    # Préstamo: la celda queda disponible para visitantes hasta la hora indicada.
    hasta = (datetime.now(UTC) + timedelta(hours=3)).isoformat()
    prestamo = await cliente.post(
        f"/api/v1/parqueaderos/mio/{c.celdas['C-01']}/prestamo",
        headers=residente,
        json={"hasta": hasta},
    )
    assert prestamo.status_code == 201, prestamo.text
    ajeno = await cliente.post(
        f"/api/v1/parqueaderos/mio/{c.celdas['C-01']}/prestamo",
        headers=c.vecino.encabezados(c.id),
        json={"hasta": hasta},
    )
    assert ajeno.status_code in {403, 404}
    visitante = await _estacionar(cliente, escenario, c, "C-01", "GGG777")
    await _suscribir_push(cliente, c.guarda, "guarda")

    # "Voy llegando" con la celda ocupada: avisa a portería para reubicar al visitante.
    aviso = await cliente.post(
        f"/api/v1/parqueaderos/mio/{c.celdas['C-01']}/llegada",
        headers=residente,
        json={"minutos": 10},
    )
    assert aviso.status_code == 201, aviso.text
    assert aviso.json()["celdaOcupada"] is True
    mapa = await _mapa(cliente, c)
    assert mapa["C-01"]["aviso"]["unidadEtiqueta"]

    reubicado = await cliente.post(
        f"/api/v1/parqueaderos/ocupaciones/{visitante['id']}/reasignacion",
        headers=guarda,
        json={"parqueaderoId": str(c.celdas["V-01"])},
    )
    assert reubicado.status_code == 200, reubicado.text
    mapa = await _mapa(cliente, c)
    assert mapa["C-01"]["estado"] == "RESIDENTE_EN_CAMINO"
    assert mapa["V-01"]["estado"] == "OCUPADA_VISITANTE"
    await procesar_avisos_push(dependencias)
    await _celda_en_camino_no_recibe_visitantes(cliente, escenario, c, push)

    cancelado = await cliente.delete(
        f"/api/v1/parqueaderos/mio/{c.celdas['C-01']}/llegada", headers=residente
    )
    assert cancelado.status_code == 204


async def inscribir_vehiculo(
    cliente: httpx.AsyncClient,
    encabezados: dict[str, str],
    unidad: UUID,
    placa: str,
    tipo: str = "CARRO",
) -> str:
    """Registra, aprueba e inscribe al sorteo un vehículo de la unidad (sin documentos pedidos)."""
    creado = await cliente.post(
        f"/api/v1/unidades/{unidad}/vehiculos",
        headers=encabezados,
        json={"placa": placa, "tipo": tipo},
    )
    assert creado.status_code == 201, creado.text
    vehiculo = str(creado.json()["id"])
    aprobado = await cliente.post(f"/api/v1/vehiculos/{vehiculo}/aprobacion", headers=encabezados)
    assert aprobado.status_code == 200, aprobado.text
    inscrito = await cliente.put(
        f"/api/v1/vehiculos/{vehiculo}/solicitud-parqueadero",
        headers=encabezados,
        json={"solicita": True},
    )
    assert inscrito.status_code == 200, inscrito.text
    return vehiculo


async def sortear_con_compromiso(
    cliente: httpx.AsyncClient, encabezados: dict[str, str], cuerpo: dict[str, Any]
) -> httpx.Response:
    """Publica el compromiso previo del sorteo y lo ejecuta."""
    compromiso = await cliente.post(
        "/api/v1/parqueaderos/sorteos/compromisos", headers=encabezados, json=cuerpo
    )
    assert compromiso.status_code == 201, compromiso.text
    return await cliente.post(
        f"/api/v1/parqueaderos/sorteos/compromisos/{compromiso.json()['id']}/ejecucion",
        headers=encabezados,
    )


async def test_sorteo_reproducible(cliente: httpx.AsyncClient, escenario: Escenario) -> None:
    c = await _conjunto(cliente, escenario)
    admin = c.admin.encabezados(c.id)
    residente = c.residente.encabezados(c.id)
    vigencia = (datetime.now(UTC) + timedelta(days=365)).date().isoformat()
    vehiculos = {
        await inscribir_vehiculo(cliente, admin, c.unidad, "SRT101"): c.unidad,
        await inscribir_vehiculo(cliente, admin, c.unidad_vecino, "SRT102"): c.unidad_vecino,
    }
    cuerpo = {"celdaIds": [str(c.celdas["C-01"])], "vigenciaHasta": vigencia}
    publicado = await cliente.post(
        "/api/v1/parqueaderos/sorteos/compromisos", headers=admin, json=cuerpo
    )
    assert publicado.status_code == 201, publicado.text
    compromiso = publicado.json()
    # Antes del sorteo se ve el hash, nunca la semilla; cualquier residente lo consulta.
    assert compromiso["estado"] == "PUBLICADO"
    assert compromiso["semilla"] is None
    assert compromiso["hashCoincide"] is None
    assert len(compromiso["hash"]) == 64
    assert compromiso["porVehiculo"] is True
    assert compromiso["listaCanonica"].split("\n") == [
        *(f"vehiculo:{v}:{vehiculos[v]}:CARRO" for v in sorted(vehiculos)),
        f"celda:{c.celdas['C-01']}:CARRO",
    ]
    vistos = await cliente.get("/api/v1/parqueaderos/sorteos/compromisos", headers=residente)
    assert [x["hash"] for x in vistos.json()] == [compromiso["hash"]]
    assert vistos.json()[0]["semilla"] is None
    assert (
        await cliente.post(
            f"/api/v1/parqueaderos/sorteos/compromisos/{compromiso['id']}/ejecucion",
            headers=residente,
        )
    ).status_code == 403

    sorteo = await cliente.post(
        f"/api/v1/parqueaderos/sorteos/compromisos/{compromiso['id']}/ejecucion", headers=admin
    )
    assert sorteo.status_code == 201, sorteo.text
    datos = sorteo.json()
    assert datos["reproducido"] is True
    assert len(datos["resultado"]) == 1
    assert datos["resultado"][0]["parqueaderoCodigo"] == "C-01"
    ganador = datos["resultado"][0]["vehiculoId"]
    assert datos["resultado"][0]["unidadId"] == str(vehiculos[ganador])
    assert datos["resultado"][0]["unidadEtiqueta"].endswith("· Carro")
    assert len(datos["semilla"]) == 64
    # La semilla revelada es la del compromiso: el hash publicado se recalcula con ella.
    assert datos["hashCoincide"] is True
    revelado = datos["compromiso"]
    assert (revelado["estado"], revelado["semilla"]) == ("EJECUTADO", datos["semilla"])
    esperado = hashlib.sha256(f"{datos['semilla']}\n{revelado['listaCanonica']}".encode())
    assert esperado.hexdigest() == compromiso["hash"] == revelado["hash"]
    assert revelado["hashCoincide"] is True

    visto = await cliente.get(f"/api/v1/parqueaderos/sorteos/{datos['id']}", headers=residente)
    assert visto.status_code == 200, visto.text
    assert visto.json()["resultado"] == datos["resultado"]
    assert visto.json()["compromiso"]["hash"] == compromiso["hash"]

    asignaciones = await cliente.get("/api/v1/parqueaderos/asignaciones", headers=admin)
    origenes = {a["origen"] for a in asignaciones.json()["asignaciones"]}
    assert origenes == {"SORTEO"}
    assert [a["vehiculoId"] for a in asignaciones.json()["asignaciones"]] == [ganador]
    # El consejo consulta las asignaciones en solo lectura; el guarda no.
    consejero = escenario.persona()
    escenario.acepta(
        consejero,
        escenario.consultar(
            "SELECT id FROM politicas_datos ORDER BY vigente_desde DESC, id LIMIT 1", ()
        ),
    )
    escenario.consejero(consejero, c.id, c.admin)
    del_consejo = await cliente.get(
        "/api/v1/parqueaderos/asignaciones", headers=consejero.encabezados(c.id)
    )
    assert del_consejo.status_code == 200, del_consejo.text
    del_guarda = await cliente.get(
        "/api/v1/parqueaderos/asignaciones", headers=c.guarda.encabezados(c.id)
    )
    assert del_guarda.status_code == 403


async def test_eventos_en_tiempo_real(
    cliente: httpx.AsyncClient, cliente_en_vivo: httpx.AsyncClient, escenario: Escenario
) -> None:
    c = await _conjunto(cliente, escenario)
    guarda = _escuchar(cliente_en_vivo, c.guarda, c.id, hasta="event: PARQUEADEROS")
    residente = _escuchar(cliente_en_vivo, c.residente, c.id, hasta="event: PARQUEADEROS")
    # El vecino lee hasta que el servidor cierra el flujo (unos segundos en las pruebas).
    vecino = _escuchar(cliente_en_vivo, c.vecino, c.id)
    await _conectados(guarda, residente, vecino)
    await _estacionar(cliente, escenario, c, "V-01", "HHH888")
    texto_guarda, texto_residente, texto_vecino = await asyncio.gather(
        guarda.tarea, residente.tarea, vecino.tarea
    )

    assert "event: PARQUEADEROS" in texto_guarda
    # El anfitrión se entera; un vecino que no tiene nada que ver, no.
    assert "event: PARQUEADEROS" in texto_residente
    assert "event: PARQUEADEROS" not in texto_vecino
    assert ": keepalive" in texto_vecino


async def test_prestamo_solo_si_el_conjunto_lo_permite(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    c = await _conjunto(cliente, escenario)
    asignada = await cliente.put(
        f"/api/v1/parqueaderos/celdas/{c.celdas['C-01']}/asignacion",
        headers=c.admin.encabezados(c.id),
        json={"unidadId": str(c.unidad)},
    )
    assert asignada.status_code == 200, asignada.text
    prestamo = await cliente.post(
        f"/api/v1/parqueaderos/mio/{c.celdas['C-01']}/prestamo",
        headers=c.residente.encabezados(c.id),
        json={"hasta": (datetime.now(UTC) + timedelta(hours=2)).isoformat()},
    )
    assert prestamo.status_code == 409
    assert prestamo.json()["codigo"] == "PRESTAMO_NO_PERMITIDO"


async def test_visitante_nunca_recibe_celda_privada_no_ofrecida(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    """C9: en modalidad PRIVADO, una celda privada solo recibe visitantes si se ofreció."""
    c = await _conjunto(
        cliente,
        escenario,
        {
            "parqueaderos.modalidad": "PRIVADO",
            "parqueaderos.celda.nueva.C-01": _celda("PRIVADO"),
            "parqueaderos.celda.nueva.C-02": _celda("PRIVADO"),
            "parqueaderos.permite_prestamo": True,
        },
    )
    asignada = await cliente.put(
        f"/api/v1/parqueaderos/celdas/{c.celdas['C-01']}/asignacion",
        headers=c.admin.encabezados(c.id),
        json={"unidadId": str(c.unidad)},
    )
    assert asignada.status_code == 200, asignada.text
    mapa = await _mapa(cliente, c)
    assert (mapa["C-01"]["estado"], mapa["C-02"]["estado"]) == ("RESERVADA", "RESERVADA")
    sugeridas = await cliente.get(
        "/api/v1/parqueaderos/sugerencias",
        headers=c.guarda.encabezados(c.id),
        params={"tipoVehiculo": "CARRO"},
    )
    assert [s["codigo"] for s in sugeridas.json()] == ["V-01", "V-02"]

    # Ni la celda asignada sin ofrecer ni la privada sin dueño reciben visitantes.
    for codigo, placa in (("C-01", "KKK111"), ("C-02", "KKK222")):
        rechazada = await cliente.post(
            "/api/v1/parqueaderos/visitantes",
            headers=c.guarda.encabezados(c.id),
            json={
                "registroAccesoId": str(_ingreso(escenario, c, placa)),
                "parqueaderoId": str(c.celdas[codigo]),
                "tipoVehiculo": "CARRO",
                "placa": placa,
            },
        )
        assert (rechazada.status_code, rechazada.json()["codigo"]) == (
            409,
            "CELDA_NO_DISPONIBLE",
        ), codigo
    # Tampoco por reasignación desde una celda de visitantes.
    visitante = await _estacionar(cliente, escenario, c, "V-01", "KKK333")
    reubicado = await cliente.post(
        f"/api/v1/parqueaderos/ocupaciones/{visitante['id']}/reasignacion",
        headers=c.guarda.encabezados(c.id),
        json={"parqueaderoId": str(c.celdas["C-01"])},
    )
    assert (reubicado.status_code, reubicado.json()["codigo"]) == (409, "CELDA_NO_DISPONIBLE")

    # Una vez el residente la ofrece, sí puede recibir al visitante.
    prestamo = await cliente.post(
        f"/api/v1/parqueaderos/mio/{c.celdas['C-01']}/prestamo",
        headers=c.residente.encabezados(c.id),
        json={"hasta": (datetime.now(UTC) + timedelta(hours=2)).isoformat()},
    )
    assert prestamo.status_code == 201, prestamo.text
    await _estacionar(cliente, escenario, c, "C-01", "KKK444")
    assert (await _mapa(cliente, c))["C-01"]["estado"] == "PRESTADA"


async def test_cargo_a_unidad_gravado_se_factura_y_su_iva_no_es_ingreso(
    cliente: httpx.AsyncClient,
    escenario: Escenario,
    dependencias: Dependencias,
    facturador: ProveedorFacturacionEnMemoria,
) -> None:
    """El parqueadero cargado a la unidad se factura al cargarlo (la cuenta de cobro de la
    propiedad horizontal no es factura de venta) y en la causación su IVA va al IVA por
    pagar."""
    c = await _conjunto(cliente, escenario)
    await _proponer(
        cliente,
        c.admin,
        c.id,
        {
            "contabilidad.facturacion_electronica": True,
            "contabilidad.porcentaje_iva": "19",
            "contabilidad.concepto_tributario": str(escenario.documento(c.id, c.admin)),
            "contabilidad.gravar_parqueadero": True,
            **cuenta_factus(facturador),
        },
    )
    ocupacion = await _estacionar(cliente, escenario, c, "V-01", "EEE555")
    _atrasar(escenario, ocupacion["id"], 130)
    salida = await cliente.post(
        f"/api/v1/parqueaderos/ocupaciones/{ocupacion['id']}/salida",
        headers=c.guarda.encabezados(c.id),
    )
    cobro = salida.json()["cobro"]
    cargo = await cliente.post(
        f"/api/v1/parqueaderos/cobros/{cobro['id']}/cargo-unidad",
        headers=c.guarda.encabezados(c.id),
    )
    assert cargo.status_code == 200, cargo.text
    valor = cargo.json()["cobro"]["valorFinal"]
    assert valor > 0

    assert (await ejecutar_tareas_periodicas(dependencias))["facturasElectronicas"] == 1
    facturas = await cliente.get("/api/v1/contabilidad/facturas", headers=c.admin.encabezados(c.id))
    [factura] = facturas.json()
    assert (factura["origen"], factura["origenId"]) == ("COBRO_PARQUEADERO", cobro["id"])
    assert factura["total"] == valor
    assert factura["iva"] > 0
    assert factura["medioPago"] == "NO_DEFINIDO"

    # La cuenta de cobro de la unidad incluye el cargo: la causación separa su IVA.
    hoy = datetime.now(ZoneInfo("America/Bogota")).date()
    cuenta = escenario.consultar(
        "INSERT INTO cuentas_cobro (conjunto_id, unidad_id, periodo, anio, numero, "
        "fecha_emision, fecha_vencimiento, valor_capital, estado, creada_en) VALUES "
        "(%s, %s, %s, %s, 900, %s, %s, %s, 'PENDIENTE', now()) RETURNING id",
        (c.id, c.unidad, f"{hoy:%Y-%m}", hoy.year, hoy, hoy + timedelta(days=9), valor),
    )
    escenario.consultar(
        "INSERT INTO cuenta_cobro_items (cuenta_cobro_id, cobro_parqueadero_id, descripcion, "
        "valor) VALUES (%s, %s, 'Parqueadero de visitante', %s) RETURNING id",
        (cuenta, cobro["id"], valor),
    )
    hechos: list[HechoContable] = []

    async def leer(uow: UnidadDeTrabajo) -> int:
        hechos.extend(
            await uow.contabilidad.hechos(c.id, hoy.replace(day=1), hoy, "America/Bogota")
        )
        return len(hechos)

    await en_transaccion(dependencias, leer)
    [causacion] = [h for h in hechos if h.tipo == TipoHechoContable.CAUSACION]
    assert (causacion.valor, causacion.iva, causacion.clave) == (valor, factura["iva"], None)


async def test_la_alerta_de_exoneracion_no_guarda_la_placa(
    cliente: httpx.AsyncClient, escenario: Escenario, dependencias: Dependencias
) -> None:
    c = await _conjunto(cliente, escenario, {"auditoria.umbral_exoneracion": 1})
    escenario.en_operacion(c.id)
    cobros = []
    for celda, placa in (("V-01", "FFF666"), ("V-02", "GGG777")):
        ocupacion = await _estacionar(cliente, escenario, c, celda, placa)
        _atrasar(escenario, ocupacion["id"], 130)
        salida = await cliente.post(
            f"/api/v1/parqueaderos/ocupaciones/{ocupacion['id']}/salida",
            headers=c.guarda.encabezados(c.id),
        )
        cobros.append(salida.json()["cobro"])
    exonerado = await cliente.post(
        f"/api/v1/parqueaderos/cobros/{cobros[0]['id']}/exoneracion",
        headers=c.admin.encabezados(c.id),
        json={"motivo": "Visita  de   mantenimiento"},
    )
    assert exonerado.status_code == 200, exonerado.text
    await ejecutar_tareas_periodicas(dependencias)
    descripcion = escenario.consultar(
        "SELECT descripcion FROM alertas_control WHERE conjunto_id = %s "
        "AND tipo = 'EXONERACION_ALTA'",
        (c.id,),
    )
    assert "FFF666" not in descripcion
    assert f"(cobro {cobros[0]['consecutivo']}: Visita de mantenimiento)." in descripcion

    # Las alertas de antes de la migración 0021 llevaban la placa: la migración la quita.
    escenario.consultar(
        "INSERT INTO alertas_control (conjunto_id, tipo, entidad_id, descripcion, valor, fecha, "
        "creada_en) VALUES (%s, 'EXONERACION_ALTA', %s, "
        "'Exoneración de parqueadero por $6.000 el 01/12/2026 (GGG777 Visita del técnico).', "
        "6000, current_date, now()) RETURNING id",
        (c.id, cobros[1]["id"]),
    )
    escenario.consultar(
        "UPDATE cobros_parqueadero SET motivo_exoneracion = 'Visita del técnico' "
        "WHERE id = %s RETURNING id",
        (cobros[1]["id"],),
    )
    migracion = (
        Path(__file__).parents[2] / "migrations" / "0021_revision_transparencia.sql"
    ).read_text()
    actualizar = migracion[migracion.index("UPDATE alertas_control") :].split(";", 1)[0]
    # SQL tomado del archivo de migración del repositorio (sin datos externos).
    sql = f"WITH x AS ({actualizar.replace('%', '%%')} RETURNING a.id) SELECT count(*) FROM x"  # noqa: S608
    assert escenario.consultar(sql, ()) >= 1
    # Reescribir una alerta que ya estaba sin placa la deja igual.
    assert (
        escenario.consultar(
            "SELECT descripcion FROM alertas_control WHERE entidad_id = %s", (cobros[0]["id"],)
        )
        == descripcion
    )
    reescrita = escenario.consultar(
        "SELECT descripcion FROM alertas_control WHERE entidad_id = %s", (cobros[1]["id"],)
    )
    assert reescrita == (
        "Exoneración de parqueadero por $6.000 el 01/12/2026 "
        f"(cobro {cobros[1]['consecutivo']}: Visita del técnico)."
    )


async def test_visitante_aprobado_en_porteria_parquea_el_maximo_de_visitantes(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    """La ventana para registrar el ingreso tras la aprobación no limita el parqueo: rige
    ``horas_max_visitante`` (4 h por defecto) y no salen alertas falsas de tiempo excedido."""
    c = await _conjunto(cliente, escenario)
    guarda = c.guarda.encabezados(c.id)
    solicitud = await cliente.post(
        "/api/v1/porteria/visitas",
        headers=guarda,
        json={
            "unidadId": str(c.unidad),
            "nombreVisitante": "Carlos Ruiz",
            "documentoVisitante": "79123456",
            "placaVehiculo": "KLM456",
        },
    )
    assert solicitud.status_code == 201, solicitud.text
    visita = solicitud.json()["id"]
    aprobada = await cliente.post(
        f"/api/v1/visitas/{visita}/respuesta",
        headers=c.residente.encabezados(c.id),
        json={"aprobar": True},
    )
    assert aprobada.status_code == 200, aprobada.text
    ingreso = await cliente.post(
        f"/api/v1/porteria/visitas/{visita}/ingreso",
        headers=guarda,
        json={"metodo": "QR", "documentoVerificado": True},
    )
    assert ingreso.status_code == 201, ingreso.text

    def duracion(ocupacion: dict[str, Any]) -> timedelta:
        return datetime.fromisoformat(ocupacion["finPrevisto"]) - datetime.fromisoformat(
            ocupacion["inicio"]
        )

    asignada = await cliente.post(
        "/api/v1/parqueaderos/visitantes",
        headers=guarda,
        json={
            "registroAccesoId": ingreso.json()["id"],
            "parqueaderoId": str(c.celdas["V-01"]),
            "tipoVehiculo": "CARRO",
        },
    )
    assert asignada.status_code == 201, asignada.text
    assert duracion(asignada.json()) == timedelta(hours=4)

    _atrasar(escenario, asignada.json()["id"], 10)
    mapa = await _mapa(cliente, c)
    assert mapa["V-01"]["ocupacion"]["excedida"] is False

    reasignada = await cliente.post(
        f"/api/v1/parqueaderos/ocupaciones/{asignada.json()['id']}/reasignacion",
        headers=guarda,
        json={"parqueaderoId": str(c.celdas["V-02"])},
    )
    assert reasignada.status_code == 200, reasignada.text
    assert duracion(reasignada.json()) == timedelta(hours=4)
    assert reasignada.json()["excedida"] is False


async def test_retirar_vehiculo_a_mano_libera_su_celda(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    """Retirar un vehículo a mano tiene el mismo efecto que darlo de baja al fin del arriendo:
    sale del sorteo y su celda (asignada por la administración o por sorteo) queda libre con la
    asignación cerrada en el historial. La celda privada asignada por propiedad es de la unidad:
    no se libera."""
    c = await _conjunto(cliente, escenario)
    admin = c.admin.encabezados(c.id)
    vehiculo = await inscribir_vehiculo(cliente, admin, c.unidad_vecino, "RET101")
    asignada = await cliente.put(
        f"/api/v1/parqueaderos/celdas/{c.celdas['C-01']}/asignacion",
        headers=admin,
        json={"unidadId": str(c.unidad_vecino), "vehiculoId": vehiculo},
    )
    assert asignada.status_code == 200, asignada.text
    # Vehículo de otra unidad con una celda que es propiedad de esa unidad.
    propio = await inscribir_vehiculo(cliente, admin, c.unidad, "PRO101")
    de_propiedad = await cliente.put(
        f"/api/v1/parqueaderos/celdas/{c.celdas['C-02']}/asignacion",
        headers=admin,
        json={"unidadId": str(c.unidad), "vehiculoId": propio},
    )
    assert de_propiedad.status_code == 200, de_propiedad.text
    escenario.consultar(
        "UPDATE asignaciones_parqueadero SET origen = 'PROPIEDAD' WHERE parqueadero_id = %s "
        "RETURNING id",
        (c.celdas["C-02"],),
    )
    for vehiculo_id, quien in ((vehiculo, c.vecino), (propio, c.residente)):
        retirado = await cliente.delete(
            f"/api/v1/vehiculos/{vehiculo_id}", headers=quien.encabezados(c.id)
        )
        assert retirado.status_code == 204, retirado.text

    estado = escenario.consultar(
        "SELECT json_build_object('activo', activo, 'solicita', solicita_parqueadero) "
        "FROM vehiculos WHERE id = %s",
        (vehiculo,),
    )
    assert estado == {"activo": False, "solicita": False}
    cerradas = escenario.consultar(
        "SELECT json_object_agg(parqueadero_id, fecha_fin IS NOT NULL) "
        "FROM asignaciones_parqueadero WHERE conjunto_id = %s",
        (c.id,),
    )
    assert cerradas == {str(c.celdas["C-01"]): True, str(c.celdas["C-02"]): False}
    vigentes = await cliente.get("/api/v1/parqueaderos/asignaciones", headers=admin)
    assert {a["parqueaderoId"] for a in vigentes.json()["asignaciones"]} == {str(c.celdas["C-02"])}
    liberaciones = escenario.consultar(
        "SELECT json_agg(json_build_object('celda', entidad_id, 'motivo', datos->>'motivo', "
        "'usuario', usuario_id)) FROM audit_log "
        "WHERE conjunto_id = %s AND accion = 'LIBERAR_PARQUEADERO'",
        (c.id,),
    )
    assert liberaciones == [
        {
            "celda": str(c.celdas["C-01"]),
            "motivo": "RETIRO_DEL_VEHICULO",
            "usuario": str(c.vecino.id),
        }
    ]


async def test_compromiso_con_vehiculo_retirado_a_mano_no_se_ejecuta(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    c = await _conjunto(cliente, escenario)
    admin = c.admin.encabezados(c.id)
    vehiculo = await inscribir_vehiculo(cliente, admin, c.unidad_vecino, "SOR101")
    compromiso = await cliente.post(
        "/api/v1/parqueaderos/sorteos/compromisos",
        headers=admin,
        json={
            "celdaIds": [str(c.celdas["C-01"])],
            "vigenciaHasta": (datetime.now(UTC).date() + timedelta(days=365)).isoformat(),
        },
    )
    assert compromiso.status_code == 201, compromiso.text
    assert vehiculo in compromiso.json()["participantes"]
    retirado = await cliente.delete(
        f"/api/v1/vehiculos/{vehiculo}", headers=c.vecino.encabezados(c.id)
    )
    assert retirado.status_code == 204, retirado.text
    ejecucion = await cliente.post(
        f"/api/v1/parqueaderos/sorteos/compromisos/{compromiso.json()['id']}/ejecucion",
        headers=admin,
    )
    assert ejecucion.status_code == 409, ejecucion.text
    assert ejecucion.json()["codigo"] == "COMPROMISO_INVALIDO"
    assert "se dio de baja" in ejecucion.json()["mensaje"]
