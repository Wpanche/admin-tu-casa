"""Convivencia (debido proceso, votos, PDF, firmeza y multa), mantenimientos, contratos,
pólizas con alertas y tablero de indicadores."""

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal
from uuid import UUID
from zoneinfo import ZoneInfo

import httpx

from app.api.deps import Dependencias
from app.application.convivencia import sumar_dias_habiles
from app.application.mantenimientos import umbral_poliza
from app.domain.cartera import periodo_de
from app.domain.enums import Rol, TipoResidente
from app.main import ejecutar_tareas_periodicas, relevar_documentos
from tests.conftest import Escenario, Persona

PDF = b"%PDF-1.4 documento de pruebas"
CUOTA = 500_000


def _hoy() -> date:
    return datetime.now(ZoneInfo("America/Bogota")).date()


@dataclass
class Conjunto:
    id: UUID
    admin: Persona
    consejeros: tuple[Persona, Persona]
    revisor: Persona  # órgano de control con acceso de lectura (auditor)
    residente: Persona
    unidad: UUID
    vecino: Persona
    conductas: dict[str, str]


async def _conjunto(cliente: httpx.AsyncClient, escenario: Escenario) -> Conjunto:
    super_admin = escenario.persona(super_admin=True, mfa=True)
    politica = escenario.politica(super_admin)
    escenario.acepta(super_admin, politica)
    conjunto = escenario.conjunto(super_admin)

    def persona(rol: Rol, unidad: UUID | None = None, mfa: bool = False) -> Persona:
        p = escenario.con_consentimiento(escenario.persona(mfa=mfa), politica)
        if rol == Rol.CONSEJO:
            escenario.consejero(p, conjunto, super_admin)
        else:
            tipo = TipoResidente.PROPIETARIO if rol == Rol.RESIDENT else None
            escenario.membresia(p, conjunto, rol, unidad, tipo)
        return p

    unidad = escenario.unidad(conjunto, "101", Decimal("60.0000"))
    unidad_vecino = escenario.unidad(conjunto, "102", Decimal("40.0000"))
    admin = persona(Rol.ADMIN, mfa=True)
    respuesta = await cliente.post(
        "/api/v1/configuracion/cambios",
        headers=admin.encabezados(conjunto),
        json={
            "motivo": "Convivencia",
            "cambios": [
                {"parametro": k, "valor": v}
                for k, v in {
                    "convivencia.dias_descargos": 3,
                    "convivencia.conducta.nueva.ruido": {
                        "nombre": "Ruido después de las 10 p. m.",
                        "articulo": "Art. 25",
                        "organoDecisor": "CONSEJO",
                        "valorMulta": 800_000,
                    },
                    "convivencia.conducta.nueva.mascotas": {
                        "nombre": "Mascota sin traílla",
                        "articulo": "Art. 31",
                        "organoDecisor": "ASAMBLEA",
                        "valorMulta": 100_000,
                    },
                    "cartera.concepto.nuevo.ordinaria": {
                        "nombre": "Cuota de administración",
                        "tipo": "ORDINARIA",
                        "porCoeficiente": True,
                        "valorBase": CUOTA,
                    },
                }.items()
            ],
        },
    )
    assert respuesta.status_code == 201, respuesta.text
    escenario.en_operacion(conjunto)
    c = Conjunto(
        id=conjunto,
        admin=admin,
        consejeros=(persona(Rol.CONSEJO, mfa=True), persona(Rol.CONSEJO, mfa=True)),
        revisor=persona(Rol.AUDITOR, mfa=True),
        residente=persona(Rol.RESIDENT, unidad),
        unidad=unidad,
        vecino=persona(Rol.RESIDENT, unidad_vecino),
        conductas={},
    )
    lista = await cliente.get("/api/v1/convivencia/conductas", headers=admin.encabezados(conjunto))
    assert lista.status_code == 200, lista.text
    c.conductas = {k["articulo"]: k["id"] for k in lista.json()}
    return c


