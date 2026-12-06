"""Restricción del uso de zonas comunes no esenciales como sanción de convivencia (Fase 19,
Art. 59 num. 3 Ley 675): corre desde la firmeza, nunca toca las zonas esenciales y avisa a la
administración de las reservas que la unidad ya tenía en el periodo."""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal
from uuid import UUID
from zoneinfo import ZoneInfo

import httpx

from app.api.deps import Dependencias
from app.domain.enums import Rol, TipoResidente
from app.main import ejecutar_tareas_periodicas
from tests.conftest import Escenario, Persona

DIAS = 30


def _hoy() -> date:
    return datetime.now(ZoneInfo("America/Bogota")).date()


@dataclass
class Conjunto:
    id: UUID
    admin: Persona
    consejeros: tuple[Persona, Persona]
    residente: Persona
    unidad: UUID
    vecino: Persona
    unidad_vecino: UUID


def _zona(nombre: str, **extra: object) -> dict[str, object]:
    return {
        "nombre": nombre,
        "descripcion": "Zona de pruebas",
        "capacidad": 30,
        "valorAlquiler": 0,
        "requiereAprobacion": False,
        "bloquearSiEnMora": False,
        "horarioApertura": "08:00",
        "horarioCierre": "22:00",
        "maxHoras": 4,
        "anticipacionDias": 60,
        **extra,
    }


def _conducta(nombre: str, articulo: str, **extra: object) -> dict[str, object]:
    return {
        "nombre": nombre,
        "articulo": articulo,
        "organoDecisor": "CONSEJO",
        "valorMulta": 0,
        "diasRestriccion": DIAS,
        **extra,
    }


async def _cambios(
    cliente: httpx.AsyncClient, conjunto: UUID, admin: Persona, cambios: Mapping[str, object]
) -> httpx.Response:
    return await cliente.post(
        "/api/v1/configuracion/cambios",
        headers=admin.encabezados(conjunto),
        json={
            "motivo": "Convivencia y zonas",
            "cambios": [{"parametro": k, "valor": v} for k, v in cambios.items()],
        },
    )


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

    # Una zona esencial no se bloquea por mora, y la restricción no pasa de un año.
    invalidos = [
        {"zonas.zona.nueva.x": _zona("Lavandería", esencial=True, bloquearSiEnMora=True)},
        {"convivencia.conducta.nueva.x": _conducta("Daños", "Art. 1", diasRestriccion=366)},
    ]
    for cambio in invalidos:
        respuesta = await _cambios(cliente, conjunto, admin, cambio)
        assert respuesta.status_code == 422, respuesta.text

    respuesta = await _cambios(
        cliente,
        conjunto,
        admin,
        {
            "convivencia.conducta.nueva.danos": _conducta("Daños en el salón", "Art. 40"),
            "zonas.zona.nueva.salon": _zona("Salón social"),
            "zonas.zona.nueva.lavanderia": _zona("Lavandería", esencial=True),
            # La unidad reserva varias veces el salón en estas pruebas.
            "zonas.max_reservas_activas": 5,
        },
    )
    assert respuesta.status_code == 201, respuesta.text
    escenario.en_operacion(conjunto)
    return Conjunto(
        id=conjunto,
        admin=admin,
        consejeros=(persona(Rol.CONSEJO, mfa=True), persona(Rol.CONSEJO, mfa=True)),
        residente=persona(Rol.RESIDENT, unidad),
        unidad=unidad,
        vecino=persona(Rol.RESIDENT, unidad_vecino),
        unidad_vecino=unidad_vecino,
    )


async def _zonas(cliente: httpx.AsyncClient, c: Conjunto) -> dict[str, dict[str, object]]:
    respuesta = await cliente.get("/api/v1/zonas-comunes", headers=c.residente.encabezados(c.id))
    assert respuesta.status_code == 200, respuesta.text
    return {z["nombre"]: z for z in respuesta.json()}


async def _reservar(
    cliente: httpx.AsyncClient, c: Conjunto, persona: Persona, unidad: UUID, zona: str, dia: date
) -> httpx.Response:
    return await cliente.post(
        "/api/v1/reservas",
        headers=persona.encabezados(c.id),
        json={
            "zonaId": zona,
            "unidadId": str(unidad),
            "fecha": dia.isoformat(),
            "horaInicio": "10:00",
            "horaFin": "12:00",
            "asistentes": 10,
            "aceptoReglamento": True,
        },
    )


