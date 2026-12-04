import json
from datetime import date, timedelta
from uuid import UUID

import httpx

from app.api.deps import Dependencias
from app.domain.enums import Rol, TipoResidente
from app.main import ejecutar_tareas_periodicas
from tests.conftest import Escenario, Persona
from tests.dobles import AlmacenEnMemoria, CanalPushEnMemoria, ProveedorLlamadasEnMemoria

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 16
ENDPOINT = "https://push-de-pruebas.invalid/suscripcion/"


def _base(escenario: Escenario) -> tuple[Persona, Persona, Persona, UUID, UUID, UUID]:
    super_admin = escenario.persona(super_admin=True, mfa=True)
    politica = escenario.politica(super_admin)
    conjunto = escenario.conjunto(super_admin)
    admin = escenario.con_consentimiento(escenario.persona(mfa=True), politica)
    escenario.membresia(admin, conjunto, Rol.ADMIN)
    guarda = escenario.con_consentimiento(escenario.persona(), politica)
    escenario.membresia(guarda, conjunto, Rol.GUARD)
    unidad = escenario.unidad(conjunto, "101")
    residente = escenario.con_consentimiento(escenario.persona(), politica)
    escenario.membresia(residente, conjunto, Rol.RESIDENT, unidad, TipoResidente.PROPIETARIO)
    return admin, guarda, residente, conjunto, unidad, politica


async def _configurar_porteria(
    cliente: httpx.AsyncClient, admin: Persona, conjunto: UUID, cambios: dict[str, object]
) -> httpx.Response:
    return await cliente.post(
        "/api/v1/configuracion/cambios",
        headers=admin.encabezados(conjunto),
        json={
            "motivo": "Reglas de portería",
            "cambios": [{"parametro": f"porteria.{k}", "valor": v} for k, v in cambios.items()],
        },
    )


async def test_configuracion_de_porteria(cliente: httpx.AsyncClient, escenario: Escenario) -> None:
    admin, _, _, conjunto, _, _ = _base(escenario)
    vigente = await cliente.get("/api/v1/configuracion", headers=admin.encabezados(conjunto))
    seccion = next(s for s in vigente.json()["secciones"] if s["seccion"] == "PORTERIA")
    valores = {p["parametro"]: p["valor"] for p in seccion["parametros"]}
    assert valores["porteria.minutos_espera_aprobacion"] == 3
    assert valores["porteria.meses_retencion_visitantes"] == 12
    assert valores["porteria.trasteo_hora_inicio"] is None

    solo_inicio = await _configurar_porteria(
        cliente, admin, conjunto, {"trasteo_hora_inicio": "08:00"}
    )
    assert solo_inicio.status_code == 422
    invertido = await _configurar_porteria(
        cliente, admin, conjunto, {"trasteo_hora_inicio": "17:00", "trasteo_hora_fin": "08:00"}
    )
    assert invertido.status_code == 422
    fuera_de_rango = await _configurar_porteria(
        cliente, admin, conjunto, {"minutos_espera_aprobacion": 0}
    )
    assert fuera_de_rango.status_code == 422

    aplicado = await _configurar_porteria(
        cliente,
        admin,
        conjunto,
        {
            "trasteo_hora_inicio": "08:00",
            "trasteo_hora_fin": "17:00",
            "trasteo_dias": [6, 1, 2, 2],
            "minutos_espera_aprobacion": 5,
        },
    )
    assert aplicado.status_code == 201, aplicado.text
    vigente = await cliente.get("/api/v1/configuracion", headers=admin.encabezados(conjunto))
    seccion = next(s for s in vigente.json()["secciones"] if s["seccion"] == "PORTERIA")
    valores = {p["parametro"]: p["valor"] for p in seccion["parametros"]}
    assert valores["porteria.trasteo_dias"] == [1, 2, 6]
    assert valores["porteria.trasteo_hora_fin"] == "17:00"
    assert valores["porteria.minutos_espera_aprobacion"] == 5


