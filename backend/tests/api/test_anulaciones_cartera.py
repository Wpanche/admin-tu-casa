"""Anulación de pagos aprobados y de cuentas de cobro, y refacturación (README, sección 6.4)."""

from collections import defaultdict
from datetime import date, timedelta
from uuid import UUID

import httpx

from app.api.deps import Dependencias
from app.domain.cartera import periodo_de
from app.domain.contabilidad import HechoContable, LibroContable, construir_libro
from app.domain.enums import CuentaBase, OrigenMapeo, Rol, TipoHechoContable
from app.domain.puertos import EstadoTransaccion, TransaccionWompi
from app.domain.transparencia import MapeoContable
from app.infrastructure.repositories.postgres import UnidadDeTrabajoPostgres
from app.main import relevar_documentos
from tests.api.test_cartera import (
    PDF,
    SECRETOS,
    Conjunto,
    _aprobar,
    _comprobante,
    _conjunto,
    _cuenta_vencida,
    _estado,
    _facturar,
    _hoy,
    _liquidar,
)
from tests.conftest import Escenario, Persona
from tests.dobles import AlmacenEnMemoria, PasarelaWompiEnMemoria, evento_wompi
from tests.pdf_texto import normalizado, texto_pdf

_ZONA = "America/Bogota"
MOTIVO = "Se registró en la unidad equivocada"


def _mes_anterior() -> str:
    return periodo_de(_hoy().replace(day=1) - timedelta(days=1))


def _organo(escenario: Escenario, c: Conjunto, rol: Rol) -> Persona:
    persona = escenario.con_consentimiento(escenario.persona(mfa=True), c.politica)
    acta = escenario.documento(c.id, c.super_admin)
    escenario.consultar(
        "INSERT INTO membresias (usuario_id, conjunto_id, rol, acta_documento_id) "
        "VALUES (%s, %s, %s, %s) RETURNING id",
        (persona.id, c.id, str(rol), acta),
    )
    return persona


async def _anular_pago(
    cliente: httpx.AsyncClient,
    c: Conjunto,
    pago_id: object,
    motivo: str = MOTIVO,
    persona: Persona | None = None,
    devolucion: date | None = None,
    soporte: bool = False,
) -> httpx.Response:
    datos = {"motivo": motivo}
    if devolucion is not None:
        datos["devolucionFecha"] = devolucion.isoformat()
    return await cliente.post(
        f"/api/v1/cartera/pagos/{pago_id}/anulacion",
        headers=(persona or c.admin).encabezados(c.id),
        data=datos,
        files={"soporte": ("devolucion.pdf", PDF, "application/pdf")} if soporte else None,
    )


async def _anular_cuenta(
    cliente: httpx.AsyncClient,
    c: Conjunto,
    cuenta_id: object,
    motivo: str = MOTIVO,
    persona: Persona | None = None,
) -> httpx.Response:
    return await cliente.post(
        f"/api/v1/cartera/cuentas/{cuenta_id}/anulacion",
        headers=(persona or c.admin).encabezados(c.id),
        json={"motivo": motivo},
    )


async def _efectivo(cliente: httpx.AsyncClient, c: Conjunto, monto: int) -> dict[str, object]:
    respuesta = await cliente.post(
        "/api/v1/cartera/pagos/efectivo",
        headers=c.admin.encabezados(c.id),
        json={
            "unidadId": str(c.unidad),
            "monto": monto,
            "fechaPago": _hoy().isoformat(),
            "confirmarDuplicado": True,
        },
    )
    assert respuesta.status_code == 201, respuesta.text
    pago: dict[str, object] = respuesta.json()
    return pago


async def _cuentas(cliente: httpx.AsyncClient, c: Conjunto) -> list[dict[str, object]]:
    respuesta = await cliente.get(
        "/api/v1/cartera/cuentas",
        headers=c.admin.encabezados(c.id),
        params={"unidadId": str(c.unidad)},
    )
    assert respuesta.status_code == 200, respuesta.text
    cuentas: list[dict[str, object]] = respuesta.json()
    return cuentas


async def _estado_admin(cliente: httpx.AsyncClient, c: Conjunto, unidad: UUID) -> dict[str, object]:
    respuesta = await cliente.get(
        f"/api/v1/cartera/unidades/{unidad}/estado-cuenta", headers=c.admin.encabezados(c.id)
    )
    assert respuesta.status_code == 200, respuesta.text
    estado: dict[str, object] = respuesta.json()
    return estado


def _auditoria(escenario: Escenario, accion: str, entidad_id: object) -> object:
    return escenario.consultar(
        "SELECT datos FROM audit_log WHERE accion = %s AND entidad_id = %s",
        (accion, str(entidad_id)),
    )


def _avisos(escenario: Escenario, persona: Persona, tipo: str) -> int:
    return int(
        escenario.consultar(
            "SELECT count(*) FROM notificaciones WHERE usuario_id = %s AND tipo = %s",
            (persona.id, tipo),
        )
    )


