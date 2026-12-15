"""Cartera: facturación, pagos, imputación, mora, extractos, Wompi, certificados y PDF."""

import hashlib
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from uuid import UUID
from zoneinfo import ZoneInfo

import httpx
import psycopg
import pytest

from app.api.deps import Dependencias
from app.application.cartera import liquidar_intereses
from app.domain.cartera import inicio_periodo, periodo_de
from app.domain.enums import Rol, TipoResidente
from app.domain.puertos import EstadoTransaccion, TransaccionWompi
from app.infrastructure.repositories.postgres import UnidadDeTrabajoPostgres
from app.main import ejecutar_tareas_periodicas, relevar_documentos
from tests.conftest import Escenario, Persona
from tests.dobles import AlmacenEnMemoria, EnviadorEnMemoria, PasarelaWompiEnMemoria, evento_wompi

SECRETOS = {
    "llavePrivada": "prv_test_cartera123456789",
    "secretoEventos": "test_events_cartera",
    "secretoIntegridad": "test_integrity_cartera",
}
PDF = b"%PDF-1.4 comprobante de pruebas"
CUOTA = 1_000_000


def _hoy() -> date:
    from datetime import datetime  # noqa: PLC0415

    return datetime.now(ZoneInfo("America/Bogota")).date()


@dataclass
class Conjunto:
    id: UUID
    super_admin: Persona
    admin: Persona
    residente: Persona
    unidad: UUID
    vecino: Persona
    unidad_vecino: UUID
    politica: UUID


async def _tasa_referencia(cliente: httpx.AsyncClient, super_admin: Persona) -> None:
    hoy = _hoy()
    respuesta = await cliente.post(
        "/api/v1/plataforma/tasas-referencia",
        headers=super_admin.encabezados(),
        json={
            "vigenteDesde": (hoy - timedelta(days=120)).isoformat(),
            "vigenteHasta": (hoy + timedelta(days=30)).isoformat(),
            "interesBancarioCorrienteEa": "25.0",
            "tasaUsuraEa": "37.5",
            "fuente": "Certificación de pruebas",
        },
    )
    assert respuesta.status_code == 201, respuesta.text
    assert Decimal(respuesta.json()["topeMensualPh"]) > Decimal("2.6")


async def _conjunto(cliente: httpx.AsyncClient, escenario: Escenario) -> Conjunto:
    super_admin = escenario.persona(super_admin=True, mfa=True)
    politica = escenario.politica(super_admin)
    escenario.acepta(super_admin, politica)
    conjunto = escenario.conjunto(super_admin)

    def persona(rol: Rol, unidad: UUID | None = None, mfa: bool = False) -> Persona:
        p = escenario.con_consentimiento(escenario.persona(mfa=mfa), politica)
        tipo = TipoResidente.PROPIETARIO if rol == Rol.RESIDENT else None
        escenario.membresia(p, conjunto, rol, unidad, tipo)
        return p

    unidad = escenario.unidad(conjunto, "101", Decimal("60.0000"))
    unidad_vecino = escenario.unidad(conjunto, "102", Decimal("40.0000"))
    admin = persona(Rol.ADMIN, mfa=True)
    cambios = {
        "cartera.concepto.nuevo.ordinaria": {
            "nombre": "Cuota de administración",
            "tipo": "ORDINARIA",
            "porCoeficiente": True,
            "valorBase": CUOTA,
        },
        "recaudo.wompi_activo": True,
        "recaudo.wompi_llave_publica": "pub_test_cartera",
        "recaudo.wompi_secretos": SECRETOS,
        "recaudo.breb_activo": True,
        "recaudo.breb_tipo_llave": "CELULAR",
        "recaudo.breb_llave": "3001234567",
        "recaudo.breb_banco": "Banco de pruebas",
        "recaudo.breb_titular": "Conjunto de pruebas",
        "recaudo.canales_cuotas": ["WOMPI", "LLAVE_BRE_B", "COMPROBANTE"],
    }
    respuesta = await cliente.post(
        "/api/v1/configuracion/cambios",
        headers=admin.encabezados(conjunto),
        json={
            "motivo": "Cartera",
            "cambios": [{"parametro": k, "valor": v} for k, v in cambios.items()],
        },
    )
    assert respuesta.status_code == 201, respuesta.text
    escenario.en_operacion(conjunto)
    return Conjunto(
        id=conjunto,
        super_admin=super_admin,
        admin=admin,
        residente=persona(Rol.RESIDENT, unidad),
        unidad=unidad,
        vecino=persona(Rol.RESIDENT, unidad_vecino),
        unidad_vecino=unidad_vecino,
        politica=politica,
    )


async def _facturar(cliente: httpx.AsyncClient, c: Conjunto) -> dict[str, object]:
    respuesta = await cliente.post(
        "/api/v1/cartera/facturacion",
        headers=c.admin.encabezados(c.id),
        json={"periodo": periodo_de(_hoy())},
    )
    assert respuesta.status_code == 200, respuesta.text
    resumen: dict[str, object] = respuesta.json()
    return resumen


async def _estado(cliente: httpx.AsyncClient, c: Conjunto, unidad: UUID) -> dict[str, object]:
    respuesta = await cliente.get(
        f"/api/v1/cartera/unidades/{unidad}/estado-cuenta", headers=c.residente.encabezados(c.id)
    )
    assert respuesta.status_code == 200, respuesta.text
    estado: dict[str, object] = respuesta.json()
    return estado


