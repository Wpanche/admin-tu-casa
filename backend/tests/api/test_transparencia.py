"""Fase 7: egresos con aprobación del consejo, pagos urgentes, débitos del extracto y alertas
de control."""

import hashlib
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

import httpx
import psycopg
import pytest

from app.api.deps import Dependencias
from app.application.auditores import mes, periodo_anterior, periodo_objetivo, sortear
from app.domain.cartera import periodo_de
from app.domain.enums import EstadoTurnoAuditoria, Rol, TipoResidente
from app.domain.puertos import UnidadDeTrabajo
from app.domain.transparencia import Candidato, TurnoAuditoria, desempate, ordenar_candidatos
from app.infrastructure.repositories.auditoria_ph import RepositorioAuditoresPostgres
from app.main import ejecutar_tareas_periodicas, en_transaccion
from tests.conftest import Escenario, Persona

FACTURA = b"%PDF-1.4 factura del proveedor"
UMBRAL = 1_000_000
TOPE_URGENTE = 500_000


def _hoy() -> date:
    return datetime.now(ZoneInfo("America/Bogota")).date()


@dataclass
class Conjunto:
    id: UUID
    super_admin: Persona
    politica: UUID
    admin: Persona
    consejeros: tuple[Persona, Persona]
    auditor: Persona
    residente: Persona
    categoria: str
    proveedor: str

    def de(self, persona: Persona) -> dict[str, str]:
        return persona.encabezados(self.id)


async def _conjunto(cliente: httpx.AsyncClient, escenario: Escenario) -> Conjunto:
    super_admin = escenario.persona(super_admin=True, mfa=True)
    politica = escenario.politica(super_admin)
    escenario.acepta(super_admin, politica)
    conjunto = escenario.conjunto(super_admin)
    unidad = escenario.unidad(conjunto, "101", Decimal("100.0000"))

    def persona(rol: Rol, mfa: bool = True) -> Persona:
        p = escenario.con_consentimiento(escenario.persona(mfa=mfa), politica)
        if rol == Rol.CONSEJO:
            escenario.consejero(p, conjunto, super_admin)
        elif rol == Rol.RESIDENT:
            escenario.membresia(p, conjunto, rol, unidad, TipoResidente.PROPIETARIO)
        else:
            escenario.membresia(p, conjunto, rol)
        return p

    admin = persona(Rol.ADMIN)
    anio = str(_hoy().year)
    # Un umbral o tope de 0 violaría el CHECK de la tabla al aplicar la solicitud.
    for parametro in ("egresos.umbral_unanimidad", "egresos.tope_urgente"):
        cero = await cliente.post(
            "/api/v1/configuracion/cambios",
            headers=admin.encabezados(conjunto),
            json={"motivo": "Sin tope", "cambios": [{"parametro": parametro, "valor": 0}]},
        )
        assert cero.status_code == 422, cero.text
    respuesta = await cliente.post(
        "/api/v1/configuracion/cambios",
        headers=admin.encabezados(conjunto),
        json={
            "motivo": "Reglas de egresos",
            "cambios": [
                {"parametro": k, "valor": v}
                for k, v in {
                    "egresos.umbral_unanimidad": UMBRAL,
                    "egresos.tope_urgente": TOPE_URGENTE,
                    "egresos.dias_recordatorio": 2,
                    "egresos.categoria.nueva.mantenimiento": {
                        "nombre": "Mantenimiento",
                        "presupuestos": {anio: 24_000_000},
                    },
                }.items()
            ],
        },
    )
    assert respuesta.status_code == 201, respuesta.text
    escenario.en_operacion(conjunto)
    categorias = await cliente.get(
        "/api/v1/egresos/categorias", headers=admin.encabezados(conjunto)
    )
    assert categorias.status_code == 200, categorias.text
    assert categorias.json()[0]["presupuestos"] == {anio: 24_000_000}
    proveedor = await cliente.post(
        "/api/v1/proveedores",
        headers=admin.encabezados(conjunto),
        json={"nombre": "Jardines del Valle", "nit": "900555111-2"},
    )
    assert proveedor.status_code == 201, proveedor.text
    return Conjunto(
        id=conjunto,
        super_admin=super_admin,
        politica=politica,
        admin=admin,
        consejeros=(persona(Rol.CONSEJO), persona(Rol.CONSEJO)),
        auditor=persona(Rol.AUDITOR),
        residente=persona(Rol.RESIDENT, mfa=False),
        categoria=categorias.json()[0]["id"],
        proveedor=proveedor.json()["id"],
    )


async def _registrar(
    cliente: httpx.AsyncClient,
    c: Conjunto,
    valor: int,
    soporte: bytes = FACTURA,
    fecha: date | None = None,
) -> str:
    respuesta = await cliente.post(
        "/api/v1/egresos",
        headers=c.de(c.admin),
        data={
            "fecha": (fecha or _hoy()).isoformat(),
            "categoriaId": c.categoria,
            "proveedorId": c.proveedor,
            "descripcion": "Poda de zonas verdes",
            "valor": str(valor),
            "medioPago": "TRANSFERENCIA",
        },
        files={"soporte": ("factura.pdf", soporte, "application/pdf")},
    )
    assert respuesta.status_code == 201, respuesta.text
    assert respuesta.json()["estado"] == "BORRADOR"
    egreso_id: str = respuesta.json()["id"]
    return egreso_id


async def _votar(
    cliente: httpx.AsyncClient,
    c: Conjunto,
    consejero: Persona,
    egreso_id: str,
    decision: str,
    comentario: str | None = None,
) -> httpx.Response:
    return await cliente.post(
        f"/api/v1/egresos/{egreso_id}/votos",
        headers=c.de(consejero),
        json={"decision": decision, "comentario": comentario},
    )