async def test_anular_pago_revierte_saldos_avisa_y_marca_el_recibo(  # noqa: PLR0915
    cliente: httpx.AsyncClient,
    escenario: Escenario,
    dependencias: Dependencias,
    almacen: AlmacenEnMemoria,
) -> None:
    c = await _conjunto(cliente, escenario)
    consejero = _organo(escenario, c, Rol.CONSEJO)
    revisor = _organo(escenario, c, Rol.REVISOR_FISCAL)
    admin = c.admin.encabezados(c.id)
    residente = c.residente.encabezados(c.id)
    await _facturar(cliente, c)
    pago = await _comprobante(cliente, c, 606_000)
    # Un pago en revisión no se anula: se rechaza.
    en_revision = await _anular_pago(cliente, c, pago["id"])
    assert (en_revision.status_code, en_revision.json()["codigo"]) == (409, "PAGO_NO_ANULABLE")
    await _aprobar(cliente, c, pago["id"])
    assert (await _estado(cliente, c, c.unidad))["saldoPendiente"] == 0

    # Paz y salvo emitido hoy: la anulación lo vuelve falso.
    solicitud = await cliente.post(
        "/api/v1/cartera/certificados",
        headers=residente,
        json={"unidadId": str(c.unidad), "tipo": "PAZ_Y_SALVO"},
    )
    assert solicitud.status_code == 201, solicitud.text
    emitido = await cliente.post(
        f"/api/v1/cartera/certificados/{solicitud.json()['id']}/aprobacion", headers=admin
    )
    codigo = emitido.json()["codigoVerificacion"]

    # Solo el ADMIN anula, y con un motivo de verdad.
    for persona in (c.residente, consejero, revisor):
        prohibido = await _anular_pago(cliente, c, pago["id"], persona=persona)
        assert prohibido.status_code == 403
    corto = await _anular_pago(cliente, c, pago["id"], motivo="error")
    assert (corto.status_code, corto.json()["codigo"]) == (422, "MOTIVO_REQUERIDO")

    anulado = await _anular_pago(cliente, c, pago["id"])
    assert anulado.status_code == 200, anulado.text
    cuerpo = anulado.json()
    assert cuerpo["estado"] == "ANULADO"
    assert cuerpo["recibo"] is not None
    assert cuerpo["motivoAnulacion"] == MOTIVO
    assert cuerpo["anuladoEn"] is not None
    assert cuerpo["saldoAFavor"] == 0
    repetido = await _anular_pago(cliente, c, pago["id"])
    assert (repetido.status_code, repetido.json()["codigo"]) == (409, "YA_ANULADO")

    # La cuenta vuelve a deber lo que el pago cubría.
    estado = await _estado(cliente, c, c.unidad)
    assert estado["saldoPendiente"] == 606_000
    assert estado["saldoAFavor"] == 0
    [cuenta] = estado["cuentas"]  # type: ignore[misc]
    assert (cuenta["estado"], cuenta["capitalPagado"]) == ("PENDIENTE", 0)
    aplicaciones = (
        await cliente.get(f"/api/v1/cartera/pagos/{pago['id']}/aplicaciones", headers=residente)
    ).json()
    assert aplicaciones and all(a["revertidaEn"] for a in aplicaciones)
    # El residente ve el pago anulado y el motivo.
    visto = (await cliente.get(f"/api/v1/cartera/pagos/{pago['id']}", headers=residente)).json()
    assert (visto["estado"], visto["motivoAnulacion"]) == ("ANULADO", MOTIVO)

    # Auditoría, aviso al consejo y a la revisoría fiscal, certificado anulado.
    datos = _auditoria(escenario, "ANULAR_PAGO_CUOTA", pago["id"])
    assert isinstance(datos, dict)
    assert (datos["motivo"], datos["aplicacionesRevertidas"]) == (MOTIVO, 606_000)
    assert _avisos(escenario, consejero, "PAGO_ANULADO") == 1
    assert _avisos(escenario, revisor, "PAGO_ANULADO") == 1
    publico = await cliente.get(f"/api/v1/publico/certificados/{codigo}")
    assert publico.json()["estado"] == "ANULADO"

    # El recibo tiene una versión nueva con la marca de anulación (la primera no se toca).
    await relevar_documentos(dependencias)
    versiones = escenario.consultar(
        "SELECT count(*) FROM documentos_generados WHERE tipo = 'RECIBO_PAGO' AND entidad_id = %s",
        (pago["id"],),
    )
    assert versiones == 2
    descarga = await cliente.get(f"/api/v1/cartera/pagos/{pago['id']}/recibo", headers=residente)
    llave = descarga.json()["url"].removeprefix("https://almacen-de-pruebas.invalid/")
    texto = normalizado(texto_pdf(almacen.objetos[llave.split("?", 1)[0]][0]))
    assert "ANULADO" in texto
    assert MOTIVO in texto

    # La anulación cuenta para la señal de anulaciones repetidas de quien anuló.
    assert (
        escenario.consultar("SELECT anulado_por_id FROM pagos_cuota WHERE id = %s", (pago["id"],))
        == c.admin.id
    )