def _correos(escenario: Escenario, persona: Persona, tipo: str) -> int:
    return int(
        escenario.consultar(
            "SELECT count(*) FROM envios_correo WHERE destinatario = %s AND tipo = %s",
            (persona.email, tipo),
        )
    )


async def test_correspondencia_avisa_la_entrega_y_recuerda_lo_pendiente(
    cliente: httpx.AsyncClient, escenario: Escenario, dependencias: Dependencias
) -> None:
    admin, guarda, residente, conjunto, unidad, _ = _base(escenario)
    vigente = await cliente.get("/api/v1/configuracion", headers=admin.encabezados(conjunto))
    seccion = next(s for s in vigente.json()["secciones"] if s["seccion"] == "PORTERIA")
    valores = {p["parametro"]: p["valor"] for p in seccion["parametros"]}
    assert valores["porteria.dias_recordatorio_correspondencia"] == 3
    fuera_de_rango = await _configurar_porteria(
        cliente, admin, conjunto, {"dias_recordatorio_correspondencia": 31}
    )
    assert fuera_de_rango.status_code == 422

    ids = []
    for tipo in ("PAQUETE", "SOBRE"):
        registro = await cliente.post(
            "/api/v1/correspondencia",
            headers=guarda.encabezados(conjunto),
            data={"unidadId": str(unidad), "tipo": tipo},
        )
        assert registro.status_code == 201, registro.text
        ids.append(registro.json()["id"])

    # Recién llegados no se recuerdan.
    await ejecutar_tareas_periodicas(dependencias)
    assert _correos(escenario, residente, "CORRESPONDENCIA_PENDIENTE") == 0

    # Cuatro días en portería: un solo recordatorio para la unidad, con los dos envíos.
    escenario.consultar(
        "UPDATE correspondencia SET fecha_recepcion = now() - interval '4 days' "
        "WHERE unidad_id = %s RETURNING 1",
        (unidad,),
    )
    resultado = await ejecutar_tareas_periodicas(dependencias)
    assert resultado["correspondenciaPendiente"] >= 1
    assert _correos(escenario, residente, "CORRESPONDENCIA_PENDIENTE") == 1
    assert (
        escenario.consultar(
            "SELECT asunto FROM envios_correo WHERE destinatario = %s "
            "AND tipo = 'CORRESPONDENCIA_PENDIENTE'",
            (residente.email,),
        )
        == "Tienes 2 envíos en portería"
    )
    # No se repite hasta que pasen otra vez los días configurados.
    await ejecutar_tareas_periodicas(dependencias)
    assert _correos(escenario, residente, "CORRESPONDENCIA_PENDIENTE") == 1

    # Al entregar, el hogar sabe quién lo recibió.
    entrega = await cliente.post(
        f"/api/v1/correspondencia/{ids[0]}/entrega",
        headers=guarda.encabezados(conjunto),
        json={"recibidoPor": "Persona que recoge"},
    )
    assert entrega.status_code == 200, entrega.text
    assert _correos(escenario, residente, "CORRESPONDENCIA_ENTREGADA") == 1

    # Con 0 días el conjunto no recuerda nada.
    desactivado = await _configurar_porteria(
        cliente, admin, conjunto, {"dias_recordatorio_correspondencia": 0}
    )
    assert desactivado.status_code == 201, desactivado.text
    escenario.consultar(
        "UPDATE correspondencia SET recordado_en = now() - interval '10 days' "
        "WHERE unidad_id = %s RETURNING 1",
        (unidad,),
    )
    await ejecutar_tareas_periodicas(dependencias)
    assert _correos(escenario, residente, "CORRESPONDENCIA_PENDIENTE") == 1


