from datetime import date, timedelta
from decimal import Decimal
from uuid import UUID

import httpx

from app.domain.consejo import EstadoCambioConsejo, resultado_votacion
from app.domain.enums import Rol, TipoResidente
from app.main import Dependencias, ejecutar_tareas_periodicas
from tests.conftest import Escenario, Persona

PDF = b"%PDF-1.7\n% acta de prueba\n"
HOY = date.today()


class Conjunto:
    def __init__(self, escenario: Escenario, propietarios: int) -> None:
        self.escenario = escenario
        self.super_admin = escenario.persona(super_admin=True, mfa=True)
        self.politica = escenario.politica(self.super_admin)
        escenario.acepta(self.super_admin, self.politica)
        self.id = escenario.conjunto(self.super_admin)
        self.admin = self._con_politica(escenario.persona(mfa=True))
        escenario.membresia(self.admin, self.id, Rol.ADMIN)
        self.propietarios: list[Persona] = []
        for i in range(propietarios):
            unidad = escenario.unidad(self.id, f"{101 + i}", Decimal(100) / propietarios)
            persona = self._con_politica(escenario.persona())
            escenario.membresia(persona, self.id, Rol.RESIDENT, unidad, TipoResidente.PROPIETARIO)
            self.propietarios.append(persona)

    def _con_politica(self, persona: Persona) -> Persona:
        return self.escenario.con_consentimiento(persona, self.politica)

    def consejero(self, persona: Persona) -> UUID:
        return self.escenario.consejero(persona, self.id, self.super_admin)


async def _proponer(
    cliente: httpx.AsyncClient,
    c: Conjunto,
    entrantes: list[Persona],
    salientes: list[UUID] = [],  # noqa: B006
    periodo_hasta: date | None = None,
) -> httpx.Response:
    return await cliente.post(
        "/api/v1/consejo/cambios",
        headers=c.admin.encabezados(c.id),
        files={"acta": ("acta.pdf", PDF, "application/pdf")},
        data={
            "fechaAsamblea": HOY.isoformat(),
            "periodoHasta": (periodo_hasta or HOY + timedelta(days=365)).isoformat(),
            "entrantes": [str(p.id) for p in entrantes],
            "salientes": [str(m) for m in salientes],
        },
    )


def _correos(escenario: Escenario, tipo: str, destinatario: str) -> int:
    return int(
        escenario.consultar(
            "SELECT count(*) FROM envios_correo WHERE tipo = %s AND destinatario = %s",
            (tipo, destinatario),
        )
    )


def test_la_mayoria_decide() -> None:
    assert resultado_votacion(3, 2, 0) == EstadoCambioConsejo.APROBADO
    assert resultado_votacion(3, 1, 1) == EstadoCambioConsejo.PENDIENTE
    assert resultado_votacion(3, 0, 2) == EstadoCambioConsejo.RECHAZADO
    assert resultado_votacion(4, 2, 2) == EstadoCambioConsejo.RECHAZADO
    assert resultado_votacion(4, 2, 1) == EstadoCambioConsejo.PENDIENTE
    assert resultado_votacion(1, 1, 0) == EstadoCambioConsejo.APROBADO


