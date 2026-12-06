"""Plataforma SaaS: tarifa base, suscripción, facturas, pagos y efectos del estado."""

from datetime import UTC, date, datetime, timedelta
from typing import Any
from uuid import UUID

import httpx

from app.api.deps import Dependencias
from app.domain.enums import Rol, TipoResidente
from app.main import ejecutar_tareas_periodicas
from tests.conftest import Escenario, Persona
from tests.dobles import AlmacenEnMemoria
from tests.pdf_texto import normalizado, texto_pdf

_TRAMOS = [
    {"viviendasDesde": 1, "viviendasHasta": 50, "valorPorVivienda": 40_000},
    {"viviendasDesde": 51, "viviendasHasta": None, "valorPorVivienda": 30_000},
]


def _super_admin(escenario: Escenario) -> tuple[Persona, UUID]:
    persona = escenario.persona(super_admin=True, mfa=True)
    politica = escenario.politica(persona)
    escenario.acepta(persona, politica)
    return persona, politica


def _tarifa(hoy: date, **cambios: Any) -> dict[str, Any]:
    return {
        "nombre": "Tarifa general",
        "vigenteDesde": hoy.isoformat(),
        "valorMinimoMensual": 100_000,
        "descuentoPagoAnualPct": "10",
        "diasPrueba": 0,
        "diasGracia": 5,
        "diasPago": 10,
        "tramos": _TRAMOS,
        **cambios,
    }


_EMISOR = {
    "razonSocial": "Plataforma registrada en la prueba SAS",
    "nit": "901234567-8",
    "direccion": "Dirección registrada",
    "ciudad": "Ciudad registrada",
    "email": "facturacion@pruebas.example.com",
    "instruccionesPago": "Transferencia a la cuenta registrada en la prueba",
}


async def suscripcion_inicial(
    cliente: httpx.AsyncClient, sa: dict[str, str], hoy: date
) -> dict[str, str]:
    """Datos de la suscripción con la que se da de alta un conjunto: la tarifa vigente hoy (ya
    registrada), periodicidad mensual e inicio hoy."""
    tarifas = (await cliente.get("/api/v1/plataforma/tarifas", headers=sa)).json()
    vigente = max(
        (t for t in tarifas if t["vigenteDesde"] <= hoy.isoformat()),
        key=lambda t: t["vigenteDesde"],
    )
    return {"tarifaId": vigente["id"], "periodicidad": "MENSUAL", "fechaInicio": hoy.isoformat()}


class _Conjunto:
    def __init__(self, escenario: Escenario, super_admin: Persona, politica: UUID) -> None:
        self.id = escenario.conjunto(super_admin)
        for numero in ("101", "102", "103"):
            escenario.unidad(self.id, numero)
        # Locales y parqueaderos no cuentan como viviendas.
        escenario.consultar(
            "INSERT INTO unidades (conjunto_id, numero, tipo, coeficiente) "
            "VALUES (%s, 'L1', 'LOCAL', 1) RETURNING id",
            (self.id,),
        )
        self.admin = escenario.con_consentimiento(escenario.persona(mfa=True), politica)
        escenario.membresia(self.admin, self.id, Rol.ADMIN)
        self.guarda = escenario.con_consentimiento(escenario.persona(), politica)
        escenario.membresia(self.guarda, self.id, Rol.GUARD)
        self.residente = escenario.con_consentimiento(escenario.persona(), politica)
        escenario.membresia(
            self.residente,
            self.id,
            Rol.RESIDENT,
            escenario.unidad(self.id, "201"),
            TipoResidente.PROPIETARIO,
        )


async def _residente_sigue_operando(
    cliente: httpx.AsyncClient, escenario: Escenario, c: _Conjunto
) -> None:
    """Con la suscripción suspendida, el residente consulta su cuenta y autoriza visitas."""
    unidad = escenario.consultar(
        "SELECT unidad_id FROM membresias WHERE usuario_id = %s AND conjunto_id = %s",
        (c.residente.id, c.id),
    )
    de = c.residente.encabezados(c.id)
    cuenta = await cliente.get(f"/api/v1/cartera/unidades/{unidad}/estado-cuenta", headers=de)
    assert cuenta.status_code == 200, cuenta.text
    assert (await cliente.get("/api/v1/cartera/medios-pago", headers=de)).status_code == 200
    ahora = datetime.now(UTC)
    visita = await cliente.post(
        "/api/v1/visitas",
        headers=de,
        json={
            "unidadId": str(unidad),
            "nombreVisitante": "Visitante de la prueba",
            "documentoVisitante": "1020304050",
            "fechaInicio": (ahora - timedelta(minutes=5)).isoformat(),
            "fechaFin": (ahora + timedelta(hours=4)).isoformat(),
            "avisoPrivacidadInformado": True,
        },
    )
    assert visita.status_code == 201, visita.text
    # Portería sigue validando el ingreso de la visita que autorizó el residente.
    codigo = await cliente.post(
        "/api/v1/porteria/visitas/codigo",
        headers=c.guarda.encabezados(c.id),
        json={"valor": visita.json()["codigoCorto"]},
    )
    assert codigo.status_code == 200, codigo.text