async def _comprobante(
    cliente: httpx.AsyncClient,
    c: Conjunto,
    monto: int,
    referencia: str = "TRF-1",
    fecha: date | None = None,
) -> dict[str, object]:
    respuesta = await cliente.post(
        "/api/v1/cartera/pagos/comprobante",
        headers=c.residente.encabezados(c.id),
        data={
            "unidadId": str(c.unidad),
            "monto": str(monto),
            "fechaPago": (fecha or _hoy()).isoformat(),
            "metodo": "TRANSFERENCIA",
            "referencia": referencia,
        },
        files={"archivo": ("comprobante.pdf", PDF, "application/pdf")},
    )
    assert respuesta.status_code == 201, respuesta.text
    pago: dict[str, object] = respuesta.json()
    return pago


async def _verificar_indicadores_sin_mora(cliente: httpx.AsyncClient, c: Conjunto) -> None:
    """KPIs del ADMIN tras un abono parcial y sin cuentas vencidas."""
    indicadores = await cliente.get(
        "/api/v1/cartera/indicadores", headers=c.admin.encabezados(c.id)
    )
    assert indicadores.status_code == 200, indicadores.text
    kpi = indicadores.json()
    assert (kpi["facturado"], kpi["recaudado"]) == (1_010_000, 300_000)
    # 300.000 / 1.010.000 = 29,70 %. Ninguna cuenta está vencida todavía.
    assert kpi["porcentajeRecaudo"] == "29.70"
    assert (kpi["cuentas"], kpi["cuentasPagadas"]) == (2, 0)
    assert (kpi["unidadesEnMora"], kpi["carteraVencida"], kpi["morosos"]) == (0, 0, [])
    assert {t["valor"] for t in kpi["carteraPorEdad"]} == {0}
    assert (
        await cliente.get("/api/v1/cartera/indicadores", headers=c.residente.encabezados(c.id))
    ).status_code == 403


async def test_facturacion_aprobacion_recibo_y_pdf(
    cliente: httpx.AsyncClient,
    escenario: Escenario,
    dependencias: Dependencias,
    almacen: AlmacenEnMemoria,
    enviador: EnviadorEnMemoria,
) -> None:
    c = await _conjunto(cliente, escenario)
    await _tasa_referencia(cliente, c.super_admin)
    resumen = await _facturar(cliente, c)
    # Cuota más el 1 % del fondo de imprevistos (Ley 675, art. 35).
    assert (resumen["creadas"], resumen["totalFacturado"]) == (2, 1_010_000)
    repetido = await _facturar(cliente, c)
    assert (repetido["creadas"], repetido["existentes"]) == (0, 2)

    estado = await _estado(cliente, c, c.unidad)
    assert estado["saldoPendiente"] == 606_000
    # El residente conoce el calendario de la cuota aunque no tenga cuentas pendientes.
    assert (estado["diaEmision"], estado["diaLimitePago"]) == (1, 10)
    otra = await cliente.get(
        f"/api/v1/cartera/unidades/{c.unidad_vecino}/estado-cuenta",
        headers=c.residente.encabezados(c.id),
    )
    assert otra.status_code == 404

    pago = await _comprobante(cliente, c, 300_000)
    assert pago["estado"] == "EN_REVISION"
    assert (await _estado(cliente, c, c.unidad))["saldoPendiente"] == 606_000

    admin = c.admin.encabezados(c.id)
    bandeja = (await cliente.get("/api/v1/cartera/bandeja", headers=admin)).json()
    assert [p["pago"]["id"] for p in bandeja] == [pago["id"]]
    prohibido = await cliente.post(
        f"/api/v1/cartera/pagos/{pago['id']}/aprobacion",
        headers=c.residente.encabezados(c.id),
        json={},
    )
    assert prohibido.status_code == 403
    aprobado = await cliente.post(
        f"/api/v1/cartera/pagos/{pago['id']}/aprobacion", headers=admin, json={}
    )
    assert aprobado.status_code == 200, aprobado.text
    assert aprobado.json()["estado"] == "APROBADO"
    assert aprobado.json()["recibo"] is not None
    estado = await _estado(cliente, c, c.unidad)
    assert estado["saldoPendiente"] == 306_000
    cuentas = estado["cuentas"]
    assert isinstance(cuentas, list)
    assert cuentas[0]["estado"] == "PAGO_PARCIAL"

    # El relevo (sin cola) genera las dos cuentas de cobro y el recibo, y encola los correos.
    assert await relevar_documentos(dependencias) == 3
    assert await relevar_documentos(dependencias) == 0
    recibo = await cliente.get(
        f"/api/v1/cartera/pagos/{pago['id']}/recibo", headers=c.residente.encabezados(c.id)
    )
    assert recibo.status_code == 200, recibo.text
    pdfs = [v for k, v in almacen.objetos.items() if "/documentos/" in k]
    assert len(pdfs) == 3
    assert all(contenido.startswith(b"%PDF-") for contenido, _ in pdfs)
    documentos = (await cliente.get("/api/v1/cartera/documentos", headers=admin)).json()
    assert {d["tipo"] for d in documentos} == {"CUENTA_COBRO", "RECIBO_PAGO"}

    from app.main import despachar_cola  # noqa: PLC0415

    await despachar_cola(dependencias)
    destinatarios = {d for d, _, _ in enviador.enviados}
    assert c.residente.email in destinatarios
    assert any(adjuntos for adjuntos in enviador.adjuntos)

    await _verificar_indicadores_sin_mora(cliente, c)
    fondo = (await cliente.get("/api/v1/cartera/fondo", headers=admin)).json()
    assert fondo["saldo"] == 10_000


async def test_rechazo_exige_motivo(cliente: httpx.AsyncClient, escenario: Escenario) -> None:
    c = await _conjunto(cliente, escenario)
    await _facturar(cliente, c)
    admin = c.admin.encabezados(c.id)
    rechazable = await _comprobante(cliente, c, 50_000, "TRF-2")
    sin_motivo = await cliente.post(
        f"/api/v1/cartera/pagos/{rechazable['id']}/rechazo",
        headers=admin,
        json={"observacion": ""},
    )
    assert sin_motivo.status_code == 422
    rechazado = await cliente.post(
        f"/api/v1/cartera/pagos/{rechazable['id']}/rechazo",
        headers=admin,
        json={"observacion": "El comprobante no corresponde al conjunto"},
    )
    assert rechazado.json()["estado"] == "RECHAZADO"


