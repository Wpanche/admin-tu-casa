import json
from datetime import UTC, datetime, timedelta
from uuid import UUID

import httpx

from app.api.deps import Dependencias
from app.application.visitas import MAX_DOCUMENTOS_SIN_RESULTADO_POR_MINUTO
from app.domain.enums import Rol, TipoResidente
from app.main import ejecutar_tareas_periodicas, procesar_avisos_push
from tests.conftest import Escenario, Persona
from tests.dobles import CanalPushEnMemoria

ENDPOINT = "https://push-de-pruebas.invalid/suscripcion/"


def _base(escenario: Escenario) -> tuple[Persona, Persona, Persona, UUID, UUID, UUID]:
    """Conjunto con administrador, guarda y un residente que vive en la unidad 101."""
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


def _franja(horas: int = 4) -> tuple[str, str]:
    ahora = datetime.now(UTC)
    return (ahora - timedelta(minutes=5)).isoformat(), (ahora + timedelta(hours=horas)).isoformat()


async def _registrar_visita(
    cliente: httpx.AsyncClient, residente: Persona, conjunto: UUID, unidad: UUID
) -> dict[str, object]:
    inicio, fin = _franja()
    respuesta = await cliente.post(
        "/api/v1/visitas",
        headers=residente.encabezados(conjunto),
        json={
            "unidadId": str(unidad),
            "nombreVisitante": "  Ana   María Gómez ",
            "documentoVisitante": "1.020.304.050",
            "telefonoVisitante": "300 123 4567",
            "placaVehiculo": "abc-123",
            "fechaInicio": inicio,
            "fechaFin": fin,
            "avisoPrivacidadInformado": True,
        },
    )
    assert respuesta.status_code == 201, respuesta.text
    cuerpo: dict[str, object] = respuesta.json()
    return cuerpo