async def _ok(respuesta: httpx.Response, estado: int = 200) -> Any:
    assert respuesta.status_code == estado, respuesta.text
    return respuesta.json()


async def test_facturacion_mora_suspension_y_pago(  # noqa: PLR0915 - recorre el ciclo completo
    cliente: httpx.AsyncClient, escenario: Escenario, dependencias: Dependencias
) -> None:
    super_admin, politica = _super_admin(escenario)
    sa = super_admin.encabezados()
    hoy = dependencias.hoy()
    c = _Conjunto(escenario, super_admin, politica)
    nueva = {"conjuntoId": str(c.id), "periodicidad": "MENSUAL", "fechaInicio": hoy.isoformat()}

    sin_tarifa = await cliente.post("/api/v1/plataforma/suscripciones", headers=sa, json=nueva)
    assert sin_tarifa.json()["codigo"] == "SIN_TARIFA_BASE"
    huecos = await cliente.post(
        "/api/v1/plataforma/tarifas",
        headers=sa,
        json=_tarifa(hoy, tramos=[{**_TRAMOS[0]}, {**_TRAMOS[1], "viviendasDesde": 60}]),
    )
    assert huecos.json()["codigo"] == "TRAMOS_INVALIDOS"
    pasada = await cliente.post(
        "/api/v1/plataforma/tarifas",
        headers=sa,
        json=_tarifa(hoy, vigenteDesde=(hoy - timedelta(days=1)).isoformat()),
    )
    assert pasada.json()["codigo"] == "VIGENCIA_PASADA"
    await _ok(await cliente.post("/api/v1/plataforma/tarifas", headers=sa, json=_tarifa(hoy)), 201)

    sin_emisor = await cliente.post("/api/v1/plataforma/suscripciones", headers=sa, json=nueva)
    assert sin_emisor.json()["codigo"] == "SIN_DATOS_FACTURACION"
    await _ok(await cliente.put("/api/v1/plataforma/datos-facturacion", headers=sa, json=_EMISOR))

    suscripcion = await _ok(
        await cliente.post("/api/v1/plataforma/suscripciones", headers=sa, json=nueva), 201
    )
    assert suscripcion["estado"] == "ACTIVA"
    ruta = f"/api/v1/plataforma/suscripciones/{suscripcion['id']}"
    detalle = await _ok(await cliente.get(ruta, headers=sa))
    assert detalle["viviendas"] == 4
    [primera] = detalle["facturas"]
    # 4 viviendas × 40.000 = 160.000 (el local no cuenta), sobre el mínimo de 100.000.
    assert (primera["cantidadViviendas"], primera["valorTotal"]) == (4, 160_000)
    assert primera["estado"] == "PENDIENTE"
    assert primera["fechaVencimiento"] == (hoy + timedelta(days=10)).isoformat()

    # Una condición negociada no cambia la factura emitida: se anula y se emite de nuevo.
    condicion = {
        "tipo": "DESCUENTO_PCT",
        "valor": "25",
        "vigenteDesde": hoy.isoformat(),
        "motivo": "Descuento acordado en la negociación",
    }
    await _ok(await cliente.post(f"{ruta}/condiciones", headers=sa, json=condicion), 201)
    cruzada = await cliente.post(f"{ruta}/condiciones", headers=sa, json=condicion)
    assert cruzada.json()["codigo"] == "CONDICION_CRUZADA"
    assert (await _ok(await cliente.get(ruta, headers=sa)))["facturas"][0]["valorTotal"] == 160_000
    factura_ruta = "/api/v1/plataforma/facturas-suscripcion"
    await _ok(
        await cliente.post(
            f"{factura_ruta}/{primera['id']}/anulacion",
            headers=sa,
            json={"motivo": "Aplicar el descuento negociado"},
        )
    )
    facturas = (await _ok(await cliente.get(ruta, headers=sa)))["facturas"]
    assert [(f["numero"], f["estado"]) for f in facturas] == [
        (primera["numero"] + 1, "PENDIENTE"),
        (primera["numero"], "ANULADA"),
    ]
    factura = facturas[0]
    assert factura["valorTotal"] == 120_000
    assert [p["valor"] for p in factura["pasos"]] == [160_000, -40_000]

    # El PDF va al correo de los administradores (el conjunto no tiene correo propio).
    await ejecutar_tareas_periodicas(dependencias)
    enviados = escenario.consultar(
        "SELECT array_agg(destinatario::text) FROM envios_correo "
        "WHERE tipo = 'FACTURA_SUSCRIPCION' AND asunto LIKE %s",
        (f"%N.º {factura['numero']}",),
    )
    assert enviados == [c.admin.email]
    pdf = await _ok(await cliente.get(f"{factura_ruta}/{factura['id']}/pdf", headers=sa))
    assert pdf["url"]
    del_conjunto = await _ok(
        await cliente.get("/api/v1/suscripcion", headers=c.admin.encabezados(c.id))
    )
    assert del_conjunto["estado"] == "ACTIVA"
    assert del_conjunto["facturas"][0]["numero"] == factura["numero"]
    pdf_admin = await cliente.get(
        f"/api/v1/suscripcion/facturas/{factura['id']}/pdf", headers=c.admin.encabezados(c.id)
    )
    assert pdf_admin.status_code == 200, pdf_admin.text
    residente = await cliente.get("/api/v1/suscripcion", headers=c.residente.encabezados(c.id))
    assert residente.status_code == 403

    # Vencida: mora y aviso a la administración.
    def vencer(dias: int) -> None:
        escenario.consultar(
            "UPDATE facturas_suscripcion SET fecha_emision = %s, fecha_vencimiento = %s "
            "WHERE id = %s RETURNING id",
            (hoy - timedelta(days=30), hoy - timedelta(days=dias), factura["id"]),
        )

    vencer(2)
    await ejecutar_tareas_periodicas(dependencias)
    assert (await _ok(await cliente.get(ruta, headers=sa)))["suscripcion"]["estado"] == "EN_MORA"
    assert (
        escenario.consultar(
            "SELECT count(*) FROM envios_correo WHERE tipo = 'SUSCRIPCION' AND destinatario = %s",
            (c.admin.email,),
        )
        == 1
    )

    # Pasados los días de gracia: la administración queda en solo lectura.
    vencer(6)
    await ejecutar_tareas_periodicas(dependencias)
    assert (await _ok(await cliente.get(ruta, headers=sa)))["suscripcion"]["estado"] == (
        "SUSPENDIDA"
    )
    renombrar = {"actual": "T1", "nueva": "T9"}
    bloqueada = await cliente.post(
        "/api/v1/torres/renombrar", headers=c.admin.encabezados(c.id), json=renombrar
    )
    assert bloqueada.status_code == 403
    assert bloqueada.json()["codigo"] == "SUSCRIPCION_SUSPENDIDA"
    lectura = await cliente.get("/api/v1/unidades", headers=c.admin.encabezados(c.id))
    assert lectura.status_code == 200
    minuta = await cliente.post(
        "/api/v1/porteria/minuta",
        headers=c.guarda.encabezados(c.id),
        data={"categoria": "RONDA", "descripcion": "Ronda sin novedad"},
    )
    assert minuta.status_code == 201, minuta.text
    await _residente_sigue_operando(cliente, escenario, c)

    # Pagos: abono, exceso rechazado y pago del saldo.
    pago = {"metodo": "TRANSFERENCIA", "referencia": "TRF-1", "fechaPago": hoy.isoformat()}
    abono = await _ok(
        await cliente.post(
            f"{factura_ruta}/{factura['id']}/pagos", headers=sa, json={**pago, "monto": 50_000}
        ),
        201,
    )
    assert (abono["factura"]["saldo"], abono["factura"]["estado"]) == (70_000, "VENCIDA")
    exceso = await cliente.post(
        f"{factura_ruta}/{factura['id']}/pagos", headers=sa, json={**pago, "monto": 70_001}
    )
    assert exceso.json()["codigo"] == "PAGO_EXCEDE_SALDO"
    pagada = await _ok(
        await cliente.post(
            f"{factura_ruta}/{factura['id']}/pagos",
            headers=sa,
            json={**pago, "monto": 70_000, "referencia": "TRF-2"},
        ),
        201,
    )
    assert pagada["factura"]["estado"] == "PAGADA"
    assert [p["monto"] for p in pagada["pagos"]] == [50_000, 70_000]
    assert (await _ok(await cliente.get(ruta, headers=sa)))["suscripcion"]["estado"] == "ACTIVA"
    await _ok(
        await cliente.post(
            "/api/v1/torres/renombrar", headers=c.admin.encabezados(c.id), json=renombrar
        )
    )
    no_anulable = await cliente.post(
        f"{factura_ruta}/{factura['id']}/anulacion", headers=sa, json={"motivo": "Error"}
    )
    assert no_anulable.json()["codigo"] == "FACTURA_NO_ANULABLE"

    metricas = await _ok(await cliente.get("/api/v1/plataforma/metricas", headers=sa))
    assert metricas["viviendasTotales"] == 4
    assert metricas["suscripciones"] == {"ACTIVA": 1}
    assert metricas["ingresosRecurrentesMensuales"] == 120_000
    assert (metricas["saldoVencido"], metricas["recaudadoMes"]) == (0, 120_000)

    # Cancelada: nadie del conjunto entra, ni siquiera portería.
    await _ok(
        await cliente.post(f"{ruta}/cancelacion", headers=sa, json={"motivo": "Fin del contrato"})
    )
    for persona in (c.admin, c.guarda):
        cancelada = await cliente.get("/api/v1/unidades", headers=persona.encabezados(c.id))
        assert cancelada.json()["codigo"] == "SUSCRIPCION_CANCELADA"