async def test_correspondencia_con_foto_y_aviso(
    cliente: httpx.AsyncClient,
    escenario: Escenario,
    almacen: AlmacenEnMemoria,
    push: CanalPushEnMemoria,
) -> None:
    admin, guarda, residente, conjunto, unidad, _ = _base(escenario)
    registro = await cliente.post(
        "/api/v1/correspondencia",
        headers=guarda.encabezados(conjunto),
        data={"unidadId": str(unidad), "tipo": "PAQUETE", "remitente": "Tienda en línea"},
        files={"foto": ("paquete.png", PNG, "image/png")},
    )
    assert registro.status_code == 201, registro.text
    assert registro.json()["tieneFoto"] is True
    assert len(almacen.objetos) == 1
    # Sin push activo, el aviso del paquete sale por correo.
    assert push.enviados == []
    assert (
        escenario.consultar(
            "SELECT count(*) FROM envios_correo "
            "WHERE destinatario = %s AND tipo = 'CORRESPONDENCIA'",
            (residente.email,),
        )
        == 1
    )

    propia = await cliente.get("/api/v1/correspondencia", headers=residente.encabezados(conjunto))
    assert [c["remitente"] for c in propia.json()] == ["Tienda en línea"]
    foto = await cliente.get(
        f"/api/v1/correspondencia/{registro.json()['id']}/foto",
        headers=residente.encabezados(conjunto),
    )
    assert foto.status_code == 200

    residente_no_registra = await cliente.post(
        "/api/v1/correspondencia",
        headers=residente.encabezados(conjunto),
        data={"unidadId": str(unidad), "tipo": "SOBRE"},
    )
    assert residente_no_registra.status_code == 403

    entrega = await cliente.post(
        f"/api/v1/correspondencia/{registro.json()['id']}/entrega",
        headers=guarda.encabezados(conjunto),
        json={"recibidoPor": "Persona de prueba"},
    )
    assert entrega.status_code == 200
    assert entrega.json()["estado"] == "ENTREGADO"
    otra_vez = await cliente.post(
        f"/api/v1/correspondencia/{registro.json()['id']}/entrega",
        headers=guarda.encabezados(conjunto),
        json={"recibidoPor": "Persona de prueba"},
    )
    assert otra_vez.status_code == 409
    pendientes = await cliente.get(
        "/api/v1/correspondencia",
        headers=admin.encabezados(conjunto),
        params={"estado": "EN_PORTERIA"},
    )
    assert pendientes.json() == []


async def test_minuta_con_filtros(cliente: httpx.AsyncClient, escenario: Escenario) -> None:
    admin, guarda, residente, conjunto, _, _ = _base(escenario)
    for categoria, descripcion in (("RONDA", "Ronda sin novedad"), ("INCIDENTE", "Puerta abierta")):
        creada = await cliente.post(
            "/api/v1/porteria/minuta",
            headers=guarda.encabezados(conjunto),
            data={"categoria": categoria, "descripcion": descripcion},
        )
        assert creada.status_code == 201, creada.text
    incidentes = await cliente.get(
        "/api/v1/porteria/minuta",
        headers=admin.encabezados(conjunto),
        params={"categoria": "INCIDENTE"},
    )
    assert [e["descripcion"] for e in incidentes.json()] == ["Puerta abierta"]
    residente_no_ve = await cliente.get(
        "/api/v1/porteria/minuta", headers=residente.encabezados(conjunto)
    )
    assert residente_no_ve.status_code == 403