async def test_visita_previa_por_qr_exige_cedula_y_se_usa_una_sola_vez(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    _, guarda, residente, conjunto, unidad, _ = _base(escenario)
    visita = await _registrar_visita(cliente, residente, conjunto, unidad)
    assert visita["nombreVisitante"] == "Ana María Gómez"
    assert visita["documentoVisitante"] == "1020304050"
    assert visita["placaVehiculo"] == "ABC123"
    assert len(str(visita["codigoCorto"])) == 6

    encontrada = await cliente.post(
        "/api/v1/porteria/visitas/codigo",
        headers=guarda.encabezados(conjunto),
        json={"valor": visita["codigoQr"]},
    )
    assert encontrada.status_code == 200, encontrada.text
    datos = encontrada.json()
    assert datos["metodo"] == "QR"
    assert datos["visita"]["vigente"] is True
    # El guarda no recibe los códigos ni el teléfono completo.
    assert "codigoQr" not in datos["visita"]
    assert "codigoCorto" not in datos["visita"]
    assert datos["visita"]["telefonoVisitante"] == "300 *** **67"

    sin_verificar = await cliente.post(
        f"/api/v1/porteria/visitas/{visita['id']}/ingreso",
        headers=guarda.encabezados(conjunto),
        json={"metodo": "QR", "documentoVerificado": False},
    )
    assert sin_verificar.status_code == 422
    assert sin_verificar.json()["codigo"] == "DOCUMENTO_NO_VERIFICADO"

    ingreso = await cliente.post(
        f"/api/v1/porteria/visitas/{visita['id']}/ingreso",
        headers=guarda.encabezados(conjunto),
        json={"metodo": "QR", "documentoVerificado": True},
    )
    assert ingreso.status_code == 201, ingreso.text
    assert ingreso.json()["metodoValidacion"] == "QR"
    assert ingreso.json()["nombrePersona"] == "Ana María Gómez"

    repetido = await cliente.post(
        f"/api/v1/porteria/visitas/{visita['id']}/ingreso",
        headers=guarda.encabezados(conjunto),
        json={"metodo": "QR", "documentoVerificado": True},
    )
    assert repetido.status_code == 409
    assert repetido.json()["codigo"] == "VISITA_USADA"

    salida = await cliente.post(
        f"/api/v1/porteria/accesos/{ingreso.json()['id']}/salida",
        headers=guarda.encabezados(conjunto),
    )
    assert salida.status_code == 200
    assert salida.json()["horaSalida"] is not None

    historial = await cliente.get(
        "/api/v1/visitas",
        headers=residente.encabezados(conjunto),
        params={"unidad_id": str(unidad)},
    )
    assert [v["estado"] for v in historial.json()] == ["USADO"]


async def test_codigo_corto_y_documento_y_limite_de_intentos(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    _, guarda, residente, conjunto, unidad, _ = _base(escenario)
    visita = await _registrar_visita(cliente, residente, conjunto, unidad)

    por_codigo = await cliente.post(
        "/api/v1/porteria/visitas/codigo",
        headers=guarda.encabezados(conjunto),
        json={"valor": str(visita["codigoCorto"]).lower()},
    )
    assert por_codigo.json()["metodo"] == "CODIGO_CORTO"

    por_documento = await cliente.get(
        "/api/v1/porteria/visitas",
        headers=guarda.encabezados(conjunto),
        params={"documento": "1020304050"},
    )
    assert [v["id"] for v in por_documento.json()] == [visita["id"]]

    # Un residente no puede usar la búsqueda de portería.
    ajeno = await cliente.post(
        "/api/v1/porteria/visitas/codigo",
        headers=residente.encabezados(conjunto),
        json={"valor": "ZZZZZZ"},
    )
    assert ajeno.status_code == 403

    for _ in range(3):
        fallido = await cliente.post(
            "/api/v1/porteria/visitas/codigo",
            headers=guarda.encabezados(conjunto),
            json={"valor": "ZZZZZZ"},
        )
        assert fallido.status_code == 404
    bloqueado = await cliente.post(
        "/api/v1/porteria/visitas/codigo",
        headers=guarda.encabezados(conjunto),
        json={"valor": str(visita["codigoCorto"])},
    )
    assert bloqueado.status_code == 429


async def test_aprobacion_en_el_momento_por_push(
    cliente: httpx.AsyncClient,
    escenario: Escenario,
    dependencias: Dependencias,
    push: CanalPushEnMemoria,
) -> None:
    _, guarda, residente, conjunto, unidad, _ = _base(escenario)
    suscrito = await cliente.post(
        "/api/v1/push/suscripciones",
        headers=residente.encabezados(),
        json={
            "endpoint": f"{ENDPOINT}residente",
            "keys": {"p256dh": "B" * 87, "auth": "a" * 22},
            "expirationTime": None,
        },
    )
    assert suscrito.status_code == 204

    solicitud = await cliente.post(
        "/api/v1/porteria/visitas",
        headers=guarda.encabezados(conjunto),
        json={
            "unidadId": str(unidad),
            "nombreVisitante": "Carlos Ruiz",
            "documentoVisitante": "79123456",
        },
    )
    assert solicitud.status_code == 201, solicitud.text
    visita = solicitud.json()
    assert visita["estado"] == "ESPERANDO_RESIDENTE"
    # El aviso queda en la bandeja de salida y lo envía el despachador.
    assert push.enviados == []
    assert await procesar_avisos_push(dependencias) == 1
    assert len(push.enviados) == 1
    aviso = json.loads(push.enviados[0][1])["notification"]
    assert aviso["title"] == "Carlos Ruiz está en portería"
    assert [a["action"] for a in aviso["actions"]] == ["aprobar", "rechazar"]

    pendientes = await cliente.get(
        "/api/v1/visitas/en-porteria", headers=residente.encabezados(conjunto)
    )
    assert [v["id"] for v in pendientes.json()] == [visita["id"]]

    aprobada = await cliente.post(
        f"/api/v1/visitas/{visita['id']}/respuesta",
        headers=residente.encabezados(conjunto),
        json={"aprobar": True},
    )
    assert aprobada.status_code == 200
    assert aprobada.json()["estado"] == "PENDIENTE"

    estado = await cliente.get(
        f"/api/v1/porteria/visitas/{visita['id']}", headers=guarda.encabezados(conjunto)
    )
    assert estado.json()["vigente"] is True
    ingreso = await cliente.post(
        f"/api/v1/porteria/visitas/{visita['id']}/ingreso",
        headers=guarda.encabezados(conjunto),
        json={"metodo": "QR", "documentoVerificado": True},
    )
    assert ingreso.status_code == 201
    assert ingreso.json()["metodoValidacion"] == "APROBACION_RESIDENTE"


async def test_sin_respuesta_se_sigue_el_protocolo(
    cliente: httpx.AsyncClient,
    escenario: Escenario,
    dependencias: Dependencias,
    push: CanalPushEnMemoria,
) -> None:
    _, guarda, residente, conjunto, unidad, _ = _base(escenario)
    solicitud = await cliente.post(
        "/api/v1/porteria/visitas",
        headers=guarda.encabezados(conjunto),
        json={
            "unidadId": str(unidad),
            "nombreVisitante": "Luisa Pérez",
            "documentoVisitante": "52987654",
        },
    )
    visita = solicitud.json()
    # La espera dura minutos: sin push activo, el aviso no sale por correo (llegaría tarde y
    # dejaría el nombre del visitante en la bandeja); la portería sigue el protocolo.
    assert push.enviados == []
    assert (
        escenario.consultar(
            "SELECT count(*) FROM envios_correo WHERE tipo = 'VISITA_EN_PORTERIA'", ()
        )
        == 0
    )

    antes = await cliente.post(
        f"/api/v1/porteria/visitas/{visita['id']}/protocolo",
        headers=guarda.encabezados(conjunto),
        json={"documentoVerificado": True, "observaciones": "Citófono"},
    )
    assert antes.status_code == 409
    assert antes.json()["codigo"] == "ESPERA_EN_CURSO"

    escenario.consultar(
        "UPDATE autorizaciones_visita SET fecha_inicio = now() - interval '10 minutes', "
        "fecha_fin = now() - interval '1 minute' WHERE id = %s RETURNING id",
        (visita["id"],),
    )
    await ejecutar_tareas_periodicas(dependencias)
    tarde = await cliente.post(
        f"/api/v1/visitas/{visita['id']}/respuesta",
        headers=residente.encabezados(conjunto),
        json={"aprobar": True},
    )
    assert tarde.status_code == 409

    protocolo = await cliente.post(
        f"/api/v1/porteria/visitas/{visita['id']}/protocolo",
        headers=guarda.encabezados(conjunto),
        json={"documentoVerificado": True, "observaciones": "Autorizó por citófono"},
    )
    assert protocolo.status_code == 201, protocolo.text
    assert protocolo.json()["metodoValidacion"] == "PROTOCOLO_CONJUNTO"


async def test_registro_manual_y_buscador(cliente: httpx.AsyncClient, escenario: Escenario) -> None:
    admin, guarda, residente, conjunto, unidad, _ = _base(escenario)
    escenario.unidad(conjunto, "102")
    await cliente.post(
        f"/api/v1/unidades/{unidad}/vehiculos",
        headers=residente.encabezados(conjunto),
        json={"placa": "XYZ987", "tipo": "CARRO"},
    )

    visitante = await cliente.post(
        "/api/v1/porteria/accesos",
        headers=guarda.encabezados(conjunto),
        json={
            "unidadId": str(unidad),
            "tipo": "VISITANTE",
            "nombrePersona": "Sin autorización",
            "documentoVerificado": True,
        },
    )
    assert visitante.status_code == 422
    domicilio = await cliente.post(
        "/api/v1/porteria/accesos",
        headers=guarda.encabezados(conjunto),
        json={
            "unidadId": str(unidad),
            "tipo": "DOMICILIO",
            "nombrePersona": "Mensajero",
            "documentoVerificado": False,
            "observaciones": "Entrega de comida",
        },
    )
    assert domicilio.status_code == 201
    abiertos = await cliente.get(
        "/api/v1/porteria/accesos",
        headers=admin.encabezados(conjunto),
        params={"abiertos": True},
    )
    assert [a["tipo"] for a in abiertos.json()] == ["DOMICILIO"]

    por_placa = await cliente.get(
        "/api/v1/porteria/buscar", headers=guarda.encabezados(conjunto), params={"q": "xyz"}
    )
    assert [r["unidad"]["numero"] for r in por_placa.json()] == ["101"]
    assert por_placa.json()[0]["placas"] == ["XYZ987"]
    por_numero = await cliente.get(
        "/api/v1/porteria/buscar", headers=guarda.encabezados(conjunto), params={"q": "T1 10"}
    )
    assert [r["unidad"]["numero"] for r in por_numero.json()] == ["101", "102"]

    ficha = await cliente.get(
        f"/api/v1/porteria/unidades/{unidad}", headers=guarda.encabezados(conjunto)
    )
    assert ficha.status_code == 200
    assert [r["nombre"] for r in ficha.json()["residentes"]] == ["Persona de prueba"]
    assert "telefono" not in json.dumps(ficha.json()["residentes"])


async def test_vencimiento_y_anonimizacion(
    cliente: httpx.AsyncClient, escenario: Escenario, dependencias: Dependencias
) -> None:
    _, guarda, residente, conjunto, unidad, _ = _base(escenario)
    vieja = await _registrar_visita(cliente, residente, conjunto, unidad)
    reciente = await _registrar_visita(cliente, residente, conjunto, unidad)
    ingreso = await cliente.post(
        f"/api/v1/porteria/visitas/{vieja['id']}/ingreso",
        headers=guarda.encabezados(conjunto),
        json={"metodo": "CODIGO_CORTO", "documentoVerificado": True},
    )
    assert ingreso.status_code == 201
    escenario.consultar(
        "UPDATE autorizaciones_visita SET creada_en = now() - interval '13 months' "
        "WHERE id = %s RETURNING id",
        (vieja["id"],),
    )
    escenario.consultar(
        "UPDATE registros_acceso SET hora_entrada = now() - interval '13 months', "
        "hora_salida = NULL WHERE id = %s RETURNING id",
        (ingreso.json()["id"],),
    )
    escenario.consultar(
        "UPDATE autorizaciones_visita SET fecha_fin = now() - interval '1 minute', "
        "fecha_inicio = now() - interval '2 hours' WHERE id = %s RETURNING id",
        (reciente["id"],),
    )

    resultado = await ejecutar_tareas_periodicas(dependencias)
    assert resultado["visitasVencidas"] == 1
    assert resultado["datosVisitantesAnonimizados"] == 2

    assert (
        escenario.consultar(
            "SELECT documento_visitante IS NULL AND nombre_visitante IS NULL "
            "FROM autorizaciones_visita WHERE id = %s",
            (vieja["id"],),
        )
        is True
    )
    assert (
        escenario.consultar(
            "SELECT estado FROM autorizaciones_visita WHERE id = %s", (reciente["id"],)
        )
        == "EXPIRADO"
    )
    assert (
        escenario.consultar(
            "SELECT nombre_persona IS NULL FROM registros_acceso WHERE id = %s",
            (ingreso.json()["id"],),
        )
        is True
    )


async def test_suscripciones_push_y_cobertura(
    cliente: httpx.AsyncClient,
    escenario: Escenario,
    dependencias: Dependencias,
    push: CanalPushEnMemoria,
) -> None:
    admin, guarda, residente, conjunto, unidad, politica = _base(escenario)
    otro = escenario.con_consentimiento(escenario.persona(), politica)
    escenario.membresia(otro, conjunto, Rol.RESIDENT, unidad, TipoResidente.PROPIETARIO)

    llave = await cliente.get("/api/v1/push/llave-publica", headers=residente.encabezados())
    assert llave.json()["llave"] == push.llave_publica
    for persona, nombre in ((residente, "uno"), (otro, "dos")):
        await cliente.post(
            "/api/v1/push/suscripciones",
            headers=persona.encabezados(),
            json={
                "endpoint": f"{ENDPOINT}{nombre}",
                "keys": {"p256dh": "B" * 87, "auth": "a" * 22},
            },
        )
    cobertura = await cliente.get("/api/v1/push/cobertura", headers=admin.encabezados(conjunto))
    assert cobertura.json() == {"conPush": 2, "total": 2}

    # Un endpoint caducado se elimina al primer envío fallido.
    push.caducados.add(f"{ENDPOINT}dos")
    await cliente.post(
        "/api/v1/porteria/visitas",
        headers=guarda.encabezados(conjunto),
        json={"unidadId": str(unidad), "nombreVisitante": "Pedro", "documentoVisitante": "123456"},
    )
    await procesar_avisos_push(dependencias)
    cobertura = await cliente.get("/api/v1/push/cobertura", headers=admin.encabezados(conjunto))
    assert cobertura.json() == {"conPush": 1, "total": 2}

    baja = await cliente.post(
        "/api/v1/push/suscripciones/baja",
        headers=residente.encabezados(),
        json={"endpoint": f"{ENDPOINT}uno"},
    )
    assert baja.status_code == 204
    cobertura = await cliente.get("/api/v1/push/cobertura", headers=admin.encabezados(conjunto))
    assert cobertura.json() == {"conPush": 0, "total": 2}


async def test_propietario_no_residente_no_autoriza_visitas(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    _, guarda, residente, conjunto, unidad, politica = _base(escenario)
    duenio = escenario.con_consentimiento(escenario.persona(), politica)
    escenario.consultar(
        "INSERT INTO membresias (usuario_id, conjunto_id, unidad_id, rol, tipo_residente, "
        "reside_en_unidad) VALUES (%s, %s, %s, 'RESIDENT', 'PROPIETARIO', false) RETURNING id",
        (duenio.id, conjunto, unidad),
    )
    inicio, fin = _franja()
    previa = await cliente.post(
        "/api/v1/visitas",
        headers=duenio.encabezados(conjunto),
        json={
            "unidadId": str(unidad),
            "nombreVisitante": "Visitante del dueño",
            "documentoVisitante": "123456",
            "fechaInicio": inicio,
            "fechaFin": fin,
            "avisoPrivacidadInformado": True,
        },
    )
    assert (previa.status_code, previa.json()["codigo"]) == (403, "NO_RESIDE_EN_UNIDAD")
    # Tampoco puede cancelar la visita que registró quien vive en la unidad.
    visita = await _registrar_visita(cliente, residente, conjunto, unidad)
    cancelada = await cliente.post(
        f"/api/v1/visitas/{visita['id']}/cancelar", headers=duenio.encabezados(conjunto)
    )
    assert cancelada.status_code == 403
    assert guarda.id != duenio.id


async def test_codigo_corto_ya_usado_es_rechazado(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    """C5: un código corto que ya se usó no permite un segundo ingreso."""
    _, guarda, residente, conjunto, unidad, _ = _base(escenario)
    visita = await _registrar_visita(cliente, residente, conjunto, unidad)
    ruta_ingreso = f"/api/v1/porteria/visitas/{visita['id']}/ingreso"
    primero = await cliente.post(
        ruta_ingreso,
        headers=guarda.encabezados(conjunto),
        json={"metodo": "CODIGO_CORTO", "documentoVerificado": True},
    )
    assert primero.status_code == 201, primero.text

    otra_vez = await cliente.post(
        "/api/v1/porteria/visitas/codigo",
        headers=guarda.encabezados(conjunto),
        json={"valor": visita["codigoCorto"]},
    )
    # Igual que con el QR: el código ya usado se reconoce con su estado y no da paso.
    assert otra_vez.status_code == 200, otra_vez.text
    assert otra_vez.json()["visita"]["estado"] == "USADO"
    assert otra_vez.json()["visita"]["vigente"] is False
    repetido = await cliente.post(
        ruta_ingreso,
        headers=guarda.encabezados(conjunto),
        json={"metodo": "CODIGO_CORTO", "documentoVerificado": True},
    )
    assert (repetido.status_code, repetido.json()["codigo"]) == (409, "VISITA_USADA")
    accesos = escenario.consultar(
        "SELECT count(*) FROM registros_acceso WHERE autorizacion_id = %s", (visita["id"],)
    )
    assert accesos == 1


async def test_qr_o_codigo_fuera_de_horario_es_rechazado(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    """C5: una autorización fuera de su franja (antes de empezar o ya terminada) se rechaza."""
    _, guarda, residente, conjunto, unidad, _ = _base(escenario)
    # Desplazamientos en minutos (inicio, fin) respecto a ahora: antes de empezar y ya vencida.
    franjas = ((120, 300), (-300, -1))
    for metodo, (inicio, fin) in zip(("QR", "CODIGO_CORTO"), franjas, strict=True):
        visita = await _registrar_visita(cliente, residente, conjunto, unidad)
        escenario.consultar(
            "UPDATE autorizaciones_visita SET fecha_inicio = now() + make_interval(mins => %s), "
            "fecha_fin = now() + make_interval(mins => %s) WHERE id = %s RETURNING id",
            (inicio, fin, visita["id"]),
        )
        valor = visita["codigoQr"] if metodo == "QR" else visita["codigoCorto"]
        encontrada = await cliente.post(
            "/api/v1/porteria/visitas/codigo",
            headers=guarda.encabezados(conjunto),
            json={"valor": valor},
        )
        assert encontrada.json()["metodo"] == metodo
        assert encontrada.json()["visita"]["vigente"] is False
        ingreso = await cliente.post(
            f"/api/v1/porteria/visitas/{visita['id']}/ingreso",
            headers=guarda.encabezados(conjunto),
            json={"metodo": metodo, "documentoVerificado": True},
        )
        assert (ingreso.status_code, ingreso.json()["codigo"]) == (409, "VISITA_NO_VIGENTE")
        # Por cédula tampoco aparece: solo se listan las autorizaciones vigentes.
        por_documento = await cliente.get(
            "/api/v1/porteria/visitas",
            headers=guarda.encabezados(conjunto),
            params={"documento": "1020304050"},
        )
        assert visita["id"] not in [v["id"] for v in por_documento.json()]
    assert escenario.consultar("SELECT count(*) FROM registros_acceso", ()) == 0


async def _configurar_porteria(
    cliente: httpx.AsyncClient, admin: Persona, conjunto: UUID, cambios: dict[str, object]
) -> httpx.Response:
    return await cliente.post(
        "/api/v1/configuracion/cambios",
        headers=admin.encabezados(conjunto),
        json={
            "motivo": "Topes de visitas",
            "cambios": [{"parametro": f"porteria.{k}", "valor": v} for k, v in cambios.items()],
        },
    )


async def _visita_con_franja(
    cliente: httpx.AsyncClient,
    residente: Persona,
    conjunto: UUID,
    unidad: UUID,
    inicio: datetime,
    fin: datetime,
) -> httpx.Response:
    return await cliente.post(
        "/api/v1/visitas",
        headers=residente.encabezados(conjunto),
        json={
            "unidadId": str(unidad),
            "nombreVisitante": "Visitante con franja",
            "documentoVisitante": "445566",
            "fechaInicio": inicio.isoformat(),
            "fechaFin": fin.isoformat(),
            "avisoPrivacidadInformado": True,
        },
    )


async def test_topes_de_duracion_y_antelacion_de_la_visita(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    admin, _, residente, conjunto, unidad, _ = _base(escenario)
    vigente = await cliente.get("/api/v1/configuracion", headers=admin.encabezados(conjunto))
    seccion = next(s for s in vigente.json()["secciones"] if s["seccion"] == "PORTERIA")
    valores = {p["parametro"]: p["valor"] for p in seccion["parametros"]}
    horas = valores["porteria.horas_max_duracion_visita"]
    dias = valores["porteria.dias_max_antelacion_visita"]
    assert (horas, dias) == (168, 60)

    ahora = datetime.now(UTC)
    muy_larga = await _visita_con_franja(
        cliente, residente, conjunto, unidad, ahora, ahora + timedelta(hours=horas + 1)
    )
    assert (muy_larga.status_code, muy_larga.json()["codigo"]) == (422, "FRANJA_MUY_LARGA")
    lejana = ahora + timedelta(days=dias, hours=1)
    muy_lejana = await _visita_con_franja(
        cliente, residente, conjunto, unidad, lejana, lejana + timedelta(hours=2)
    )
    assert (muy_lejana.status_code, muy_lejana.json()["codigo"]) == (422, "ANTELACION_EXCEDIDA")
    en_el_tope = await _visita_con_franja(
        cliente, residente, conjunto, unidad, ahora, ahora + timedelta(hours=horas)
    )
    assert en_el_tope.status_code == 201, en_el_tope.text

    # El conjunto ajusta los topes dentro de sus rangos.
    for fuera_de_rango in ({"horas_max_duracion_visita": 0}, {"dias_max_antelacion_visita": 366}):
        rechazado = await _configurar_porteria(cliente, admin, conjunto, fuera_de_rango)
        assert rechazado.status_code == 422
    cambio = await _configurar_porteria(
        cliente, admin, conjunto, {"horas_max_duracion_visita": 2, "dias_max_antelacion_visita": 1}
    )
    assert cambio.status_code == 201, cambio.text
    cuatro_horas = await _visita_con_franja(
        cliente, residente, conjunto, unidad, ahora, ahora + timedelta(hours=4)
    )
    assert cuatro_horas.json()["codigo"] == "FRANJA_MUY_LARGA"
    pasado_manana = ahora + timedelta(days=2)
    antelacion = await _visita_con_franja(
        cliente, residente, conjunto, unidad, pasado_manana, pasado_manana + timedelta(hours=1)
    )
    assert antelacion.json()["codigo"] == "ANTELACION_EXCEDIDA"


async def test_terminar_ocupante_cancela_sus_visitas_y_trasteos(
    cliente: httpx.AsyncClient, escenario: Escenario, dependencias: Dependencias
) -> None:
    admin, guarda, residente, conjunto, unidad, politica = _base(escenario)
    arrendatario = escenario.con_consentimiento(escenario.persona(), politica)
    membresia = escenario.consultar(
        "INSERT INTO membresias (usuario_id, conjunto_id, unidad_id, rol, tipo_residente, "
        "reside_en_unidad, fecha_fin) VALUES (%s, %s, %s, 'RESIDENT', 'ARRENDATARIO', true, "
        "current_date + 100) RETURNING id",
        (arrendatario.id, conjunto, unidad),
    )
    del_arrendatario = await _registrar_visita(cliente, arrendatario, conjunto, unidad)
    del_propietario = await _registrar_visita(cliente, residente, conjunto, unidad)
    manana = dependencias.hoy() + timedelta(days=1)
    trasteos = {
        tipo: escenario.consultar(
            "INSERT INTO trasteos (conjunto_id, unidad_id, solicitado_por_id, tipo, fecha, "
            "hora_inicio, hora_fin, placa_vehiculo, personal, estado) VALUES (%s, %s, %s, %s, "
            "%s, %s, %s, 'TRK321', '[]'::jsonb, 'APROBADO') RETURNING id",
            (conjunto, unidad, arrendatario.id, tipo, manana, inicio, fin),
        )
        for tipo, inicio, fin in (("SALIDA", "08:00", "12:00"), ("ENTRADA", "13:00", "17:00"))
    }

    terminado = await cliente.post(
        f"/api/v1/ocupantes/{membresia}/terminar", headers=admin.encabezados(conjunto)
    )
    assert terminado.status_code == 204, terminado.text

    estados = {
        v: escenario.consultar("SELECT estado FROM autorizaciones_visita WHERE id = %s", (v,))
        for v in (del_arrendatario["id"], del_propietario["id"])
    }
    assert estados == {del_arrendatario["id"]: "CANCELADO", del_propietario["id"]: "PENDIENTE"}
    # La mudanza de salida sigue programada (es justo lo que sigue al fin del arriendo); la
    # de entrada se cancela.
    estados_trasteo = {
        tipo: escenario.consultar("SELECT estado FROM trasteos WHERE id = %s", (t,))
        for tipo, t in trasteos.items()
    }
    assert estados_trasteo == {"SALIDA": "APROBADO", "ENTRADA": "CANCELADO"}
    ingreso = await cliente.post(
        f"/api/v1/porteria/visitas/{del_arrendatario['id']}/ingreso",
        headers=guarda.encabezados(conjunto),
        json={"metodo": "QR", "documentoVerificado": True},
    )
    assert ingreso.status_code == 409


async def test_ingreso_exige_que_quien_autorizo_siga_en_la_unidad(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    _, guarda, residente, conjunto, unidad, _ = _base(escenario)
    visita = await _registrar_visita(cliente, residente, conjunto, unidad)
    # La membresía terminó por fuera del flujo de terminación (la visita sigue pendiente).
    escenario.consultar(
        "UPDATE membresias SET activo = false WHERE usuario_id = %s RETURNING id",
        (residente.id,),
    )
    ingreso = await cliente.post(
        f"/api/v1/porteria/visitas/{visita['id']}/ingreso",
        headers=guarda.encabezados(conjunto),
        json={"metodo": "QR", "documentoVerificado": True},
    )
    assert (ingreso.status_code, ingreso.json()["codigo"]) == (409, "AUTORIZANTE_SIN_MEMBRESIA")
    assert escenario.consultar("SELECT count(*) FROM registros_acceso", ()) == 0


async def test_residente_que_aun_no_llega_no_atiende_la_porteria(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    """Una membresía que empieza en el futuro no cuenta como residente de hoy."""
    admin, guarda, _, conjunto, _, politica = _base(escenario)
    otra = escenario.unidad(conjunto, "202")
    futuro = escenario.con_consentimiento(escenario.persona(), politica)
    membresia = escenario.consultar(
        "INSERT INTO membresias (usuario_id, conjunto_id, unidad_id, rol, tipo_residente, "
        "reside_en_unidad, fecha_inicio, fecha_fin) VALUES (%s, %s, %s, 'RESIDENT', "
        "'ARRENDATARIO', true, current_date + 5, current_date + 100) RETURNING id",
        (futuro.id, conjunto, otra),
    )
    solicitud = await cliente.post(
        "/api/v1/porteria/visitas",
        headers=guarda.encabezados(conjunto),
        json={"unidadId": str(otra), "nombreVisitante": "Pedro", "documentoVisitante": "123456"},
    )
    assert (solicitud.status_code, solicitud.json()["codigo"]) == (409, "UNIDAD_SIN_RESIDENTES")
    ficha = await cliente.get(
        f"/api/v1/porteria/unidades/{otra}", headers=guarda.encabezados(conjunto)
    )
    assert ficha.json()["residentes"] == []
    # La administración sí lo ve entre los ocupantes, para gestionarlo.
    ocupantes = await cliente.get(
        f"/api/v1/unidades/{otra}/ocupantes", headers=admin.encabezados(conjunto)
    )
    assert [o["membresiaId"] for o in ocupantes.json()] == [str(membresia)]


async def test_visita_vigente_vieja_se_anonimiza_y_se_purgan_correos(
    escenario: Escenario, dependencias: Dependencias, cliente: httpx.AsyncClient
) -> None:
    _, guarda, residente, conjunto, unidad, _ = _base(escenario)
    vieja = await _registrar_visita(cliente, residente, conjunto, unidad)
    reciente = await _registrar_visita(cliente, residente, conjunto, unidad)
    # Pendiente desde hace 14 meses, con una franja que terminó hace 13: sigue sin vencer
    # (por ejemplo, porque la tarea de vencimiento falló) y debe anonimizarse.
    escenario.consultar(
        "UPDATE autorizaciones_visita SET creada_en = now() - interval '14 months', "
        "fecha_inicio = now() - interval '14 months', fecha_fin = now() - interval '13 months' "
        "WHERE id = %s RETURNING id",
        (vieja["id"],),
    )
    # Un ingreso viejo con observaciones del guarda.
    manual = await cliente.post(
        "/api/v1/porteria/accesos",
        headers=guarda.encabezados(conjunto),
        json={
            "unidadId": str(unidad),
            "tipo": "PROVEEDOR",
            "nombrePersona": "Técnico del gas",
            "documentoVerificado": True,
            "observaciones": "Vino con su hijo Juan",
        },
    )
    assert manual.status_code == 201, manual.text
    escenario.consultar(
        "UPDATE registros_acceso SET hora_entrada = now() - interval '13 months' "
        "WHERE id = %s RETURNING id",
        (manual.json()["id"],),
    )
    correos = [
        ("VISITA_EN_PORTERIA", "13 months", "ENVIADO"),
        ("CORRESPONDENCIA_ENTREGADA", "13 months", "ENTREGADO"),
        ("CORRESPONDENCIA", "1 month", "ENVIADO"),
        ("CUENTA_COBRO", "13 months", "ENVIADO"),
    ]
    for tipo, antiguedad, estado in correos:
        escenario.consultar(
            "INSERT INTO envios_correo (conjunto_id, tipo, destinatario, asunto, cuerpo, estado, "
            "creado_en) VALUES (%s, %s, %s, 'Asunto', 'Cuerpo', %s, now() - %s::interval) "
            "RETURNING id",
            (conjunto, tipo, residente.email, estado, antiguedad),
        )

    await ejecutar_tareas_periodicas(dependencias)

    assert escenario.consultar(
        "SELECT (estado, nombre_visitante IS NULL, anonimizado_en IS NOT NULL) "
        "FROM autorizaciones_visita WHERE id = %s",
        (vieja["id"],),
    ) == ("EXPIRADO", "t", "t")
    assert escenario.consultar(
        "SELECT (estado, nombre_visitante) FROM autorizaciones_visita WHERE id = %s",
        (reciente["id"],),
    ) == ("PENDIENTE", "Ana María Gómez")
    assert escenario.consultar(
        "SELECT (nombre_persona IS NULL, observaciones IS NULL) FROM registros_acceso "
        "WHERE id = %s",
        (manual.json()["id"],),
    ) == ("t", "t")
    restantes = escenario.consultar(
        "SELECT array_agg(tipo ORDER BY tipo) FROM envios_correo WHERE conjunto_id = %s",
        (conjunto,),
    )
    assert restantes == ["CORRESPONDENCIA", "CUENTA_COBRO"]


async def test_propietario_no_residente_no_ve_visitas_de_la_unidad(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    _, _, residente, conjunto, unidad, politica = _base(escenario)
    duenio = escenario.con_consentimiento(escenario.persona(), politica)
    escenario.consultar(
        "INSERT INTO membresias (usuario_id, conjunto_id, unidad_id, rol, tipo_residente, "
        "reside_en_unidad) VALUES (%s, %s, %s, 'RESIDENT', 'PROPIETARIO', false) RETURNING id",
        (duenio.id, conjunto, unidad),
    )
    visita = await _registrar_visita(cliente, residente, conjunto, unidad)
    historial = await cliente.get(
        "/api/v1/visitas", headers=duenio.encabezados(conjunto), params={"unidad_id": str(unidad)}
    )
    assert (historial.status_code, historial.json()["codigo"]) == (403, "NO_RESIDE_EN_UNIDAD")
    detalle = await cliente.get(
        f"/api/v1/visitas/{visita['id']}", headers=duenio.encabezados(conjunto)
    )
    assert detalle.status_code == 403
    en_porteria = await cliente.get(
        "/api/v1/visitas/en-porteria", headers=duenio.encabezados(conjunto)
    )
    assert en_porteria.json() == []
    propio = await cliente.get(
        "/api/v1/visitas",
        headers=residente.encabezados(conjunto),
        params={"unidad_id": str(unidad)},
    )
    assert [v["id"] for v in propio.json()] == [visita["id"]]


# -- QA portería: aprobación, protocolo, unidades sin app, códigos y llegada temprana ---------


async def _solicitar(
    cliente: httpx.AsyncClient,
    guarda: Persona,
    conjunto: UUID,
    unidad: UUID,
    documento: str = "79123456",
) -> dict[str, object]:
    solicitud = await cliente.post(
        "/api/v1/porteria/visitas",
        headers=guarda.encabezados(conjunto),
        json={
            "unidadId": str(unidad),
            "nombreVisitante": "Carlos Ruiz",
            "documentoVisitante": documento,
            "placaVehiculo": "KLM456",
        },
    )
    assert solicitud.status_code == 201, solicitud.text
    cuerpo: dict[str, object] = solicitud.json()
    return cuerpo


async def test_aprobacion_da_ventana_de_ingreso_y_avisa_cuando_vence(
    cliente: httpx.AsyncClient, escenario: Escenario, dependencias: Dependencias
) -> None:
    """La aprobación del residente deja 30 min para registrar el ingreso (no los minutos de la
    espera) y, si vence, el error lo dice y pide una nueva aprobación."""
    _, guarda, residente, conjunto, unidad, _ = _base(escenario)
    visita = await _solicitar(cliente, guarda, conjunto, unidad)
    aprobada = await cliente.post(
        f"/api/v1/visitas/{visita['id']}/respuesta",
        headers=residente.encabezados(conjunto),
        json={"aprobar": True},
    )
    assert aprobada.status_code == 200, aprobada.text
    ventana = escenario.consultar(
        "SELECT extract(epoch FROM fecha_fin - respondida_en)::int FROM autorizaciones_visita "
        "WHERE id = %s",
        (visita["id"],),
    )
    assert ventana == 30 * 60

    # El guarda tardó 10 minutos (más que la espera de 3): todavía puede registrar el ingreso.
    escenario.consultar(
        "UPDATE autorizaciones_visita SET fecha_inicio = fecha_inicio - interval '15 minutes',"
        " respondida_en = respondida_en - interval '10 minutes',"
        " fecha_fin = fecha_fin - interval '10 minutes' WHERE id = %s RETURNING id",
        (visita["id"],),
    )
    estado = await cliente.get(
        f"/api/v1/porteria/visitas/{visita['id']}", headers=guarda.encabezados(conjunto)
    )
    assert estado.json()["vigente"] is True

    # Vencida la ventana: mensaje claro, también en el protocolo y tras la tarea periódica.
    escenario.consultar(
        "UPDATE autorizaciones_visita SET fecha_inicio = now() - interval '45 minutes', "
        "fecha_fin = now() - interval '1 minute' "
        "WHERE id = %s RETURNING id",
        (visita["id"],),
    )
    for _ in range(2):
        ingreso = await cliente.post(
            f"/api/v1/porteria/visitas/{visita['id']}/ingreso",
            headers=guarda.encabezados(conjunto),
            json={"metodo": "QR", "documentoVerificado": True},
        )
        assert (ingreso.status_code, ingreso.json()["codigo"]) == (409, "APROBACION_VENCIDA")
        assert "nueva aprobación" in ingreso.json()["mensaje"]
        protocolo = await cliente.post(
            f"/api/v1/porteria/visitas/{visita['id']}/protocolo",
            headers=guarda.encabezados(conjunto),
            json={"documentoVerificado": True, "observaciones": "Citófono"},
        )
        assert (protocolo.status_code, protocolo.json()["codigo"]) == (409, "APROBACION_VENCIDA")
        await ejecutar_tareas_periodicas(dependencias)
    assert escenario.consultar("SELECT count(*) FROM registros_acceso", ()) == 0


async def test_aprobada_a_tiempo_entra_y_rechazada_no_admite_protocolo(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    _, guarda, residente, conjunto, unidad, _ = _base(escenario)
    rechazada = await _solicitar(cliente, guarda, conjunto, unidad)
    await cliente.post(
        f"/api/v1/visitas/{rechazada['id']}/respuesta",
        headers=residente.encabezados(conjunto),
        json={"aprobar": False},
    )
    escenario.consultar(
        "UPDATE autorizaciones_visita SET fecha_inicio = now() - interval '10 minutes', "
        "fecha_fin = now() - interval '1 minute' "
        "WHERE id = %s RETURNING id",
        (rechazada["id"],),
    )
    protocolo = await cliente.post(
        f"/api/v1/porteria/visitas/{rechazada['id']}/protocolo",
        headers=guarda.encabezados(conjunto),
        json={"documentoVerificado": True, "observaciones": "Citófono"},
    )
    assert (protocolo.status_code, protocolo.json()["codigo"]) == (409, "VISITA_RECHAZADA")
    ingreso = await cliente.post(
        f"/api/v1/porteria/visitas/{rechazada['id']}/ingreso",
        headers=guarda.encabezados(conjunto),
        json={"metodo": "QR", "documentoVerificado": True},
    )
    assert (ingreso.status_code, ingreso.json()["mensaje"]) == (
        409,
        "El residente rechazó esta visita",
    )


async def test_protocolo_solo_poco_despues_de_vencer_la_espera(
    cliente: httpx.AsyncClient, escenario: Escenario, dependencias: Dependencias
) -> None:
    """Una espera vencida hace días no sirve para justificar un ingreso de hoy."""
    _, guarda, _, conjunto, unidad, _ = _base(escenario)
    vieja = await _solicitar(cliente, guarda, conjunto, unidad)
    reciente = await _solicitar(cliente, guarda, conjunto, unidad, "80111222")
    escenario.consultar(
        "UPDATE autorizaciones_visita SET fecha_inicio = now() - interval '3 days', "
        "fecha_fin = now() - interval '3 days' + interval '3 minutes' WHERE id = %s RETURNING id",
        (vieja["id"],),
    )
    escenario.consultar(
        "UPDATE autorizaciones_visita SET fecha_inicio = now() - interval '28 minutes', "
        "fecha_fin = now() - interval '25 minutes' WHERE id = %s RETURNING id",
        (reciente["id"],),
    )
    await ejecutar_tareas_periodicas(dependencias)
    cuerpo = {"documentoVerificado": True, "observaciones": "Autorizó por citófono"}
    tarde = await cliente.post(
        f"/api/v1/porteria/visitas/{vieja['id']}/protocolo",
        headers=guarda.encabezados(conjunto),
        json=cuerpo,
    )
    assert (tarde.status_code, tarde.json()["codigo"]) == (409, "ESPERA_VENCIDA")
    a_tiempo = await cliente.post(
        f"/api/v1/porteria/visitas/{reciente['id']}/protocolo",
        headers=guarda.encabezados(conjunto),
        json=cuerpo,
    )
    assert a_tiempo.status_code == 201, a_tiempo.text


async def test_unidad_sin_residentes_en_la_app_registra_visitante_con_quien_autorizo(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    _, guarda, _, conjunto, _, politica = _base(escenario)
    sin_app = escenario.unidad(conjunto, "102")
    # Un propietario que no vive allí no cuenta: no responde por los visitantes.
    ausente = escenario.con_consentimiento(escenario.persona(), politica)
    escenario.membresia(ausente, conjunto, Rol.RESIDENT, sin_app, TipoResidente.PROPIETARIO)
    escenario.consultar(
        "UPDATE membresias SET reside_en_unidad = false WHERE usuario_id = %s RETURNING id",
        (ausente.id,),
    )

    solicitud = await cliente.post(
        "/api/v1/porteria/visitas",
        headers=guarda.encabezados(conjunto),
        json={
            "unidadId": str(sin_app),
            "nombreVisitante": "Pedro Pérez",
            "documentoVisitante": "80111222",
        },
    )
    assert (solicitud.status_code, solicitud.json()["codigo"]) == (409, "UNIDAD_SIN_RESIDENTES")
    assert "quién lo autorizó" in solicitud.json()["mensaje"]

    base = {
        "unidadId": str(sin_app),
        "tipo": "VISITANTE",
        "nombrePersona": "Pedro Pérez",
        "documento": "80.111.222",
        "placa": "QWE123",
        "documentoVerificado": True,
        "observaciones": "Autorizó por citófono: Marta Gómez",
    }
    casos = (
        ({"observaciones": None}, "AUTORIZANTE_REQUERIDO"),
        ({"observaciones": "   "}, "AUTORIZANTE_REQUERIDO"),
        ({"documento": None}, "DOCUMENTO_REQUERIDO"),
        ({"documentoVerificado": False}, "DOCUMENTO_NO_VERIFICADO"),
    )
    for cambio, codigo in casos:
        rechazado = await cliente.post(
            "/api/v1/porteria/accesos",
            headers=guarda.encabezados(conjunto),
            json={**base, **cambio},
        )
        assert (rechazado.status_code, rechazado.json()["codigo"]) == (422, codigo), cambio

    registro = await cliente.post(
        "/api/v1/porteria/accesos", headers=guarda.encabezados(conjunto), json=base
    )
    assert registro.status_code == 201, registro.text
    datos = registro.json()
    assert datos["tipo"] == "VISITANTE"
    assert datos["metodoValidacion"] == "PROTOCOLO_CONJUNTO"
    assert datos["documento"] == "80111222"
    assert datos["observaciones"] == "Autorizó por citófono: Marta Gómez"
    assert datos["guardaNombre"]


async def test_qr_y_codigo_corto_igual_con_visitas_usadas_o_canceladas(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    """Una visita que existe (usada, cancelada) no es un intento fallido; el bloqueo es solo
    para códigos inexistentes, dura un minuto y no frena el QR."""
    _, guarda, residente, conjunto, unidad, _ = _base(escenario)
    usada = await _registrar_visita(cliente, residente, conjunto, unidad)
    cancelada = await _registrar_visita(cliente, residente, conjunto, unidad)
    vigente = await _registrar_visita(cliente, residente, conjunto, unidad)
    ingreso = await cliente.post(
        f"/api/v1/porteria/visitas/{usada['id']}/ingreso",
        headers=guarda.encabezados(conjunto),
        json={"metodo": "CODIGO_CORTO", "documentoVerificado": True},
    )
    assert ingreso.status_code == 201
    cancelar = await cliente.post(
        f"/api/v1/visitas/{cancelada['id']}/cancelar", headers=residente.encabezados(conjunto)
    )
    assert cancelar.status_code == 204

    async def buscar(valor: object) -> httpx.Response:
        return await cliente.post(
            "/api/v1/porteria/visitas/codigo",
            headers=guarda.encabezados(conjunto),
            json={"valor": valor},
        )

    # Más consultas que el límite (3 en pruebas): ninguna cuenta como fallida.
    for visita, estado in ((usada, "USADO"), (cancelada, "CANCELADO")) * 2:
        for campo in ("codigoQr", "codigoCorto"):
            respuesta = await buscar(visita[campo])
            assert respuesta.status_code == 200, respuesta.text
            assert respuesta.json()["visita"]["estado"] == estado
            assert respuesta.json()["visita"]["vigente"] is False
    assert (await buscar(vigente["codigoCorto"])).status_code == 200
    assert escenario.consultar("SELECT count(*) FROM intentos_codigo", ()) == 0

    cancelado_ingreso = await cliente.post(
        f"/api/v1/porteria/visitas/{cancelada['id']}/ingreso",
        headers=guarda.encabezados(conjunto),
        json={"metodo": "QR", "documentoVerificado": True},
    )
    assert cancelado_ingreso.json()["mensaje"] == "El residente canceló esta visita"

    # Un código usado hace días se trata como inexistente (no se exponen visitas viejas).
    escenario.consultar(
        "UPDATE autorizaciones_visita SET fecha_inicio = now() - interval '3 days', "
        "fecha_fin = now() - interval '3 days' + interval '1 hour' WHERE id = %s RETURNING id",
        (usada["id"],),
    )
    assert (await buscar(usada["codigoCorto"])).status_code == 404
    for _ in range(2):
        assert (await buscar("ZZZZZZ")).status_code == 404
    bloqueado = await buscar(vigente["codigoCorto"])
    assert (bloqueado.status_code, bloqueado.json()["codigo"]) == (429, "DEMASIADOS_INTENTOS")
    # El QR no se puede adivinar: sigue funcionando durante el bloqueo.
    assert (await buscar(vigente["codigoQr"])).status_code == 200
    # El bloqueo dura una ventana de un minuto.
    escenario.consultar(
        "UPDATE intentos_codigo SET creado_en = creado_en - interval '61 seconds' RETURNING 1", ()
    )
    assert (await buscar(vigente["codigoCorto"])).status_code == 200


async def test_busqueda_por_documento_limita_las_busquedas_sin_resultado(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    """H6: buscar por documento es otro camino para consultar visitantes. Las búsquedas sin
    resultado se limitan por guarda en una ventana de un minuto, aparte de los códigos; las que
    encuentran la visita no cuentan."""
    _, guarda, residente, conjunto, unidad, politica = _base(escenario)
    await _registrar_visita(cliente, residente, conjunto, unidad)
    otro_guarda = escenario.con_consentimiento(escenario.persona(), politica)
    escenario.membresia(otro_guarda, conjunto, Rol.GUARD)

    async def buscar(documento: str, quien: Persona = guarda) -> httpx.Response:
        return await cliente.get(
            "/api/v1/porteria/visitas",
            headers=quien.encabezados(conjunto),
            params={"documento": documento},
        )

    # Encontrar la visita no cuenta, por muchas veces que se busque.
    for _ in range(MAX_DOCUMENTOS_SIN_RESULTADO_POR_MINUTO + 2):
        encontrada = await buscar("1020304050")
        assert encontrada.status_code == 200, encontrada.text
        assert len(encontrada.json()) == 1
    for i in range(MAX_DOCUMENTOS_SIN_RESULTADO_POR_MINUTO):
        vacia = await buscar(f"99000{i:03d}")
        assert (vacia.status_code, vacia.json()) == (200, [])
    # Ni los códigos cortos inexistentes comparten la cuenta.
    codigo = await cliente.post(
        "/api/v1/porteria/visitas/codigo",
        headers=guarda.encabezados(conjunto),
        json={"valor": "ZZZZZZ"},
    )
    assert codigo.status_code == 404, codigo.text

    bloqueada = await buscar("1020304050")
    assert bloqueada.status_code == 429, bloqueada.text
    assert bloqueada.json()["codigo"] == "DEMASIADOS_INTENTOS"
    assert "espera un minuto" in bloqueada.json()["mensaje"]
    # El límite es por guarda.
    assert (await buscar("1020304050", otro_guarda)).status_code == 200
    # Y dura una ventana de un minuto.
    escenario.consultar(
        "UPDATE intentos_codigo SET creado_en = creado_en - interval '61 seconds' "
        "WHERE tipo = 'DOCUMENTO' RETURNING 1",
        (),
    )
    assert (await buscar("1020304050")).status_code == 200


async def test_visitante_que_llega_un_poco_antes_de_su_franja_puede_entrar(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    _, guarda, residente, conjunto, unidad, _ = _base(escenario)
    ahora = datetime.now(UTC)
    pronto = await _visita_con_franja(
        cliente,
        residente,
        conjunto,
        unidad,
        ahora + timedelta(minutes=15),
        ahora + timedelta(hours=2),
    )
    assert pronto.status_code == 201, pronto.text
    lejana = await _visita_con_franja(
        cliente,
        residente,
        conjunto,
        unidad,
        ahora + timedelta(hours=2),
        ahora + timedelta(hours=4),
    )
    assert lejana.status_code == 201, lejana.text

    ficha = await cliente.get(
        f"/api/v1/porteria/unidades/{unidad}", headers=guarda.encabezados(conjunto)
    )
    assert [(v["id"], v["vigente"]) for v in ficha.json()["visitas"]] == [
        (pronto.json()["id"], True)
    ]
    por_documento = await cliente.get(
        "/api/v1/porteria/visitas",
        headers=guarda.encabezados(conjunto),
        params={"documento": "445566"},
    )
    assert [v["id"] for v in por_documento.json()] == [pronto.json()["id"]]

    temprano = await cliente.post(
        f"/api/v1/porteria/visitas/{lejana.json()['id']}/ingreso",
        headers=guarda.encabezados(conjunto),
        json={"metodo": "DOCUMENTO", "documentoVerificado": True},
    )
    assert (temprano.status_code, temprano.json()["codigo"]) == (409, "VISITA_NO_VIGENTE")
    assert "aún no empieza" in temprano.json()["mensaje"]
    ingreso = await cliente.post(
        f"/api/v1/porteria/visitas/{pronto.json()['id']}/ingreso",
        headers=guarda.encabezados(conjunto),
        json={"metodo": "DOCUMENTO", "documentoVerificado": True},
    )
    assert ingreso.status_code == 201, ingreso.text


def _avisos(escenario: Escenario, persona: Persona, tipo: str) -> int:
    total: int = escenario.consultar(
        "SELECT count(*) FROM notificaciones WHERE usuario_id = %s AND tipo = %s",
        (persona.id, tipo),
    )
    return total


async def test_el_residente_recibe_aviso_al_ingresar_su_visita_sin_rafaga(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    _, guarda, residente, conjunto, unidad, _ = _base(escenario)
    visita = await _registrar_visita(cliente, residente, conjunto, unidad)
    ingreso = await cliente.post(
        f"/api/v1/porteria/visitas/{visita['id']}/ingreso",
        headers=guarda.encabezados(conjunto),
        json={"metodo": "QR", "documentoVerificado": True},
    )
    assert ingreso.status_code == 201, ingreso.text
    assert _avisos(escenario, residente, "INGRESO_VISITA") == 1
    titulo = escenario.consultar(
        "SELECT titulo || ' | ' || cuerpo FROM notificaciones WHERE usuario_id = %s "
        "AND tipo = 'INGRESO_VISITA'",
        (residente.id,),
    )
    assert "Ana María Gómez" in titulo

    # Una segunda visita a los pocos minutos no repite el aviso (ventana de agrupación).
    otra = await _registrar_visita(cliente, residente, conjunto, unidad)
    await cliente.post(
        f"/api/v1/porteria/visitas/{otra['id']}/ingreso",
        headers=guarda.encabezados(conjunto),
        json={"metodo": "QR", "documentoVerificado": True},
    )
    assert _avisos(escenario, residente, "INGRESO_VISITA") == 1

    # Un domicilio sin anunciar es otro tipo de aviso: sí llega.
    for _ in range(3):
        domicilio = await cliente.post(
            "/api/v1/porteria/accesos",
            headers=guarda.encabezados(conjunto),
            json={
                "unidadId": str(unidad),
                "tipo": "DOMICILIO",
                "nombrePersona": "Mensajero",
                "documentoVerificado": False,
            },
        )
        assert domicilio.status_code == 201
    assert _avisos(escenario, residente, "INGRESO_DOMICILIO") == 1

    # Pasada la ventana, el siguiente ingreso vuelve a avisar.
    escenario.consultar(
        "UPDATE notificaciones SET creada_en = creada_en - interval '10 minutes' "
        "WHERE usuario_id = %s RETURNING 1",
        (residente.id,),
    )
    tercera = await _registrar_visita(cliente, residente, conjunto, unidad)
    await cliente.post(
        f"/api/v1/porteria/visitas/{tercera['id']}/ingreso",
        headers=guarda.encabezados(conjunto),
        json={"metodo": "QR", "documentoVerificado": True},
    )
    assert _avisos(escenario, residente, "INGRESO_VISITA") == 2


async def test_solicitudes_repetidas_no_generan_rafaga_de_avisos(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    _, guarda, residente, conjunto, unidad, _ = _base(escenario)
    ids = set()
    for _ in range(12):
        solicitud = await cliente.post(
            "/api/v1/porteria/visitas",
            headers=guarda.encabezados(conjunto),
            json={
                "unidadId": str(unidad),
                "nombreVisitante": "Carlos Ruiz",
                "documentoVisitante": "79.123.456",
            },
        )
        assert solicitud.status_code == 201, solicitud.text
        ids.add(solicitud.json()["id"])
    # El mismo visitante sigue la misma solicitud: un solo aviso.
    assert len(ids) == 1
    assert _avisos(escenario, residente, "VISITA_EN_PORTERIA") == 1

    # Visitantes distintos: a lo sumo MAX_SOLICITUDES_PENDIENTES esperando a la vez.
    codigos = []
    for i in range(5):
        respuesta = await cliente.post(
            "/api/v1/porteria/visitas",
            headers=guarda.encabezados(conjunto),
            json={
                "unidadId": str(unidad),
                "nombreVisitante": f"Visitante {i}",
                "documentoVisitante": f"5000{i}",
            },
        )
        codigos.append(respuesta.status_code)
    assert codigos == [201, 201, 409, 409, 409]
    assert _avisos(escenario, residente, "VISITA_EN_PORTERIA") == 3


async def test_protocolo_avisa_al_hogar_que_la_visita_entro(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    _, guarda, residente, conjunto, unidad, _ = _base(escenario)
    solicitud = await cliente.post(
        "/api/v1/porteria/visitas",
        headers=guarda.encabezados(conjunto),
        json={
            "unidadId": str(unidad),
            "nombreVisitante": "Luisa Pérez",
            "documentoVisitante": "52987654",
        },
    )
    escenario.consultar(
        "UPDATE autorizaciones_visita SET fecha_inicio = now() - interval '10 minutes', "
        "fecha_fin = now() - interval '1 minute' WHERE id = %s RETURNING id",
        (solicitud.json()["id"],),
    )
    protocolo = await cliente.post(
        f"/api/v1/porteria/visitas/{solicitud.json()['id']}/protocolo",
        headers=guarda.encabezados(conjunto),
        json={"documentoVerificado": True, "observaciones": "Autorizó por citófono"},
    )
    assert protocolo.status_code == 201, protocolo.text
    assert _avisos(escenario, residente, "INGRESO_VISITA") == 1
