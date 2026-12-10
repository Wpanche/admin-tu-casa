"""Revisión del módulo de comunidad: recaudo y devolución de reservas, copia de la conducta en
el proceso, historial por ocupante, renovación de pólizas, consejeros impedidos, tareas
periódicas por ítem, motivo al aplazar, esquema de portería, vencimiento y tope de reservas y
año local del radicado.

Las franjas se piden para mañana o después, y las fechas pasadas se fijan directamente en la
base: ninguna prueba depende de la hora del día en que corre."""

from datetime import date, datetime, timedelta
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

import httpx
import pytest

from app.api.deps import Dependencias
from app.application import convivencia as app_convivencia
from app.application.convivencia import abrir as abrir_proceso
from app.application.identidad import contexto_en_conjunto
from app.application.pqrs import radicar
from app.domain.cartera import periodo_de
from app.domain.enums import OrigenSancion, Rol, TipoHechoContable, TipoPqrs, TipoResidente
from app.infrastructure.repositories.postgres import UnidadDeTrabajoPostgres
from app.main import ejecutar_tareas_periodicas
from tests.api import test_comunidad as comunidad
from tests.api import test_gestion as gestion
from tests.conftest import Escenario, Persona

ZONA = ZoneInfo("America/Bogota")
PDF = b"%PDF-1.4 documento de pruebas"


def _hoy() -> date:
    return datetime.now(ZONA).date()


def _correos(escenario: Escenario, conjunto: UUID, asunto: str) -> int:
    return int(
        escenario.consultar(
            "SELECT count(*) FROM envios_correo WHERE conjunto_id = %s AND asunto LIKE %s",
            (conjunto, f"{asunto}%"),
        )
    )


def _auditorias(escenario: Escenario, conjunto: UUID, accion: str) -> int:
    return int(
        escenario.consultar(
            "SELECT count(*) FROM audit_log WHERE conjunto_id = %s AND accion = %s",
            (conjunto, accion),
        )
    )


async def _reservar(
    cliente: httpx.AsyncClient, c: comunidad.Conjunto, cuerpo: dict[str, object]
) -> httpx.Response:
    return await cliente.post(
        "/api/v1/reservas", headers=c.residente.encabezados(c.id), json=cuerpo
    )


async def _resolver(
    cliente: httpx.AsyncClient, c: comunidad.Conjunto, reserva_id: str
) -> httpx.Response:
    return await cliente.post(
        f"/api/v1/reservas/{reserva_id}/resolucion",
        headers=c.admin.encabezados(c.id),
        json={"aprobar": True},
    )


async def _pagar(
    cliente: httpx.AsyncClient, c: comunidad.Conjunto, reserva_id: str
) -> httpx.Response:
    """Aprueba la reserva, el residente reporta el pago y la administración lo confirma."""
    aprobada = await _resolver(cliente, c, reserva_id)
    assert aprobada.json()["estado"] == "APROBADA", aprobada.text
    reportado = await cliente.post(
        f"/api/v1/reservas/{reserva_id}/pago",
        headers=c.residente.encabezados(c.id),
        files={"comprobante": ("pago.pdf", comunidad.PDF, "application/pdf")},
    )
    assert reportado.status_code == 200, reportado.text
    return await _resolver(cliente, c, reserva_id)


# --- 1. Recaudo fijo y devolución de la reserva pagada ------------------------------------