async def _abrir(cliente: httpx.AsyncClient, c: Conjunto, articulo: str) -> str:
    respuesta = await cliente.post(
        "/api/v1/convivencia/procesos",
        headers=c.admin.encabezados(c.id),
        json={
            "unidadId": str(c.unidad),
            "conductaId": c.conductas[articulo],
            "hechos": "Ruido reportado por varios vecinos el sábado",
            "origen": "ADMIN",
        },
    )
    assert respuesta.status_code == 201, respuesta.text
    proceso_id: str = respuesta.json()["id"]
    citacion = await cliente.post(
        f"/api/v1/convivencia/procesos/{proceso_id}/citacion",
        headers=c.admin.encabezados(c.id),
        json={"texto": "Se le cita para que presente sus descargos."},
    )
    assert citacion.status_code == 200, citacion.text
    assert citacion.json()["proceso"]["estado"] == "CITADO_A_DESCARGOS"
    return proceso_id


def test_dias_habiles_y_umbrales() -> None:
    viernes = date(2026, 12, 4)
    assert sumar_dias_habiles(viernes, 1) == date(2026, 12, 7)
    assert sumar_dias_habiles(viernes, 5) == date(2026, 12, 11)
    assert [umbral_poliza(d) for d in (90, 60, 31, 30, 8, 7, 1, 0, -3)] == [
        None,
        60,
        60,
        30,
        30,
        7,
        7,
        0,
        0,
    ]