async def test_mora_e_imputacion_a_intereses(
    cliente: httpx.AsyncClient, escenario: Escenario, dependencias: Dependencias
) -> None:
    c = await _conjunto(cliente, escenario)
    await _tasa_referencia(cliente, c.super_admin)
    await _facturar(cliente, c)
    hoy = _hoy()
    # La cuenta venció hace 40 días; la asamblea aprobó 2 % mensual desde hace tres meses.
    escenario.consultar(
        "WITH c AS (UPDATE cuentas_cobro SET fecha_emision = %s, fecha_vencimiento = %s "
        "WHERE conjunto_id = %s RETURNING 1) SELECT count(*) FROM c",
        (hoy - timedelta(days=50), hoy - timedelta(days=40), c.id),
    )
    escenario.consultar(
        "INSERT INTO tasas_mora (conjunto_id, tasa_mensual, vigente_desde, registrada_por_id) "
        "VALUES (%s, 2.0, %s, %s) RETURNING id",
        (c.id, inicio_periodo(periodo_de(hoy - timedelta(days=90))), c.admin.id),
    )
    async with dependencias.pool.connection() as conexion, conexion.transaction():
        actualizadas = await liquidar_intereses(
            UnidadDeTrabajoPostgres(conexion), dependencias.reloj, hoy
        )
    assert actualizadas == 2
    estado = await _estado(cliente, c, c.unidad)
    cuenta = estado["cuentas"][0]  # type: ignore[index]
    assert cuenta["estado"] == "VENCIDA"
    interes = cuenta["valorInteresMora"]
    # 606.000 × 2 % × 40/30 aprox.: entre uno y dos meses de interés.
    assert 606_000 * 0.02 < interes < 606_000 * 0.02 * 2

    # Indicadores: las dos unidades están en mora y su saldo cae en el tramo de 31 a 60 días.
    kpi = (
        await cliente.get("/api/v1/cartera/indicadores", headers=c.admin.encabezados(c.id))
    ).json()
    assert kpi["unidadesEnMora"] == 2
    assert {m["unidadId"] for m in kpi["morosos"]} == {str(c.unidad), str(c.unidad_vecino)}
    assert all(m["cuentasVencidas"] == 1 for m in kpi["morosos"])
    assert kpi["carteraVencida"] == sum(m["saldoVencido"] for m in kpi["morosos"])
    assert {t["tramo"]: t["valor"] for t in kpi["carteraPorEdad"]} == {
        "1-30": 0,
        "31-60": kpi["carteraVencida"],
        "61-90": 0,
        "91+": 0,
    }

    pago = await _comprobante(cliente, c, interes)
    await cliente.post(
        f"/api/v1/cartera/pagos/{pago['id']}/aprobacion",
        headers=c.admin.encabezados(c.id),
        json={},
    )
    detalle = await cliente.get(
        f"/api/v1/cartera/cuentas/{cuenta['id']}", headers=c.residente.encabezados(c.id)
    )
    aplicacion = detalle.json()["aplicaciones"][0]
    # El pago de hoy cubre primero los intereses causados hasta ayer y el resto va a capital.
    assert aplicacion["montoInteres"] + aplicacion["montoCapital"] == interes
    assert 0 < aplicacion["montoCapital"] < aplicacion["montoInteres"]
    await _pago_total_deja_al_dia(cliente, escenario, c)


async def _pago_total_deja_al_dia(
    cliente: httpx.AsyncClient, escenario: Escenario, c: Conjunto
) -> None:
    """Aprobar el pago del saldo actualiza saldo, estado de la cuenta y estado de cartera."""

    def estado_cartera() -> str:
        return str(
            escenario.consultar("SELECT estado_cartera FROM unidades WHERE id = %s", (c.unidad,))
        )

    assert estado_cartera() == "EN_MORA"
    saldo = (await _estado(cliente, c, c.unidad))["saldoPendiente"]
    assert isinstance(saldo, int)
    assert saldo > 0
    pago = await _comprobante(cliente, c, saldo, "TRF-TOTAL")
    aprobado = await cliente.post(
        f"/api/v1/cartera/pagos/{pago['id']}/aprobacion",
        headers=c.admin.encabezados(c.id),
        json={},
    )
    assert aprobado.status_code == 200, aprobado.text
    estado = await _estado(cliente, c, c.unidad)
    assert estado["saldoPendiente"] == 0
    assert [cuenta["estado"] for cuenta in estado["cuentas"]] == ["PAGADA"]  # type: ignore[union-attr]
    assert estado_cartera() == "AL_DIA"


def _asobancaria(nit: str, referencia: str, valor: int, fecha: date) -> bytes:
    def linea(texto: str) -> str:
        return texto.ljust(162)

    centavos = valor * 100
    registros = [
        linea(f"01{nit.zfill(10)}{fecha:%Y%m%d}007{'12345678901'.ljust(17)}{fecha:%Y%m%d}1200A01"),
        linea("05" + "0000000000001".rjust(13) + "0001"),
        linea(f"06{referencia.zfill(48)}{centavos:014d}0101000123000456007000100000010000"),
        linea(f"08{1:09d}{centavos:018d}0001"),
        linea(f"09{1:09d}{centavos:018d}"),
    ]
    return ("\r\n".join(registros) + "\r\n").encode()


