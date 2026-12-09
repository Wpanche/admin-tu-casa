"""Revisión del módulo de parqueaderos: complemento del anfitrión, pagos abiertos, Wompi,
conciliación de la llave Bre-B, sorteo, caja y retención de correos."""

import asyncio
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import psycopg

from app.api.deps import Dependencias
from app.application.cobros import Pasarela, anonimizar_cobros, conciliar_pagos_wompi
from app.domain.puertos import EstadoTransaccion, UnidadDeTrabajo
from app.main import en_transaccion
from tests.api.test_parqueaderos import (
    SECRETOS,
    Conjunto,
    _atrasar,
    _conjunto,
    _estacionar,
    _mapa,
    inscribir_vehiculo,
    sortear_con_compromiso,
)
from tests.conftest import Escenario
from tests.dobles import PasarelaWompiEnMemoria, evento_wompi


async def _salida(cliente: httpx.AsyncClient, c: Conjunto, ocupacion_id: str) -> dict[str, Any]:
    respuesta = await cliente.post(
        f"/api/v1/parqueaderos/ocupaciones/{ocupacion_id}/salida",
        headers=c.guarda.encabezados(c.id),
    )
    assert respuesta.status_code == 200, respuesta.text
    datos: dict[str, Any] = respuesta.json()
    return datos


async def _conciliar_wompi(dependencias: Dependencias) -> int:
    pasarela = Pasarela(
        wompi=dependencias.wompi,
        secretos=dependencias.secretos,
        minutos_enlace=dependencias.pagos.minutos_enlace,
    )

    async def tarea(uow: UnidadDeTrabajo) -> int:
        return await conciliar_pagos_wompi(
            uow,
            dependencias.reloj,
            dependencias.notificaciones,
            pasarela,
            dependencias.reloj.ahora(),
        )

    return await en_transaccion(dependencias, tarea)


def _envejecer_pago(escenario: Escenario, pago_id: str, minutos: int) -> None:
    escenario.consultar(
        "UPDATE pagos_parqueadero SET creado_en = creado_en - make_interval(mins => %s) "
        "WHERE id = %s RETURNING id",
        (minutos, pago_id),
    )


def _estado_pago(escenario: Escenario, pago_id: str) -> str:
    return str(
        escenario.consultar("SELECT estado FROM pagos_parqueadero WHERE id = %s", (pago_id,))
    )


def _auditorias(escenario: Escenario, c: Conjunto, accion: str) -> int:
    return int(
        escenario.consultar(
            "SELECT count(*) FROM audit_log WHERE conjunto_id = %s AND accion = %s",
            (c.id, accion),
        )
    )


async def test_anfitrion_en_tiempo_gratis_y_complemento_en_la_salida(
    cliente: httpx.AsyncClient, escenario: Escenario, wompi: PasarelaWompiEnMemoria
) -> None:
    """Hallazgo 1: dentro del tiempo gratis no hay cobro en $0; lo que el anfitrión pagó no
    cubre el tiempo posterior, que se cobra en un complemento; y su pago no impide reasignar."""
    c = await _conjunto(cliente, escenario)
    residente = c.residente.encabezados(c.id)
    ocupacion = await _estacionar(cliente, escenario, c, "V-01", "GRA001")
    _atrasar(escenario, ocupacion["id"], 30)
    ruta = f"/api/v1/parqueaderos/mio/visitantes/{ocupacion['id']}/cobro"

    gratis = await cliente.post(ruta, headers=residente)
    assert gratis.status_code == 204, gratis.text
    sin_cobro = escenario.consultar(
        "SELECT count(*) FROM cobros_parqueadero WHERE ocupacion_id = %s", (ocupacion["id"],)
    )
    assert sin_cobro == 0

    _atrasar(escenario, ocupacion["id"], 95)
    cobro = (await cliente.post(ruta, headers=residente)).json()
    assert (cobro["valorFinal"], cobro["estado"], cobro["enSalida"]) == (6000, "PENDIENTE", False)
    enlace = await cliente.post(
        f"/api/v1/parqueaderos/cobros/{cobro['id']}/enlace", headers=residente
    )
    pago = enlace.json()["pago"]
    wompi.pagar_en_checkout(pago["referencia"], pago["monto"] * 100, EstadoTransaccion.APPROVED)
    consultado = await cliente.get(f"/api/v1/parqueaderos/pagos/{pago['id']}", headers=residente)
    assert consultado.json()["estado"] == "APROBADO"

    # Pagado por el anfitrión, el visitante sigue adentro: portería todavía puede moverlo.
    movido = await cliente.post(
        f"/api/v1/parqueaderos/ocupaciones/{ocupacion['id']}/reasignacion",
        headers=c.guarda.encabezados(c.id),
        json={"parqueaderoId": str(c.celdas["V-02"])},
    )
    assert movido.status_code == 200, movido.text

    # Se queda dos horas más: 245 min - 60 gratis → 4 horas ($12.000); faltan $6.000.
    _atrasar(escenario, ocupacion["id"], 120)
    salida = await _salida(cliente, c, ocupacion["id"])
    complemento = salida["cobro"]
    assert salida["cerrada"] is False
    assert complemento["complementaCobroId"] == cobro["id"]
    assert (complemento["valorFinal"], complemento["estado"], complemento["enSalida"]) == (
        6000,
        "PENDIENTE",
        True,
    )
    assert complemento["minutosCobrados"] == 120
    # El cobro original no cambia: su pago y su comprobante siguen valiendo.
    original = escenario.consultar(
        "SELECT valor_final || '-' || estado FROM cobros_parqueadero WHERE id = %s",
        (cobro["id"],),
    )
    assert original == "6000-PAGADO"
    # Registrar la salida otra vez no crea otro complemento.
    repetida = await _salida(cliente, c, ocupacion["id"])
    assert repetida["cobro"]["id"] == complemento["id"]

    cargado = await cliente.post(
        f"/api/v1/parqueaderos/cobros/{complemento['id']}/cargo-unidad",
        headers=c.guarda.encabezados(c.id),
    )
    assert cargado.status_code == 200, cargado.text
    assert cargado.json()["cerrada"] is True
    assert (await _mapa(cliente, c))["V-02"]["estado"] == "LIBRE"


