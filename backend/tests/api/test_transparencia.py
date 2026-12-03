"""Fase 7: egresos con aprobación del consejo, pagos urgentes, débitos del extracto y alertas
de control."""

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from uuid import UUID
from zoneinfo import ZoneInfo

import httpx

from app.api.deps import Dependencias
from app.domain.enums import Rol, TipoResidente
from app.main import ejecutar_tareas_periodicas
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
    cliente: httpx.AsyncClient, c: Conjunto, valor: int, soporte: bytes = FACTURA
) -> str:
    respuesta = await cliente.post(
        "/api/v1/egresos",
        headers=c.de(c.admin),
        data={
            "fecha": _hoy().isoformat(),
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