async def _sancionar(cliente: httpx.AsyncClient, c: Conjunto) -> str:
    """Abre, cita, recibe descargos y el consejo sanciona por unanimidad."""
    conductas = await cliente.get(
        "/api/v1/convivencia/conductas", headers=c.admin.encabezados(c.id)
    )
    conducta = conductas.json()[0]
    assert conducta["diasRestriccion"] == DIAS
    abierto = await cliente.post(
        "/api/v1/convivencia/procesos",
        headers=c.admin.encabezados(c.id),
        json={
            "unidadId": str(c.unidad),
            "conductaId": conducta["id"],
            "hechos": "Se rompieron sillas del salón en una fiesta",
            "origen": "ADMIN",
        },
    )
    assert abierto.status_code == 201, abierto.text
    url = f"/api/v1/convivencia/procesos/{abierto.json()['id']}"
    citacion = await cliente.post(
        f"{url}/citacion", headers=c.admin.encabezados(c.id), json={"texto": "Descargos"}
    )
    assert citacion.status_code == 200, citacion.text
    descargos = await cliente.post(
        f"{url}/descargos", headers=c.residente.encabezados(c.id), data={"texto": "Fue sin culpa"}
    )
    assert descargos.status_code == 200, descargos.text
    for consejero in c.consejeros:
        voto = await cliente.post(
            f"{url}/votos", headers=consejero.encabezados(c.id), json={"sancionar": True}
        )
        assert voto.status_code == 200, voto.text
    return url


def _avisos(escenario: Escenario, conjunto: UUID, prefijo: str) -> int:
    return int(
        escenario.consultar(
            "SELECT count(*) FROM envios_correo WHERE conjunto_id = %s AND asunto LIKE %s",
            (conjunto, f"{prefijo}%"),
        )
    )