async def test_salida_sin_diferencia_tras_pago_del_anfitrion(
    cliente: httpx.AsyncClient, escenario: Escenario, wompi: PasarelaWompiEnMemoria
) -> None:
    c = await _conjunto(cliente, escenario)
    residente = c.residente.encabezados(c.id)
    ocupacion = await _estacionar(cliente, escenario, c, "V-01", "GRA002")
    _atrasar(escenario, ocupacion["id"], 70)
    cobro = (
        await cliente.post(
            f"/api/v1/parqueaderos/mio/visitantes/{ocupacion['id']}/cobro", headers=residente
        )
    ).json()
    enlace = await cliente.post(
        f"/api/v1/parqueaderos/cobros/{cobro['id']}/enlace", headers=residente
    )
    pago = enlace.json()["pago"]
    wompi.pagar_en_checkout(pago["referencia"], pago["monto"] * 100, EstadoTransaccion.APPROVED)
    await cliente.get(f"/api/v1/parqueaderos/pagos/{pago['id']}", headers=residente)
    # Sale dentro de la misma hora cobrada: no hay diferencia y la salida se cierra.
    confirmada = await cliente.post(
        f"/api/v1/parqueaderos/ocupaciones/{ocupacion['id']}/salida/confirmacion",
        headers=c.guarda.encabezados(c.id),
    )
    assert confirmada.status_code == 200, confirmada.text
    assert confirmada.json()["cerrada"] is True
    assert confirmada.json()["cobro"]["id"] == cobro["id"]
    total = escenario.consultar(
        "SELECT count(*) FROM cobros_parqueadero WHERE ocupacion_id = %s", (ocupacion["id"],)
    )
    assert total == 1