async def test_reserva_pagada_fija_el_recaudo_y_al_cancelar_registra_la_devolucion(
    cliente: httpx.AsyncClient, escenario: Escenario, dependencias: Dependencias
) -> None:
    c = await comunidad._conjunto(cliente, escenario)
    zonas = await comunidad._zonas(cliente, c)
    manana = _hoy() + timedelta(days=1)
    pendiente = await _reservar(
        cliente, c, comunidad._reserva(zonas["Salón social"], c.unidad, manana, "18:00", "21:00")
    )
    assert pendiente.status_code == 201, pendiente.text
    assert pendiente.json()["pagadaEn"] is None
    reserva_id = pendiente.json()["id"]

    aprobada = await _pagar(cliente, c, reserva_id)
    assert aprobada.status_code == 200, aprobada.text
    assert aprobada.json()["estado"] == "CONFIRMADA"
    assert aprobada.json()["pagadaEn"] is not None
    assert aprobada.json()["devolucion"] is None

    cancelada = await cliente.post(
        f"/api/v1/reservas/{reserva_id}/cancelar",
        headers=c.residente.encabezados(c.id),
        json={"motivo": "Cambio de planes"},
    )
    assert cancelada.status_code == 200, cancelada.text
    cuerpo = cancelada.json()
    assert cuerpo["estado"] == "CANCELADA"
    # La fecha del recaudo no cambia; con la política por defecto (100 %) la devolución
    # completa queda pendiente hasta que la administración la pague (migración 0034).
    assert cuerpo["pagadaEn"] == aprobada.json()["pagadaEn"]
    assert cuerpo["devolucion"]["valor"] == 150_000
    assert cuerpo["devolucion"]["estado"] == "PENDIENTE"
    assert _auditorias(escenario, c.id, "RESERVA_DEVOLUCION_CALCULADA") == 1
    assert _correos(escenario, c.id, "Devolución pendiente") == 1
    pagada = await cliente.post(
        f"/api/v1/reservas/{reserva_id}/devolucion/pago",
        headers=c.admin.encabezados(c.id),
        data={"medio": "TRANSFERENCIA", "fecha": _hoy().isoformat(), "referencia": "TRF-1"},
    )
    assert pagada.status_code == 200, pagada.text

    # Recaudo en un mes y pago de la devolución en el siguiente: cada hecho va en su mes.
    escenario.consultar(
        "UPDATE reservas_zona SET pagada_en = '2025-03-20 10:00-05' WHERE id = %s RETURNING id",
        (reserva_id,),
    )
    escenario.consultar(
        "UPDATE devoluciones_reserva SET pagada_en = '2025-04-05 10:00-05' "
        "WHERE reserva_id = %s RETURNING id",
        (reserva_id,),
    )
    async with dependencias.pool.connection() as conexion:
        repositorio = UnidadDeTrabajoPostgres(conexion).contabilidad
        marzo = await repositorio.hechos(c.id, date(2025, 3, 1), date(2025, 3, 31), str(ZONA))
        abril = await repositorio.hechos(c.id, date(2025, 4, 1), date(2025, 4, 30), str(ZONA))
    assert [(h.tipo, h.valor, h.fecha) for h in marzo] == [
        (TipoHechoContable.RESERVA_ZONA, 150_000, date(2025, 3, 20))
    ]
    assert [(h.tipo, h.valor, h.fecha) for h in abril] == [
        (TipoHechoContable.REEMBOLSO_RESERVA, 150_000, date(2025, 4, 5))
    ]


# --- 9. Vencimiento, tope y nueva validación al confirmar ----------------------------------