async def test_recaudo_referenciado_aprueba_y_no_duplica(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    c = await _conjunto(cliente, escenario)
    await _facturar(cliente, c)
    nit = str(escenario.consultar("SELECT nit FROM conjuntos WHERE id = %s", (c.id,)))
    referencia = str(
        escenario.consultar("SELECT referencia_pago FROM unidades WHERE id = %s", (c.unidad,))
    )
    archivo = _asobancaria(nit, referencia, 606_000, _hoy())
    admin = c.admin.encabezados(c.id)

    async def importar(contenido: bytes) -> httpx.Response:
        return await cliente.post(
            "/api/v1/cartera/extractos",
            headers=admin,
            data={"formato": "RECAUDO_REFERENCIADO", "banco": "Banco de pruebas"},
            files={"archivo": ("recaudo.txt", contenido, "text/plain")},
        )

    otro_nit = await importar(_asobancaria("999999999", referencia, 606_000, _hoy()))
    assert otro_nit.status_code == 422
    primera = await importar(archivo)
    assert primera.status_code == 201, primera.text
    assert primera.json()["importacion"]["conciliadas"] == 1
    assert (await _estado(cliente, c, c.unidad))["saldoPendiente"] == 0
    segunda = await importar(archivo)
    assert segunda.json()["importacion"]["nuevas"] == 0
    assert segunda.json()["repetidas"] == 1


async def test_extracto_sugiere_movimiento_para_pago_bre_b(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    c = await _conjunto(cliente, escenario)
    medios = await cliente.get("/api/v1/cartera/medios-pago", headers=c.residente.encabezados(c.id))
    assert medios.status_code == 200, medios.text
    assert {"LLAVE_BRE_B", "COMPROBANTE"} <= set(medios.json()["canales"])
    assert medios.json()["llave"] == "3001234567"
    await _facturar(cliente, c)
    pago = await cliente.post(
        "/api/v1/cartera/pagos/llave",
        headers=c.residente.encabezados(c.id),
        data={
            "unidadId": str(c.unidad),
            "monto": "150000",
            "fechaPago": _hoy().isoformat(),
            "referencia": "BRB778899",
        },
    )
    assert pago.status_code == 201, pago.text
    admin = c.admin.encabezados(c.id)
    extracto = (
        "Fecha;Descripción;Referencia;Débito;Crédito\n"
        f"{_hoy():%d/%m/%Y};PAGO SERVICIO;;80.000,00;\n"
        f"{_hoy():%d/%m/%Y};TRANSFERENCIA BRE-B;BRB778899;;150.000,00\n"
    ).encode()
    importado = await cliente.post(
        "/api/v1/cartera/extractos",
        headers=admin,
        data={"formato": "BANCOLOMBIA", "banco": "Bancolombia"},
        files={"archivo": ("extracto.csv", extracto, "text/csv")},
    )
    assert importado.status_code == 201, importado.text
    # El débito también se guarda (para ligarlo a un egreso), pero no se sugiere a pagos.
    assert importado.json()["importacion"]["nuevas"] == 2
    bandeja = (await cliente.get("/api/v1/cartera/bandeja", headers=admin)).json()
    sugeridos = bandeja[0]["sugeridos"]
    assert [m["valor"] for m in sugeridos] == [150_000]
    aprobado = await cliente.post(
        f"/api/v1/cartera/pagos/{pago.json()['id']}/aprobacion",
        headers=admin,
        json={"movimientoId": sugeridos[0]["id"]},
    )
    assert aprobado.status_code == 200, aprobado.text
    assert aprobado.json()["movimientoBancarioId"] == sugeridos[0]["id"]
    pendientes = (await cliente.get("/api/v1/cartera/movimientos", headers=admin)).json()
    assert [(m["valor"], m["naturaleza"]) for m in pendientes] == [(80_000, "DEBITO")]


async def test_pago_wompi_por_webhook(
    cliente: httpx.AsyncClient,
    escenario: Escenario,
    wompi: PasarelaWompiEnMemoria,
    dependencias: Dependencias,
) -> None:
    c = await _conjunto(cliente, escenario)
    await _facturar(cliente, c)
    enlace = await cliente.post(
        "/api/v1/cartera/pagos/wompi",
        headers=c.residente.encabezados(c.id),
        json={"unidadId": str(c.unidad)},
    )
    assert enlace.status_code == 201, enlace.text
    pago = enlace.json()["pago"]
    assert (pago["monto"], pago["estado"]) == (606_000, "PENDIENTE_PASARELA")
    referencia = str(
        escenario.consultar(
            "SELECT referencia_pasarela FROM pagos_cuota WHERE id = %s", (pago["id"],)
        )
    )
    transaccion = TransaccionWompi(
        id="tx-cuota-1",
        estado=EstadoTransaccion.APPROVED,
        referencia=referencia,
        monto_centavos=60_600_000,
        metodo="PSE",
    )
    wompi.transacciones[transaccion.id] = transaccion
    respuesta = await cliente.post(
        f"/api/v1/webhooks/wompi/{c.id}", json=evento_wompi(transaccion, SECRETOS["secretoEventos"])
    )
    assert respuesta.status_code == 200, respuesta.text
    final = await cliente.get(
        f"/api/v1/cartera/pagos/{pago['id']}", headers=c.residente.encabezados(c.id)
    )
    assert final.json()["estado"] == "APROBADO"
    assert (await _estado(cliente, c, c.unidad))["saldoPendiente"] == 0
    # Sin intervención del ADMIN: el pago queda imputado y su recibo se genera en el relevo.
    assert final.json()["recibo"] is not None
    await relevar_documentos(dependencias)
    recibo = await cliente.get(
        f"/api/v1/cartera/pagos/{pago['id']}/recibo", headers=c.residente.encabezados(c.id)
    )
    assert recibo.status_code == 200, recibo.text
    aplicaciones = await cliente.get(
        f"/api/v1/cartera/pagos/{pago['id']}/aplicaciones", headers=c.residente.encabezados(c.id)
    )
    assert sum(a["montoCapital"] + a["montoInteres"] for a in aplicaciones.json()) == 606_000


def _verificar_pdfs_inmutables(escenario: Escenario, almacen: AlmacenEnMemoria) -> None:
    """Cada PDF guardado coincide con su hash y el registro no se puede reescribir."""
    filas = escenario.consultar(
        "SELECT json_agg(json_build_array(a.llave, d.hash_sha256, d.id)) "
        "FROM documentos_generados d JOIN archivos a ON a.id = d.archivo_id",
        (),
    )
    assert filas
    for llave, hash_sha256, _ in filas:
        assert hashlib.sha256(almacen.objetos[llave][0]).hexdigest() == hash_sha256
    with pytest.raises(psycopg.errors.RaiseException):
        escenario.consultar(
            "UPDATE documentos_generados SET hash_sha256 = repeat('0', 64) WHERE id = %s "
            "RETURNING id",
            (filas[0][2],),
        )


async def test_certificados_verificacion_publica_y_anulacion(
    cliente: httpx.AsyncClient,
    escenario: Escenario,
    dependencias: Dependencias,
    almacen: AlmacenEnMemoria,
) -> None:
    c = await _conjunto(cliente, escenario)
    residente = c.residente.encabezados(c.id)
    admin = c.admin.encabezados(c.id)
    await _facturar(cliente, c)
    con_deuda = await cliente.post(
        "/api/v1/cartera/certificados",
        headers=residente,
        json={"unidadId": str(c.unidad), "tipo": "PAZ_Y_SALVO"},
    )
    assert con_deuda.status_code == 409
    solicitud = await cliente.post(
        "/api/v1/cartera/certificados",
        headers=residente,
        json={"unidadId": str(c.unidad), "tipo": "CERTIFICADO_DEUDA"},
    )
    assert solicitud.status_code == 201, solicitud.text
    certificado = solicitud.json()
    emitido = await cliente.post(
        f"/api/v1/cartera/certificados/{certificado['id']}/aprobacion", headers=admin
    )
    assert emitido.status_code == 200, emitido.text
    codigo = emitido.json()["codigoVerificacion"]
    assert codigo

    await relevar_documentos(dependencias)
    pdf = await cliente.get(
        f"/api/v1/cartera/certificados/{certificado['id']}/pdf", headers=residente
    )
    assert pdf.status_code == 200, pdf.text
    publico = await cliente.get(f"/api/v1/publico/certificados/{codigo}")
    assert publico.status_code == 200, publico.text
    assert publico.json()["estado"] == "VIGENTE"
    assert publico.json()["hashSha256"]
    # La verificación pública dice si está vigente, pero no revela montos.
    assert not {"saldo", "valor", "monto", "saldoPendiente", "deuda"} & set(publico.json())
    assert not any(isinstance(v, int) and v >= 1000 for v in publico.json().values())
    assert (await cliente.get("/api/v1/publico/certificados/NOEXISTE")).status_code == 404
    _verificar_pdfs_inmutables(escenario, almacen)

    # Un pago con fecha anterior al corte cambia lo certificado: el certificado se anula.
    pago = await _comprobante(cliente, c, 100_000)
    await cliente.post(f"/api/v1/cartera/pagos/{pago['id']}/aprobacion", headers=admin, json={})
    anulado = await cliente.get(f"/api/v1/publico/certificados/{codigo}")
    assert anulado.json()["estado"] == "ANULADO"


async def test_arrendatario_no_ve_deudas_anteriores_a_su_arriendo(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    c = await _conjunto(cliente, escenario)
    actual = periodo_de(_hoy())
    anterior = periodo_de(inicio_periodo(actual) - timedelta(days=1))
    for periodo in (anterior, actual):
        respuesta = await cliente.post(
            "/api/v1/cartera/facturacion",
            headers=c.admin.encabezados(c.id),
            json={"periodo": periodo},
        )
        assert respuesta.status_code == 200, respuesta.text
    # El arriendo empieza hoy (valor por defecto de la membresía); el familiar de su hogar ve
    # las finanzas con el mismo límite.
    arrendatario = escenario.con_consentimiento(escenario.persona(), c.politica)
    titular = escenario.consultar(
        "INSERT INTO membresias (usuario_id, conjunto_id, unidad_id, rol, tipo_residente, "
        "reside_en_unidad, fecha_fin) VALUES (%s, %s, %s, 'RESIDENT', 'ARRENDATARIO', true, "
        "current_date + 365) RETURNING id",
        (arrendatario.id, c.id, c.unidad),
    )
    familiar = escenario.con_consentimiento(escenario.persona(), c.politica)
    escenario.consultar(
        "INSERT INTO membresias (usuario_id, conjunto_id, unidad_id, rol, tipo_residente, "
        "reside_en_unidad, hogar_de_id, ve_finanzas) "
        "VALUES (%s, %s, %s, 'RESIDENT', 'FAMILIAR', true, %s, true) RETURNING id",
        (familiar.id, c.id, c.unidad, titular),
    )
    ruta = f"/api/v1/cartera/unidades/{c.unidad}/estado-cuenta"

    propietario = (await cliente.get(ruta, headers=c.residente.encabezados(c.id))).json()
    assert sorted(cuenta["periodo"] for cuenta in propietario["cuentas"]) == [anterior, actual]
    vieja = next(cuenta for cuenta in propietario["cuentas"] if cuenta["periodo"] == anterior)
    for persona in (arrendatario, familiar):
        encabezados = persona.encabezados(c.id)
        estado = (await cliente.get(ruta, headers=encabezados)).json()
        assert [cuenta["periodo"] for cuenta in estado["cuentas"]] == [actual]
        assert estado["saldoPendiente"] == propietario["saldoPendiente"] - vieja["saldoPendiente"]
        cuentas = (await cliente.get("/api/v1/cartera/cuentas", headers=encabezados)).json()
        assert {cuenta["periodo"] for cuenta in cuentas} == {actual}
        detalle = await cliente.get(f"/api/v1/cartera/cuentas/{vieja['id']}", headers=encabezados)
        assert detalle.status_code == 404
        pdf = await cliente.get(f"/api/v1/cartera/cuentas/{vieja['id']}/pdf", headers=encabezados)
        assert pdf.status_code == 404
    # La administración sigue viendo toda la historia de la unidad.
    admin = (await cliente.get(ruta, headers=c.admin.encabezados(c.id))).json()
    assert len(admin["cuentas"]) == 2


async def _liquidar(dependencias: Dependencias, hoy: date) -> None:
    async with dependencias.pool.connection() as conexion, conexion.transaction():
        await liquidar_intereses(
            UnidadDeTrabajoPostgres(conexion), dependencias.reloj, hoy, forzar=True
        )


async def _intereses_por_mes(
    cliente: httpx.AsyncClient, c: Conjunto, cuenta_id: str
) -> dict[str, dict[str, object]]:
    detalle = await cliente.get(
        f"/api/v1/cartera/cuentas/{cuenta_id}", headers=c.admin.encabezados(c.id)
    )
    assert detalle.status_code == 200, detalle.text
    return {i["periodo"]: i for i in detalle.json()["intereses"]}


async def test_cambiar_la_tasa_de_mora_no_altera_meses_anteriores(
    cliente: httpx.AsyncClient, escenario: Escenario, dependencias: Dependencias
) -> None:
    c = await _conjunto(cliente, escenario)
    await _tasa_referencia(cliente, c.super_admin)
    await _facturar(cliente, c)
    hoy = _hoy()
    escenario.consultar(
        "WITH c AS (UPDATE cuentas_cobro SET fecha_emision = %s, fecha_vencimiento = %s "
        "WHERE conjunto_id = %s RETURNING 1) SELECT count(*) FROM c",
        (hoy - timedelta(days=50), hoy - timedelta(days=40), c.id),
    )
    escenario.consultar(
        "INSERT INTO tasas_mora (conjunto_id, tasa_mensual, vigente_desde, registrada_por_id) "
        "VALUES (%s, 2.0, %s, %s) RETURNING id",
        (c.id, inicio_periodo(periodo_de(hoy - timedelta(days=90))), c.admin.id),
    )
    await _liquidar(dependencias, hoy)
    cuenta_id = (await _estado(cliente, c, c.unidad))["cuentas"][0]["id"]  # type: ignore[index]
    antes = await _intereses_por_mes(cliente, c, cuenta_id)
    actual = periodo_de(hoy)
    anteriores = {p: i for p, i in antes.items() if p < actual}
    assert anteriores, "la cuenta debe tener intereses de un mes ya cerrado"
    assert all(i["cerrado"] for i in anteriores.values())

    # La asamblea baja la tasa desde este mes: solo cambia el interés del mes en curso.
    escenario.consultar(
        "INSERT INTO tasas_mora (conjunto_id, tasa_mensual, vigente_desde, registrada_por_id) "
        "VALUES (%s, 1.0, %s, %s) RETURNING id",
        (c.id, inicio_periodo(actual), c.admin.id),
    )
    await _liquidar(dependencias, hoy)
    despues = await _intereses_por_mes(cliente, c, cuenta_id)
    for periodo, interes in anteriores.items():
        assert despues[periodo] == interes
    if actual in antes:
        assert Decimal(despues[actual]["tasaAplicada"]) == Decimal("1.0")
        assert despues[actual]["valor"] <= antes[actual]["valor"]


async def test_fondo_minimo_del_uno_por_ciento_y_saldo_cuadrado(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    c = await _conjunto(cliente, escenario)
    admin = c.admin.encabezados(c.id)
    bajo = await cliente.post(
        "/api/v1/configuracion/cambios",
        headers=admin,
        json={
            "motivo": "Fondo menor al legal",
            "cambios": [{"parametro": "cartera.porcentaje_fondo_imprevistos", "valor": "0.5"}],
        },
    )
    assert bajo.status_code == 422, bajo.text

    await _facturar(cliente, c)
    rendimiento = await cliente.post(
        "/api/v1/cartera/fondo/movimientos",
        headers=admin,
        data={
            "tipo": "RENDIMIENTO",
            "valor": "2500",
            "fecha": _hoy().isoformat(),
            "descripcion": "Rendimientos de la cuenta de ahorros",
        },
    )
    assert rendimiento.status_code == 201, rendimiento.text
    # Usar el fondo sin acta ni soporte se rechaza y no mueve el saldo.
    sin_acta = await cliente.post(
        "/api/v1/cartera/fondo/movimientos",
        headers=admin,
        data={
            "tipo": "USO",
            "valor": "1000",
            "fecha": _hoy().isoformat(),
            "descripcion": "Reparación urgente",
        },
    )
    assert sin_acta.status_code == 422, sin_acta.text
    fondo = (await cliente.get("/api/v1/cartera/fondo", headers=admin)).json()
    firmados = [-m["valor"] if m["tipo"] == "USO" else m["valor"] for m in fondo["movimientos"]]
    assert fondo["saldo"] == sum(firmados) == 12_500
    # Un aporte por cuenta de cobro facturada y el rendimiento; el uso rechazado no aparece.
    assert {m["tipo"] for m in fondo["movimientos"]} == {"APORTE", "RENDIMIENTO"}


async def test_fondo_valida_fechas_y_acepta_ajuste_a_la_baja(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    c = await _conjunto(cliente, escenario)
    admin = c.admin.encabezados(c.id)
    hoy = _hoy()
    url = "/api/v1/cartera/fondo/movimientos"

    def movimiento(tipo: str, valor: int, fecha: date) -> dict[str, str]:
        return {
            "tipo": tipo,
            "valor": str(valor),
            "fecha": fecha.isoformat(),
            "descripcion": "Movimiento de prueba",
        }

    futura = await cliente.post(
        url, headers=admin, data=movimiento("RENDIMIENTO", 100, hoy + timedelta(days=1))
    )
    assert (futura.status_code, futura.json()["codigo"]) == (422, "FECHA_FUTURA")
    antigua = await cliente.post(
        url, headers=admin, data=movimiento("RENDIMIENTO", 100, hoy - timedelta(days=366))
    )
    assert (antigua.status_code, antigua.json()["codigo"]) == (422, "FECHA_MUY_ANTIGUA")
    rendimiento = await cliente.post(
        url, headers=admin, data=movimiento("RENDIMIENTO", 1_000, hoy - timedelta(days=365))
    )
    assert rendimiento.status_code == 201, rendimiento.text

    # Solo el ajuste admite valores negativos.
    negativo = await cliente.post(url, headers=admin, data=movimiento("RENDIMIENTO", -100, hoy))
    assert negativo.json()["codigo"] == "VALOR_INVALIDO"
    sin_soporte = await cliente.post(url, headers=admin, data=movimiento("AJUSTE", -300, hoy))
    assert (sin_soporte.status_code, sin_soporte.json()["codigo"]) == (422, "SOPORTE_REQUERIDO")
    soporte = {"soporte": ("nota.pdf", b"%PDF-1.4 nota contable", "application/pdf")}
    excesivo = await cliente.post(
        url, headers=admin, data=movimiento("AJUSTE", -5_000, hoy), files=soporte
    )
    assert (excesivo.status_code, excesivo.json()["codigo"]) == (409, "FONDO_INSUFICIENTE")
    ajuste = await cliente.post(
        url, headers=admin, data=movimiento("AJUSTE", -300, hoy), files=soporte
    )
    assert ajuste.status_code == 201, ajuste.text
    assert ajuste.json()["valor"] == -300
    fondo = (await cliente.get("/api/v1/cartera/fondo", headers=admin)).json()
    assert fondo["saldo"] == 700


async def test_cuenta_de_cobro_llega_a_propietario_y_arrendatario_con_estado_de_entrega(
    cliente: httpx.AsyncClient,
    escenario: Escenario,
    dependencias: Dependencias,
    enviador: EnviadorEnMemoria,
) -> None:
    c = await _conjunto(cliente, escenario)
    arrendatario = escenario.con_consentimiento(escenario.persona(), c.politica)
    escenario.consultar(
        "INSERT INTO membresias (usuario_id, conjunto_id, unidad_id, rol, tipo_residente, "
        "reside_en_unidad, fecha_fin) VALUES (%s, %s, %s, 'RESIDENT', 'ARRENDATARIO', true, "
        "current_date + 365) RETURNING id",
        (arrendatario.id, c.id, c.unidad),
    )
    await _facturar(cliente, c)
    await relevar_documentos(dependencias)
    from app.main import despachar_cola  # noqa: PLC0415

    await despachar_cola(dependencias)
    con_pdf = {
        destinatario
        for (destinatario, _, _), adjuntos in zip(enviador.enviados, enviador.adjuntos, strict=True)
        if any(nombre.endswith(".pdf") for nombre in adjuntos)
    }
    assert {c.residente.email, arrendatario.email, c.vecino.email} <= con_pdf

    admin = c.admin.encabezados(c.id)
    documentos = (await cliente.get("/api/v1/cartera/documentos", headers=admin)).json()
    cuentas = (await cliente.get("/api/v1/cartera/cuentas", headers=admin)).json()
    de_la_unidad = next(cuenta["id"] for cuenta in cuentas if cuenta["unidadId"] == str(c.unidad))
    documento = next(d for d in documentos if d["entidadId"] == de_la_unidad)
    envios = {e["destinatario"]: e for e in documento["envios"]}
    assert set(envios) == {c.residente.email, arrendatario.email}
    assert {e["estado"] for e in envios.values()} == {"ENVIADO"}
    assert all(e["enviadoEn"] for e in envios.values())


async def _cuenta_vencida(
    cliente: httpx.AsyncClient,
    escenario: Escenario,
    dependencias: Dependencias,
    dias_vencida: int,
) -> tuple[Conjunto, dict[str, object]]:
    """Cuenta del residente vencida hace ``dias_vencida`` días, con 2 % mensual de mora y los
    intereses ya liquidados por la tarea diaria."""
    c = await _conjunto(cliente, escenario)
    await _tasa_referencia(cliente, c.super_admin)
    await _facturar(cliente, c)
    hoy = _hoy()
    escenario.consultar(
        "WITH c AS (UPDATE cuentas_cobro SET fecha_emision = %s, fecha_vencimiento = %s "
        "WHERE conjunto_id = %s RETURNING 1) SELECT count(*) FROM c",
        (hoy - timedelta(days=dias_vencida + 10), hoy - timedelta(days=dias_vencida), c.id),
    )
    escenario.consultar(
        "INSERT INTO tasas_mora (conjunto_id, tasa_mensual, vigente_desde, registrada_por_id) "
        "VALUES (%s, 2.0, %s, %s) RETURNING id",
        (c.id, inicio_periodo(periodo_de(hoy - timedelta(days=dias_vencida + 30))), c.admin.id),
    )
    await _liquidar(dependencias, hoy)
    cuenta = (await _estado(cliente, c, c.unidad))["cuentas"][0]  # type: ignore[index]
    assert cuenta["valorInteresMora"] > 0
    return c, cuenta


async def _aprobar(cliente: httpx.AsyncClient, c: Conjunto, pago_id: object) -> None:
    respuesta = await cliente.post(
        f"/api/v1/cartera/pagos/{pago_id}/aprobacion", headers=c.admin.encabezados(c.id), json={}
    )
    assert respuesta.status_code == 200, respuesta.text


async def test_pago_a_tiempo_aprobado_tarde_no_cobra_mora(
    cliente: httpx.AsyncClient, escenario: Escenario, dependencias: Dependencias
) -> None:
    c, cuenta = await _cuenta_vencida(cliente, escenario, dependencias, 20)
    vencimiento = date.fromisoformat(str(cuenta["fechaVencimiento"]))
    pago = await _comprobante(
        cliente, c, int(cuenta["valorCapital"]), fecha=vencimiento - timedelta(days=2)
    )
    await _aprobar(cliente, c, pago["id"])
    estado = await _estado(cliente, c, c.unidad)
    assert estado["saldoPendiente"] == 0
    [final] = estado["cuentas"]  # type: ignore[misc]
    assert (final["estado"], final["valorInteresMora"]) == ("PAGADA", 0)


async def test_pago_con_fecha_en_un_mes_cerrado_reduce_su_mora(
    cliente: httpx.AsyncClient, escenario: Escenario, dependencias: Dependencias
) -> None:
    c, cuenta = await _cuenta_vencida(cliente, escenario, dependencias, 75)
    capital = int(cuenta["valorCapital"])
    vencimiento = date.fromisoformat(str(cuenta["fechaVencimiento"]))
    # Pagó el capital 10 días después del vencimiento, en un mes que la tarea ya cerró.
    pago = await _comprobante(
        cliente, c, capital, fecha=vencimiento + timedelta(days=10), referencia="TRF-ATRASO"
    )
    await _aprobar(cliente, c, pago["id"])
    [final] = (await _estado(cliente, c, c.unidad))["cuentas"]  # type: ignore[misc]
    # Solo se causan los 10 días de mora (2 % mensual), no los 75.
    assert 0 < final["valorInteresMora"] <= capital * 0.02 * 11 / 28
    meses = await _intereses_por_mes(cliente, c, str(cuenta["id"]))
    assert sum(int(m["valor"]) for m in meses.values()) == final["valorInteresMora"]  # type: ignore[call-overload]


async def test_pago_wompi_en_curso_no_se_anula_al_vencer_el_enlace(
    cliente: httpx.AsyncClient,
    escenario: Escenario,
    wompi: PasarelaWompiEnMemoria,
    dependencias: Dependencias,
) -> None:
    c = await _conjunto(cliente, escenario)
    await _facturar(cliente, c)
    enlace = await cliente.post(
        "/api/v1/cartera/pagos/wompi",
        headers=c.residente.encabezados(c.id),
        json={"unidadId": str(c.unidad)},
    )
    pago = enlace.json()["pago"]
    referencia = str(
        escenario.consultar(
            "SELECT referencia_pasarela FROM pagos_cuota WHERE id = %s", (pago["id"],)
        )
    )
    pendiente = TransaccionWompi(
        id="tx-cuota-pse",
        estado=EstadoTransaccion.PENDING,
        referencia=referencia,
        monto_centavos=60_600_000,
        metodo="PSE",
    )
    wompi.transacciones[pendiente.id] = pendiente
    respuesta = await cliente.post(
        f"/api/v1/webhooks/wompi/{c.id}", json=evento_wompi(pendiente, SECRETOS["secretoEventos"])
    )
    assert respuesta.status_code == 200, respuesta.text
    # El enlace vence mientras el banco confirma: la tarea no anula el pago.
    escenario.consultar(
        "UPDATE pagos_cuota SET creado_en = now() - interval '2 days' WHERE id = %s RETURNING id",
        (pago["id"],),
    )
    await ejecutar_tareas_periodicas(dependencias)
    assert (
        escenario.consultar("SELECT estado FROM pagos_cuota WHERE id = %s", (pago["id"],))
        == "PENDIENTE_PASARELA"
    )
    aprobada = TransaccionWompi(
        id=pendiente.id,
        estado=EstadoTransaccion.APPROVED,
        referencia=referencia,
        monto_centavos=60_600_000,
        metodo="PSE",
    )
    wompi.transacciones[aprobada.id] = aprobada
    respuesta = await cliente.post(
        f"/api/v1/webhooks/wompi/{c.id}", json=evento_wompi(aprobada, SECRETOS["secretoEventos"])
    )
    assert respuesta.status_code == 200, respuesta.text
    assert (await _estado(cliente, c, c.unidad))["saldoPendiente"] == 0


async def test_tasa_de_referencia_que_contiene_otra_es_un_traslape(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    super_admin = escenario.persona(super_admin=True, mfa=True)
    escenario.acepta(super_admin, escenario.politica(super_admin))
    base = date(2031, 2, 1)

    async def registrar(desde: date, hasta: date) -> httpx.Response:
        return await cliente.post(
            "/api/v1/plataforma/tasas-referencia",
            headers=super_admin.encabezados(),
            json={
                "vigenteDesde": desde.isoformat(),
                "vigenteHasta": hasta.isoformat(),
                "interesBancarioCorrienteEa": "25.0",
                "tasaUsuraEa": "37.5",
                "fuente": "Certificación de pruebas",
            },
        )

    assert (await registrar(base, date(2031, 2, 28))).status_code == 201
    contiene = await registrar(date(2031, 1, 1), date(2031, 3, 31))
    assert contiene.status_code == 409
    assert contiene.json()["codigo"] == "VIGENCIA_TRASLAPADA"