async def _cerrar_duplicado(
    cliente: httpx.AsyncClient,
    escenario: Escenario,
    dependencias: Dependencias,
    c: Conjunto,
    pago_id: str,
    cobro: dict[str, Any],
) -> None:
    """El pago duplicado espera en la bandeja hasta que la administración registre su cierre,
    con resolución, motivo y fecha. El cierre es definitivo y queda auditado."""
    admin = c.admin.encabezados(c.id)
    ruta = "/api/v1/parqueaderos/pagos-duplicados"
    [duplicado] = (await cliente.get(ruta, headers=admin)).json()
    assert (duplicado["pagoId"], duplicado["cobroId"]) == (pago_id, cobro["id"])
    assert (duplicado["estado"], duplicado["causa"]) == ("ABIERTO", "COBRO_SALDADO")
    assert duplicado["monto"] == cobro["valorFinal"]
    assert duplicado["cobroConsecutivo"] == cobro["consecutivo"]
    for ajeno in (c.guarda, c.residente):
        assert (await cliente.get(ruta, headers=ajeno.encabezados(c.id))).status_code == 403

    cierre = f"{ruta}/{duplicado['id']}/cierre"
    hoy = dependencias.hoy()
    datos = {
        "resolucion": "DEVUELTO",
        "motivo": "Reembolso desde Wompi",
        "fechaResolucion": str(hoy),
    }
    assert (
        await cliente.post(cierre, headers=c.guarda.encabezados(c.id), json=datos)
    ).status_code == 403
    sin_motivo = await cliente.post(cierre, headers=admin, json={**datos, "motivo": "  "})
    assert sin_motivo.status_code == 422
    futura = await cliente.post(
        cierre, headers=admin, json={**datos, "fechaResolucion": str(hoy + timedelta(days=1))}
    )
    assert (futura.status_code, futura.json()["codigo"]) == (422, "FECHA_FUTURA")
    otra = await cliente.post(cierre, headers=admin, json={**datos, "resolucion": "REGALADO"})
    assert otra.status_code == 422

    cerrado = await cliente.post(cierre, headers=admin, json=datos)
    assert cerrado.status_code == 200, cerrado.text
    assert (cerrado.json()["estado"], cerrado.json()["resolucion"]) == ("CERRADO", "DEVUELTO")
    assert cerrado.json()["fechaResolucion"] == str(hoy)
    assert cerrado.json()["cerradoPorNombre"]
    repetido = await cliente.post(
        cierre, headers=admin, json={**datos, "resolucion": "ABONADO_A_UNIDAD"}
    )
    assert (repetido.status_code, repetido.json()["codigo"]) == (409, "DUPLICADO_CERRADO")
    auditado = escenario.consultar(
        "SELECT datos FROM audit_log WHERE conjunto_id = %s "
        "AND accion = 'CERRAR_PAGO_DUPLICADO_PARQUEADERO'",
        (c.id,),
    )
    assert auditado["antes"] == {
        "estado": "ABIERTO",
        "resolucion": None,
        "motivo": None,
        "fechaResolucion": None,
    }
    assert auditado["despues"]["estado"] == "CERRADO"
    assert auditado["despues"]["motivo"] == "Reembolso desde Wompi"
    assert (await cliente.get(ruta, headers=admin, params={"estado": "ABIERTO"})).json() == []
    # La base tampoco deja reabrirlo.
    try:
        escenario.consultar(
            "UPDATE pagos_parqueadero_duplicados SET estado = 'ABIERTO', resolucion = NULL, "
            "motivo = NULL, fecha_resolucion = NULL, cerrado_por_id = NULL, cerrado_en = NULL "
            "WHERE id = %s RETURNING id",
            (duplicado["id"],),
        )
    except psycopg.errors.RaiseException:
        return
    raise AssertionError("Se reabrió un pago duplicado cerrado")