async def test_el_primer_consejo_lo_valida_tucasa(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    c = Conjunto(escenario, 3)
    a, b, externo = c.propietarios[0], c.propietarios[1], escenario.persona()

    rechazo = await _proponer(cliente, c, [a, externo])
    assert rechazo.json()["codigo"] == "NO_ES_PROPIETARIO"

    propuesta = await _proponer(cliente, c, [a, b])
    assert propuesta.status_code == 201, propuesta.text
    cambio = propuesta.json()
    assert cambio["revisa"] == "PLATAFORMA"
    assert {p["nombreCompleto"] for p in cambio["entrantes"]} == {"Persona de prueba"}
    assert _correos(escenario, "CAMBIO_CONSEJO_PROPUESTO", c.super_admin.email) == 1

    otra = await _proponer(cliente, c, [c.propietarios[2]])
    assert otra.json()["codigo"] == "CAMBIO_PENDIENTE"

    # Un propietario no ve la sección ni vota.
    ajeno = await cliente.get("/api/v1/consejo", headers=a.encabezados(c.id))
    assert ajeno.status_code == 403

    pendientes = await cliente.get(
        "/api/v1/plataforma/cambios-consejo", headers=c.super_admin.encabezados()
    )
    assert [p["id"] for p in pendientes.json()] == [cambio["id"]]
    acta = await cliente.get(
        f"/api/v1/plataforma/cambios-consejo/{cambio['id']}/acta",
        headers=c.super_admin.encabezados(),
    )
    assert acta.status_code == 200

    sin_motivo = await cliente.post(
        f"/api/v1/plataforma/cambios-consejo/{cambio['id']}/resolver",
        headers=c.super_admin.encabezados(),
        json={"aprobar": False},
    )
    assert sin_motivo.json()["codigo"] == "MOTIVO_REQUERIDO"
    aprobado = await cliente.post(
        f"/api/v1/plataforma/cambios-consejo/{cambio['id']}/resolver",
        headers=c.super_admin.encabezados(),
        json={"aprobar": True},
    )
    assert aprobado.status_code == 204, aprobado.text

    vista = (await cliente.get("/api/v1/consejo", headers=c.admin.encabezados(c.id))).json()
    assert {m["usuarioId"] for m in vista["miembros"]} == {str(a.id), str(b.id)}
    assert vista["periodoHasta"] == (HOY + timedelta(days=365)).isoformat()
    assert vista["pendiente"] is None
    assert [h["estado"] for h in vista["historial"]] == ["APROBADO"]
    assert [p["id"] for p in vista["candidatos"]] == [str(c.propietarios[2].id)]
    assert _correos(escenario, "CAMBIO_CONSEJO_RESUELTO", a.email) == 1
    # Los propietarios ven en el inicio que cambió el consejo.
    novedades = (
        await cliente.get("/api/v1/novedades", headers=c.propietarios[2].encabezados(c.id))
    ).json()
    assert [(n["tipo"], n["detalle"]) for n in novedades] == [
        ("CONSEJO", "Entran: Persona de prueba, Persona de prueba")
    ]


async def test_el_consejo_saliente_aprueba_por_mayoria(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    c = Conjunto(escenario, 5)
    a, b, d, nuevo, otro = c.propietarios
    membresias = [c.consejero(p) for p in (a, b, d)]

    propuesta = await _proponer(cliente, c, [nuevo], [membresias[2]])
    assert propuesta.status_code == 201, propuesta.text
    cambio = propuesta.json()
    assert cambio["revisa"] == "CONSEJO"
    assert cambio["votosNecesarios"] == 2
    assert _correos(escenario, "CAMBIO_CONSEJO_PROPUESTO", d.email) == 1

    url = f"/api/v1/consejo/cambios/{cambio['id']}/votos"
    externo = await cliente.post(url, headers=nuevo.encabezados(c.id), json={"voto": "APROBADO"})
    assert externo.status_code == 403

    # Quien sale también vota.
    primero = await cliente.post(url, headers=d.encabezados(c.id), json={"voto": "APROBADO"})
    assert primero.json() == {"estado": "PENDIENTE"}
    # El menú cuenta el cambio solo a los consejeros que aún no votan.
    por_votar = await cliente.get("/api/v1/pendientes", headers=b.encabezados(c.id))
    assert por_votar.json() == [
        {
            "clave": "cambios_consejo_por_votar",
            "texto": "Cambio de consejo esperando tu voto",
            "cantidad": 1,
            "ruta": "/consejo-administracion",
        }
    ]
    ya_voto = await cliente.get("/api/v1/pendientes", headers=d.encabezados(c.id))
    assert ya_voto.json() == []
    repetido = await cliente.post(url, headers=d.encabezados(c.id), json={"voto": "APROBADO"})
    assert repetido.json()["codigo"] == "YA_VOTO"
    vista_b = (await cliente.get("/api/v1/consejo", headers=b.encabezados(c.id))).json()
    assert vista_b["puedeVotar"] and not vista_b["yaVoto"]
    assert vista_b["candidatos"] == []

    segundo = await cliente.post(url, headers=a.encabezados(c.id), json={"voto": "APROBADO"})
    assert segundo.json() == {"estado": "APROBADO"}

    vista = (await cliente.get("/api/v1/consejo", headers=c.admin.encabezados(c.id))).json()
    assert {m["usuarioId"] for m in vista["miembros"]} == {str(a.id), str(b.id), str(nuevo.id)}
    salio = await cliente.get("/api/v1/consejo", headers=d.encabezados(c.id))
    assert salio.status_code == 403
    assert _correos(escenario, "CAMBIO_CONSEJO_RESUELTO", d.email) == 1
    assert _correos(escenario, "CAMBIO_CONSEJO_RESUELTO", nuevo.email) == 1

    # Un rechazo necesita motivo; con la mayoría en contra, se rechaza.
    segunda = await _proponer(cliente, c, [otro])
    url = f"/api/v1/consejo/cambios/{segunda.json()['id']}/votos"
    sin_motivo = await cliente.post(url, headers=a.encabezados(c.id), json={"voto": "RECHAZADO"})
    assert sin_motivo.json()["codigo"] == "MOTIVO_REQUERIDO"
    for p in (a, b):
        voto = await cliente.post(
            url,
            headers=p.encabezados(c.id),
            json={"voto": "RECHAZADO", "comentario": "No coincide con el acta"},
        )
    assert voto.json() == {"estado": "RECHAZADO"}
    vista = (await cliente.get("/api/v1/consejo", headers=c.admin.encabezados(c.id))).json()
    assert vista["historial"][0]["estado"] == "RECHAZADO"
    assert "No coincide con el acta" in vista["historial"][0]["motivoRechazo"]


async def test_validaciones_y_cancelacion(cliente: httpx.AsyncClient, escenario: Escenario) -> None:
    c = Conjunto(escenario, 2)
    a, b = c.propietarios
    membresia = c.consejero(a)

    vacio = await _proponer(cliente, c, [])
    assert vacio.json()["codigo"] == "CAMBIO_VACIO"
    ya = await _proponer(cliente, c, [a])
    assert ya.json()["codigo"] == "YA_ES_CONSEJERO"
    sin_consejo = await _proponer(cliente, c, [], [membresia])
    assert sin_consejo.json()["codigo"] == "CONSEJO_VACIO"
    vencido = await _proponer(cliente, c, [b], periodo_hasta=HOY)
    assert vencido.json()["codigo"] == "PERIODO_VENCIDO"

    propuesta = await _proponer(cliente, c, [b])
    cancelar = f"/api/v1/consejo/cambios/{propuesta.json()['id']}/cancelar"
    ajena = await cliente.post(cancelar, headers=a.encabezados(c.id))
    assert ajena.status_code == 403
    assert (await cliente.post(cancelar, headers=c.admin.encabezados(c.id))).status_code == 204
    otra = await _proponer(cliente, c, [b])
    assert otra.status_code == 201


async def test_aviso_cuando_vence_el_periodo(
    cliente: httpx.AsyncClient, escenario: Escenario, dependencias: Dependencias
) -> None:
    c = Conjunto(escenario, 1)
    propuesta = await _proponer(cliente, c, [c.propietarios[0]])
    await cliente.post(
        f"/api/v1/plataforma/cambios-consejo/{propuesta.json()['id']}/resolver",
        headers=c.super_admin.encabezados(),
        json={"aprobar": True},
    )
    escenario.consultar(
        "UPDATE cambios_consejo SET fecha_asamblea = %s, periodo_hasta = %s "
        "WHERE id = %s RETURNING id",
        (HOY - timedelta(days=400), HOY - timedelta(days=1), propuesta.json()["id"]),
    )
    for _ in range(2):
        await ejecutar_tareas_periodicas(dependencias)
    assert _correos(escenario, "PERIODO_CONSEJO_VENCIDO", c.admin.email) == 1
    vista = (await cliente.get("/api/v1/consejo", headers=c.admin.encabezados(c.id))).json()
    assert vista["vencido"] is True