async def test_proceso_con_votos_del_consejo_firmeza_y_multa(  # noqa: PLR0915
    cliente: httpx.AsyncClient, escenario: Escenario, dependencias: Dependencias
) -> None:
    c = await _conjunto(cliente, escenario)
    proceso_id = await _abrir(cliente, c, "Art. 25")
    url = f"/api/v1/convivencia/procesos/{proceso_id}"

    # La citación queda en PDF para la unidad; el vecino no ve el proceso.
    assert await relevar_documentos(dependencias) >= 1
    citacion = await cliente.get(f"{url}/citacion", headers=c.residente.encabezados(c.id))
    assert citacion.status_code == 200, citacion.text
    assert (await cliente.get(url, headers=c.vecino.encabezados(c.id))).status_code == 404
    assert (
        await cliente.get(f"{url}/citacion", headers=c.vecino.encabezados(c.id))
    ).status_code == 404
    propio = await cliente.get(url, headers=c.residente.encabezados(c.id))
    assert propio.json()["votos"] is None
    assert propio.json()["proceso"]["plazoDescargos"] == sumar_dias_habiles(_hoy(), 3).isoformat()

    # Descargos de la unidad: pasa a decisión del consejo (dos consejeros convocados).
    ajeno = await cliente.post(
        f"{url}/descargos", headers=c.vecino.encabezados(c.id), data={"texto": "No fui yo"}
    )
    assert ajeno.status_code == 404
    descargos = await cliente.post(
        f"{url}/descargos",
        headers=c.residente.encabezados(c.id),
        data={"texto": "Fue una reunión familiar"},
        files={"adjunto": ("soporte.pdf", PDF, "application/pdf")},
    )
    assert descargos.status_code == 200, descargos.text
    proceso = descargos.json()["proceso"]
    assert proceso["estado"] == "EN_DECISION"
    assert proceso["consejerosRequeridos"] == 2

    # Solo el consejo vota, una vez por ronda; con mayoría de dos, se sanciona.
    async def votar(persona: Persona, sancionar: bool) -> httpx.Response:
        return await cliente.post(
            f"{url}/votos",
            headers=persona.encabezados(c.id),
            json={"sancionar": sancionar, "comentario": "Hay pruebas suficientes"},
        )

    assert descargos.json()["puedoVotar"] is False
    convocado = await cliente.get(url, headers=c.consejeros[0].encabezados(c.id))
    assert convocado.json()["puedoVotar"] is True
    assert (await cliente.get(url, headers=c.admin.encabezados(c.id))).json()["puedoVotar"] is False
    assert (await votar(c.admin, True)).status_code == 403
    primero = await votar(c.consejeros[0], True)
    assert primero.status_code == 200, primero.text
    assert primero.json()["proceso"]["estado"] == "EN_DECISION"
    assert primero.json()["puedoVotar"] is False
    assert (await votar(c.consejeros[0], True)).status_code == 409
    sancion = await votar(c.consejeros[1], True)
    proceso = sancion.json()["proceso"]
    assert proceso["estado"] == "SANCIONADO"
    # La conducta vale 800.000, pero el tope es dos cuotas: 2 × 60 % × 500.000.
    assert proceso["valorMulta"] == 600_000
    decision = next(a for a in sancion.json()["actuaciones"] if a["tipo"] == "DECISION")
    assert "tope legal" in decision["texto"]
    assert len(sancion.json()["votos"]) == 2

    await relevar_documentos(dependencias)
    pdf = await cliente.get(f"{url}/decision", headers=c.residente.encabezados(c.id))
    assert pdf.status_code == 200, pdf.text

    # Vencido el plazo de recurso sin recurso, la tarea diaria la deja en firme.
    escenario.consultar(
        "UPDATE procesos_sancion SET plazo_recurso = %s WHERE id = %s RETURNING id",
        (_hoy() - timedelta(days=1), proceso_id),
    )
    tarde = await cliente.post(
        f"{url}/recurso", headers=c.residente.encabezados(c.id), data={"texto": "Apelo"}
    )
    assert tarde.status_code == 409
    resultado = await ejecutar_tareas_periodicas(dependencias)
    assert resultado["sancionesEnFirme"] >= 1
    firme = await cliente.get(url, headers=c.admin.encabezados(c.id))
    assert firme.json()["proceso"]["estado"] == "EN_FIRME"
    assert firme.json()["actuaciones"][-1]["tipo"] == "FIRMEZA"

    # La multa en firme entra en la siguiente cuenta de cobro de la unidad.
    facturacion = await cliente.post(
        "/api/v1/cartera/facturacion",
        headers=c.admin.encabezados(c.id),
        json={"periodo": periodo_de(_hoy())},
    )
    assert facturacion.status_code == 200, facturacion.text
    cuentas = await cliente.get(
        "/api/v1/cartera/cuentas",
        headers=c.admin.encabezados(c.id),
        params={"unidadId": str(c.unidad)},
    )
    cuenta_id = cuentas.json()[0]["id"]
    detalle = await cliente.get(
        f"/api/v1/cartera/cuentas/{cuenta_id}", headers=c.admin.encabezados(c.id)
    )
    multas = [i for i in detalle.json()["items"] if i["esMulta"]]
    assert [m["valor"] for m in multas] == [600_000]
    cobrado = await cliente.get(url, headers=c.admin.encabezados(c.id))
    assert cobrado.json()["proceso"]["cobrada"] is True


async def test_consejero_que_sale_sin_votar_y_unidad_sin_cuota(
    cliente: httpx.AsyncClient, escenario: Escenario, dependencias: Dependencias
) -> None:
    c = await _conjunto(cliente, escenario)
    proceso_id = await _abrir(cliente, c, "Art. 25")
    url = f"/api/v1/convivencia/procesos/{proceso_id}"
    descargos = await cliente.post(
        f"{url}/descargos", headers=c.residente.encabezados(c.id), data={"texto": "No fui yo"}
    )
    assert descargos.json()["proceso"]["estado"] == "EN_DECISION"
    voto = await cliente.post(
        f"{url}/votos",
        headers=c.consejeros[0].encabezados(c.id),
        json={"sancionar": True, "comentario": "Hay pruebas"},
    )
    assert voto.json()["proceso"]["estado"] == "EN_DECISION"

    # Sin cuota ordinaria vigente el tope del Art. 59 es cero: no hay multa.
    escenario.consultar(
        "UPDATE conceptos_cobro SET activo = false WHERE conjunto_id = %s RETURNING id", (c.id,)
    )
    # El otro convocado sale del consejo sin votar: la tarea diaria decide con quien queda.
    escenario.consultar(
        "UPDATE membresias SET activo = false WHERE usuario_id = %s AND conjunto_id = %s "
        "RETURNING id",
        (c.consejeros[1].id, c.id),
    )
    resultado = await ejecutar_tareas_periodicas(dependencias)
    assert resultado["rondasConsejo"] >= 1
    decidido = await cliente.get(url, headers=c.admin.encabezados(c.id))
    proceso = decidido.json()["proceso"]
    assert proceso["estado"] == "SANCIONADO"
    assert proceso["valorMulta"] == 0
    decision = next(a for a in decidido.json()["actuaciones"] if a["tipo"] == "DECISION")
    assert "No se impone multa" in decision["texto"]
    assert "1 consejeros habilitados" in decision["texto"]