async def test_un_solo_pago_abierto_y_pago_duplicado(
    cliente: httpx.AsyncClient,
    escenario: Escenario,
    wompi: PasarelaWompiEnMemoria,
    dependencias: Dependencias,
) -> None:
    """Hallazgos 2 y 3: un pago nuevo anula los pendientes; «usar otro método» anula en el
    servidor; una aprobación tardía reactiva el pago o, si el cobro ya se saldó, avisa."""
    c = await _conjunto(cliente, escenario)
    guarda = c.guarda.encabezados(c.id)
    url = f"/api/v1/webhooks/wompi/{c.id}"

    ocupacion = await _estacionar(cliente, escenario, c, "V-01", "DUP001")
    _atrasar(escenario, ocupacion["id"], 70)
    cobro = (await _salida(cliente, c, ocupacion["id"]))["cobro"]
    qr = (
        await cliente.post(f"/api/v1/parqueaderos/cobros/{cobro['id']}/enlace", headers=guarda)
    ).json()
    nequi = await cliente.post(
        f"/api/v1/parqueaderos/cobros/{cobro['id']}/nequi",
        headers=guarda,
        json={"celular": "3001234567"},
    )
    assert nequi.status_code == 201, nequi.text
    assert nequi.json()["wompiTransaccionId"]
    assert _estado_pago(escenario, qr["pago"]["id"]) == "ANULADO"

    anulado = await cliente.post(
        f"/api/v1/parqueaderos/pagos/{nequi.json()['id']}/anulacion", headers=guarda
    )
    assert anulado.status_code == 200, anulado.text
    assert anulado.json()["estado"] == "ANULADO"
    ajeno = await cliente.post(
        f"/api/v1/parqueaderos/pagos/{nequi.json()['id']}/anulacion",
        headers=c.vecino.encabezados(c.id),
    )
    assert ajeno.status_code == 404

    assert (await cliente.post("/api/v1/caja/turno", headers=guarda)).status_code == 201
    efectivo = await cliente.post(
        f"/api/v1/parqueaderos/cobros/{cobro['id']}/efectivo", headers=guarda
    )
    assert efectivo.json()["cerrada"] is True

    # El visitante igual aprueba la solicitud de Nequi: pagó dos veces.
    tardia = wompi.resolver(nequi.json()["wompiTransaccionId"], EstadoTransaccion.APPROVED)
    aplicado = await cliente.post(url, json=evento_wompi(tardia, SECRETOS["secretoEventos"]))
    assert aplicado.json()["resultado"] == "APLICADO"
    assert _estado_pago(escenario, nequi.json()["id"]) == "ANULADO"
    assert _auditorias(escenario, c, "PAGO_DUPLICADO_PARQUEADERO") == 1
    aviso = escenario.consultar(
        "SELECT array_agg(destinatario::text) FROM envios_correo "
        "WHERE conjunto_id = %s AND tipo = 'PAGO_DUPLICADO_PARQUEADERO'",
        (c.id,),
    )
    assert aviso == [c.admin.email]
    recaudo = escenario.consultar(
        "SELECT count(*) FROM pagos_parqueadero WHERE cobro_id = %s AND estado = 'APROBADO'",
        (cobro["id"],),
    )
    assert recaudo == 1

    # Consultar otra vez el pago no lo duplica en la bandeja ni repite el aviso.
    otra = await cliente.get(f"/api/v1/parqueaderos/pagos/{nequi.json()['id']}", headers=guarda)
    assert otra.status_code == 200, otra.text
    assert _auditorias(escenario, c, "PAGO_DUPLICADO_PARQUEADERO") == 1
    await _cerrar_duplicado(cliente, escenario, dependencias, c, nequi.json()["id"], cobro)

    # Otro cobro: el QR se anula con «usar otro método», pero Wompi lo aprueba después con el
    # cobro aún pendiente: el pago se reactiva y salda el cobro.
    otra = await _estacionar(cliente, escenario, c, "V-02", "DUP002")
    _atrasar(escenario, otra["id"], 70)
    segundo = (await _salida(cliente, c, otra["id"]))["cobro"]
    qr = (
        await cliente.post(f"/api/v1/parqueaderos/cobros/{segundo['id']}/enlace", headers=guarda)
    ).json()
    await cliente.post(f"/api/v1/parqueaderos/pagos/{qr['pago']['id']}/anulacion", headers=guarda)
    transaccion = wompi.pagar_en_checkout(
        qr["pago"]["referencia"], qr["pago"]["monto"] * 100, EstadoTransaccion.APPROVED
    )
    await cliente.post(url, json=evento_wompi(transaccion, SECRETOS["secretoEventos"]))
    assert _estado_pago(escenario, qr["pago"]["id"]) == "APROBADO"
    estado = await cliente.get(
        f"/api/v1/parqueaderos/ocupaciones/{otra['id']}/salida", headers=guarda
    )
    assert estado.json()["cobro"]["estado"] == "PAGADO"
    assert estado.json()["cerrada"] is True
    assert _auditorias(escenario, c, "PAGO_PARQUEADERO_REACTIVADO") == 1