async def test_egreso_aprobado_por_mayoria_y_pagado_con_debito(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    c = await _conjunto(cliente, escenario)
    egreso_id = await _registrar(cliente, c, 600_000)
    url = f"/api/v1/egresos/{egreso_id}"

    # Ni el residente ni un consejero pueden registrar o ver el borrador fuera de su rol.
    assert (await cliente.get("/api/v1/egresos", headers=c.de(c.residente))).status_code == 403
    temprano = await _votar(cliente, c, c.consejeros[0], egreso_id, "APROBAR")
    assert temprano.status_code == 409

    enviado = await cliente.post(f"{url}/envio", headers=c.de(c.admin))
    assert enviado.status_code == 200, enviado.text
    egreso = enviado.json()["egreso"]
    assert egreso["estado"] == "PENDIENTE_APROBACION"
    assert egreso["reglaAprobacion"] == "MAYORIA"
    assert egreso["valorAcumulado"] == 600_000

    # Un consejero que llega después del envío no vota este egreso.
    nuevo = escenario.con_consentimiento(escenario.persona(mfa=True), c.politica)
    escenario.consejero(nuevo, c.id, c.super_admin)
    assert (await _votar(cliente, c, nuevo, egreso_id, "APROBAR")).status_code == 403

    primero = await _votar(cliente, c, c.consejeros[0], egreso_id, "APROBAR")
    assert primero.status_code == 200, primero.text
    assert primero.json()["egreso"]["estado"] == "PENDIENTE_APROBACION"
    assert primero.json()["puedoVotar"] is False
    repetido = await _votar(cliente, c, c.consejeros[0], egreso_id, "APROBAR")
    assert repetido.status_code == 409
    vista = await cliente.get(url, headers=c.de(c.consejeros[1]))
    assert vista.json()["puedoVotar"] is True
    segundo = await _votar(cliente, c, c.consejeros[1], egreso_id, "APROBAR")
    assert segundo.json()["egreso"]["estado"] == "APROBADO"
    assert segundo.json()["escrutinio"] == {"aFavor": 2, "enContra": 0, "habilitados": 2}

    # El extracto trae el débito del pago (y un crédito que no le corresponde).
    extracto = (
        "Fecha;Descripción;Referencia;Débito;Crédito\n"
        f"{_hoy():%d/%m/%Y};PAGO PROVEEDOR JARDINES;;600.000,00;\n"
        f"{_hoy():%d/%m/%Y};CONSIGNACION;;;600.000,00\n"
    ).encode()
    importado = await cliente.post(
        "/api/v1/cartera/extractos",
        headers=c.de(c.admin),
        data={"formato": "BANCOLOMBIA", "banco": "Bancolombia"},
        files={"archivo": ("extracto.csv", extracto, "text/csv")},
    )
    assert importado.status_code == 201, importado.text
    assert importado.json()["importacion"]["nuevas"] == 2
    debitos = (await cliente.get("/api/v1/egresos/debitos", headers=c.de(c.admin))).json()
    assert [(d["valor"], d["naturaleza"]) for d in debitos] == [(600_000, "DEBITO")]
    credito = next(
        m["id"]
        for m in (await cliente.get("/api/v1/cartera/movimientos", headers=c.de(c.admin))).json()
        if m["naturaleza"] == "CREDITO"
    )

    async def pagar(movimiento: str) -> httpx.Response:
        return await cliente.post(
            f"{url}/pago",
            headers=c.de(c.admin),
            data={"fechaPago": _hoy().isoformat(), "movimientoId": movimiento},
            files={"comprobante": ("pago.pdf", b"%PDF-1.4 comprobante", "application/pdf")},
        )

    assert (await pagar(credito)).status_code == 409
    pagado = await pagar(debitos[0]["id"])
    assert pagado.status_code == 200, pagado.text
    assert pagado.json()["egreso"]["estado"] == "PAGADO"
    assert pagado.json()["egreso"]["movimientoBancarioId"] == debitos[0]["id"]
    assert (await cliente.get("/api/v1/egresos/debitos", headers=c.de(c.admin))).json() == []
    anulado = await cliente.post(
        f"{url}/anulacion", headers=c.de(c.admin), json={"motivo": "Error"}
    )
    assert anulado.status_code == 409

    # El auditor consulta en modo lectura, incluido el comprobante; no puede pagar.
    lectura = await cliente.get(f"{url}/comprobante", headers=c.de(c.auditor))
    assert lectura.status_code == 200, lectura.text
    assert (await cliente.post(f"{url}/envio", headers=c.de(c.auditor))).status_code == 403


async def test_unanimidad_por_acumulado_y_soporte_duplicado(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    c = await _conjunto(cliente, escenario)
    primero = await _registrar(cliente, c, 700_000)
    await cliente.post(f"/api/v1/egresos/{primero}/envio", headers=c.de(c.admin))

    # La segunda factura del mismo proveedor en 30 días suma 1.100.000: exige unanimidad.
    # Además repite el soporte del primero, lo que genera una alerta de control.
    segundo = await _registrar(cliente, c, 400_000)
    enviado = await cliente.post(f"/api/v1/egresos/{segundo}/envio", headers=c.de(c.admin))
    assert enviado.json()["egreso"]["reglaAprobacion"] == "UNANIMIDAD"
    assert enviado.json()["egreso"]["valorAcumulado"] == 1_100_000

    sin_motivo = await _votar(cliente, c, c.consejeros[0], segundo, "RECHAZAR")
    assert sin_motivo.status_code == 422
    rechazo = await _votar(cliente, c, c.consejeros[0], segundo, "RECHAZAR", "Factura repetida")
    assert rechazo.json()["egreso"]["estado"] == "RECHAZADO"

    alertas = await cliente.get("/api/v1/alertas", headers=c.de(c.auditor))
    assert alertas.status_code == 200, alertas.text
    assert [a["tipo"] for a in alertas.json()] == ["SOPORTE_DUPLICADO"]
    assert alertas.json()[0]["entidadId"] == segundo
    assert (await cliente.get("/api/v1/alertas", headers=c.de(c.residente))).status_code == 403
    avisos = escenario.consultar(
        "SELECT count(*) FROM envios_correo WHERE conjunto_id = %s AND asunto LIKE %s",
        (c.id, "Alerta de control%"),
    )
    assert int(avisos) >= 1

    anulado = await cliente.post(
        f"/api/v1/egresos/{segundo}/anulacion",
        headers=c.de(c.admin),
        json={"motivo": "Factura duplicada"},
    )
    assert anulado.json()["egreso"]["estado"] == "ANULADO"


async def test_una_fecha_antigua_no_saca_al_egreso_del_acumulado_por_proveedor(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    c = await _conjunto(cliente, escenario)
    antigua = _hoy() - timedelta(days=90)

    # Se envía primero uno de hoy y luego otro con fecha de hace 90 días: se suman.
    reciente = await _registrar(cliente, c, 700_000)
    await cliente.post(f"/api/v1/egresos/{reciente}/envio", headers=c.de(c.admin))
    atrasado = await _registrar(cliente, c, 400_000, b"%PDF-1.4 otra factura", antigua)
    enviado = await cliente.post(f"/api/v1/egresos/{atrasado}/envio", headers=c.de(c.admin))
    assert enviado.json()["egreso"]["reglaAprobacion"] == "UNANIMIDAD"
    assert enviado.json()["egreso"]["valorAcumulado"] == 1_100_000

    # En el orden contrario también: el de hoy ve el atrasado porque se envió hace poco.
    otro = await _conjunto(cliente, escenario)
    primero = await _registrar(cliente, otro, 400_000, b"%PDF-1.4 factura vieja", antigua)
    await cliente.post(f"/api/v1/egresos/{primero}/envio", headers=otro.de(otro.admin))
    segundo = await _registrar(cliente, otro, 700_000)
    enviado = await cliente.post(f"/api/v1/egresos/{segundo}/envio", headers=otro.de(otro.admin))
    assert enviado.json()["egreso"]["reglaAprobacion"] == "UNANIMIDAD"
    assert enviado.json()["egreso"]["valorAcumulado"] == 1_100_000


async def test_pago_urgente_no_ratificado_genera_alerta(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    c = await _conjunto(cliente, escenario)

    async def urgente(egreso_id: str) -> httpx.Response:
        return await cliente.post(
            f"/api/v1/egresos/{egreso_id}/pago-urgente",
            headers=c.de(c.admin),
            data={"motivo": "Fuga de agua en el tanque", "fechaPago": _hoy().isoformat()},
            files={"comprobante": ("pago.pdf", b"%PDF-1.4 comprobante", "application/pdf")},
        )

    grande = await _registrar(cliente, c, TOPE_URGENTE + 1, b"%PDF-1.4 otra factura")
    assert (await urgente(grande)).status_code == 409
    egreso_id = await _registrar(cliente, c, 300_000)
    pagado = await urgente(egreso_id)
    assert pagado.status_code == 200, pagado.text
    assert pagado.json()["egreso"]["estado"] == "PENDIENTE_RATIFICACION"
    assert pagado.json()["egreso"]["urgente"] is True
    # Con dos consejeros, un rechazo ya impide la mayoría: la votación queda decidida.
    final = await _votar(cliente, c, c.consejeros[0], egreso_id, "RECHAZAR", "No era urgente")
    assert final.json()["egreso"]["estado"] == "NO_RATIFICADO"
    tarde = await _votar(cliente, c, c.consejeros[1], egreso_id, "APROBAR")
    assert tarde.status_code == 409
    tipos = [
        a["tipo"] for a in (await cliente.get("/api/v1/alertas", headers=c.de(c.admin))).json()
    ]
    assert tipos == ["EGRESO_NO_RATIFICADO"]


async def test_recordatorio_y_consejero_que_sale(
    cliente: httpx.AsyncClient, escenario: Escenario, dependencias: Dependencias
) -> None:
    c = await _conjunto(cliente, escenario)
    egreso_id = await _registrar(cliente, c, 200_000)
    await cliente.post(f"/api/v1/egresos/{egreso_id}/envio", headers=c.de(c.admin))
    await _votar(cliente, c, c.consejeros[0], egreso_id, "APROBAR")

    escenario.consultar(
        "UPDATE egresos SET enviado_en = enviado_en - interval '3 days' WHERE id = %s RETURNING id",
        (egreso_id,),
    )
    resultado = await ejecutar_tareas_periodicas(dependencias)
    assert resultado["votacionesEgresos"] == 1
    otra = await ejecutar_tareas_periodicas(dependencias)
    assert otra["votacionesEgresos"] == 0

    # El consejero que no votó sale del consejo: la tarea decide con quien queda.
    escenario.consultar(
        "UPDATE membresias SET activo = false WHERE usuario_id = %s AND conjunto_id = %s "
        "RETURNING id",
        (c.consejeros[1].id, c.id),
    )
    await ejecutar_tareas_periodicas(dependencias)
    detalle = await cliente.get(f"/api/v1/egresos/{egreso_id}", headers=c.de(c.admin))
    assert detalle.json()["egreso"]["estado"] == "APROBADO"
    assert detalle.json()["escrutinio"]["habilitados"] == 1


# -- propietarios auditores, hallazgos y accesos sensibles ------------------------------------


@dataclass
class ConjuntoAuditoria:
    id: UUID
    admin: Persona
    consejero: Persona
    revisor: Persona
    propietarios: dict[str, Persona]
    unidades: dict[str, UUID]
    arrendatario: Persona

    def de(self, persona: Persona) -> dict[str, str]:
        return persona.encabezados(self.id)


async def _conjunto_auditoria(escenario: Escenario) -> ConjuntoAuditoria:
    super_admin = escenario.persona(super_admin=True, mfa=True)
    politica = escenario.politica(super_admin)
    escenario.acepta(super_admin, politica)
    conjunto = escenario.conjunto(super_admin)

    def persona(mfa: bool = True) -> Persona:
        return escenario.con_consentimiento(escenario.persona(mfa=mfa), politica)

    unidades = {
        n: escenario.unidad(conjunto, n, Decimal("25.0000")) for n in ("101", "102", "103", "104")
    }
    propietarios = {n: persona(mfa=False) for n in ("101", "102", "103")}
    for numero, p in propietarios.items():
        escenario.membresia(p, conjunto, Rol.RESIDENT, unidades[numero], TipoResidente.PROPIETARIO)
        # Sin documento no se puede descartar que sea proveedor: no se inscribe ni se sortea.
        escenario.consultar(
            "UPDATE usuarios SET documento_identidad = %s WHERE id = %s RETURNING id",
            (f"10{numero}{uuid4().int % 10**6:06d}", p.id),
        )
    arrendatario = persona(mfa=False)
    escenario.consultar(
        "INSERT INTO membresias (usuario_id, conjunto_id, unidad_id, rol, tipo_residente, "
        "reside_en_unidad, fecha_fin) VALUES (%s, %s, %s, 'RESIDENT', 'ARRENDATARIO', true, "
        "current_date + 365) RETURNING id",
        (arrendatario.id, conjunto, unidades["104"]),
    )
    admin, consejero, revisor = persona(), persona(), persona()
    escenario.membresia(admin, conjunto, Rol.ADMIN)
    escenario.consejero(consejero, conjunto, super_admin)
    escenario.consultar(
        "INSERT INTO membresias (usuario_id, conjunto_id, rol, acta_documento_id) "
        "VALUES (%s, %s, 'REVISOR_FISCAL', %s) RETURNING id",
        (revisor.id, conjunto, escenario.documento(conjunto, super_admin)),
    )
    escenario.en_operacion(conjunto)
    return ConjuntoAuditoria(
        conjunto, admin, consejero, revisor, propietarios, unidades, arrendatario
    )


async def test_sorteo_aceptacion_hallazgos_y_accesos_sensibles(  # noqa: PLR0915
    cliente: httpx.AsyncClient,
    escenario: Escenario,
    dependencias: Dependencias,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    c = await _conjunto_auditoria(escenario)
    hoy = _hoy()

    # El propietario de la 103 es proveedor del conjunto: queda fuera del sorteo.
    documento = "79123456"
    escenario.consultar(
        "UPDATE usuarios SET documento_identidad = %s WHERE id = %s RETURNING id",
        (documento, c.propietarios["103"].id),
    )
    proveedor = await cliente.post(
        "/api/v1/proveedores",
        headers=c.de(c.admin),
        json={"nombre": "Pinturas del propietario", "nit": f"{documento}-1"},
    )
    categoria = escenario.consultar(
        "INSERT INTO categorias_egreso (conjunto_id, nombre) VALUES (%s, 'Pintura') RETURNING id",
        (c.id,),
    )
    egreso = await cliente.post(
        "/api/v1/egresos",
        headers=c.de(c.admin),
        data={
            "fecha": hoy.isoformat(),
            "categoriaId": str(categoria),
            "proveedorId": proveedor.json()["id"],
            "descripcion": "Pintura de fachada",
            "valor": "900000",
            "medioPago": "TRANSFERENCIA",
        },
        files={"soporte": ("factura.pdf", FACTURA, "application/pdf")},
    )
    assert egreso.status_code == 201, egreso.text

    for numero, propietario in c.propietarios.items():
        inscrito = await cliente.post(
            "/api/v1/auditoria/inscripciones",
            headers=c.de(propietario),
            json={"unidadId": str(c.unidades[numero])},
        )
        assert inscrito.status_code == 201, inscrito.text
    arrendatario = await cliente.post(
        "/api/v1/auditoria/inscripciones",
        headers=c.de(c.arrendatario),
        json={"unidadId": str(c.unidades["104"])},
    )
    assert arrendatario.status_code == 403

    await ejecutar_tareas_periodicas(dependencias)
    periodo = periodo_objetivo(hoy)
    # Primero se publica el compromiso: el hash, sin semilla ni turnos todavía.
    [publicado] = await _compromisos(cliente, c, periodo)
    assert (publicado["estado"], publicado["semilla"]) == ("PUBLICADO", None)
    assert publicado["listaCanonica"].startswith(f"periodo:{periodo}\n")
    assert {x["usuarioId"] for x in publicado["candidatos"]} == {
        str(c.propietarios["101"].id),
        str(c.propietarios["102"].id),
    }
    sin_turnos = await cliente.get(
        "/api/v1/auditoria/turnos", headers=c.de(c.revisor), params={"periodo": periodo}
    )
    assert sin_turnos.json() == []
    # Antes de la hora de ejecución la tarea no sortea.
    await ejecutar_tareas_periodicas(dependencias)
    assert (await _compromisos(cliente, c, periodo))[0]["estado"] == "PUBLICADO"
    madurar_compromisos(escenario)
    await ejecutar_tareas_periodicas(dependencias)
    lista = await cliente.get(
        "/api/v1/auditoria/turnos", headers=c.de(c.revisor), params={"periodo": periodo}
    )
    assert lista.status_code == 200, lista.text
    [turno] = lista.json()
    assert turno["estado"] == "ASIGNADO"
    # El sorteo es reproducible: el orden sale de la semilla publicada.
    candidatos = turno["candidatos"]
    assert {x["usuarioId"] for x in candidatos} == {
        str(c.propietarios["101"].id),
        str(c.propietarios["102"].id),
    }
    for candidato in candidatos:
        assert candidato["desempate"] == desempate(turno["semilla"], UUID(candidato["usuarioId"]))
    assert [x["desempate"] for x in candidatos] == sorted(x["desempate"] for x in candidatos)
    assert turno["auditorId"] == candidatos[0]["usuarioId"]
    # La semilla revelada es la comprometida: el hash coincide y el orden se reproduce.
    [ejecutado] = await _compromisos(cliente, c, periodo)
    assert (ejecutado["estado"], ejecutado["semilla"]) == ("EJECUTADO", turno["semilla"])
    assert turno["compromisoId"] == ejecutado["id"]
    huella = hashlib.sha256(f"{turno['semilla']}\n{ejecutado['listaCanonica']}".encode())
    assert huella.hexdigest() == publicado["hash"] == ejecutado["hash"]
    assert (ejecutado["hashCoincide"], ejecutado["reproducido"]) == (True, True)

    sorteado = next(p for p in c.propietarios.values() if str(p.id) == turno["auditorId"])
    reemplazo = next(
        p for n, p in c.propietarios.items() if n != "103" and str(p.id) != turno["auditorId"]
    )
    ajeno = await cliente.post(
        f"/api/v1/auditoria/turnos/{turno['id']}/rechazo", headers=c.de(reemplazo)
    )
    assert ajeno.status_code == 403
    declinado = await cliente.post(
        f"/api/v1/auditoria/turnos/{turno['id']}/rechazo", headers=c.de(sorteado)
    )
    assert declinado.json()["estado"] == "DECLINADO"
    # El reemplazo sale de un compromiso nuevo, sin quien declinó.
    reemplazo_publicado = [
        x for x in await _compromisos(cliente, c, periodo) if x["estado"] == "PUBLICADO"
    ]
    assert [[y["usuarioId"] for y in x["candidatos"]] for x in reemplazo_publicado] == [
        [str(reemplazo.id)]
    ]
    madurar_compromisos(escenario)
    await ejecutar_tareas_periodicas(dependencias)
    nuevo = (await cliente.get("/api/v1/auditoria/turnos", headers=c.de(reemplazo))).json()
    assert [t["estado"] for t in nuevo] == ["ASIGNADO"]
    url_turno = f"/api/v1/auditoria/turnos/{nuevo[0]['id']}"
    sin_compromiso = await cliente.post(
        f"{url_turno}/aceptacion",
        headers=c.de(reemplazo),
        json={"aceptaConfidencialidad": False},
    )
    assert sin_compromiso.status_code == 422
    aceptado = await cliente.post(
        f"{url_turno}/aceptacion", headers=c.de(reemplazo), json={"aceptaConfidencialidad": True}
    )
    assert aceptado.json()["estado"] == "ACEPTADO"
    # Si el sorteo fue para el mes siguiente, el rol empieza el día 1: se adelanta en la prueba.
    escenario.consultar(
        "UPDATE membresias SET fecha_inicio = least(fecha_inicio, current_date) "
        "WHERE usuario_id = %s AND conjunto_id = %s AND rol = 'AUDITOR' RETURNING id",
        (reemplazo.id, c.id),
    )
    auditor = c.de(reemplazo)
    assert (await cliente.get("/api/v1/egresos", headers=auditor)).status_code == 200

    # La tarea periódica leyó el turno como ASIGNADO justo antes de que se aceptara: no lo
    # declina ni sortea otro auditor para el mismo cupo.
    async def vencidos_desactualizados(
        repositorio: RepositorioAuditoresPostgres, ahora: datetime
    ) -> list[TurnoAuditoria]:
        actual = await repositorio.turno(c.id, UUID(nuevo[0]["id"]))
        assert actual is not None
        return [replace(actual, estado=EstadoTurnoAuditoria.ASIGNADO)]

    monkeypatch.setattr(
        RepositorioAuditoresPostgres, "asignados_vencidos", vencidos_desactualizados
    )
    await ejecutar_tareas_periodicas(dependencias)
    monkeypatch.undo()
    turnos = escenario.consultar(
        "SELECT array_agg(estado ORDER BY sorteado_en) FROM turnos_auditoria "
        "WHERE conjunto_id = %s AND periodo = %s",
        (c.id, periodo),
    )
    assert turnos == ["DECLINADO", "ACEPTADO"]

    # Accesos a datos sensibles: el auditor y el consejo quedan registrados; la administración
    # y la consulta de la propia unidad no.
    unidad_auditor = next(n for n, p in c.propietarios.items() if p == reemplazo)
    otra = c.unidades["104"]
    for persona in (reemplazo, c.consejero, c.admin):
        consulta = await cliente.get(
            f"/api/v1/cartera/unidades/{otra}/estado-cuenta", headers=c.de(persona)
        )
        assert consulta.status_code == 200, consulta.text
    propia = await cliente.get(
        f"/api/v1/cartera/unidades/{c.unidades[unidad_auditor]}/estado-cuenta", headers=auditor
    )
    assert propia.status_code == 200
    registro = await cliente.get(
        "/api/v1/auditoria/accesos",
        headers=c.de(c.revisor),
        params={"desde": hoy.isoformat(), "hasta": hoy.isoformat()},
    )
    assert registro.status_code == 200, registro.text
    assert sorted((a["rol"], a["entidadId"]) for a in registro.json()) == [
        ("AUDITOR", str(otra)),
        ("CONSEJO", str(otra)),
    ]
    otro_propietario = c.de(c.propietarios["103"])
    assert (
        await cliente.get(
            "/api/v1/auditoria/accesos",
            headers=otro_propietario,
            params={"desde": hoy.isoformat(), "hasta": hoy.isoformat()},
        )
    ).status_code == 403

    # Hallazgo con evidencia: la administración responde; el auditor publica y cierra.
    invalido = await cliente.post(
        "/api/v1/auditoria/hallazgos",
        headers=auditor,
        json={
            "titulo": "Factura",
            "descripcion": "Revisar",
            "severidad": "ALERTA",
            "evidencias": [{"tipo": "EGRESO", "id": str(otra)}],
        },
    )
    assert invalido.status_code == 422
    creado = await cliente.post(
        "/api/v1/auditoria/hallazgos",
        headers=auditor,
        json={
            "titulo": "Proveedor vinculado a un propietario",
            "descripcion": "El egreso se pagaría a un propietario del conjunto.",
            "severidad": "CRITICO",
            "evidencias": [{"tipo": "EGRESO", "id": egreso.json()["id"]}],
        },
    )
    assert creado.status_code == 201, creado.text
    hallazgo_id = creado.json()["id"]
    url_hallazgo = f"/api/v1/auditoria/hallazgos/{hallazgo_id}"
    assert (await cliente.get("/api/v1/auditoria/hallazgos", headers=otro_propietario)).json() == []
    assert (
        await cliente.get("/api/v1/auditoria/hallazgos", headers=c.de(c.arrendatario))
    ).status_code == 403
    assert (await cliente.get(url_hallazgo, headers=otro_propietario)).status_code == 404
    assert (await cliente.post(f"{url_hallazgo}/cierre", headers=c.de(c.admin))).status_code == 403

    respuesta = await cliente.post(
        f"{url_hallazgo}/respuestas",
        headers=c.de(c.admin),
        data={"mensaje": "El contrato se suspendió hasta revisar el caso."},
        files={"adjunto": ("soporte.pdf", b"%PDF-1.4 soporte", "application/pdf")},
    )
    assert respuesta.status_code == 200, respuesta.text
    assert respuesta.json()["hallazgo"]["estado"] == "RESPONDIDO"
    assert respuesta.json()["vencido"] is False
    respuesta_id = respuesta.json()["respuestas"][0]["id"]
    descarga = await cliente.get(
        f"{url_hallazgo}/respuestas/{respuesta_id}/adjunto", headers=auditor
    )
    assert descarga.status_code == 200, descarga.text

    # Cada respuesta queda con el rol de quien responde, no con el del autor del hallazgo.
    replica = await cliente.post(
        f"{url_hallazgo}/respuestas",
        headers=c.de(c.revisor),
        data={"mensaje": "La revisoría fiscal pide el contrato firmado."},
    )
    assert replica.status_code == 200, replica.text
    assert [r["rolAutor"] for r in replica.json()["respuestas"]] == ["ADMIN", "REVISOR_FISCAL"]

    publicado = await cliente.post(f"{url_hallazgo}/publicacion", headers=auditor)
    assert publicado.json()["hallazgo"]["publicado"] is True
    vistos = (await cliente.get("/api/v1/auditoria/hallazgos", headers=otro_propietario)).json()
    assert [h["id"] for h in vistos] == [hallazgo_id]
    assert (await cliente.get(url_hallazgo, headers=c.de(c.arrendatario))).status_code == 404
    cerrado = await cliente.post(f"{url_hallazgo}/cierre", headers=auditor)
    assert cerrado.json()["hallazgo"]["estado"] == "CERRADO"

    # Al cerrar el turno pierde el rol, pero conserva acceso a sus hallazgos.
    informe = await cliente.post(
        f"{url_turno}/cierre", headers=auditor, json={"informe": "Revisé egresos y cartera."}
    )
    assert informe.status_code == 200, informe.text
    assert informe.json()["estado"] == "CERRADO"
    assert (await cliente.get("/api/v1/egresos", headers=auditor)).status_code == 403
    propios = (await cliente.get("/api/v1/auditoria/hallazgos", headers=auditor)).json()
    assert [h["id"] for h in propios] == [hallazgo_id]


async def test_debito_sin_egreso_genera_alerta_una_vez(
    cliente: httpx.AsyncClient, escenario: Escenario, dependencias: Dependencias
) -> None:
    c = await _conjunto(cliente, escenario)
    viejo = _hoy() - timedelta(days=10)
    extracto = (
        "Fecha;Descripción;Referencia;Débito;Crédito\n"
        f"{viejo:%d/%m/%Y};RETIRO CAJERO;;250.000,00;\n"
        f"{_hoy():%d/%m/%Y};PAGO RECIENTE;;90.000,00;\n"
    ).encode()
    importado = await cliente.post(
        "/api/v1/cartera/extractos",
        headers=c.de(c.admin),
        data={"formato": "BANCOLOMBIA", "banco": "Bancolombia"},
        files={"archivo": ("extracto.csv", extracto, "text/csv")},
    )
    assert importado.status_code == 201, importado.text
    primera = await ejecutar_tareas_periodicas(dependencias)
    assert primera["alertasControl"] >= 1
    alertas = (await cliente.get("/api/v1/alertas", headers=c.de(c.consejeros[0]))).json()
    # Solo el débito que lleva más días que el plazo (5 por defecto) sin egreso.
    assert [(a["tipo"], a["valor"]) for a in alertas] == [("DEBITO_SIN_EGRESO", 250_000)]
    assert "RETIRO CAJERO" in alertas[0]["descripcion"]
    await ejecutar_tareas_periodicas(dependencias)
    otra_vez = (await cliente.get("/api/v1/alertas", headers=c.de(c.consejeros[0]))).json()
    assert len(otra_vez) == 1


# -- auditor de solo lectura y pagos de egresos sin aprobación -------------------------------


async def _escrituras_financieras(
    cliente: httpx.AsyncClient, c: Conjunto, egreso_id: str, unidad: UUID
) -> dict[str, httpx.Response]:
    """Intenta, como auditor, cada escritura financiera."""
    de = c.de(c.auditor)
    hoy = _hoy().isoformat()
    pdf = {"comprobante": ("pago.pdf", b"%PDF-1.4 comprobante", "application/pdf")}
    otro = uuid4()
    url = f"/api/v1/egresos/{egreso_id}"
    return {
        "facturación": await cliente.post(
            "/api/v1/cartera/facturacion", headers=de, json={"periodo": hoy[:7]}
        ),
        "pago en efectivo": await cliente.post(
            "/api/v1/cartera/pagos/efectivo",
            headers=de,
            json={"unidadId": str(unidad), "monto": 1000, "fechaPago": hoy},
        ),
        "aprobación de pago": await cliente.post(
            f"/api/v1/cartera/pagos/{otro}/aprobacion", headers=de, json={}
        ),
        "rechazo de pago": await cliente.post(
            f"/api/v1/cartera/pagos/{otro}/rechazo", headers=de, json={"observacion": "No"}
        ),
        "movimiento del fondo": await cliente.post(
            "/api/v1/cartera/fondo/movimientos",
            headers=de,
            data={"tipo": "APORTE", "valor": "1000", "fecha": hoy, "descripcion": "Aporte"},
        ),
        "aprobación de certificado": await cliente.post(
            f"/api/v1/cartera/certificados/{otro}/aprobacion", headers=de
        ),
        "anulación de certificado": await cliente.post(
            f"/api/v1/cartera/certificados/{otro}/anulacion", headers=de, json={"motivo": "No"}
        ),
        "extracto": await cliente.post(
            "/api/v1/cartera/extractos",
            headers=de,
            data={"formato": "BANCOLOMBIA", "banco": "Bancolombia"},
            files={"archivo": ("extracto.csv", b"Fecha;Descripcion\n", "text/csv")},
        ),
        "registro de egreso": await cliente.post(
            "/api/v1/egresos",
            headers=de,
            data={
                "fecha": hoy,
                "categoriaId": c.categoria,
                "proveedorId": c.proveedor,
                "descripcion": "Compra",
                "valor": "1000",
                "medioPago": "TRANSFERENCIA",
            },
            files={"soporte": ("factura.pdf", b"%PDF-1.4 otra", "application/pdf")},
        ),
        "envío de egreso": await cliente.post(f"{url}/envio", headers=de),
        "voto de egreso": await _votar(cliente, c, c.auditor, egreso_id, "APROBAR"),
        "pago de egreso": await cliente.post(
            f"{url}/pago", headers=de, data={"fechaPago": hoy}, files=pdf
        ),
        "pago urgente": await cliente.post(
            f"{url}/pago-urgente",
            headers=de,
            data={"motivo": "Urgencia", "fechaPago": hoy},
            files=pdf,
        ),
        "anulación de egreso": await cliente.post(
            f"{url}/anulacion", headers=de, json={"motivo": "Error"}
        ),
        "proveedor": await cliente.post(
            "/api/v1/proveedores", headers=de, json={"nombre": "Otro", "nit": "900111222-3"}
        ),
        "exportación contable": await cliente.post(
            "/api/v1/contabilidad/exportaciones", headers=de, json={"periodo": hoy[:7]}
        ),
        "configuración": await cliente.post(
            "/api/v1/configuracion/cambios",
            headers=de,
            json={
                "motivo": "Cambio",
                "cambios": [{"parametro": "egresos.tope_urgente", "valor": 900_000}],
            },
        ),
    }


async def test_auditor_consulta_todo_lo_financiero_pero_no_modifica_nada(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    c = await _conjunto(cliente, escenario)
    egreso_id = await _registrar(cliente, c, 300_000)
    unidad = UUID(
        str(escenario.consultar("SELECT id FROM unidades WHERE conjunto_id = %s", (c.id,)))
    )
    egresos_antes = escenario.consultar(
        "SELECT count(*) FROM egresos WHERE conjunto_id = %s", (c.id,)
    )

    escrituras = await _escrituras_financieras(cliente, c, egreso_id, unidad)
    assert {k: r.status_code for k, r in escrituras.items()} == dict.fromkeys(escrituras, 403)
    assert (
        escenario.consultar("SELECT count(*) FROM egresos WHERE conjunto_id = %s", (c.id,))
        == egresos_antes
    )
    estado = escenario.consultar("SELECT estado FROM egresos WHERE id = %s", (egreso_id,))
    assert estado == "BORRADOR"
    for tabla in ("cuentas_cobro", "pagos_cuota", "movimientos_fondo", "exportaciones_contables"):
        filas = escenario.consultar(
            f"SELECT count(*) FROM {tabla} WHERE conjunto_id = %s",  # noqa: S608
            (c.id,),
        )
        assert filas == 0, tabla

    lecturas = [
        "/api/v1/cartera/cuentas",
        "/api/v1/cartera/pagos",
        "/api/v1/cartera/indicadores",
        "/api/v1/cartera/fondo",
        "/api/v1/cartera/certificados",
        "/api/v1/cartera/documentos",
        f"/api/v1/cartera/unidades/{unidad}/estado-cuenta",
        "/api/v1/egresos",
        "/api/v1/egresos/categorias",
        "/api/v1/egresos/debitos",
        f"/api/v1/egresos/{egreso_id}",
        f"/api/v1/egresos/{egreso_id}/soporte",
        "/api/v1/alertas",
        "/api/v1/contabilidad/catalogo",
        "/api/v1/contabilidad/exportaciones",
        "/api/v1/contabilidad/facturas",
        "/api/v1/configuracion",
        "/api/v1/configuracion/solicitudes",
        "/api/v1/cartera/extractos",
        "/api/v1/cartera/movimientos",
    ]
    estados = {r: (await cliente.get(r, headers=c.de(c.auditor))).status_code for r in lecturas}
    assert estados == dict.fromkeys(lecturas, 200)

    # Las consultas de datos de unidades quedaron registradas a nombre del auditor.
    registro = await cliente.get(
        "/api/v1/auditoria/accesos",
        headers=c.de(c.admin),
        params={"desde": _hoy().isoformat(), "hasta": _hoy().isoformat()},
    )
    assert registro.status_code == 200, registro.text
    assert sorted((a["rol"], a["recurso"], a["entidadId"]) for a in registro.json()) == [
        ("AUDITOR", "CUENTAS_COBRO", str(c.id)),
        ("AUDITOR", "ESTADO_CUENTA", str(unidad)),
        ("AUDITOR", "PAGOS_CUOTA", str(c.id)),
    ]


async def test_egreso_sin_aprobacion_no_se_paga_y_el_urgente_exige_motivo(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    c = await _conjunto(cliente, escenario)
    comprobante = {"comprobante": ("pago.pdf", b"%PDF-1.4 comprobante", "application/pdf")}

    async def pagar(egreso_id: str) -> httpx.Response:
        return await cliente.post(
            f"/api/v1/egresos/{egreso_id}/pago",
            headers=c.de(c.admin),
            data={"fechaPago": _hoy().isoformat()},
            files=comprobante,
        )

    def estado(egreso_id: str) -> tuple[str, object]:
        fila = escenario.consultar(
            "SELECT ARRAY[estado, comprobante_archivo_id::text] FROM egresos WHERE id = %s",
            (egreso_id,),
        )
        return fila[0], fila[1]

    # En borrador, en votación o rechazado: no se paga.
    borrador = await _registrar(cliente, c, 200_000)
    en_votacion = await _registrar(cliente, c, 250_000, b"%PDF-1.4 factura en votacion")
    await cliente.post(f"/api/v1/egresos/{en_votacion}/envio", headers=c.de(c.admin))
    await _votar(cliente, c, c.consejeros[0], en_votacion, "APROBAR")
    rechazado = await _registrar(cliente, c, 150_000, b"%PDF-1.4 factura rechazada")
    await cliente.post(f"/api/v1/egresos/{rechazado}/envio", headers=c.de(c.admin))
    for consejero in c.consejeros:
        await _votar(cliente, c, consejero, rechazado, "RECHAZAR", "Sin cotizaciones")
    esperados = {
        borrador: "BORRADOR",
        en_votacion: "PENDIENTE_APROBACION",
        rechazado: "RECHAZADO",
    }
    for egreso_id, esperado in esperados.items():
        assert estado(egreso_id)[0] == esperado
        respuesta = await pagar(egreso_id)
        assert respuesta.status_code == 409, esperado
        assert respuesta.json()["codigo"] == "NO_APROBADO"
        assert estado(egreso_id) == (esperado, None)

    # Urgente: sin motivo (ausente o en blanco) no se paga.
    url = f"/api/v1/egresos/{borrador}/pago-urgente"
    sin_motivo = await cliente.post(
        url, headers=c.de(c.admin), data={"fechaPago": _hoy().isoformat()}, files=comprobante
    )
    assert sin_motivo.status_code == 422
    en_blanco = await cliente.post(
        url,
        headers=c.de(c.admin),
        data={"motivo": "   ", "fechaPago": _hoy().isoformat()},
        files=comprobante,
    )
    assert en_blanco.status_code == 422
    assert en_blanco.json()["codigo"] == "DATO_REQUERIDO"
    assert estado(borrador) == ("BORRADOR", None)
    # Ni uno que ya está en votación, aunque traiga motivo y quepa en el tope.
    en_votacion_urgente = await cliente.post(
        f"/api/v1/egresos/{en_votacion}/pago-urgente",
        headers=c.de(c.admin),
        data={"motivo": "Fuga de agua", "fechaPago": _hoy().isoformat()},
        files=comprobante,
    )
    assert en_votacion_urgente.status_code == 409
    assert estado(en_votacion) == ("PENDIENTE_APROBACION", None)


# -- rol AUDITOR: solo por sorteo, vigente durante el turno y rotación ------------------------


async def _compromisos(
    cliente: httpx.AsyncClient, c: ConjuntoAuditoria, periodo: str
) -> list[dict[str, Any]]:
    respuesta = await cliente.get(
        "/api/v1/auditoria/compromisos", headers=c.de(c.revisor), params={"periodo": periodo}
    )
    assert respuesta.status_code == 200, respuesta.text
    datos: list[dict[str, Any]] = respuesta.json()
    return datos


def madurar_compromisos(escenario: Escenario) -> None:
    """Adelanta la hora de ejecución de los compromisos publicados: el sorteo de auditores se
    ejecuta en una corrida posterior a la que publica el compromiso."""
    escenario.consultar(
        "WITH c AS (UPDATE compromisos_sorteo_auditoria "
        "SET ejecutable_desde = publicado_en + interval '1 millisecond' "
        "WHERE estado = 'PUBLICADO' RETURNING id) SELECT count(*) FROM c",
        (),
    )


async def sortear_con_compromiso(dependencias: Dependencias, escenario: Escenario) -> None:
    """Corre la tarea periódica: publica el compromiso y, ya maduro, lo ejecuta."""
    await ejecutar_tareas_periodicas(dependencias)
    madurar_compromisos(escenario)
    await ejecutar_tareas_periodicas(dependencias)


async def _inscribir(cliente: httpx.AsyncClient, c: ConjuntoAuditoria, *numeros: str) -> None:
    for numero in numeros:
        inscrito = await cliente.post(
            "/api/v1/auditoria/inscripciones",
            headers=c.de(c.propietarios[numero]),
            json={"unidadId": str(c.unidades[numero])},
        )
        assert inscrito.status_code == 201, inscrito.text


async def test_rol_auditor_solo_por_sorteo_y_vence_al_terminar_el_turno(
    cliente: httpx.AsyncClient, escenario: Escenario, dependencias: Dependencias
) -> None:
    c = await _conjunto_auditoria(escenario)
    hoy = _hoy()
    # La administración y el consejo no se inscriben; solo los propietarios.
    for persona in (c.admin, c.consejero):
        assert (
            await cliente.post(
                "/api/v1/auditoria/inscripciones",
                headers=c.de(persona),
                json={"unidadId": str(c.unidades["101"])},
            )
        ).status_code in (403, 409)
    await _inscribir(cliente, c, "101")
    auditor = c.propietarios["101"]
    await sortear_con_compromiso(dependencias, escenario)
    [turno] = (await cliente.get("/api/v1/auditoria/turnos", headers=c.de(auditor))).json()
    assert turno["auditorId"] == str(auditor.id)
    # Sorteado pero sin aceptar todavía no tiene el rol.
    assert (await cliente.get("/api/v1/egresos", headers=c.de(auditor))).status_code == 403
    aceptado = await cliente.post(
        f"/api/v1/auditoria/turnos/{turno['id']}/aceptacion",
        headers=c.de(auditor),
        json={"aceptaConfidencialidad": True},
    )
    assert aceptado.status_code == 200, aceptado.text
    membresia = escenario.consultar(
        "SELECT id FROM membresias WHERE usuario_id = %s AND conjunto_id = %s AND rol = 'AUDITOR'",
        (auditor.id, c.id),
    )
    # Si el sorteo fue para el mes siguiente, el rol empieza el día 1: se adelanta en la prueba.
    escenario.consultar(
        "UPDATE membresias SET fecha_inicio = least(fecha_inicio, current_date) WHERE id = %s "
        "RETURNING id",
        (membresia,),
    )
    fin = escenario.consultar("SELECT fecha_fin FROM membresias WHERE id = %s", (membresia,))
    assert fin == date.fromisoformat(turno["finCierre"])

    # Durante el turno el rol sigue vigente, también tras la tarea diaria; y nadie lo retira a mano.
    await ejecutar_tareas_periodicas(dependencias)
    assert (await cliente.get("/api/v1/egresos", headers=c.de(auditor))).status_code == 200
    desactivar = await cliente.post(
        f"/api/v1/usuarios/{membresia}/desactivar", headers=c.de(c.admin)
    )
    assert desactivar.status_code == 403
    assert desactivar.json()["codigo"] == "ROL_NO_GESTIONABLE"
    super_admin = escenario.persona(super_admin=True, mfa=True)
    escenario.acepta(
        super_admin,
        escenario.consultar(
            "SELECT politica_id FROM aceptaciones_politica WHERE usuario_id = %s", (auditor.id,)
        ),
    )
    retiro = await cliente.post(
        f"/api/v1/plataforma/conjuntos/{c.id}/organos/{membresia}/retirar",
        headers=super_admin.encabezados(),
    )
    assert retiro.status_code == 404
    assert (await cliente.get("/api/v1/egresos", headers=c.de(auditor))).status_code == 200

    # Pasa el tiempo hasta después del plazo de cierre: el rol vence solo.
    dias = (date.fromisoformat(turno["finCierre"]) - hoy).days + 1
    escenario.consultar(
        "UPDATE turnos_auditoria SET inicio = inicio - %s, fin = fin - %s, "
        "fin_cierre = fin_cierre - %s WHERE id = %s RETURNING id",
        (dias, dias, dias, turno["id"]),
    )
    escenario.consultar(
        "UPDATE membresias SET fecha_inicio = fecha_inicio - %s, fecha_fin = fecha_fin - %s "
        "WHERE id = %s RETURNING id",
        (dias, dias, membresia),
    )
    assert (await cliente.get("/api/v1/egresos", headers=c.de(auditor))).status_code == 403
    await ejecutar_tareas_periodicas(dependencias)
    estado = escenario.consultar(
        "SELECT estado FROM turnos_auditoria WHERE id = %s", (turno["id"],)
    )
    assert estado == "SIN_CIERRE"
    assert (await cliente.get("/api/v1/egresos", headers=c.de(auditor))).status_code == 403
    assert (await cliente.get("/api/v1/egresos", headers=c.de(c.admin))).status_code == 200


async def _sortear(
    dependencias: Dependencias,
    escenario: Escenario,
    conjunto_id: UUID,
    periodo: str,
    hoy: date,
) -> TurnoAuditoria:
    """Corre el sorteo de un periodo (publica el compromiso y, ya maduro, lo ejecuta), cada
    paso en su propia transacción, y devuelve el único turno."""
    turnos: list[TurnoAuditoria] = []

    async def trabajo(uow: UnidadDeTrabajo) -> int:
        turnos.extend(
            await sortear(
                uow,
                dependencias.notificaciones,
                conjunto_id,
                periodo,
                hoy,
                dependencias.reloj.ahora(),
            )
        )
        return len(turnos)

    assert await en_transaccion(dependencias, trabajo) == 0
    madurar_compromisos(escenario)
    assert await en_transaccion(dependencias, trabajo) == 1
    return turnos[0]


def _siguiente(periodo: str) -> str:
    return periodo_de(mes(periodo).fin + timedelta(days=1))


async def test_sorteo_rota_sin_repetir_y_se_reproduce_con_la_semilla(
    cliente: httpx.AsyncClient, escenario: Escenario, dependencias: Dependencias
) -> None:
    c = await _conjunto_auditoria(escenario)
    await _inscribir(cliente, c, "101", "102", "103")
    inscritos = {str(c.propietarios[n].id): c.propietarios[n] for n in ("101", "102", "103")}
    hoy = dependencias.hoy()
    periodo = periodo_objetivo(hoy)
    sorteados: list[str] = []

    for _ in range(len(inscritos) + 1):
        turno = await _sortear(dependencias, escenario, c.id, periodo, hoy)
        # Reproducible: con la semilla publicada, la lista registrada sale en el mismo orden.
        candidatos = [
            Candidato(
                usuario_id=UUID(str(x["usuarioId"])),
                unidad_id=turno.unidad_id,
                turnos=int(str(x["turnos"])),
                ultimo_periodo=None if x["ultimoPeriodo"] is None else str(x["ultimoPeriodo"]),
            )
            for x in turno.candidatos
        ]
        orden = ordenar_candidatos(
            list(reversed(candidatos)), turno.semilla, periodo_anterior(periodo)
        )
        assert [str(o.candidato.usuario_id) for o in orden] == [
            str(x["usuarioId"]) for x in turno.candidatos
        ]
        assert str(turno.auditor_id) == turno.candidatos[0]["usuarioId"]
        aceptado = await cliente.post(
            f"/api/v1/auditoria/turnos/{turno.id}/aceptacion",
            headers=c.de(inscritos[str(turno.auditor_id)]),
            json={"aceptaConfidencialidad": True},
        )
        assert aceptado.status_code == 200, aceptado.text
        sorteados.append(str(turno.auditor_id))
        periodo = _siguiente(periodo)

    # Los primeros turnos pasan por todos los inscritos sin repetir a nadie; luego vuelve a
    # empezar por quien lleva más tiempo sin auditar, y nadie audita dos meses seguidos.
    primeros, siguiente = sorteados[: len(inscritos)], sorteados[len(inscritos)]
    assert sorted(primeros) == sorted(inscritos)
    assert siguiente == primeros[0]
    assert siguiente != primeros[-1]


async def test_quien_deja_de_ser_elegible_no_acepta_y_pierde_el_turno(
    cliente: httpx.AsyncClient, escenario: Escenario, dependencias: Dependencias
) -> None:
    c = await _conjunto_auditoria(escenario)
    await _inscribir(cliente, c, "101", "102")
    await sortear_con_compromiso(dependencias, escenario)
    periodo = periodo_objetivo(_hoy())
    [turno] = (
        await cliente.get(
            "/api/v1/auditoria/turnos", headers=c.de(c.revisor), params={"periodo": periodo}
        )
    ).json()
    numero, sorteado = next(
        (n, p) for n, p in c.propietarios.items() if str(p.id) == turno["auditorId"]
    )
    reemplazo = next(p for n, p in c.propietarios.items() if n in ("101", "102") and n != numero)

    # Mientras está inscrito no cambia el documento con que se descarta a los proveedores.
    perfil = {"nombreCompleto": "Persona de prueba", "documentoIdentidad": "99887766"}
    bloqueado = await cliente.put("/api/v1/me", headers=sorteado.encabezados(), json=perfil)
    assert bloqueado.status_code == 409, bloqueado.text
    assert bloqueado.json()["codigo"] == "DOCUMENTO_BLOQUEADO_AUDITORIA"

    # Vendió la unidad después del sorteo (sigue viviendo en ella como arrendatario): al
    # aceptar se revalida y no puede.
    escenario.consultar(
        "UPDATE membresias SET tipo_residente = 'ARRENDATARIO', fecha_fin = current_date + 365 "
        "WHERE usuario_id = %s AND conjunto_id = %s AND rol = 'RESIDENT' RETURNING id",
        (sorteado.id, c.id),
    )
    rechazada = await cliente.post(
        f"/api/v1/auditoria/turnos/{turno['id']}/aceptacion",
        headers=c.de(sorteado),
        json={"aceptaConfidencialidad": True},
    )
    assert rechazada.status_code == 409, rechazada.text
    assert rechazada.json()["codigo"] == "AUDITOR_NO_ELEGIBLE"
    # La tarea diaria le retira el turno y sortea un reemplazo.
    await sortear_con_compromiso(dependencias, escenario)
    estado = escenario.consultar(
        "SELECT estado FROM turnos_auditoria WHERE id = %s", (turno["id"],)
    )
    assert estado == "DECLINADO"
    [nuevo] = (await cliente.get("/api/v1/auditoria/turnos", headers=c.de(reemplazo))).json()
    assert nuevo["estado"] == "ASIGNADO"
    aceptado = await cliente.post(
        f"/api/v1/auditoria/turnos/{nuevo['id']}/aceptacion",
        headers=c.de(reemplazo),
        json={"aceptaConfidencialidad": True},
    )
    assert aceptado.status_code == 200, aceptado.text
    membresia = escenario.consultar(
        "SELECT id FROM membresias WHERE usuario_id = %s AND conjunto_id = %s AND rol = 'AUDITOR'",
        (reemplazo.id, c.id),
    )
    escenario.consultar(
        "UPDATE membresias SET fecha_inicio = least(fecha_inicio, current_date) WHERE id = %s "
        "RETURNING id",
        (membresia,),
    )
    assert (await cliente.get("/api/v1/egresos", headers=c.de(reemplazo))).status_code == 200

    # Elegido al consejo durante el turno: pierde el turno y el rol AUDITOR.
    super_admin = escenario.persona(super_admin=True, mfa=True)
    escenario.consejero(reemplazo, c.id, super_admin)
    await ejecutar_tareas_periodicas(dependencias)
    estado = escenario.consultar(
        "SELECT estado FROM turnos_auditoria WHERE id = %s", (nuevo["id"],)
    )
    assert estado == "REVOCADO"
    activa = escenario.consultar("SELECT activo FROM membresias WHERE id = %s", (membresia,))
    assert activa is False
    eventos = escenario.consultar(
        "SELECT array_agg(accion ORDER BY accion) FROM audit_log WHERE conjunto_id = %s "
        "AND accion IN ('TURNO_AUDITORIA_INELEGIBLE', 'TURNO_AUDITORIA_REVOCADO')",
        (c.id,),
    )
    assert eventos == ["TURNO_AUDITORIA_INELEGIBLE", "TURNO_AUDITORIA_REVOCADO"]


async def test_sin_documento_no_se_inscribe_ni_se_sortea(
    cliente: httpx.AsyncClient, escenario: Escenario, dependencias: Dependencias
) -> None:
    c = await _conjunto_auditoria(escenario)
    await _inscribir(cliente, c, "101")
    sin_documento = c.propietarios["102"]
    escenario.consultar(
        "UPDATE usuarios SET documento_identidad = NULL WHERE id = %s RETURNING id",
        (sin_documento.id,),
    )
    inscrito = await cliente.post(
        "/api/v1/auditoria/inscripciones",
        headers=c.de(sin_documento),
        json={"unidadId": str(c.unidades["102"])},
    )
    assert inscrito.status_code == 422, inscrito.text
    assert inscrito.json()["codigo"] == "DOCUMENTO_REQUERIDO"
    # Quien borró su documento después de inscribirse tampoco entra al sorteo.
    escenario.consultar(
        "UPDATE usuarios SET documento_identidad = '' WHERE id = %s RETURNING id",
        (c.propietarios["101"].id,),
    )
    await ejecutar_tareas_periodicas(dependencias)
    turnos = await cliente.get(
        "/api/v1/auditoria/turnos",
        headers=c.de(c.revisor),
        params={"periodo": periodo_objetivo(_hoy())},
    )
    assert turnos.json() == []


async def test_compromiso_del_sorteo_de_auditores(
    cliente: httpx.AsyncClient, escenario: Escenario, dependencias: Dependencias
) -> None:
    """Antes del sorteo se publica el hash; la lista comprometida no cambia (nadie se retira)
    salvo que la administración o el consejo anulen el compromiso, lo que revela su semilla."""
    c = await _conjunto_auditoria(escenario)
    await _inscribir(cliente, c, "101", "102")
    await ejecutar_tareas_periodicas(dependencias)
    periodo = periodo_objetivo(_hoy())
    [compromiso] = await _compromisos(cliente, c, periodo)
    publicado = datetime.fromisoformat(compromiso["publicadoEn"])
    ejecutable = datetime.fromisoformat(compromiso["ejecutableDesde"])
    assert ejecutable - publicado == timedelta(hours=24)

    # Quien está en la lista no se retira mientras el compromiso esté publicado.
    retiro = await cliente.delete(
        "/api/v1/auditoria/inscripciones/mia", headers=c.de(c.propietarios["101"])
    )
    assert (retiro.status_code, retiro.json()["codigo"]) == (409, "COMPROMISO_PUBLICADO")
    # Los inscritos ven los compromisos; quien no está inscrito ni es órgano de control, no.
    inscrito = await cliente.get(
        "/api/v1/auditoria/compromisos", headers=c.de(c.propietarios["102"])
    )
    assert inscrito.status_code == 200, inscrito.text
    ajeno = await cliente.get("/api/v1/auditoria/compromisos", headers=c.de(c.arrendatario))
    assert (ajeno.status_code, ajeno.json()["codigo"]) == (403, "SOLO_INSCRITOS")
    # Quien se inscribe después no entra a la lista ya comprometida.
    await _inscribir(cliente, c, "103")
    [igual] = await _compromisos(cliente, c, periodo)
    assert igual["hash"] == compromiso["hash"]
    assert len(igual["candidatos"]) == 2

    ruta = f"/api/v1/auditoria/compromisos/{compromiso['id']}/anulacion"
    propietario = await cliente.post(
        ruta, headers=c.de(c.propietarios["102"]), json={"motivo": "No me gusta"}
    )
    assert propietario.status_code == 403
    vacio = await cliente.post(ruta, headers=c.de(c.consejero), json={"motivo": "   "})
    assert (vacio.status_code, vacio.json()["codigo"]) == (422, "MOTIVO_REQUERIDO")
    anulado = await cliente.post(
        ruta, headers=c.de(c.consejero), json={"motivo": "Entra la 103 a la lista"}
    )
    assert anulado.status_code == 200, anulado.text
    assert (anulado.json()["estado"], anulado.json()["motivoAnulacion"]) == (
        "ANULADO",
        "Entra la 103 a la lista",
    )
    semilla = anulado.json()["semilla"]
    huella = hashlib.sha256(f"{semilla}\n{compromiso['listaCanonica']}".encode())
    assert huella.hexdigest() == compromiso["hash"]
    otra = await cliente.post(ruta, headers=c.de(c.consejero), json={"motivo": "Otra vez"})
    assert (otra.status_code, otra.json()["codigo"]) == (409, "COMPROMISO_CERRADO")
    auditado = escenario.consultar(
        "SELECT datos FROM audit_log WHERE conjunto_id = %s "
        "AND accion = 'COMPROMISO_SORTEO_AUDITORES_ANULADO'",
        (c.id,),
    )
    assert auditado["antes"]["estado"] == "PUBLICADO"
    assert auditado["despues"] == {
        "estado": "ANULADO",
        "motivo": "Entra la 103 a la lista",
        "semilla": semilla,
    }

    # Anulado, ya puede retirarse; la siguiente corrida publica otro compromiso sin él.
    retiro = await cliente.delete(
        "/api/v1/auditoria/inscripciones/mia", headers=c.de(c.propietarios["101"])
    )
    assert retiro.status_code == 204, retiro.text
    await sortear_con_compromiso(dependencias, escenario)
    nuevo = next(x for x in await _compromisos(cliente, c, periodo) if x["estado"] == "EJECUTADO")
    assert {x["usuarioId"] for x in nuevo["candidatos"]} == {
        str(c.propietarios["102"].id),
        str(c.propietarios["103"].id),
    }
    assert (nuevo["hashCoincide"], nuevo["reproducido"]) == (True, True)
    # Lo comprometido no se modifica en la base.
    try:
        escenario.consultar(
            "UPDATE compromisos_sorteo_auditoria SET candidatos = '[]' WHERE id = %s RETURNING id",
            (nuevo["id"],),
        )
    except psycopg.errors.RaiseException:
        return
    raise AssertionError("Se modificó un compromiso de sorteo")