async def test_recurso_revoca_la_sancion(cliente: httpx.AsyncClient, escenario: Escenario) -> None:
    c = await _conjunto(cliente, escenario)
    proceso_id = await _abrir(cliente, c, "Art. 25")
    url = f"/api/v1/convivencia/procesos/{proceso_id}"
    # Sin descargos no se puede decidir antes de que venza el plazo.
    prematuro = await cliente.post(f"{url}/decision", headers=c.admin.encabezados(c.id))
    assert prematuro.status_code == 409
    escenario.consultar(
        "UPDATE procesos_sancion SET plazo_descargos = %s WHERE id = %s RETURNING id",
        (_hoy() - timedelta(days=1), proceso_id),
    )
    sin_descargos = await cliente.post(
        f"{url}/descargos", headers=c.residente.encabezados(c.id), data={"texto": "Tarde"}
    )
    assert sin_descargos.status_code == 409
    a_decision = await cliente.post(f"{url}/decision", headers=c.admin.encabezados(c.id))
    assert a_decision.json()["proceso"]["estado"] == "EN_DECISION"
    for consejero in c.consejeros:
        await cliente.post(
            f"{url}/votos", headers=consejero.encabezados(c.id), json={"sancionar": True}
        )
    recurso = await cliente.post(
        f"{url}/recurso",
        headers=c.residente.encabezados(c.id),
        data={"texto": "No se valoraron las pruebas"},
    )
    assert recurso.status_code == 200, recurso.text
    assert recurso.json()["proceso"]["estado"] == "EN_RECURSO"
    # Un voto por confirmar y otro por revocar: sin mayoría para confirmar, se revoca.
    await cliente.post(
        f"{url}/votos", headers=c.consejeros[0].encabezados(c.id), json={"sancionar": True}
    )
    revocada = await cliente.post(
        f"{url}/votos", headers=c.consejeros[1].encabezados(c.id), json={"sancionar": False}
    )
    assert revocada.json()["proceso"]["estado"] == "ARCHIVADO"
    assert revocada.json()["actuaciones"][-1]["tipo"] == "DECISION_RECURSO"