async def test_nequi_sin_respuesta_y_conciliacion_wompi(
    cliente: httpx.AsyncClient,
    escenario: Escenario,
    wompi: PasarelaWompiEnMemoria,
    dependencias: Dependencias,
) -> None:
    """Hallazgos 3, 4 y 5: el pago se guarda antes de llamar a Wompi; la conciliación lo
    resuelve por referencia, no anula pagos con transacción y aísla los que fallan."""
    # Las comunales también reciben visitantes, para tener cuatro cobros a la vez.
    c = await _conjunto(cliente, escenario, {"parqueaderos.permite_prestamo": True})
    guarda = c.guarda.encabezados(c.id)

    ocupacion = await _estacionar(cliente, escenario, c, "V-01", "NEQ001")
    _atrasar(escenario, ocupacion["id"], 70)
    cobro = (await _salida(cliente, c, ocupacion["id"]))["cobro"]
    wompi.nequi_sin_respuesta = True
    sin_respuesta = await cliente.post(
        f"/api/v1/parqueaderos/cobros/{cobro['id']}/nequi",
        headers=guarda,
        json={"celular": "3001234567"},
    )
    assert (sin_respuesta.status_code, sin_respuesta.json()["codigo"]) == (
        503,
        "WOMPI_SIN_RESPUESTA",
    )
    wompi.nequi_sin_respuesta = False
    pendiente = escenario.consultar(
        "SELECT id::text FROM pagos_parqueadero WHERE cobro_id = %s AND estado = 'PENDIENTE' "
        "AND wompi_transaccion_id IS NULL",
        (cobro["id"],),
    )
    referencia, _, _, _ = wompi.cobros_nequi[0]
    transaccion = next(t for t in wompi.transacciones.values() if t.referencia == referencia)
    wompi.resolver(transaccion.id, EstadoTransaccion.APPROVED)

    # Un pago con transacción PENDING en Wompi no se anula aunque el enlace haya vencido.
    otra = await _estacionar(cliente, escenario, c, "V-02", "NEQ002")
    _atrasar(escenario, otra["id"], 70)
    segundo = (await _salida(cliente, c, otra["id"]))["cobro"]
    con_transaccion = (
        await cliente.post(
            f"/api/v1/parqueaderos/cobros/{segundo['id']}/nequi",
            headers=guarda,
            json={"celular": "3007654321"},
        )
    ).json()
    # Un enlace vencido que nunca tuvo transacción sí se anula.
    tercera = await _estacionar(cliente, escenario, c, "C-01", "NEQ003")
    _atrasar(escenario, tercera["id"], 70)
    tercero = (await _salida(cliente, c, tercera["id"]))["cobro"]
    abandonado = (
        await cliente.post(f"/api/v1/parqueaderos/cobros/{tercero['id']}/enlace", headers=guarda)
    ).json()["pago"]
    # Y uno cuya consulta falla (transacción que Wompi no conoce) no detiene a los demás.
    cuarta = await _estacionar(cliente, escenario, c, "C-02", "NEQ004")
    _atrasar(escenario, cuarta["id"], 70)
    cuarto = (await _salida(cliente, c, cuarta["id"]))["cobro"]
    roto = (
        await cliente.post(f"/api/v1/parqueaderos/cobros/{cuarto['id']}/enlace", headers=guarda)
    ).json()["pago"]
    escenario.consultar(
        "UPDATE pagos_parqueadero SET wompi_transaccion_id = 'tx-desconocida' WHERE id = %s "
        "RETURNING id",
        (roto["id"],),
    )
    for pago_id in (pendiente, con_transaccion["id"], abandonado["id"], roto["id"]):
        _envejecer_pago(escenario, pago_id, 60)

    revisados = await _conciliar_wompi(dependencias)
    assert revisados == 3
    assert _estado_pago(escenario, pendiente) == "APROBADO"
    estado = await cliente.get(
        f"/api/v1/parqueaderos/ocupaciones/{ocupacion['id']}/salida", headers=guarda
    )
    assert estado.json()["cerrada"] is True
    assert _estado_pago(escenario, con_transaccion["id"]) == "PENDIENTE"
    assert _estado_pago(escenario, abandonado["id"]) == "ANULADO"
    assert _estado_pago(escenario, roto["id"]) == "PENDIENTE"

    # Con Wompi deshabilitado no se puede consultar: el pago vencido se anula y se audita.
    escenario.consultar(
        "UPDATE configuracion_recaudo SET wompi_activo = false WHERE conjunto_id = %s "
        "RETURNING conjunto_id",
        (c.id,),
    )
    await _conciliar_wompi(dependencias)
    assert _estado_pago(escenario, con_transaccion["id"]) == "ANULADO"
    assert _auditorias(escenario, c, "PAGO_WOMPI_ANULADO_SIN_CONSULTA") == 2


async def test_webhook_con_referencia_desconocida_aprobada_queda_auditado(
    cliente: httpx.AsyncClient, escenario: Escenario, wompi: PasarelaWompiEnMemoria
) -> None:
    c = await _conjunto(cliente, escenario)
    transaccion = wompi.pagar_en_checkout(
        "referencia-que-nadie-conoce", 500000, EstadoTransaccion.APPROVED
    )
    respuesta = await cliente.post(
        f"/api/v1/webhooks/wompi/{c.id}",
        json=evento_wompi(transaccion, SECRETOS["secretoEventos"]),
    )
    assert respuesta.json()["resultado"] == "REFERENCIA_DESCONOCIDA"
    assert _auditorias(escenario, c, "PAGO_WOMPI_REFERENCIA_DESCONOCIDA") == 1