async def test_prueba_negociada_y_pago_anual(
    cliente: httpx.AsyncClient, escenario: Escenario, dependencias: Dependencias
) -> None:
    super_admin, politica = _super_admin(escenario)
    sa = super_admin.encabezados()
    hoy = dependencias.hoy()
    c = _Conjunto(escenario, super_admin, politica)
    await _ok(
        await cliente.post(
            "/api/v1/plataforma/tarifas", headers=sa, json=_tarifa(hoy, diasPrueba=30)
        ),
        201,
    )
    await _ok(await cliente.put("/api/v1/plataforma/datos-facturacion", headers=sa, json=_EMISOR))
    suscripcion = await _ok(
        await cliente.post(
            "/api/v1/plataforma/suscripciones",
            headers=sa,
            json={"conjuntoId": str(c.id), "periodicidad": "ANUAL", "fechaInicio": hoy.isoformat()},
        ),
        201,
    )
    assert suscripcion["estado"] == "PRUEBA"
    assert suscripcion["finPrueba"] == (hoy + timedelta(days=29)).isoformat()
    ruta = f"/api/v1/plataforma/suscripciones/{suscripcion['id']}"

    # Días de prueba negociados: la prueba termina antes y se recalcula desde el inicio.
    await _ok(
        await cliente.post(
            f"{ruta}/condiciones",
            headers=sa,
            json={
                "tipo": "DIAS_PRUEBA",
                "valor": "1",
                "vigenteDesde": hoy.isoformat(),
                "motivo": "Prueba corta acordada",
            },
        ),
        201,
    )
    detalle = await _ok(await cliente.get(ruta, headers=sa))
    assert detalle["suscripcion"]["finPrueba"] == hoy.isoformat()
    assert detalle["facturas"] == []

    # Al día siguiente del fin de la prueba se factura el año con el descuento anual.
    escenario.consultar(
        "UPDATE suscripciones SET fecha_inicio = %s, fin_prueba = %s WHERE id = %s RETURNING id",
        (hoy - timedelta(days=1), hoy - timedelta(days=1), suscripcion["id"]),
    )
    await ejecutar_tareas_periodicas(dependencias)
    detalle = await _ok(await cliente.get(ruta, headers=sa))
    assert detalle["suscripcion"]["estado"] == "ACTIVA"
    [factura] = detalle["facturas"]
    # 160.000 × 12 = 1.920.000 − 10 % = 1.728.000
    assert (factura["periodicidad"], factura["valorTotal"]) == ("ANUAL", 1_728_000)
    assert factura["periodoDesde"] == hoy.isoformat()
    assert date.fromisoformat(factura["periodoHasta"]) > hoy + timedelta(days=360)
    otra_prueba = await cliente.post(
        f"{ruta}/condiciones",
        headers=sa,
        json={
            "tipo": "DIAS_PRUEBA",
            "valor": "10",
            "vigenteDesde": (hoy + timedelta(days=5)).isoformat(),
            "motivo": "Fuera de tiempo",
        },
    )
    assert otra_prueba.json()["codigo"] == "PRUEBA_TERMINADA"
    metricas = await _ok(await cliente.get("/api/v1/plataforma/metricas", headers=sa))
    assert metricas["ingresosRecurrentesMensuales"] == 144_000