async def test_decision_de_asamblea_con_acta(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    c = await _conjunto(cliente, escenario)
    proceso_id = await _abrir(cliente, c, "Art. 31")
    url = f"/api/v1/convivencia/procesos/{proceso_id}"
    await cliente.post(
        f"{url}/descargos",
        headers=c.residente.encabezados(c.id),
        data={"texto": "Ya tiene traílla"},
    )
    voto = await cliente.post(
        f"{url}/votos", headers=c.consejeros[0].encabezados(c.id), json={"sancionar": True}
    )
    assert voto.status_code == 409
    sin_acta = await cliente.post(
        f"{url}/decision-asamblea",
        headers=c.admin.encabezados(c.id),
        json={
            "sancionar": True,
            "texto": "La asamblea sanciona",
            "actaDocumentoId": escenario.documento(c.id, c.admin, "REGLAMENTO_PH").__str__(),
        },
    )
    assert sin_acta.status_code == 422
    decision = await cliente.post(
        f"{url}/decision-asamblea",
        headers=c.admin.encabezados(c.id),
        json={
            "sancionar": True,
            "texto": "La asamblea ordinaria aprobó la sanción",
            "actaDocumentoId": str(escenario.documento(c.id, c.admin)),
        },
    )
    assert decision.status_code == 200, decision.text
    assert decision.json()["proceso"]["estado"] == "SANCIONADO"
    assert decision.json()["proceso"]["valorMulta"] == 100_000


async def test_mantenimientos_contratos_polizas_y_tablero(  # noqa: PLR0915
    cliente: httpx.AsyncClient, escenario: Escenario, dependencias: Dependencias
) -> None:
    c = await _conjunto(cliente, escenario)
    admin = c.admin.encabezados(c.id)
    hoy = _hoy()

    def avisos(asunto: str) -> int:
        return int(
            escenario.consultar(
                "SELECT count(*) FROM envios_correo WHERE conjunto_id = %s AND asunto LIKE %s",
                (c.id, f"{asunto}%"),
            )
        )

    proveedor = await cliente.post(
        "/api/v1/proveedores",
        headers=admin,
        json={"nombre": "Ascensores S. A.", "nit": "900.123.456-7", "contacto": "Soporte"},
    )
    assert proveedor.status_code == 201, proveedor.text
    assert proveedor.json()["nit"] == "900123456-7"
    proveedor_id = proveedor.json()["id"]
    residente = await cliente.get("/api/v1/proveedores", headers=c.residente.encabezados(c.id))
    assert residente.status_code == 403

    contrato = await cliente.post(
        "/api/v1/contratos",
        headers=admin,
        data={
            "proveedorId": proveedor_id,
            "objeto": "Mantenimiento mensual de ascensores",
            "valorMensual": "1200000",
            "inicio": (hoy - timedelta(days=300)).isoformat(),
            "fin": (hoy + timedelta(days=20)).isoformat(),
            "renovacionAutomatica": "false",
            "diasAlerta": "30",
        },
        files={"documento": ("contrato.pdf", PDF, "application/pdf")},
    )
    assert contrato.status_code == 201, contrato.text
    imagen = await cliente.post(
        "/api/v1/polizas",
        headers=admin,
        data={
            "tipo": "AREAS_COMUNES",
            "aseguradora": "Aseguradora de pruebas",
            "numero": "P-1",
            "valorAsegurado": "1000000000",
            "inicio": (hoy - timedelta(days=360)).isoformat(),
            "vence": (hoy + timedelta(days=5)).isoformat(),
        },
        files={"documento": ("poliza.png", b"\x89PNG\r\n\x1a\nxx", "image/png")},
    )
    assert imagen.status_code == 422
    poliza = await cliente.post(
        "/api/v1/polizas",
        headers=admin,
        data={
            "tipo": "AREAS_COMUNES",
            "aseguradora": "Aseguradora de pruebas",
            "numero": "P-1",
            "valorAsegurado": "1000000000",
            "inicio": (hoy - timedelta(days=360)).isoformat(),
            "vence": (hoy + timedelta(days=5)).isoformat(),
        },
        files={"documento": ("poliza.pdf", PDF, "application/pdf")},
    )
    assert poliza.status_code == 201, poliza.text
    documento = await cliente.get(
        f"/api/v1/polizas/{poliza.json()['id']}/documento", headers=c.revisor.encabezados(c.id)
    )
    assert documento.status_code == 200, documento.text

    activo = await cliente.post(
        "/api/v1/mantenimientos/activos",
        headers=admin,
        json={"nombre": "Ascensor torre 1", "tipo": "Ascensor", "requiereCertificacion": True},
    )
    assert activo.status_code == 201, activo.text
    plan = await cliente.post(
        "/api/v1/mantenimientos/planes",
        headers=admin,
        json={
            "activoId": activo.json()["id"],
            "actividad": "Revisión preventiva",
            "frecuenciaDias": 30,
            "proveedorId": proveedor_id,
            "proximaFecha": (hoy - timedelta(days=2)).isoformat(),
            "diasAlerta": 5,
        },
    )
    assert plan.status_code == 201, plan.text
    plan_id = plan.json()["id"]

    tablero = await cliente.get("/api/v1/tablero", headers=c.consejeros[0].encabezados(c.id))
    assert tablero.status_code == 200, tablero.text
    assert tablero.json()["polizasPorVencer"] == 1
    assert tablero.json()["contratosPorVencer"] == 1
    assert tablero.json()["mantenimientosVencidos"] == 1
    assert tablero.json()["accesosHoy"] == 0
    assert tablero.json()["pqrsAbiertas"] == 0
    prohibido = await cliente.get("/api/v1/tablero", headers=c.residente.encabezados(c.id))
    assert prohibido.status_code == 403

    # Alertas: una sola vez por umbral de póliza, por contrato y por fecha programada.
    primera = await ejecutar_tareas_periodicas(dependencias)
    assert primera["alertasVencimientos"] == 4
    assert avisos("Póliza por vencer") == 3
    assert avisos("Contrato por vencer") == 1
    assert avisos("Mantenimiento vencido") == 3
    segunda = await ejecutar_tareas_periodicas(dependencias)
    assert segunda["alertasVencimientos"] == 0

    # Un activo con certificación exige el certificado al registrar la ejecución.
    url = f"/api/v1/mantenimientos/planes/{plan_id}/ejecuciones"
    sin_certificado = await cliente.post(url, headers=admin, data={"fecha": hoy.isoformat()})
    assert sin_certificado.status_code == 422
    vence = hoy + timedelta(days=365)
    ejecucion = await cliente.post(
        url,
        headers=admin,
        data={"fecha": hoy.isoformat(), "certificadoVence": vence.isoformat()},
        files={"certificado": ("certificado.pdf", PDF, "application/pdf")},
    )
    assert ejecucion.status_code == 201, ejecucion.text
    assert ejecucion.json()["proveedorNombre"] == "Ascensores S. A."
    planes = await cliente.get("/api/v1/mantenimientos/planes", headers=admin)
    assert planes.json()[0]["proximaFecha"] == (hoy + timedelta(days=30)).isoformat()
    certificado = await cliente.get(
        f"{url}/{ejecucion.json()['id']}/archivo",
        headers=c.revisor.encabezados(c.id),
        params={"certificado": "true"},
    )
    assert certificado.status_code == 200, certificado.text
    tablero = await cliente.get("/api/v1/tablero", headers=admin)
    assert tablero.json()["mantenimientosVencidos"] == 0

    # Una ejecución atrasada se registra, pero no reprograma el plan que ya avanzó.
    atrasada = await cliente.post(
        url,
        headers=admin,
        data={
            "fecha": (hoy - timedelta(days=10)).isoformat(),
            "certificadoVence": vence.isoformat(),
        },
        files={"certificado": ("certificado.pdf", PDF, "application/pdf")},
    )
    assert atrasada.status_code == 201, atrasada.text
    planes = await cliente.get("/api/v1/mantenimientos/planes", headers=admin)
    assert planes.json()[0]["proximaFecha"] == (hoy + timedelta(days=30)).isoformat()

    # Otra póliza del mismo tipo con otro número no reemplaza a la que está por vencer, y un
    # contrato ya vencido no cuenta como "por vencer".
    otra = await cliente.post(
        "/api/v1/polizas",
        headers=admin,
        data={
            "tipo": "AREAS_COMUNES",
            "aseguradora": "Aseguradora de pruebas",
            "numero": "P-2",
            "valorAsegurado": "500000000",
            "inicio": (hoy - timedelta(days=30)).isoformat(),
            "vence": (hoy + timedelta(days=330)).isoformat(),
        },
        files={"documento": ("poliza.pdf", PDF, "application/pdf")},
    )
    assert otra.status_code == 201, otra.text
    vencido = await cliente.post(
        "/api/v1/contratos",
        headers=admin,
        data={
            "proveedorId": proveedor_id,
            "objeto": "Vigilancia del año anterior",
            "valorMensual": "900000",
            "inicio": (hoy - timedelta(days=400)).isoformat(),
            "fin": (hoy - timedelta(days=5)).isoformat(),
            "renovacionAutomatica": "false",
            "diasAlerta": "30",
        },
        files={"documento": ("contrato.pdf", PDF, "application/pdf")},
    )
    assert vencido.status_code == 201, vencido.text
    tablero = await cliente.get("/api/v1/tablero", headers=admin)
    assert tablero.json()["polizasPorVencer"] == 1
    assert tablero.json()["contratosPorVencer"] == 1

    terminado = await cliente.post(
        f"/api/v1/contratos/{contrato.json()['id']}/terminar", headers=admin
    )
    assert terminado.status_code == 200
    assert terminado.json()["terminadoEn"] is not None


async def test_multa_sancionada_sin_firmeza_no_llega_a_la_cuenta_de_cobro(
    cliente: httpx.AsyncClient, escenario: Escenario, dependencias: Dependencias
) -> None:
    c = await _conjunto(cliente, escenario)
    proceso_id = await _abrir(cliente, c, "Art. 25")
    url = f"/api/v1/convivencia/procesos/{proceso_id}"
    await cliente.post(
        f"{url}/descargos", headers=c.residente.encabezados(c.id), data={"texto": "No fui yo"}
    )
    for consejero in c.consejeros:
        await cliente.post(
            f"{url}/votos",
            headers=consejero.encabezados(c.id),
            json={"sancionar": True, "comentario": "Hay pruebas"},
        )
    sancionado = (await cliente.get(url, headers=c.admin.encabezados(c.id))).json()["proceso"]
    assert (sancionado["estado"], sancionado["valorMulta"]) == ("SANCIONADO", 600_000)

    # Con el plazo de recurso abierto la tarea diaria no la deja en firme.
    await ejecutar_tareas_periodicas(dependencias)
    proceso = (await cliente.get(url, headers=c.admin.encabezados(c.id))).json()["proceso"]
    assert proceso["estado"] == "SANCIONADO"

    facturacion = await cliente.post(
        "/api/v1/cartera/facturacion",
        headers=c.admin.encabezados(c.id),
        json={"periodo": periodo_de(_hoy())},
    )
    assert facturacion.status_code == 200, facturacion.text
    cuentas = await cliente.get(
        "/api/v1/cartera/cuentas",
        headers=c.admin.encabezados(c.id),
        params={"unidadId": str(c.unidad)},
    )
    [cuenta] = cuentas.json()
    detalle = await cliente.get(
        f"/api/v1/cartera/cuentas/{cuenta['id']}", headers=c.admin.encabezados(c.id)
    )
    items = detalle.json()["items"]
    assert items
    assert [i for i in items if i["esMulta"]] == []
    assert all(i["valor"] != 600_000 for i in items)
    proceso = (await cliente.get(url, headers=c.admin.encabezados(c.id))).json()["proceso"]
    assert (proceso["estado"], proceso["cobrada"]) == ("SANCIONADO", False)

    # Si la unidad recurre, la multa sigue sin cobrarse mientras se decide el recurso.
    recurso = await cliente.post(
        f"{url}/recurso", headers=c.residente.encabezados(c.id), data={"texto": "Apelo"}
    )
    assert recurso.json()["proceso"]["estado"] == "EN_RECURSO"
    await ejecutar_tareas_periodicas(dependencias)
    proceso = (await cliente.get(url, headers=c.admin.encabezados(c.id))).json()["proceso"]
    assert (proceso["estado"], proceso["cobrada"]) == ("EN_RECURSO", False)
    multas = escenario.consultar(
        "SELECT count(*) FROM cuenta_cobro_items i JOIN cuentas_cobro cc "
        "ON cc.id = i.cuenta_cobro_id WHERE cc.conjunto_id = %s AND i.valor = 600000",
        (c.id,),
    )
    assert multas == 0