async def test_reservas_pendientes_vencen_y_la_unidad_tiene_tope_por_zona(
    cliente: httpx.AsyncClient, escenario: Escenario, dependencias: Dependencias
) -> None:
    c = await comunidad._conjunto(cliente, escenario)
    zonas = await comunidad._zonas(cliente, c)
    bbq, salon = zonas["Zona BBQ"], zonas["Salón social"]
    hoy = _hoy()

    # Tope por defecto: dos reservas activas por unidad en una misma zona.
    for dias in (1, 2):
        hecha = await _reservar(
            cliente,
            c,
            comunidad._reserva(bbq, c.unidad, hoy + timedelta(days=dias), "10:00", "12:00"),
        )
        assert hecha.status_code == 201, hecha.text
    tope = await _reservar(
        cliente, c, comunidad._reserva(bbq, c.unidad, hoy + timedelta(days=3), "10:00", "12:00")
    )
    assert tope.status_code == 409, tope.text
    assert tope.json()["codigo"] == "TOPE_RESERVAS"

    # Una pendiente que superó las horas de espera se cancela sola, con aviso.
    pendiente = await _reservar(
        cliente, c, comunidad._reserva(salon, c.unidad, hoy + timedelta(days=5), "18:00", "21:00")
    )
    assert pendiente.status_code == 201, pendiente.text
    vigente = await _reservar(
        cliente, c, comunidad._reserva(salon, c.unidad, hoy + timedelta(days=6), "18:00", "21:00")
    )
    assert vigente.status_code == 201, vigente.text
    escenario.consultar(
        "UPDATE reservas_zona SET creada_en = now() - interval '49 hours' WHERE id = %s "
        "RETURNING id",
        (pendiente.json()["id"],),
    )
    resultado = await ejecutar_tareas_periodicas(dependencias)
    assert resultado["reservasVencidas"] == 1
    assert (await ejecutar_tareas_periodicas(dependencias))["reservasVencidas"] == 0
    lista = await cliente.get("/api/v1/reservas", headers=c.admin.encabezados(c.id))
    estados = {r["id"]: (r["estado"], r["motivo"]) for r in lista.json()}
    estado, motivo = estados[pendiente.json()["id"]]
    assert estado == "CANCELADA"
    assert "Venció" in motivo
    assert estados[vigente.json()["id"]][0] == "PENDIENTE_PAGO"
    assert _auditorias(escenario, c.id, "RESERVA_VENCIDA") == 1
    assert _correos(escenario, c.id, "Reserva vencida") == 1

    # Aprobada y sin pagar: el plazo para pagar corre desde la aprobación.
    assert (await _resolver(cliente, c, vigente.json()["id"])).json()["estado"] == "APROBADA"
    escenario.consultar(
        "UPDATE reservas_zona SET aprobada_en = now() - interval '49 hours' WHERE id = %s "
        "RETURNING id",
        (vigente.json()["id"],),
    )
    assert (await ejecutar_tareas_periodicas(dependencias))["reservasVencidas"] == 1