async def test_restriccion_corre_desde_la_firmeza_y_respeta_zonas_esenciales(
    cliente: httpx.AsyncClient, escenario: Escenario, dependencias: Dependencias
) -> None:
    c = await _conjunto(cliente, escenario)
    zonas = await _zonas(cliente, c)
    salon, lavanderia = str(zonas["Salón social"]["id"]), str(zonas["Lavandería"]["id"])
    assert zonas["Lavandería"]["esencial"] is True
    assert zonas["Salón social"]["esencial"] is False
    hoy = _hoy()

    url = await _sancionar(cliente, c)
    sancion = await cliente.get(url, headers=c.residente.encabezados(c.id))
    proceso = sancion.json()["proceso"]
    assert proceso["estado"] == "SANCIONADO"
    assert proceso["diasRestriccion"] == DIAS
    assert proceso["restriccionDesde"] is None
    decision = next(a for a in sancion.json()["actuaciones"] if a["tipo"] == "DECISION")
    assert "zonas comunes no esenciales" in decision["texto"]

    # Mientras la sanción no está en firme, la unidad reserva con normalidad.
    previa = await _reservar(cliente, c, c.residente, c.unidad, salon, hoy + timedelta(days=5))
    assert previa.status_code == 201, previa.text

    # Vencido el plazo del recurso, la tarea diaria la deja en firme y la restricción empieza.
    escenario.consultar(
        "UPDATE procesos_sancion SET plazo_recurso = %s WHERE id = %s RETURNING id",
        (hoy - timedelta(days=1), url.rsplit("/", 1)[1]),
    )
    resultado = await ejecutar_tareas_periodicas(dependencias)
    assert resultado["sancionesEnFirme"] >= 1
    firme = (await cliente.get(url, headers=c.residente.encabezados(c.id))).json()["proceso"]
    assert firme["estado"] == "EN_FIRME"
    assert firme["restriccionDesde"] == hoy.isoformat()
    assert firme["restriccionHasta"] == (hoy + timedelta(days=DIAS - 1)).isoformat()
    # La reserva que ya tenía no se cancela sola: la administración recibe el aviso.
    assert _avisos(escenario, c.id, "Reservas durante una restricción") >= 1
    assert _avisos(escenario, c.id, "Sanción en firme") >= 1

    dia = hoy + timedelta(days=3)
    restringida = await _reservar(cliente, c, c.residente, c.unidad, salon, dia)
    assert restringida.status_code == 409, restringida.text
    assert restringida.json()["codigo"] == "UNIDAD_RESTRINGIDA"
    assert "Lavandería" not in restringida.json()["mensaje"]
    # La zona esencial no se restringe, la otra unidad no está sancionada y el día siguiente al
    # fin de la restricción ya se puede reservar.
    esencial = await _reservar(cliente, c, c.residente, c.unidad, lavanderia, dia)
    assert esencial.status_code == 201, esencial.text
    vecino = await _reservar(cliente, c, c.vecino, c.unidad_vecino, salon, dia + timedelta(days=1))
    assert vecino.status_code == 201, vecino.text
    despues = await _reservar(cliente, c, c.residente, c.unidad, salon, hoy + timedelta(days=DIAS))
    assert despues.status_code == 201, despues.text

    # La unidad ve su restricción; el vecino no; la administración y el consejo, todas.
    propias = await cliente.get(
        "/api/v1/convivencia/restricciones", headers=c.residente.encabezados(c.id)
    )
    assert propias.status_code == 200, propias.text
    assert [(r["unidadId"], r["hasta"]) for r in propias.json()] == [
        (str(c.unidad), firme["restriccionHasta"])
    ]
    ajenas = await cliente.get(
        "/api/v1/convivencia/restricciones", headers=c.vecino.encabezados(c.id)
    )
    assert ajenas.json() == []
    for persona in (c.admin, c.consejeros[0]):
        todas = await cliente.get(
            "/api/v1/convivencia/restricciones", headers=persona.encabezados(c.id)
        )
        assert len(todas.json()) == 1

    # Terminado el periodo deja de figurar como vigente.
    escenario.consultar(
        "UPDATE procesos_sancion SET restriccion_desde = %s, restriccion_hasta = %s "
        "WHERE id = %s RETURNING id",
        (
            hoy - timedelta(days=DIAS),
            hoy - timedelta(days=1),
            url.rsplit("/", 1)[1],
        ),
    )
    vencida = await cliente.get(
        "/api/v1/convivencia/restricciones", headers=c.residente.encabezados(c.id)
    )
    assert vencida.json() == []
    libre = await _reservar(cliente, c, c.residente, c.unidad, salon, dia)
    assert libre.status_code == 201, libre.text


async def test_recurso_confirmado_aplica_la_restriccion_y_revocado_no(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    c = await _conjunto(cliente, escenario)
    salon = str((await _zonas(cliente, c))["Salón social"]["id"])
    hoy = _hoy()

    async def recurrir_y_votar(url: str, confirmar: bool) -> dict[str, object]:
        recurso = await cliente.post(
            f"{url}/recurso", headers=c.residente.encabezados(c.id), data={"texto": "Apelo"}
        )
        assert recurso.status_code == 200, recurso.text
        # Con dos consejeros, un voto por revocar ya impide la mayoría para confirmar.
        proceso: dict[str, object] = recurso.json()["proceso"]
        for consejero in c.consejeros:
            if proceso["estado"] != "EN_RECURSO":
                break
            respuesta = await cliente.post(
                f"{url}/votos", headers=consejero.encabezados(c.id), json={"sancionar": confirmar}
            )
            assert respuesta.status_code == 200, respuesta.text
            proceso = respuesta.json()["proceso"]
        return proceso

    revocado = await recurrir_y_votar(await _sancionar(cliente, c), confirmar=False)
    assert revocado["estado"] == "ARCHIVADO"
    assert revocado["restriccionDesde"] is None
    libre = await _reservar(cliente, c, c.residente, c.unidad, salon, hoy + timedelta(days=2))
    assert libre.status_code == 201, libre.text

    confirmado = await recurrir_y_votar(await _sancionar(cliente, c), confirmar=True)
    assert confirmado["estado"] == "EN_FIRME"
    assert confirmado["restriccionDesde"] == hoy.isoformat()
    restringida = await _reservar(cliente, c, c.residente, c.unidad, salon, hoy + timedelta(days=4))
    assert restringida.status_code == 409
    assert restringida.json()["codigo"] == "UNIDAD_RESTRINGIDA"