async def test_trasteo_con_aprobacion_y_salida_de_arrendatario(
    cliente: httpx.AsyncClient,
    escenario: Escenario,
    dependencias: Dependencias,
) -> None:
    admin, guarda, residente, conjunto, unidad, politica = _base(escenario)
    arrendatario = escenario.con_consentimiento(escenario.persona(), politica)
    escenario.consultar(
        "INSERT INTO membresias (usuario_id, conjunto_id, unidad_id, rol, tipo_residente, "
        "reside_en_unidad, fecha_fin) VALUES (%s, %s, %s, 'RESIDENT', 'ARRENDATARIO', true, "
        "current_date + 100) RETURNING id",
        (arrendatario.id, conjunto, unidad),
    )
    hoy = dependencias.hoy()
    solicitud = {
        "unidadId": str(unidad),
        "tipo": "SALIDA",
        "fecha": hoy.isoformat(),
        "horaInicio": "00:30",
        "horaFin": "23:00",
        "placaVehiculo": "trk-321",
        "empresa": "Mudanzas",
        "personal": [{"nombre": "Operario Uno", "documento": "1.111.111"}],
    }

    sin_horario = await cliente.post(
        "/api/v1/trasteos", headers=arrendatario.encabezados(conjunto), json=solicitud
    )
    assert sin_horario.status_code == 409
    assert sin_horario.json()["codigo"] == "TRASTEOS_SIN_HORARIO"

    otro_dia = (hoy.isoweekday() % 7) + 1
    configurado = await _configurar_porteria(
        cliente,
        admin,
        conjunto,
        {"trasteo_hora_inicio": "00:00", "trasteo_hora_fin": "23:30", "trasteo_dias": [otro_dia]},
    )
    assert configurado.status_code == 201, configurado.text
    dia_no_permitido = await cliente.post(
        "/api/v1/trasteos", headers=arrendatario.encabezados(conjunto), json=solicitud
    )
    assert dia_no_permitido.status_code == 422
    assert dia_no_permitido.json()["codigo"] == "DIA_NO_PERMITIDO"

    await _configurar_porteria(cliente, admin, conjunto, {"trasteo_dias": [1, 2, 3, 4, 5, 6, 7]})
    creado = await cliente.post(
        "/api/v1/trasteos", headers=arrendatario.encabezados(conjunto), json=solicitud
    )
    assert creado.status_code == 201, creado.text
    trasteo = creado.json()
    assert trasteo["estado"] == "SOLICITADO"
    assert trasteo["placaVehiculo"] == "TRK321"
    assert trasteo["personal"] == [{"nombre": "Operario Uno", "documento": "1111111"}]

    rechazo_sin_motivo = await cliente.post(
        f"/api/v1/trasteos/{trasteo['id']}/resolucion",
        headers=admin.encabezados(conjunto),
        json={"aprobar": False},
    )
    assert rechazo_sin_motivo.status_code == 422
    aprobado = await cliente.post(
        f"/api/v1/trasteos/{trasteo['id']}/resolucion",
        headers=admin.encabezados(conjunto),
        json={"aprobar": True},
    )
    assert aprobado.json()["estado"] == "APROBADO"

    del_dia = await cliente.get("/api/v1/porteria/trasteos", headers=guarda.encabezados(conjunto))
    assert [t["id"] for t in del_dia.json()] == [trasteo["id"]]
    sin_verificar = await cliente.post(
        f"/api/v1/trasteos/{trasteo['id']}/inicio",
        headers=guarda.encabezados(conjunto),
        json={"personalVerificado": False},
    )
    assert sin_verificar.status_code == 422
    iniciado = await cliente.post(
        f"/api/v1/trasteos/{trasteo['id']}/inicio",
        headers=guarda.encabezados(conjunto),
        json={"personalVerificado": True},
    )
    assert iniciado.json()["estado"] == "EN_CURSO"
    terminado = await cliente.post(
        f"/api/v1/trasteos/{trasteo['id']}/fin",
        headers=guarda.encabezados(conjunto),
        data={"novedadesDanos": "Rayón en el ascensor"},
        files={"foto": ("rayon.png", PNG, "image/png")},
    )
    assert terminado.status_code == 200, terminado.text
    assert terminado.json()["estado"] == "TERMINADO"
    assert terminado.json()["tieneFotoNovedad"] is True

    # La salida del arrendatario avisa al propietario y a la administración.
    avisados = escenario.consultar(
        "SELECT array_agg(destinatario::text ORDER BY destinatario) FROM envios_correo "
        "WHERE tipo = 'SALIDA_ARRENDATARIO'",
        (),
    )
    assert sorted(avisados) == sorted([residente.email, admin.email])

    # El propietario que no reside no puede pedir trasteos.
    propietario_ausente = escenario.con_consentimiento(escenario.persona(), politica)
    otra_unidad = escenario.unidad(conjunto, "102")
    escenario.consultar(
        "INSERT INTO membresias (usuario_id, conjunto_id, unidad_id, rol, tipo_residente, "
        "reside_en_unidad) VALUES (%s, %s, %s, 'RESIDENT', 'PROPIETARIO', false) RETURNING id",
        (propietario_ausente.id, conjunto, otra_unidad),
    )
    ajeno = await cliente.post(
        "/api/v1/trasteos",
        headers=propietario_ausente.encabezados(conjunto),
        json={**solicitud, "unidadId": str(otra_unidad)},
    )
    assert ajeno.status_code == 403