async def test_confirmar_rechaza_la_franja_pasada_y_la_unidad_en_mora(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    c = await comunidad._conjunto(cliente, escenario)
    zonas = await comunidad._zonas(cliente, c)
    salon = zonas["Salón social"]
    hoy = _hoy()
    pasada = await _reservar(
        cliente, c, comunidad._reserva(salon, c.unidad, hoy + timedelta(days=1), "18:00", "21:00")
    )
    assert pasada.status_code == 201, pasada.text
    escenario.consultar(
        "UPDATE reservas_zona SET fecha_reserva = %s WHERE id = %s RETURNING id",
        (hoy - timedelta(days=1), pasada.json()["id"]),
    )
    respuesta = await _resolver(cliente, c, pasada.json()["id"])
    assert respuesta.status_code == 409, respuesta.text
    assert respuesta.json()["codigo"] == "FRANJA_PASADA"

    # La unidad entró en mora después de pedirla: al confirmar se vuelve a validar.
    en_mora = await _reservar(
        cliente, c, comunidad._reserva(salon, c.unidad, hoy + timedelta(days=2), "18:00", "21:00")
    )
    assert en_mora.status_code == 201, en_mora.text
    facturacion = await cliente.post(
        "/api/v1/cartera/facturacion",
        headers=c.admin.encabezados(c.id),
        json={"periodo": periodo_de(hoy)},
    )
    assert facturacion.status_code == 200, facturacion.text
    escenario.consultar(
        "UPDATE cuentas_cobro SET fecha_emision = %s, fecha_vencimiento = %s "
        "WHERE unidad_id = %s RETURNING id",
        (hoy - timedelta(days=20), hoy - timedelta(days=5), c.unidad),
    )
    respuesta = await _resolver(cliente, c, en_mora.json()["id"])
    assert respuesta.status_code == 409, respuesta.text
    assert respuesta.json()["codigo"] == "UNIDAD_EN_MORA"


# --- 8. Portería ve lo justo -------------------------------------------------------------


async def test_porteria_ve_la_reserva_sin_valor_ni_solicitante(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    c = await comunidad._conjunto(cliente, escenario)
    zonas = await comunidad._zonas(cliente, c)
    reserva = await _reservar(
        cliente,
        c,
        comunidad._reserva(
            zonas["Zona BBQ"],
            c.unidad,
            _hoy() + timedelta(days=1),
            "10:00",
            "12:00",
            observaciones="Cumpleaños de la abuela",
        ),
    )
    assert reserva.status_code == 201, reserva.text
    escenario.consultar(
        "UPDATE reservas_zona SET fecha_reserva = %s WHERE id = %s RETURNING id",
        (_hoy(), reserva.json()["id"]),
    )
    respuesta = await cliente.get("/api/v1/porteria/reservas", headers=c.guarda.encabezados(c.id))
    assert respuesta.status_code == 200, respuesta.text
    [vista] = respuesta.json()
    assert set(vista) == {
        "id",
        "zonaNombre",
        "unidadEtiqueta",
        "fecha",
        "horaInicio",
        "horaFin",
        "asistentes",
        "estado",
    }


# --- 3. Historial por ocupante y hogar en PQRS --------------------------------------------


def _residente(
    escenario: Escenario,
    conjunto: UUID,
    unidad: UUID,
    tipo: TipoResidente,
    desde: date,
    hogar_de: UUID | None = None,
    persona: Persona | None = None,
) -> tuple[Persona, UUID]:
    """Residente que vive en la unidad desde ``desde`` (el arrendatario, con contrato de un
    año; el familiar, en el hogar ``hogar_de``)."""
    if persona is None:
        politica = escenario.consultar("SELECT id FROM politicas_datos LIMIT 1", ())
        persona = escenario.con_consentimiento(escenario.persona(), politica)
    fin = desde + timedelta(days=365) if tipo == TipoResidente.ARRENDATARIO else None
    membresia = escenario.consultar(
        "INSERT INTO membresias (usuario_id, conjunto_id, unidad_id, rol, tipo_residente, "
        "reside_en_unidad, hogar_de_id, fecha_inicio, fecha_fin) "
        "VALUES (%s, %s, %s, %s, %s, true, %s, %s, %s) RETURNING id",
        (persona.id, conjunto, unidad, str(Rol.RESIDENT), str(tipo), hogar_de, desde, fin),
    )
    return persona, membresia


async def test_arrendatario_no_ve_lo_del_ocupante_anterior_y_solo_el_hogar_responde(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    c = await comunidad._conjunto(cliente, escenario)
    zonas = await comunidad._zonas(cliente, c)
    hoy = _hoy()
    titular = escenario.consultar(
        "SELECT id FROM membresias WHERE usuario_id = %s", (c.residente.id,)
    )
    familiar, _ = _residente(
        escenario, c.id, c.unidad, TipoResidente.FAMILIAR, hoy - timedelta(days=30), titular
    )
    arrendatario, _ = _residente(
        escenario, c.id, c.unidad, TipoResidente.ARRENDATARIO, hoy - timedelta(days=30)
    )

    radicada = await cliente.post(
        "/api/v1/pqrs",
        headers=c.residente.encabezados(c.id),
        data={
            "unidadId": str(c.unidad),
            "tipo": "PETICION",
            "asunto": "Filtración",
            "descripcion": "Hay humedad en el techo",
        },
    )
    assert radicada.status_code == 201, radicada.text
    pqrs_id = radicada.json()["id"]
    url = f"/api/v1/pqrs/{pqrs_id}"

    # El familiar es del hogar de quien radicó: responde. El arrendatario la ve, pero no.
    del_hogar = await cliente.get(url, headers=familiar.encabezados(c.id))
    assert del_hogar.json()["puedoResponder"] is True
    otro_hogar = await cliente.get(url, headers=arrendatario.encabezados(c.id))
    assert otro_hogar.status_code == 200, otro_hogar.text
    assert otro_hogar.json()["puedoResponder"] is False
    ajeno = await cliente.post(
        f"{url}/mensajes", headers=arrendatario.encabezados(c.id), data={"mensaje": "Opino"}
    )
    assert ajeno.status_code == 403, ajeno.text
    propio = await cliente.post(
        f"{url}/mensajes", headers=familiar.encabezados(c.id), data={"mensaje": "Sigue igual"}
    )
    assert propio.status_code == 200, propio.text
    assert (
        await cliente.post(f"{url}/cerrar", headers=arrendatario.encabezados(c.id))
    ).status_code == 403

    reserva = await _reservar(
        cliente,
        c,
        comunidad._reserva(zonas["Zona BBQ"], c.unidad, hoy + timedelta(days=1), "10:00", "12:00"),
    )
    assert reserva.status_code == 201, reserva.text

    # Lo radicado y reservado antes de que llegara el arrendatario no lo ve; el propietario sí.
    escenario.consultar(
        "UPDATE pqrs SET creado_en = now() - interval '60 days' WHERE id = %s RETURNING id",
        (pqrs_id,),
    )
    escenario.consultar(
        "UPDATE reservas_zona SET creada_en = now() - interval '60 days' WHERE id = %s "
        "RETURNING id",
        (reserva.json()["id"],),
    )
    assert (await cliente.get(url, headers=arrendatario.encabezados(c.id))).status_code == 404
    lista = await cliente.get("/api/v1/pqrs", headers=arrendatario.encabezados(c.id))
    assert lista.json() == []
    reservas = await cliente.get("/api/v1/reservas", headers=arrendatario.encabezados(c.id))
    assert reservas.json() == []
    dueno = await cliente.get("/api/v1/pqrs", headers=c.residente.encabezados(c.id))
    assert [p["id"] for p in dueno.json()] == [pqrs_id]
    reservas_dueno = await cliente.get("/api/v1/reservas", headers=c.residente.encabezados(c.id))
    assert [r["id"] for r in reservas_dueno.json()] == [reserva.json()["id"]]

    # Lo que el arrendatario radica sí lo ve.
    nueva = await cliente.post(
        "/api/v1/pqrs",
        headers=arrendatario.encabezados(c.id),
        data={
            "unidadId": str(c.unidad),
            "tipo": "QUEJA",
            "asunto": "Ruido",
            "descripcion": "Ruido en el parqueadero",
        },
    )
    assert nueva.status_code == 201, nueva.text
    lista = await cliente.get("/api/v1/pqrs", headers=arrendatario.encabezados(c.id))
    assert [p["id"] for p in lista.json()] == [nueva.json()["id"]]


# --- 10. Año local del radicado ------------------------------------------------------------


async def test_el_radicado_usa_el_anio_local(
    cliente: httpx.AsyncClient, escenario: Escenario, dependencias: Dependencias
) -> None:
    c = await gestion._conjunto(cliente, escenario)
    # 31 de diciembre a las 23:30 en Bogotá ya es 1 de enero en UTC.
    noche_vieja = datetime(2026, 12, 31, 23, 30, tzinfo=ZONA)
    async with dependencias.pool.connection() as conexion, conexion.transaction():
        uow = UnidadDeTrabajoPostgres(conexion)
        residente = await uow.usuarios.por_id(c.residente.id)
        admin = await uow.usuarios.por_id(c.admin.id)
        assert residente is not None and admin is not None
        pqrs = await radicar(
            uow,
            dependencias.almacen,
            dependencias.imagenes,
            dependencias.notificaciones,
            await contexto_en_conjunto(uow, residente, c.id),
            c.unidad,
            TipoPqrs.QUEJA,
            "Pólvora",
            "Pólvora en la terraza",
            None,
            dependencias.archivo_max_bytes,
            noche_vieja,
        )
        proceso = await abrir_proceso(
            uow,
            await contexto_en_conjunto(uow, admin, c.id),
            c.unidad,
            UUID(c.conductas["Art. 25"]),
            "Pólvora en la terraza",
            OrigenSancion.ADMIN,
            None,
            noche_vieja,
        )
    assert pqrs.radicado == "PQRS-2026-0001"
    assert proceso.radicado == "CONV-2026-0001"


# --- 2 y 5. Copia de la conducta y consejeros impedidos -------------------------------------


async def _a_decision(
    cliente: httpx.AsyncClient, c: gestion.Conjunto
) -> tuple[str, httpx.Response]:
    proceso_id = await gestion._abrir(cliente, c, "Art. 25")
    descargos = await cliente.post(
        f"/api/v1/convivencia/procesos/{proceso_id}/descargos",
        headers=c.residente.encabezados(c.id),
        data={"texto": "No fui yo"},
    )
    return proceso_id, descargos


async def _votar(
    cliente: httpx.AsyncClient, c: gestion.Conjunto, proceso_id: str, consejero: Persona
) -> httpx.Response:
    return await cliente.post(
        f"/api/v1/convivencia/procesos/{proceso_id}/votos",
        headers=consejero.encabezados(c.id),
        json={"sancionar": True, "comentario": "Hay pruebas"},
    )


async def test_editar_la_conducta_no_cambia_el_proceso_abierto(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    c = await gestion._conjunto(cliente, escenario)
    proceso_id, descargos = await _a_decision(cliente, c)
    assert descargos.status_code == 200, descargos.text
    # La conducta baja a 50.000 y gana restricción después de abrir el proceso.
    escenario.consultar(
        "UPDATE conductas_sancionables SET valor_multa = 50000, dias_restriccion = 10 "
        "WHERE id = %s RETURNING id",
        (c.conductas["Art. 25"],),
    )
    await _votar(cliente, c, proceso_id, c.consejeros[0])
    sancion = await _votar(cliente, c, proceso_id, c.consejeros[1])
    proceso = sancion.json()["proceso"]
    assert proceso["estado"] == "SANCIONADO"
    # Se decide con los 800.000 de la conducta al abrir (ajustados al tope de dos cuotas).
    assert proceso["valorMulta"] == 600_000
    assert proceso["diasRestriccion"] in {None, 0}


async def test_consejero_que_reside_en_la_unidad_queda_impedido(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    c = await gestion._conjunto(cliente, escenario)
    impedido = c.consejeros[0]
    _residente(escenario, c.id, c.unidad, TipoResidente.ARRENDATARIO, _hoy(), persona=impedido)
    proceso_id, descargos = await _a_decision(cliente, c)
    assert descargos.status_code == 200, descargos.text
    assert descargos.json()["proceso"]["consejerosRequeridos"] == 1
    actuaciones = descargos.json()["actuaciones"]
    [impedimento] = [a for a in actuaciones if a["tipo"] == "IMPEDIMENTO"]
    assert "No votan en esta ronda" in impedimento["texto"]
    url = f"/api/v1/convivencia/procesos/{proceso_id}"
    assert (await cliente.get(url, headers=impedido.encabezados(c.id))).json()[
        "puedoVotar"
    ] is False
    assert (await _votar(cliente, c, proceso_id, impedido)).status_code in {403, 409}
    decidido = await _votar(cliente, c, proceso_id, c.consejeros[1])
    assert decidido.json()["proceso"]["estado"] == "SANCIONADO"

    # Si todos residen en la unidad, nadie puede votar: los descargos se reciben igual y el
    # proceso queda pendiente de instancia (migración 0034).
    titular = escenario.consultar(
        "SELECT id FROM membresias WHERE usuario_id = %s", (c.residente.id,)
    )
    _residente(
        escenario,
        c.id,
        c.unidad,
        TipoResidente.FAMILIAR,
        _hoy(),
        hogar_de=titular,
        persona=c.consejeros[1],
    )
    _, sin_consejo = await _a_decision(cliente, c)
    assert sin_consejo.status_code == 200, sin_consejo.text
    assert sin_consejo.json()["proceso"]["estado"] == "PENDIENTE_INSTANCIA"


# --- 6. Firmeza por ítem -------------------------------------------------------------------


async def _sancionado(cliente: httpx.AsyncClient, c: gestion.Conjunto, escenario: Escenario) -> str:
    proceso_id, descargos = await _a_decision(cliente, c)
    assert descargos.status_code == 200, descargos.text
    for consejero in c.consejeros:
        await _votar(cliente, c, proceso_id, consejero)
    escenario.consultar(
        "UPDATE procesos_sancion SET plazo_recurso = %s WHERE id = %s AND estado = 'SANCIONADO' "
        "RETURNING id",
        (_hoy() - timedelta(days=1), proceso_id),
    )
    return proceso_id


async def test_firmeza_falla_por_proceso_sin_detener_los_demas(
    cliente: httpx.AsyncClient,
    escenario: Escenario,
    dependencias: Dependencias,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    c = await gestion._conjunto(cliente, escenario)
    fallido = await _sancionado(cliente, c, escenario)
    sano = await _sancionado(cliente, c, escenario)
    original = app_convivencia._en_firme

    def en_firme(proceso: Any, hoy: date, ahora: datetime) -> Any:
        if str(proceso.id) == fallido:
            raise RuntimeError("Falla simulada de la prueba")
        return original(proceso, hoy, ahora)

    monkeypatch.setattr(app_convivencia, "_en_firme", en_firme)
    resultado = await ejecutar_tareas_periodicas(dependencias)
    assert resultado["sancionesEnFirme"] == 1

    def estado(proceso_id: str) -> str:
        return str(
            escenario.consultar("SELECT estado FROM procesos_sancion WHERE id = %s", (proceso_id,))
        )

    assert estado(sano) == "EN_FIRME"
    assert estado(fallido) == "SANCIONADO"
    # El fallido no dejó actuaciones a medias; se reintenta en la siguiente corrida.
    firmezas = escenario.consultar(
        "SELECT count(*) FROM actuaciones_sancion WHERE proceso_id = %s AND tipo = 'FIRMEZA'",
        (fallido,),
    )
    assert firmezas == 0
    monkeypatch.setattr(app_convivencia, "_en_firme", original)
    assert (await ejecutar_tareas_periodicas(dependencias))["sancionesEnFirme"] == 1
    assert estado(fallido) == "EN_FIRME"


# --- 4 y 7. Renovación de pólizas y motivo al aplazar --------------------------------------


async def _poliza(
    cliente: httpx.AsyncClient,
    c: gestion.Conjunto,
    inicio: date,
    vence: date,
    tipo: str = "AREAS_COMUNES",
    reemplaza: str | None = None,
) -> httpx.Response:
    datos = {
        "tipo": tipo,
        "aseguradora": "Aseguradora de pruebas",
        "numero": "P-1",
        "valorAsegurado": "1000000000",
        "inicio": inicio.isoformat(),
        "vence": vence.isoformat(),
    }
    if reemplaza:
        datos["reemplazaAId"] = reemplaza
    return await cliente.post(
        "/api/v1/polizas",
        headers=c.admin.encabezados(c.id),
        data=datos,
        files={"documento": ("poliza.pdf", PDF, "application/pdf")},
    )


async def test_renovacion_explicita_de_poliza_con_el_mismo_numero(
    cliente: httpx.AsyncClient, escenario: Escenario, dependencias: Dependencias
) -> None:
    c = await gestion._conjunto(cliente, escenario)
    hoy = _hoy()
    anterior = await _poliza(cliente, c, hoy - timedelta(days=360), hoy + timedelta(days=5))
    assert anterior.status_code == 201, anterior.text
    anterior_id = anterior.json()["id"]
    tablero = await cliente.get("/api/v1/tablero", headers=c.admin.encabezados(c.id))
    assert tablero.json()["polizasPorVencer"] == 1

    # Otro tipo o una que vence antes no la renuevan.
    otro_tipo = await _poliza(
        cliente, c, hoy + timedelta(days=5), hoy + timedelta(days=370), "MANEJO", anterior_id
    )
    assert otro_tipo.status_code in {409, 422}, otro_tipo.text
    antes = await _poliza(cliente, c, hoy, hoy + timedelta(days=2), reemplaza=anterior_id)
    assert antes.status_code in {409, 422}, antes.text

    renovada = await _poliza(
        cliente, c, hoy + timedelta(days=5), hoy + timedelta(days=370), reemplaza=anterior_id
    )
    assert renovada.status_code == 201, renovada.text
    assert renovada.json()["reemplazaAId"] == anterior_id
    otra_vez = await _poliza(
        cliente, c, hoy + timedelta(days=6), hoy + timedelta(days=371), reemplaza=anterior_id
    )
    assert otra_vez.status_code == 409, otra_vez.text
    assert otra_vez.json()["codigo"] == "POLIZA_YA_RENOVADA"
    assert _auditorias(escenario, c.id, "POLIZA_RENOVADA") == 1

    polizas = await cliente.get("/api/v1/polizas", headers=c.admin.encabezados(c.id))
    renovadas = {p["id"]: p["reemplazadaPorId"] for p in polizas.json()}
    assert renovadas[anterior_id] == renovada.json()["id"]
    # La renovada ya no cuenta en el tablero ni alerta.
    tablero = await cliente.get("/api/v1/tablero", headers=c.admin.encabezados(c.id))
    assert tablero.json()["polizasPorVencer"] == 0
    await ejecutar_tareas_periodicas(dependencias)
    assert _correos(escenario, c.id, "Póliza") == 0


async def test_aplazar_plan_o_quitar_certificacion_exige_motivo_y_avisa_al_consejo(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    c = await gestion._conjunto(cliente, escenario)
    admin = c.admin.encabezados(c.id)
    hoy = _hoy()
    activo = await cliente.post(
        "/api/v1/mantenimientos/activos",
        headers=admin,
        json={"nombre": "Ascensor torre 1", "tipo": "Ascensor", "requiereCertificacion": True},
    )
    assert activo.status_code == 201, activo.text
    activo_id = activo.json()["id"]
    sin_certificacion = {
        "nombre": "Ascensor torre 1",
        "tipo": "Ascensor",
        "requiereCertificacion": False,
    }
    url_activo = f"/api/v1/mantenimientos/activos/{activo_id}"
    sin_motivo = await cliente.put(url_activo, headers=admin, json=sin_certificacion)
    assert sin_motivo.status_code == 422, sin_motivo.text
    assert sin_motivo.json()["codigo"] == "MOTIVO_REQUERIDO"

    plan = {
        "activoId": activo_id,
        "actividad": "Revisión preventiva",
        "frecuenciaDias": 30,
        "proximaFecha": (hoy + timedelta(days=2)).isoformat(),
        "diasAlerta": 5,
    }
    creado = await cliente.post("/api/v1/mantenimientos/planes", headers=admin, json=plan)
    assert creado.status_code == 201, creado.text
    url = f"/api/v1/mantenimientos/planes/{creado.json()['id']}"
    aplazado = {**plan, "proximaFecha": (hoy + timedelta(days=40)).isoformat()}
    sin_motivo = await cliente.put(url, headers=admin, json=aplazado)
    assert sin_motivo.status_code == 422, sin_motivo.text
    assert sin_motivo.json()["codigo"] == "MOTIVO_REQUERIDO"

    con_motivo = await cliente.put(
        url, headers=admin, json={**aplazado, "motivo": "El proveedor reprogramó la visita"}
    )
    assert con_motivo.status_code == 200, con_motivo.text
    assert con_motivo.json()["proximaFecha"] == aplazado["proximaFecha"]
    # Estaba dentro de la ventana de aviso: el consejo se entera.
    assert _correos(escenario, c.id, "Mantenimiento aplazado") == len(c.consejeros)
    datos = escenario.consultar(
        "SELECT datos FROM audit_log WHERE conjunto_id = %s "
        "AND accion = 'PLAN_MANTENIMIENTO_ACTUALIZADO'",
        (c.id,),
    )
    assert datos["motivo"] == "El proveedor reprogramó la visita"
    assert datos["cambios"]["proxima_fecha"] == {
        "anterior": plan["proximaFecha"],
        "nuevo": aplazado["proximaFecha"],
    }

    # Adelantar no exige motivo.
    adelantado = await cliente.put(
        url, headers=admin, json={**plan, "proximaFecha": (hoy + timedelta(days=20)).isoformat()}
    )
    assert adelantado.status_code == 200, adelantado.text