async def test_anular_pago_quita_su_saldo_a_favor_y_aplica_el_de_otros_pagos(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    c = await _conjunto(cliente, escenario)
    await _facturar(cliente, c)
    # Paga de más: 394.000 quedan como saldo a favor y cubren la cuenta del mes anterior.
    pago = await _comprobante(cliente, c, 1_000_000)
    await _aprobar(cliente, c, pago["id"])
    assert (await _estado(cliente, c, c.unidad))["saldoAFavor"] == 394_000
    anterior = await cliente.post(
        "/api/v1/cartera/facturacion",
        headers=c.admin.encabezados(c.id),
        json={"periodo": _mes_anterior()},
    )
    assert anterior.status_code == 200, anterior.text
    estado = await _estado(cliente, c, c.unidad)
    assert (estado["saldoPendiente"], estado["saldoAFavor"]) == (606_000 - 394_000, 0)

    # Otro pago deja saldo a favor; al anular el primero, la deuda que reaparece lo consume.
    otro = await _efectivo(cliente, c, 300_000)
    assert otro["estado"] == "APROBADO"
    estado = await _estado(cliente, c, c.unidad)
    assert (estado["saldoPendiente"], estado["saldoAFavor"]) == (0, 88_000)
    anulado = await _anular_pago(cliente, c, pago["id"])
    assert anulado.status_code == 200, anulado.text
    estado = await _estado(cliente, c, c.unidad)
    assert estado["saldoAFavor"] == 0
    assert estado["saldoPendiente"] == 2 * 606_000 - 300_000
    assert all(c_["estado"] != "PAGADA" for c_ in estado["cuentas"])  # type: ignore[attr-defined]
    datos = _auditoria(escenario, "ANULAR_PAGO_CUOTA", pago["id"])
    assert isinstance(datos, dict)
    assert datos["saldoAFavorReaplicado"] == 88_000


async def test_anular_pago_wompi_exige_devolucion_e_ignora_el_evento_tardio(
    cliente: httpx.AsyncClient,
    escenario: Escenario,
    wompi: PasarelaWompiEnMemoria,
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
    transaccion = TransaccionWompi(
        id="tx-anulada-1",
        estado=EstadoTransaccion.APPROVED,
        referencia=referencia,
        monto_centavos=60_600_000,
        metodo="PSE",
    )
    wompi.transacciones[transaccion.id] = transaccion
    evento = evento_wompi(transaccion, SECRETOS["secretoEventos"])
    assert (await cliente.post(f"/api/v1/webhooks/wompi/{c.id}", json=evento)).status_code == 200
    assert (await _estado(cliente, c, c.unidad))["saldoPendiente"] == 0

    sin_devolucion = await _anular_pago(cliente, c, pago["id"])
    assert (sin_devolucion.status_code, sin_devolucion.json()["codigo"]) == (
        422,
        "DEVOLUCION_REQUERIDA",
    )
    sin_soporte = await _anular_pago(cliente, c, pago["id"], devolucion=_hoy())
    assert sin_soporte.json()["codigo"] == "DEVOLUCION_REQUERIDA"
    futura = await _anular_pago(
        cliente, c, pago["id"], devolucion=_hoy() + timedelta(days=1), soporte=True
    )
    assert (futura.status_code, futura.json()["codigo"]) == (422, "FECHA_FUTURA")
    anulado = await _anular_pago(cliente, c, pago["id"], devolucion=_hoy(), soporte=True)
    assert anulado.status_code == 200, anulado.text
    assert anulado.json()["devolucionFecha"] == _hoy().isoformat()
    assert anulado.json()["tieneSoporteAnulacion"] is True
    soporte = await cliente.get(
        f"/api/v1/cartera/pagos/{pago['id']}/soporte-anulacion",
        headers=c.admin.encabezados(c.id),
    )
    assert soporte.status_code == 200, soporte.text

    # El mismo evento de Wompi llega de nuevo: el pago anulado no se vuelve a aprobar.
    assert (await cliente.post(f"/api/v1/webhooks/wompi/{c.id}", json=evento)).status_code == 200
    final = await cliente.get(
        f"/api/v1/cartera/pagos/{pago['id']}", headers=c.residente.encabezados(c.id)
    )
    assert final.json()["estado"] == "ANULADO"
    assert (await _estado(cliente, c, c.unidad))["saldoPendiente"] == 606_000


async def test_anular_pago_del_extracto_libera_el_movimiento(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    c = await _conjunto(cliente, escenario)
    await _facturar(cliente, c)
    pago = await _comprobante(cliente, c, 606_000)
    movimiento = escenario.consultar(
        "WITH i AS (INSERT INTO importaciones_extracto (conjunto_id, formato, banco, archivo_id, "
        "lineas, nuevas, conciliadas, importado_por_id, importado_en) SELECT %s, 'GENERICO_CSV', "
        "'Banco', comprobante_archivo_id, 1, 1, 0, %s, now() FROM pagos_cuota WHERE id = %s "
        "RETURNING id) INSERT INTO movimientos_bancarios (conjunto_id, importacion_id, fecha, "
        "valor, descripcion, banco, formato, huella, naturaleza) SELECT %s, i.id, %s, 606000, "
        "'Transferencia', 'Banco', 'GENERICO_CSV', 'huella-anulacion', 'CREDITO' FROM i "
        "RETURNING id",
        (c.id, c.admin.id, pago["id"], c.id, _hoy()),
    )
    aprobado = await cliente.post(
        f"/api/v1/cartera/pagos/{pago['id']}/aprobacion",
        headers=c.admin.encabezados(c.id),
        json={"movimientoId": str(movimiento)},
    )
    assert aprobado.status_code == 200, aprobado.text
    anulado = await _anular_pago(cliente, c, pago["id"])
    assert anulado.status_code == 200, anulado.text
    assert anulado.json()["movimientoBancarioId"] is None
    assert (
        escenario.consultar(
            "SELECT conciliado FROM movimientos_bancarios WHERE id = %s", (movimiento,)
        )
        is False
    )


async def test_anular_cuenta_reaplica_lo_pagado_libera_cargos_y_reversa_el_fondo(  # noqa: PLR0915
    cliente: httpx.AsyncClient, escenario: Escenario, dependencias: Dependencias
) -> None:
    c = await _conjunto(cliente, escenario)
    consejero = _organo(escenario, c, Rol.CONSEJO)
    admin = c.admin.encabezados(c.id)
    anterior = await cliente.post(
        "/api/v1/cartera/facturacion", headers=admin, json={"periodo": _mes_anterior()}
    )
    assert anterior.status_code == 200, anterior.text
    # Una multa en firme entra en la cuenta del mes actual.
    proceso = escenario.consultar(
        "WITH k AS (INSERT INTO conductas_sancionables (conjunto_id, nombre, articulo, "
        "organo_decisor, valor_multa) VALUES (%s, 'Ruido', 'Art. 1', 'CONSEJO', 50000) "
        "RETURNING id) INSERT INTO procesos_sancion (conjunto_id, anio, numero, unidad_id, "
        "conducta_id, conducta, articulo, organo_decisor, hechos, origen, estado, valor_multa, "
        "en_firme_en, abierto_por_id, abierto_en, actualizado_en, multa_conducta, "
        "dias_restriccion_conducta) SELECT %s, 2026, 1, %s, k.id, 'Ruido', 'Art. 1', "
        "'CONSEJO', 'Ruido en la noche', 'ADMIN', 'EN_FIRME', 50000, now(), %s, now(), now(), "
        "50000, 0 FROM k RETURNING id",
        (c.id, c.id, c.unidad, c.admin.id),
    )
    await _facturar(cliente, c)
    cuentas = sorted(await _cuentas(cliente, c), key=lambda x: str(x["periodo"]))
    vieja, actual = cuentas
    assert actual["valorCapital"] == 606_000 + 50_000
    fondo_antes = (await cliente.get("/api/v1/cartera/fondo", headers=admin)).json()["saldo"]

    # El pago cubre la cuenta más antigua; anularla lo libera y cubre la del mes actual.
    pago = await _comprobante(cliente, c, 606_000)
    await _aprobar(cliente, c, pago["id"])
    prohibido = await _anular_cuenta(cliente, c, vieja["id"], persona=consejero)
    assert prohibido.status_code == 403
    corto = await _anular_cuenta(cliente, c, vieja["id"], motivo="  no  ")
    assert corto.json()["codigo"] == "MOTIVO_REQUERIDO"
    anulada = await _anular_cuenta(cliente, c, vieja["id"])
    assert anulada.status_code == 200, anulada.text
    assert (anulada.json()["estado"], anulada.json()["saldoPendiente"]) == ("ANULADA", 0)
    assert anulada.json()["motivoAnulacion"] == MOTIVO
    repetida = await _anular_cuenta(cliente, c, vieja["id"])
    assert (repetida.status_code, repetida.json()["codigo"]) == (409, "YA_ANULADA")

    estado = await _estado(cliente, c, c.unidad)
    assert estado["saldoAFavor"] == 0
    assert estado["saldoPendiente"] == 50_000
    por_id = {x["id"]: x for x in estado["cuentas"]}  # type: ignore[attr-defined]
    assert por_id[actual["id"]]["capitalPagado"] == 606_000
    detalle = (await cliente.get(f"/api/v1/cartera/cuentas/{vieja['id']}", headers=admin)).json()
    assert all(a["revertidaEn"] for a in detalle["aplicaciones"])
    # El aporte de la cuenta anulada sale del fondo con un ajuste fechado hoy.
    fondo = (await cliente.get("/api/v1/cartera/fondo", headers=admin)).json()
    assert fondo["saldo"] == fondo_antes - 6_000
    assert fondo["movimientos"][0]["tipo"] == "AJUSTE"
    assert _avisos(escenario, consejero, "CUENTA_COBRO_ANULADA") == 1
    datos = _auditoria(escenario, "ANULAR_CUENTA_COBRO", vieja["id"])
    assert isinstance(datos, dict)
    assert (datos["liberadoASaldoAFavor"], datos["saldoAFavorReaplicado"]) == (606_000, 606_000)

    # Anular la cuenta del mes libera la multa para la refacturación.
    await _anular_cuenta(cliente, c, actual["id"])
    assert (
        escenario.consultar(
            "SELECT cuenta_cobro_id FROM procesos_sancion WHERE id = %s", (proceso,)
        )
        is None
    )
    # La facturación del conjunto no vuelve a crear la cuenta anulada: eso es refacturar.
    repetida_facturacion = await _facturar(cliente, c)
    assert repetida_facturacion["creadas"] == 0
    nueva = await cliente.post(
        f"/api/v1/cartera/cuentas/{actual['id']}/refacturacion", headers=admin, json={}
    )
    assert nueva.status_code == 201, nueva.text
    assert nueva.json()["numero"] != actual["numero"]
    assert nueva.json()["refacturaDeId"] == actual["id"]
    assert nueva.json()["valorCapital"] == 606_000 + 50_000
    # Lo pagado (liberado de nuevo) cubre la cuenta nueva, menos la multa.
    assert nueva.json()["saldoPendiente"] == 50_000
    assert escenario.consultar(
        "SELECT cuenta_cobro_id FROM procesos_sancion WHERE id = %s", (proceso,)
    ) == UUID(nueva.json()["id"])
    otra_vez = await cliente.post(
        f"/api/v1/cartera/cuentas/{actual['id']}/refacturacion", headers=admin, json={}
    )
    assert (otra_vez.status_code, otra_vez.json()["codigo"]) == (409, "CUENTA_YA_REFACTURADA")
    vigente = await cliente.post(
        f"/api/v1/cartera/cuentas/{nueva.json()['id']}/refacturacion", headers=admin, json={}
    )
    assert vigente.json()["codigo"] == "CUENTA_NO_ANULADA"
    residente = await cliente.post(
        f"/api/v1/cartera/cuentas/{actual['id']}/refacturacion",
        headers=c.residente.encabezados(c.id),
        json={},
    )
    assert residente.status_code == 403
    # Un periodo de hace más de un mes no se refactura.
    escenario.consultar(
        "UPDATE cuentas_cobro SET periodo = %s WHERE id = %s RETURNING id",
        (periodo_de(_hoy().replace(day=1) - timedelta(days=70)), vieja["id"]),
    )
    vieja_otra = await cliente.post(
        f"/api/v1/cartera/cuentas/{vieja['id']}/refacturacion", headers=admin, json={}
    )
    assert (vieja_otra.status_code, vieja_otra.json()["codigo"]) == (422, "PERIODO_NO_PERMITIDO")

    # El residente ve la cuenta anulada (con su motivo) y su PDF tiene la marca.
    await relevar_documentos(dependencias)
    visto = await cliente.get(
        f"/api/v1/cartera/cuentas/{vieja['id']}", headers=c.residente.encabezados(c.id)
    )
    assert (visto.json()["cuenta"]["estado"], visto.json()["cuenta"]["motivoAnulacion"]) == (
        "ANULADA",
        MOTIVO,
    )
    # Un pago no puede elegir una cuenta anulada.
    elegida = await cliente.post(
        "/api/v1/cartera/pagos/comprobante",
        headers=c.residente.encabezados(c.id),
        data={
            "unidadId": str(c.unidad),
            "monto": "1000",
            "fechaPago": _hoy().isoformat(),
            "metodo": "TRANSFERENCIA",
            "referencia": "TRF-ANULADA",
            "cuentaCobroId": str(vieja["id"]),
        },
        files={"archivo": ("comprobante.pdf", PDF, "application/pdf")},
    )
    assert (elegida.status_code, elegida.json()["codigo"]) == (409, "CUENTA_ANULADA")


def _mapeos(hechos: list[HechoContable]) -> list[MapeoContable]:
    mapeos = [
        MapeoContable(OrigenMapeo.CUENTA_BASE, b.value, f"1{i:03d}", None)
        for i, b in enumerate(CuentaBase)
    ]
    conceptos = {h.clave for h in hechos if h.clave and "CAUSACION" in h.tipo.value}
    mapeos += [MapeoContable(OrigenMapeo.CONCEPTO_COBRO, k, "4170", None) for k in conceptos]
    return mapeos


def _meses(desde: date, hasta: date) -> list[tuple[str, date, date]]:
    meses = []
    mes = desde.replace(day=1)
    while mes <= hasta:
        siguiente = (mes + timedelta(days=32)).replace(day=1)
        meses.append((periodo_de(mes), mes, siguiente - timedelta(days=1)))
        mes = siguiente
    return meses


async def _hechos(
    dependencias: Dependencias, conjunto: UUID, desde: date, hasta: date
) -> list[HechoContable]:
    async with dependencias.pool.connection() as conexion:
        uow = UnidadDeTrabajoPostgres(conexion)
        return list(await uow.contabilidad.hechos(conjunto, desde, hasta, _ZONA))


def _ordenados(hechos: list[HechoContable]) -> list[tuple[object, ...]]:
    return sorted(
        (h.tipo, str(h.documento_id), h.fecha, h.valor, h.aplicado, h.clave) for h in hechos
    )


def _cuadre(libros: list[LibroContable]) -> dict[CuentaBase, int]:
    """Saldo neto (débitos menos créditos) de cada cuenta base en los libros, verificando que
    cada asiento cuadre."""
    puc = {f"1{i:03d}": b for i, b in enumerate(CuentaBase)}
    neto: dict[CuentaBase, int] = defaultdict(int)
    for libro in libros:
        assert not libro.faltantes
        for asiento in libro.asientos:
            assert asiento.cuadrado, asiento
            for linea in asiento.lineas:
                if linea.cuenta in puc:
                    neto[puc[linea.cuenta]] += linea.debito - linea.credito
    return neto


async def _libros(
    dependencias: Dependencias, conjunto: UUID, meses: list[tuple[str, date, date]]
) -> list[LibroContable]:
    libros = []
    for periodo, desde, hasta in meses:
        hechos = await _hechos(dependencias, conjunto, desde, hasta)
        libros.append(construir_libro(periodo, hechos, _mapeos(hechos)))
    return libros


async def _verificar_saldos_contables(
    cliente: httpx.AsyncClient,
    c: Conjunto,
    dependencias: Dependencias,
    meses: list[tuple[str, date, date]],
) -> None:
    neto = _cuadre(await _libros(dependencias, c.id, meses))
    saldos = [await _estado_admin(cliente, c, u) for u in (c.unidad, c.unidad_vecino)]
    assert neto[CuentaBase.CARTERA] == sum(int(str(s["saldoPendiente"])) for s in saldos)
    assert -neto[CuentaBase.SALDO_A_FAVOR] == sum(int(str(s["saldoAFavor"])) for s in saldos)


async def test_anular_pago_reversa_en_su_mes_sin_cambiar_los_meses_anteriores(
    cliente: httpx.AsyncClient, escenario: Escenario, dependencias: Dependencias
) -> None:
    """El reverso va en el mes de la anulación; los meses anteriores (quizá exportados) se
    reconstruyen idénticos aunque la mora de los meses cerrados cambie; cada asiento cuadra y
    la cartera y el saldo a favor contables coinciden con los saldos de las cuentas."""
    c, cuenta = await _cuenta_vencida(cliente, escenario, dependencias, 75)
    hoy = _hoy()
    capital = int(str(cuenta["valorCapital"]))
    vencimiento = date.fromisoformat(str(cuenta["fechaVencimiento"]))
    # Pagó el capital 10 días después de vencer: la mora de los meses cerrados se reduce.
    pago = await _comprobante(
        cliente, c, capital, fecha=vencimiento + timedelta(days=10), referencia="TRF-TARDE"
    )
    await _aprobar(cliente, c, pago["id"])
    meses = _meses(hoy - timedelta(days=90), hoy)
    anteriores = {p: _ordenados(await _hechos(dependencias, c.id, d, h)) for p, d, h in meses[:-1]}
    [pagada] = (await _estado(cliente, c, c.unidad))["cuentas"]  # type: ignore[misc]

    anulado = await _anular_pago(cliente, c, pago["id"])
    assert anulado.status_code == 200, anulado.text
    [reabierta] = (await _estado(cliente, c, c.unidad))["cuentas"]  # type: ignore[misc]
    # Sin el pago, la mora vuelve a correr desde el vencimiento.
    assert reabierta["valorInteresMora"] > pagada["valorInteresMora"]
    assert reabierta["estado"] == "VENCIDA"
    ajustes = escenario.consultar(
        "SELECT count(*) FROM ajustes_interes_mora WHERE cuenta_cobro_id = %s", (cuenta["id"],)
    )
    assert ajustes > 0
    await _liquidar(dependencias, hoy)

    # Otro pago con saldo a favor y la cuenta del mes anterior, que se anula el mismo día.
    assert (await _efectivo(cliente, c, 2_000_000))["estado"] == "APROBADO"
    facturada = await cliente.post(
        "/api/v1/cartera/facturacion",
        headers=c.admin.encabezados(c.id),
        json={"periodo": _mes_anterior()},
    )
    assert facturada.status_code == 200, facturada.text
    nueva = next(x for x in await _cuentas(cliente, c) if x["periodo"] == _mes_anterior())
    assert (await _anular_cuenta(cliente, c, nueva["id"])).status_code == 200

    for periodo, desde, hasta in meses[:-1]:
        actuales = _ordenados(await _hechos(dependencias, c.id, desde, hasta))
        assert actuales == anteriores[periodo], f"cambió el libro de {periodo}"
    _, desde, hasta = meses[-1]
    del_mes = await _hechos(dependencias, c.id, desde, hasta)
    tipos = {h.tipo for h in del_mes}
    assert {TipoHechoContable.ANULACION_RECAUDO, TipoHechoContable.ANULACION_CAUSACION} <= tipos
    # La mora de los meses cerrados que reabrió la anulación se reconoce en este mes.
    assert any(
        h.tipo == TipoHechoContable.INTERES and h.documento_id == UUID(str(cuenta["id"]))
        for h in del_mes
    )
    await _verificar_saldos_contables(cliente, c, dependencias, meses)


async def test_anular_cuenta_pagada_el_mes_anterior_reversa_la_aplicacion(
    cliente: httpx.AsyncClient, escenario: Escenario, dependencias: Dependencias
) -> None:
    c = await _conjunto(cliente, escenario)
    await _facturar(cliente, c)
    [cuenta] = await _cuentas(cliente, c)
    pago = await _comprobante(cliente, c, 606_000)
    await _aprobar(cliente, c, pago["id"])
    # El pago se aprobó y se aplicó el mes pasado (y la cuenta se emitió entonces).
    hace = timedelta(days=35)
    escenario.consultar(
        "WITH p AS (UPDATE pagos_cuota SET resuelto_en = resuelto_en - %s, "
        "fecha_pago = fecha_pago - %s WHERE id = %s RETURNING id) "
        "UPDATE aplicaciones_pago SET creada_en = creada_en - %s, fecha = fecha - %s "
        "WHERE pago_id = (SELECT id FROM p) RETURNING id",
        (hace, hace, pago["id"], hace, hace),
    )
    escenario.consultar(
        "UPDATE cuentas_cobro SET fecha_emision = fecha_emision - %s, "
        "fecha_vencimiento = fecha_vencimiento - %s WHERE conjunto_id = %s RETURNING id",
        (hace, hace, c.id),
    )
    hoy = _hoy()
    meses = _meses(hoy - timedelta(days=40), hoy)
    anteriores = {p: _ordenados(await _hechos(dependencias, c.id, d, h)) for p, d, h in meses[:-1]}

    assert (await _anular_cuenta(cliente, c, cuenta["id"])).status_code == 200
    estado = await _estado(cliente, c, c.unidad)
    assert (estado["saldoPendiente"], estado["saldoAFavor"]) == (0, 606_000)
    _, desde, hasta = meses[-1]
    del_mes = await _hechos(dependencias, c.id, desde, hasta)
    [reverso] = [h for h in del_mes if h.tipo == TipoHechoContable.REVERSO_APLICACION]
    assert reverso.valor == 606_000
    await _verificar_saldos_contables(cliente, c, dependencias, meses)

    # Luego se anula el pago: su abono ya era saldo a favor, que sale de la contabilidad.
    anulado = await _anular_pago(cliente, c, pago["id"])
    assert anulado.status_code == 200, anulado.text
    [reverso_pago] = [
        h
        for h in await _hechos(dependencias, c.id, desde, hasta)
        if h.tipo == TipoHechoContable.ANULACION_RECAUDO
    ]
    assert (reverso_pago.valor, reverso_pago.aplicado) == (606_000, 0)
    for periodo, d, h in meses[:-1]:
        assert _ordenados(await _hechos(dependencias, c.id, d, h)) == anteriores[periodo]
    await _verificar_saldos_contables(cliente, c, dependencias, meses)


async def _vista_previa(
    cliente: httpx.AsyncClient, c: Conjunto, cuenta_id: object, persona: Persona | None = None
) -> httpx.Response:
    return await cliente.get(
        f"/api/v1/cartera/cuentas/{cuenta_id}/anulacion/vista-previa",
        headers=(persona or c.admin).encabezados(c.id),
    )


async def test_anular_cuenta_advierte_y_avisa_al_consejo_si_el_fondo_queda_negativo(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    c = await _conjunto(cliente, escenario)
    consejero = _organo(escenario, c, Rol.CONSEJO)
    revisor = _organo(escenario, c, Rol.REVISOR_FISCAL)
    await _facturar(cliente, c)
    [cuenta] = await _cuentas(cliente, c)
    # El fondo tiene los aportes de las dos unidades: 6.000 + 4.000.
    previa = await _vista_previa(cliente, c, cuenta["id"])
    assert previa.status_code == 200, previa.text
    assert previa.json() == {
        "aporteFondo": 6_000,
        "saldoFondo": 10_000,
        "saldoFondoResultante": 4_000,
        "fondoQuedaNegativo": False,
    }
    assert (await _vista_previa(cliente, c, cuenta["id"], consejero)).status_code == 403
    # Un uso del fondo lo deja en 2.000: anular la cuenta lo llevaría a -4.000.
    escenario.consultar(
        "INSERT INTO movimientos_fondo (conjunto_id, tipo, valor, fecha, descripcion, "
        "registrado_en) VALUES (%s, 'AJUSTE', -8000, %s, 'Corrección', now()) RETURNING id",
        (c.id, _hoy()),
    )
    previa = await _vista_previa(cliente, c, cuenta["id"])
    assert (previa.json()["saldoFondoResultante"], previa.json()["fondoQuedaNegativo"]) == (
        -4_000,
        True,
    )

    # Se permite: el aporte nunca se debió. El consejo recibe un aviso con el saldo.
    assert (await _anular_cuenta(cliente, c, cuenta["id"])).status_code == 200
    fondo = await cliente.get("/api/v1/cartera/fondo", headers=c.admin.encabezados(c.id))
    assert fondo.json()["saldo"] == -4_000
    assert _avisos(escenario, consejero, "FONDO_IMPREVISTOS_NEGATIVO") == 1
    assert _avisos(escenario, revisor, "FONDO_IMPREVISTOS_NEGATIVO") == 0
    assert _avisos(escenario, revisor, "CUENTA_COBRO_ANULADA") == 1
    cuerpo = escenario.consultar(
        "SELECT cuerpo FROM notificaciones WHERE usuario_id = %s AND tipo = %s",
        (consejero.id, "FONDO_IMPREVISTOS_NEGATIVO"),
    )
    assert "de $2.000 a -$4.000" in cuerpo
    datos = _auditoria(escenario, "ANULAR_CUENTA_COBRO", cuenta["id"])
    assert isinstance(datos, dict)
    assert (datos["aporteFondoReversado"], datos["saldoFondoResultante"]) == (6_000, -4_000)
    ya = await _vista_previa(cliente, c, cuenta["id"])
    assert (ya.status_code, ya.json()["codigo"]) == (409, "YA_ANULADA")


async def test_anular_cuenta_sin_dejar_el_fondo_negativo_no_avisa_del_fondo(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    c = await _conjunto(cliente, escenario)
    consejero = _organo(escenario, c, Rol.CONSEJO)
    await _facturar(cliente, c)
    [cuenta] = await _cuentas(cliente, c)
    assert (await _anular_cuenta(cliente, c, cuenta["id"])).status_code == 200
    assert _avisos(escenario, consejero, "CUENTA_COBRO_ANULADA") == 1
    assert _avisos(escenario, consejero, "FONDO_IMPREVISTOS_NEGATIVO") == 0


async def test_refacturar_usa_los_valores_de_la_cuenta_anulada(
    cliente: httpx.AsyncClient, escenario: Escenario, dependencias: Dependencias
) -> None:
    """La cuenta nueva sale como si se hubiera facturado bien desde el principio: con la cuota,
    el coeficiente y los conceptos del periodo, aunque hoy hayan cambiado. El libro del mes en
    que se emitió la cuenta anulada (quizá exportado) no cambia."""
    c = await _conjunto(cliente, escenario)
    admin = c.admin.encabezados(c.id)
    await _facturar(cliente, c)
    [cuenta] = await _cuentas(cliente, c)
    assert cuenta["valorCapital"] == 606_000
    original = (await cliente.get(f"/api/v1/cartera/cuentas/{cuenta['id']}", headers=admin)).json()
    # La cuenta se emitió el mes pasado (su periodo sigue siendo el actual).
    hace = timedelta(days=35)
    escenario.consultar(
        "UPDATE cuentas_cobro SET fecha_emision = fecha_emision - %s, "
        "fecha_vencimiento = fecha_vencimiento - %s WHERE conjunto_id = %s RETURNING id",
        (hace, hace, c.id),
    )
    escenario.consultar(
        "UPDATE movimientos_fondo SET fecha = fecha - %s WHERE conjunto_id = %s RETURNING id",
        (hace, c.id),
    )
    hoy = _hoy()
    meses = _meses(hoy - timedelta(days=40), hoy)
    anteriores = {p: _ordenados(await _hechos(dependencias, c.id, d, h)) for p, d, h in meses[:-1]}
    libros_antes = await _libros(dependencias, c.id, meses[:-1])

    # Después cambian la cuota, el coeficiente y los conceptos: la cuota ordinaria se
    # desactiva y otra la reemplaza, con otro valor.
    escenario.consultar(
        "UPDATE conceptos_cobro SET valor_base = 2000000, activo = false "
        "WHERE conjunto_id = %s AND tipo = 'ORDINARIA' RETURNING id",
        (c.id,),
    )
    escenario.consultar(
        "INSERT INTO conceptos_cobro (conjunto_id, nombre, tipo, calculo_por_coeficiente, "
        "valor_base, activo) VALUES (%s, 'Cuota nueva', 'ORDINARIA', true, 3000000, true) "
        "RETURNING id",
        (c.id,),
    )
    escenario.consultar(
        "UPDATE unidades SET coeficiente = 50 WHERE conjunto_id = %s RETURNING id",
        (c.id,),
    )
    fondo_antes = (await cliente.get("/api/v1/cartera/fondo", headers=admin)).json()["saldo"]

    assert (await _anular_cuenta(cliente, c, cuenta["id"])).status_code == 200
    nueva = await cliente.post(
        f"/api/v1/cartera/cuentas/{cuenta['id']}/refacturacion", headers=admin
    )
    assert nueva.status_code == 201, nueva.text
    assert nueva.json()["valorCapital"] == 606_000
    detalle = (
        await cliente.get(f"/api/v1/cartera/cuentas/{nueva.json()['id']}", headers=admin)
    ).json()

    def renglones(d: dict[str, object]) -> list[tuple[object, ...]]:
        return sorted((i["descripcion"], i["valor"]) for i in d["items"])  # type: ignore[attr-defined,index]

    assert renglones(detalle) == renglones(original)
    # El aporte de la cuenta nueva es el de la anulada: el fondo queda como estaba.
    fondo = (await cliente.get("/api/v1/cartera/fondo", headers=admin)).json()["saldo"]
    assert fondo == fondo_antes
    datos = _auditoria(escenario, "REFACTURAR_CUENTA_COBRO", nueva.json()["id"])
    assert isinstance(datos, dict)
    assert datos["valoresDe"] == "CUENTA_ANULADA"
    assert datos["conceptosInactivosCopiados"] == ["Cuota de administración"]

    # El mes en que se emitió la anulada no cambia; el reverso y la cuenta nueva van en este.
    for periodo, desde, hasta in meses[:-1]:
        assert _ordenados(await _hechos(dependencias, c.id, desde, hasta)) == anteriores[periodo]
    assert await _libros(dependencias, c.id, meses[:-1]) == libros_antes
    _, desde, hasta = meses[-1]
    del_mes = await _hechos(dependencias, c.id, desde, hasta)
    causado = sum(h.valor for h in del_mes if h.tipo == TipoHechoContable.CAUSACION)
    anulado = sum(h.valor for h in del_mes if h.tipo == TipoHechoContable.ANULACION_CAUSACION)
    assert (causado, anulado) == (606_000, 606_000)
    await _verificar_saldos_contables(cliente, c, dependencias, meses)