async def test_llave_repetida_rechazo_y_total_de_llave(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    """Hallazgo 6: la referencia de la llave no se repite; el ADMIN rechaza un pago por
    conciliar (con motivo) y el cobro se reabre; el recaudo trae el total por llave."""
    c = await _conjunto(cliente, escenario)
    guarda = c.guarda.encabezados(c.id)
    admin = c.admin.encabezados(c.id)
    primera = await _estacionar(cliente, escenario, c, "V-01", "LLA001")
    _atrasar(escenario, primera["id"], 70)
    cobro = (await _salida(cliente, c, primera["id"]))["cobro"]
    pagado = await cliente.post(
        f"/api/v1/parqueaderos/cobros/{cobro['id']}/llave",
        headers=guarda,
        json={"referenciaTransferencia": "M777"},
    )
    pago = pagado.json()["pagos"][0]

    segunda = await _estacionar(cliente, escenario, c, "V-02", "LLA002")
    _atrasar(escenario, segunda["id"], 70)
    otro = (await _salida(cliente, c, segunda["id"]))["cobro"]
    repetida = await cliente.post(
        f"/api/v1/parqueaderos/cobros/{otro['id']}/llave",
        headers=guarda,
        json={"referenciaTransferencia": " m777 "},
    )
    assert (repetida.status_code, repetida.json()["codigo"]) == (409, "REFERENCIA_REPETIDA")

    ruta = f"/api/v1/cartera/conciliacion-parqueadero/{pago['id']}/rechazo"
    assert (
        await cliente.post(ruta, headers=guarda, json={"motivo": "No llegó"})
    ).status_code == 403
    sin_motivo = await cliente.post(ruta, headers=admin, json={"motivo": " "})
    assert sin_motivo.status_code == 422
    rechazado = await cliente.post(
        ruta, headers=admin, json={"motivo": "No aparece en el extracto"}
    )
    assert rechazado.status_code == 200, rechazado.text
    assert rechazado.json()["estado"] == "RECHAZADO"
    reabierto = await cliente.get(
        f"/api/v1/parqueaderos/ocupaciones/{primera['id']}/salida", headers=guarda
    )
    assert reabierto.json()["cobro"]["estado"] == "PENDIENTE"
    assert _auditorias(escenario, c, "RECHAZAR_PAGO_PARQUEADERO") == 1
    otra_vez = await cliente.post(ruta, headers=admin, json={"motivo": "No aparece"})
    assert (otra_vez.status_code, otra_vez.json()["codigo"]) == (409, "PAGO_YA_CONCILIADO")

    # Rechazada, la referencia se puede volver a usar; el cobro reabierto se carga a la unidad.
    usada = await cliente.post(
        f"/api/v1/parqueaderos/cobros/{otro['id']}/llave",
        headers=guarda,
        json={"referenciaTransferencia": "M777"},
    )
    assert usada.status_code == 200, usada.text
    cargado = await cliente.post(
        f"/api/v1/parqueaderos/cobros/{cobro['id']}/cargo-unidad", headers=admin
    )
    assert cargado.status_code == 200, cargado.text

    escenario.consultar(
        "UPDATE pagos_parqueadero SET estado = 'APROBADO' WHERE id = %s RETURNING id",
        (usada.json()["pagos"][0]["id"],),
    )
    ahora = datetime.now(UTC)
    periodo = {"desde": (ahora - timedelta(days=1)).isoformat(), "hasta": ahora.isoformat()}
    recaudo = (
        await cliente.get("/api/v1/recaudo/parqueaderos", headers=admin, params=periodo)
    ).json()
    assert recaudo["totalLlave"] == 3000
    assert recaudo["totalLlavePorConciliar"] == 0
    assert recaudo["totalCargadoAUnidades"] == 3000


async def test_sorteo_no_se_repite_sin_anulacion(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    """Hallazgo 9: un doble clic no sortea dos veces y re-sortear exige anular con motivo. La
    lista comprometida no cambia sin anular el compromiso (y la anulación revela la semilla)."""
    c = await _conjunto(cliente, escenario)
    admin = c.admin.encabezados(c.id)
    await inscribir_vehiculo(cliente, admin, c.unidad, "REP101")
    await inscribir_vehiculo(cliente, admin, c.unidad_vecino, "REP102")
    cuerpo = {
        "celdaIds": [str(c.celdas["C-01"]), str(c.celdas["C-02"])],
        "vigenciaHasta": (datetime.now(UTC) + timedelta(days=365)).date().isoformat(),
    }
    compromisos = "/api/v1/parqueaderos/sorteos/compromisos"
    publicado = await cliente.post(compromisos, headers=admin, json=cuerpo)
    assert publicado.status_code == 201, publicado.text
    compromiso = publicado.json()
    # Cambiar la lista con un compromiso publicado: 409 hasta anularlo.
    otra_lista = {**cuerpo, "celdaIds": [str(c.celdas["C-01"])]}
    cambio = await cliente.post(compromisos, headers=admin, json=otra_lista)
    assert (cambio.status_code, cambio.json()["codigo"]) == (409, "COMPROMISO_VIGENTE")

    ejecucion = f"{compromisos}/{compromiso['id']}/ejecucion"
    primero, segundo = await asyncio.gather(
        cliente.post(ejecucion, headers=admin), cliente.post(ejecucion, headers=admin)
    )
    estados = sorted([primero.status_code, segundo.status_code])
    assert estados == [201, 409], (primero.text, segundo.text)
    rechazado = primero if primero.status_code == 409 else segundo
    assert rechazado.json()["codigo"] == "COMPROMISO_EJECUTADO"
    sorteo = (primero if primero.status_code == 201 else segundo).json()
    assert sorteo["hashCoincide"] is True

    # Sobre celdas con sorteo vigente no se publica otro compromiso.
    vigente = await cliente.post(compromisos, headers=admin, json=cuerpo)
    assert (vigente.status_code, vigente.json()["codigo"]) == (409, "SORTEO_VIGENTE")

    ruta = f"/api/v1/parqueaderos/sorteos/{sorteo['id']}/anulacion"
    assert (await cliente.post(ruta, headers=admin, json={"motivo": ""})).status_code == 422
    assert (
        await cliente.post(ruta, headers=c.residente.encabezados(c.id), json={"motivo": "Error"})
    ).status_code == 403
    anulado = await cliente.post(ruta, headers=admin, json={"motivo": "Faltó una vivienda"})
    assert anulado.status_code == 200, anulado.text
    assert anulado.json()["anuladoEn"] is not None
    assert anulado.json()["motivoAnulacion"] == "Faltó una vivienda"
    assert _auditorias(escenario, c, "ANULAR_SORTEO_PARQUEADEROS") == 1
    asignaciones = await cliente.get("/api/v1/parqueaderos/asignaciones", headers=admin)
    assert asignaciones.json()["asignaciones"] == []
    repetida = await cliente.post(ruta, headers=admin, json={"motivo": "Otra vez"})
    assert (repetida.status_code, repetida.json()["codigo"]) == (409, "SORTEO_ANULADO")

    final = await sortear_con_compromiso(cliente, admin, cuerpo)
    assert final.status_code == 201, final.text


async def test_compromiso_anulado_revela_la_semilla_y_no_se_modifica(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    c = await _conjunto(cliente, escenario)
    admin = c.admin.encabezados(c.id)
    compromisos = "/api/v1/parqueaderos/sorteos/compromisos"
    await inscribir_vehiculo(cliente, admin, c.unidad, "ANU101")
    otra_lista = {
        "celdaIds": [str(c.celdas["C-01"])],
        "vigenciaHasta": (datetime.now(UTC) + timedelta(days=365)).date().isoformat(),
    }
    # Nuevo compromiso; se anula antes de sortear: revela su semilla y no se ejecuta.
    nuevo = (await cliente.post(compromisos, headers=admin, json=otra_lista)).json()
    anulacion = f"{compromisos}/{nuevo['id']}/anulacion"
    del_residente = await cliente.post(
        anulacion, headers=c.residente.encabezados(c.id), json={"motivo": "Error"}
    )
    assert del_residente.status_code == 403
    anulado_c = await cliente.post(anulacion, headers=admin, json={"motivo": "Faltó la 102"})
    assert anulado_c.status_code == 200, anulado_c.text
    assert anulado_c.json()["estado"] == "ANULADO"
    assert anulado_c.json()["semilla"] is not None
    assert anulado_c.json()["hashCoincide"] is True
    otra_vez = await cliente.post(anulacion, headers=admin, json={"motivo": "Otra vez"})
    assert (otra_vez.status_code, otra_vez.json()["codigo"]) == (409, "COMPROMISO_ANULADO")
    sin_compromiso = await cliente.post(f"{compromisos}/{nuevo['id']}/ejecucion", headers=admin)
    assert (sin_compromiso.status_code, sin_compromiso.json()["codigo"]) == (
        409,
        "COMPROMISO_ANULADO",
    )
    auditado = escenario.consultar(
        "SELECT datos FROM audit_log WHERE conjunto_id = %s "
        "AND accion = 'ANULAR_COMPROMISO_SORTEO_PARQUEADEROS'",
        (c.id,),
    )
    assert auditado["antes"]["estado"] == "PUBLICADO"
    assert auditado["despues"]["estado"] == "ANULADO"

    # La base no deja cambiar lo comprometido ni reabrir un compromiso cerrado.
    for sql in (
        "UPDATE compromisos_sorteo_parqueaderos SET participantes = '[]' WHERE id = %s",
        "UPDATE compromisos_sorteo_parqueaderos SET estado = 'PUBLICADO' WHERE id = %s",
    ):
        try:
            escenario.consultar(sql + " RETURNING id", (nuevo["id"],))
        except psycopg.errors.RaiseException:
            continue
        raise AssertionError(sql)


async def test_pago_en_efectivo_y_cierre_de_turno_simultaneos(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    """Hallazgo 10: el efectivo no queda fuera del cuadre de un turno que se cierra a la vez."""
    c = await _conjunto(cliente, escenario)
    guarda = c.guarda.encabezados(c.id)
    ocupacion = await _estacionar(cliente, escenario, c, "V-01", "CAJ001")
    _atrasar(escenario, ocupacion["id"], 70)
    cobro = (await _salida(cliente, c, ocupacion["id"]))["cobro"]
    turno = (await cliente.post("/api/v1/caja/turno", headers=guarda)).json()
    pago, cierre = await asyncio.gather(
        cliente.post(f"/api/v1/parqueaderos/cobros/{cobro['id']}/efectivo", headers=guarda),
        cliente.post(
            "/api/v1/caja/turno/cierre",
            headers=guarda,
            json={"efectivoEntregado": 3000, "observaciones": "Cierre simultáneo"},
        ),
    )
    assert cierre.status_code == 200, cierre.text
    en_turno = escenario.consultar(
        "SELECT coalesce(sum(monto), 0)::int FROM pagos_parqueadero WHERE turno_caja_id = %s",
        (turno["id"],),
    )
    assert cierre.json()["efectivoEsperado"] == en_turno
    if pago.status_code != 200:
        assert pago.json()["codigo"] == "TURNO_CERRADO"


async def test_exoneracion_sin_placa_y_purga_de_correos(
    cliente: httpx.AsyncClient, escenario: Escenario, dependencias: Dependencias
) -> None:
    """Hallazgo 8: la auditoría de la exoneración no guarda la placa y los correos de
    parqueadero con placa se purgan con la retención de datos de visitantes."""
    c = await _conjunto(cliente, escenario)
    ocupacion = await _estacionar(cliente, escenario, c, "V-01", "LEY158")
    _atrasar(escenario, ocupacion["id"], 70)
    cobro = (await _salida(cliente, c, ocupacion["id"]))["cobro"]
    exonerado = await cliente.post(
        f"/api/v1/parqueaderos/cobros/{cobro['id']}/exoneracion",
        headers=c.admin.encabezados(c.id),
        json={"motivo": "Visita técnica"},
    )
    assert exonerado.status_code == 200, exonerado.text
    datos = escenario.consultar(
        "SELECT datos FROM audit_log WHERE accion = 'EXONERAR_COBRO_PARQUEADERO' "
        "AND conjunto_id = %s",
        (c.id,),
    )
    assert "placa" not in datos
    assert datos["cobro"] == cobro["consecutivo"]

    hace_dos_anios = datetime.now(UTC) - timedelta(days=800)
    for tipo in ("VISITANTE_PARQUEADO", "TIEMPO_EXCEDIDO", "SORTEO_PARQUEADEROS"):
        escenario.consultar(
            "INSERT INTO envios_correo (conjunto_id, tipo, destinatario, asunto, cuerpo, estado, "
            "creado_en) VALUES (%s, %s, 'residente@correo.invalid', 'Aviso', 'Vehículo LEY158', "
            "'ENVIADO', %s) RETURNING id",
            (c.id, tipo, hace_dos_anios),
        )

    async def tarea(uow: UnidadDeTrabajo) -> int:
        return await anonimizar_cobros(uow, datetime.now(UTC))

    await en_transaccion(dependencias, tarea)
    restantes = escenario.consultar(
        "SELECT array_agg(tipo ORDER BY tipo) FROM envios_correo WHERE conjunto_id = %s "
        "AND creado_en < now() - interval '1 year'",
        (c.id,),
    )
    assert restantes == ["SORTEO_PARQUEADEROS"]