async def test_pdf_de_la_factura_muestra_el_detalle_del_calculo(
    cliente: httpx.AsyncClient,
    escenario: Escenario,
    dependencias: Dependencias,
    almacen: AlmacenEnMemoria,
) -> None:
    super_admin, politica = _super_admin(escenario)
    sa = super_admin.encabezados()
    hoy = dependencias.hoy()
    c = _Conjunto(escenario, super_admin, politica)
    await _ok(
        await cliente.post(
            "/api/v1/plataforma/tarifas",
            headers=sa,
            json=_tarifa(hoy, valorMinimoMensual=200_000),
        ),
        201,
    )
    await _ok(await cliente.put("/api/v1/plataforma/datos-facturacion", headers=sa, json=_EMISOR))
    suscripcion = await _ok(
        await cliente.post(
            "/api/v1/plataforma/suscripciones",
            headers=sa,
            json={"conjuntoId": str(c.id), "periodicidad": "ANUAL", "fechaInicio": hoy.isoformat()},
        ),
        201,
    )
    ruta = f"/api/v1/plataforma/suscripciones/{suscripcion['id']}"
    # Un descuento negociado vigente y un precio por vivienda que solo rige desde el mes próximo.
    condiciones: list[dict[str, str]] = [
        {"tipo": "DESCUENTO_PCT", "valor": "10", "vigenteDesde": hoy.isoformat()},
        {
            "tipo": "PRECIO_POR_VIVIENDA",
            "valor": "1000",
            "vigenteDesde": (hoy + timedelta(days=40)).isoformat(),
        },
    ]
    for condicion in condiciones:
        await _ok(
            await cliente.post(
                f"{ruta}/condiciones", headers=sa, json={**condicion, "motivo": "Negociación"}
            ),
            201,
        )
    [emitida] = (await _ok(await cliente.get(ruta, headers=sa)))["facturas"]
    factura_ruta = "/api/v1/plataforma/facturas-suscripcion"
    await _ok(
        await cliente.post(
            f"{factura_ruta}/{emitida['id']}/anulacion",
            headers=sa,
            json={"motivo": "Aplicar las condiciones negociadas"},
        )
    )
    factura = (await _ok(await cliente.get(ruta, headers=sa)))["facturas"][0]
    # 4 × 40.000 = 160.000 → mínimo 200.000 → −10 % = 180.000 → × 12 = 2.160.000 → −10 % anual.
    assert [p["valor"] for p in factura["pasos"]] == [
        160_000,
        40_000,
        -20_000,
        1_980_000,
        -216_000,
    ]
    assert factura["valorTotal"] == 1_944_000

    await ejecutar_tareas_periodicas(dependencias)
    pdf = await _ok(await cliente.get(f"{factura_ruta}/{factura['id']}/pdf", headers=sa))
    llave = pdf["url"].removeprefix("https://almacen-de-pruebas.invalid/").split("?", 1)[0]
    texto = normalizado(texto_pdf(almacen.objetos[llave][0]))
    assert f"Factura de suscripción N.º {factura['numero']}" in texto
    assert "Viviendas activas al facturar: 4" in texto
    for renglon in (
        "4 viviendas × $40.000 por vivienda Tarifa base $160.000",
        "Ajuste al valor mínimo mensual Tarifa base $40.000",
        "Descuento negociado del 10 % Condición negociada -$20.000",
        "Valor mensual × 12 meses Tarifa base $1.980.000",
        "Descuento por pago anual del 10 % Tarifa base -$216.000",
        "Total a pagar $1.944.000",
    ):
        assert renglon in texto, renglon
    # La condición que aún no rige no aparece en el cálculo.
    assert "por vivienda negociado" not in texto
