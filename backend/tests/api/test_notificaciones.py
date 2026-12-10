"""Bandeja de notificaciones de la web (la campana) y trámites pendientes del conjunto."""

from decimal import Decimal
from uuid import uuid4

import httpx

from app.application.notificaciones import EVENTO_NOTIFICACION, evento_notificacion
from app.domain.enums import Rol, TipoResidente
from tests.conftest import Escenario


async def test_la_pqrs_radicada_llega_a_la_campana_y_a_los_pendientes_del_admin(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    super_admin = escenario.persona(super_admin=True, mfa=True)
    politica = escenario.politica(super_admin)
    escenario.acepta(super_admin, politica)
    conjunto = escenario.conjunto(super_admin)
    otro_conjunto = escenario.conjunto(super_admin)
    unidad = escenario.unidad(conjunto, "101", Decimal("60.0000"))
    admin = escenario.con_consentimiento(escenario.persona(mfa=True), politica)
    escenario.membresia(admin, conjunto, Rol.ADMIN)
    escenario.membresia(admin, otro_conjunto, Rol.ADMIN)
    residente = escenario.con_consentimiento(escenario.persona(), politica)
    escenario.membresia(residente, conjunto, Rol.RESIDENT, unidad, TipoResidente.PROPIETARIO)

    # Sin pendientes ni notificaciones al empezar.
    vacia = await cliente.get("/api/v1/notificaciones", headers=admin.encabezados(conjunto))
    assert vacia.status_code == 200, vacia.text
    assert vacia.json() == {"sinLeer": 0, "notificaciones": []}
    sin_pendientes = await cliente.get("/api/v1/pendientes", headers=admin.encabezados(conjunto))
    assert sin_pendientes.json() == []

    radicada = await cliente.post(
        "/api/v1/pqrs",
        headers=residente.encabezados(conjunto),
        data={
            "unidadId": str(unidad),
            "tipo": "QUEJA",
            "asunto": "Ruido",
            "descripcion": "<p>Ruido en la <strong>noche</strong></p>",
        },
    )
    assert radicada.status_code == 201, radicada.text
    pqrs_id = radicada.json()["id"]

    bandeja = (
        await cliente.get("/api/v1/notificaciones", headers=admin.encabezados(conjunto))
    ).json()
    assert bandeja["sinLeer"] == 1
    [aviso] = bandeja["notificaciones"]
    assert aviso["titulo"].startswith("Nueva PQRS")
    assert aviso["ruta"] == f"/pqrs/{pqrs_id}"
    assert aviso["leida"] is False
    # El extracto va en texto plano, sin el HTML del editor.
    assert "<" not in aviso["cuerpo"]

    # Cada quien ve solo las suyas, y solo las del conjunto activo.
    del_residente = await cliente.get(
        "/api/v1/notificaciones", headers=residente.encabezados(conjunto)
    )
    assert del_residente.json()["sinLeer"] == 0
    en_otro = await cliente.get("/api/v1/notificaciones", headers=admin.encabezados(otro_conjunto))
    assert en_otro.json() == {"sinLeer": 0, "notificaciones": []}

    pendientes = await cliente.get("/api/v1/pendientes", headers=admin.encabezados(conjunto))
    assert pendientes.json() == [
        {
            "clave": "pqrs_por_responder",
            "texto": "PQRS por resolver",
            "cantidad": 1,
            "ruta": "/pqrs",
        }
    ]
    # El residente no atiende trámites del conjunto.
    nada = await cliente.get("/api/v1/pendientes", headers=residente.encabezados(conjunto))
    assert nada.json() == []

    # Nadie marca como leída una notificación ajena.
    ajena = await cliente.post(
        f"/api/v1/notificaciones/{aviso['id']}/leida", headers=residente.encabezados(conjunto)
    )
    assert ajena.status_code == 404
    inexistente = await cliente.post(
        f"/api/v1/notificaciones/{uuid4()}/leida", headers=admin.encabezados(conjunto)
    )
    assert inexistente.status_code == 404
    leida = await cliente.post(
        f"/api/v1/notificaciones/{aviso['id']}/leida", headers=admin.encabezados(conjunto)
    )
    assert leida.status_code == 204
    despues = (
        await cliente.get("/api/v1/notificaciones", headers=admin.encabezados(conjunto))
    ).json()
    assert despues["sinLeer"] == 0
    assert despues["notificaciones"][0]["leida"] is True

    # La respuesta oficial resuelve la PQRS: sale de los pendientes y le llega al residente.
    respuesta = await cliente.post(
        f"/api/v1/pqrs/{pqrs_id}/mensajes",
        headers=admin.encabezados(conjunto),
        data={"mensaje": "<p>Se habló con el vecino.</p>", "respuestaOficial": "true"},
    )
    assert respuesta.status_code == 200, respuesta.text
    final = await cliente.get("/api/v1/pendientes", headers=admin.encabezados(conjunto))
    assert final.json() == []
    del_residente = (
        await cliente.get("/api/v1/notificaciones", headers=residente.encabezados(conjunto))
    ).json()
    assert del_residente["sinLeer"] == 1
    assert del_residente["notificaciones"][0]["ruta"] == f"/pqrs/{pqrs_id}"


async def test_marcar_todas_como_leidas_solo_toca_el_conjunto_activo(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    super_admin = escenario.persona(super_admin=True, mfa=True)
    politica = escenario.politica(super_admin)
    escenario.acepta(super_admin, politica)
    conjunto = escenario.conjunto(super_admin)
    otro_conjunto = escenario.conjunto(super_admin)
    persona = escenario.con_consentimiento(escenario.persona(), politica)
    unidad = escenario.unidad(conjunto, "101", Decimal("60.0000"))
    otra_unidad = escenario.unidad(otro_conjunto, "201", Decimal("60.0000"))
    escenario.membresia(persona, conjunto, Rol.RESIDENT, unidad, TipoResidente.PROPIETARIO)
    escenario.membresia(
        persona, otro_conjunto, Rol.RESIDENT, otra_unidad, TipoResidente.PROPIETARIO
    )
    for destino in (conjunto, conjunto, otro_conjunto, None):
        escenario.consultar(
            "INSERT INTO notificaciones (usuario_id, conjunto_id, tipo, titulo, cuerpo, ruta, "
            "creada_en) VALUES (%s, %s, 'PRUEBA', 'Aviso', 'Cuerpo', '/inicio', now()) "
            "RETURNING id",
            (persona.id, destino),
        )

    # Las del conjunto activo y las de la plataforma (sin conjunto).
    inicial = await cliente.get("/api/v1/notificaciones", headers=persona.encabezados(conjunto))
    assert inicial.json()["sinLeer"] == 3
    marcadas = await cliente.post(
        "/api/v1/notificaciones/leidas", headers=persona.encabezados(conjunto)
    )
    assert marcadas.status_code == 204
    aqui = await cliente.get("/api/v1/notificaciones", headers=persona.encabezados(conjunto))
    assert aqui.json()["sinLeer"] == 0
    alla = await cliente.get("/api/v1/notificaciones", headers=persona.encabezados(otro_conjunto))
    assert alla.json()["sinLeer"] == 1


def test_el_evento_va_a_los_destinatarios_o_a_todo_el_conjunto_si_son_muchos() -> None:
    conjunto = uuid4()
    pocos = {uuid4() for _ in range(3)}
    evento = evento_notificacion(conjunto, pocos)
    assert evento.tipo == EVENTO_NOTIFICACION
    assert evento.usuario_ids == frozenset(pocos)
    assert evento.roles == frozenset()

    muchos = {uuid4() for _ in range(101)}
    masivo = evento_notificacion(conjunto, muchos)
    assert masivo.usuario_ids == frozenset()
    assert masivo.roles == frozenset(Rol)


async def test_la_solicitud_de_certificado_avisa_a_la_administracion(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    super_admin = escenario.persona(super_admin=True, mfa=True)
    politica = escenario.politica(super_admin)
    escenario.acepta(super_admin, politica)
    conjunto = escenario.conjunto(super_admin)
    unidad = escenario.unidad(conjunto, "101", Decimal("60.0000"))
    admin = escenario.con_consentimiento(escenario.persona(mfa=True), politica)
    escenario.membresia(admin, conjunto, Rol.ADMIN)
    residente = escenario.con_consentimiento(escenario.persona(), politica)
    escenario.membresia(residente, conjunto, Rol.RESIDENT, unidad, TipoResidente.PROPIETARIO)

    solicitud = await cliente.post(
        "/api/v1/cartera/certificados",
        headers=residente.encabezados(conjunto),
        json={"unidadId": str(unidad), "tipo": "CERTIFICADO_DEUDA"},
    )
    assert solicitud.status_code == 201, solicitud.text

    bandeja = (
        await cliente.get("/api/v1/notificaciones", headers=admin.encabezados(conjunto))
    ).json()
    [aviso] = bandeja["notificaciones"]
    assert aviso["titulo"] == "Solicitud de certificado de deuda"
    assert aviso["ruta"] == "/admin/cartera?pestana=certificados"
    pendientes = await cliente.get("/api/v1/pendientes", headers=admin.encabezados(conjunto))
    assert pendientes.json() == [
        {
            "clave": "certificados_por_emitir",
            "texto": "Paz y salvos y certificados por emitir",
            "cantidad": 1,
            "ruta": "/admin/cartera?pestana=certificados",
        }
    ]

    rechazo = await cliente.post(
        f"/api/v1/cartera/certificados/{solicitud.json()['id']}/rechazo",
        headers=admin.encabezados(conjunto),
        json={"motivo": "Prueba"},
    )
    assert rechazo.status_code == 200, rechazo.text
    final = await cliente.get("/api/v1/pendientes", headers=admin.encabezados(conjunto))
    assert final.json() == []