async def test_trasteo_sin_aprobacion_y_fecha_pasada(
    cliente: httpx.AsyncClient, escenario: Escenario, dependencias: Dependencias
) -> None:
    admin, _, residente, conjunto, unidad, _ = _base(escenario)
    await _configurar_porteria(
        cliente,
        admin,
        conjunto,
        {
            "trasteo_hora_inicio": "08:00",
            "trasteo_hora_fin": "17:00",
            "trasteo_dias": [1, 2, 3, 4, 5, 6, 7],
            "trasteo_requiere_aprobacion": False,
        },
    )
    manana: date = dependencias.hoy() + timedelta(days=1)
    base = {
        "unidadId": str(unidad),
        "tipo": "ENTRADA",
        "horaInicio": "09:00",
        "horaFin": "12:00",
        "placaVehiculo": "ABC123",
        "personal": [{"nombre": "Operario", "documento": "123456"}],
    }
    pasada = await cliente.post(
        "/api/v1/trasteos",
        headers=residente.encabezados(conjunto),
        json={**base, "fecha": (manana - timedelta(days=2)).isoformat()},
    )
    assert pasada.status_code == 422
    fuera_de_horario = await cliente.post(
        "/api/v1/trasteos",
        headers=residente.encabezados(conjunto),
        json={**base, "fecha": manana.isoformat(), "horaFin": "18:00"},
    )
    assert fuera_de_horario.json()["codigo"] == "HORARIO_NO_PERMITIDO"
    creado = await cliente.post(
        "/api/v1/trasteos",
        headers=residente.encabezados(conjunto),
        json={**base, "fecha": manana.isoformat()},
    )
    assert creado.json()["estado"] == "APROBADO"
    cancelado = await cliente.post(
        f"/api/v1/trasteos/{creado.json()['id']}/cancelar",
        headers=residente.encabezados(conjunto),
    )
    assert cancelado.status_code == 204


async def test_llamada_de_porteria(
    cliente: httpx.AsyncClient,
    escenario: Escenario,
    push: CanalPushEnMemoria,
    salas: ProveedorLlamadasEnMemoria,
) -> None:
    admin, guarda, residente, conjunto, unidad, _ = _base(escenario)
    await cliente.post(
        "/api/v1/push/suscripciones",
        headers=residente.encabezados(),
        json={"endpoint": f"{ENDPOINT}r", "keys": {"p256dh": "B" * 87, "auth": "a" * 22}},
    )
    residente_no_llama = await cliente.post(
        "/api/v1/llamadas", headers=residente.encabezados(conjunto), json={"unidadId": str(unidad)}
    )
    assert residente_no_llama.status_code == 403

    llamada = await cliente.post(
        "/api/v1/llamadas", headers=guarda.encabezados(conjunto), json={"unidadId": str(unidad)}
    )
    assert llamada.status_code == 201, llamada.text
    conexion = llamada.json()
    assert conexion["llamada"]["estado"] == "TIMBRANDO"
    assert conexion["participante"]["ExternalUserId"] == f"guarda-{guarda.id}"
    aviso = json.loads(push.enviados[-1][1])["notification"]
    assert aviso["title"] == "Llamada de portería"

    entrantes = await cliente.get(
        "/api/v1/llamadas/entrantes", headers=residente.encabezados(conjunto)
    )
    assert [l["id"] for l in entrantes.json()] == [conexion["llamada"]["id"]]  # noqa: E741

    contestada = await cliente.post(
        f"/api/v1/llamadas/{conexion['llamada']['id']}/contestar",
        headers=residente.encabezados(conjunto),
    )
    assert contestada.status_code == 200, contestada.text
    assert contestada.json()["llamada"]["estado"] == "CONTESTADA"
    assert contestada.json()["sala"]["MeetingId"] == conexion["sala"]["MeetingId"]

    colgada = await cliente.post(
        f"/api/v1/llamadas/{conexion['llamada']['id']}/colgar",
        headers=residente.encabezados(conjunto),
    )
    assert colgada.json()["estado"] == "TERMINADA"
    assert salas.cerradas == [conexion["sala"]["MeetingId"]]

    sin_respuesta = await cliente.post(
        "/api/v1/llamadas", headers=guarda.encabezados(conjunto), json={"unidadId": str(unidad)}
    )
    no_contestada = await cliente.post(
        f"/api/v1/llamadas/{sin_respuesta.json()['llamada']['id']}/colgar",
        headers=guarda.encabezados(conjunto),
    )
    assert no_contestada.json()["estado"] == "NO_CONTESTADA"

    historial = await cliente.get("/api/v1/llamadas", headers=admin.encabezados(conjunto))
    assert sorted(l["estado"] for l in historial.json()) == ["NO_CONTESTADA", "TERMINADA"]  # noqa: E741


async def test_unidad_en_mora_solicita_y_realiza_su_trasteo(
    cliente: httpx.AsyncClient, escenario: Escenario, dependencias: Dependencias
) -> None:
    """C44: la mora nunca bloquea un trasteo: se solicita, se aprueba y se realiza."""
    admin, guarda, residente, conjunto, unidad, _ = _base(escenario)
    hoy = dependencias.hoy()
    vencida = hoy - timedelta(days=45)
    escenario.consultar(
        "INSERT INTO cuentas_cobro (conjunto_id, unidad_id, periodo, anio, numero, "
        "fecha_emision, fecha_vencimiento, valor_capital, estado, creada_en) "
        "VALUES (%s, %s, %s, %s, 1, %s, %s, 350000, 'VENCIDA', now()) RETURNING id",
        (conjunto, unidad, f"{vencida:%Y-%m}", vencida.year, vencida, vencida),
    )
    escenario.consultar(
        "UPDATE unidades SET estado_cartera = 'EN_MORA' WHERE id = %s RETURNING id", (unidad,)
    )
    assert (
        escenario.consultar(
            "SELECT sum(saldo_pendiente) FROM cuentas_cobro WHERE unidad_id = %s", (unidad,)
        )
        == 350000
    )
    await _configurar_porteria(
        cliente,
        admin,
        conjunto,
        {
            "trasteo_hora_inicio": "00:00",
            "trasteo_hora_fin": "23:30",
            "trasteo_dias": list(range(1, 8)),
        },
    )
    creado = await cliente.post(
        "/api/v1/trasteos",
        headers=residente.encabezados(conjunto),
        json={
            "unidadId": str(unidad),
            "tipo": "ENTRADA",
            "fecha": hoy.isoformat(),
            "horaInicio": "00:30",
            "horaFin": "23:00",
            "placaVehiculo": "MOR123",
            "personal": [{"nombre": "Operario", "documento": "123456"}],
        },
    )
    assert creado.status_code == 201, creado.text
    trasteo = creado.json()
    assert trasteo["estado"] == "SOLICITADO"
    aprobado = await cliente.post(
        f"/api/v1/trasteos/{trasteo['id']}/resolucion",
        headers=admin.encabezados(conjunto),
        json={"aprobar": True},
    )
    assert aprobado.json()["estado"] == "APROBADO"
    iniciado = await cliente.post(
        f"/api/v1/trasteos/{trasteo['id']}/inicio",
        headers=guarda.encabezados(conjunto),
        json={"personalVerificado": True},
    )
    assert iniciado.json()["estado"] == "EN_CURSO"
    terminado = await cliente.post(
        f"/api/v1/trasteos/{trasteo['id']}/fin", headers=guarda.encabezados(conjunto)
    )
    assert terminado.status_code == 200, terminado.text
    assert terminado.json()["estado"] == "TERMINADO"
    # La unidad sigue en mora: el trasteo no dependió de ponerse al día.
    assert (
        escenario.consultar("SELECT estado_cartera FROM unidades WHERE id = %s", (unidad,))
        == "EN_MORA"
    )
