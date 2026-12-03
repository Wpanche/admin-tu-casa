import json
from datetime import UTC, datetime, timedelta
from uuid import UUID

import httpx

from app.api.deps import Dependencias
from app.domain.enums import Rol, TipoResidente
from app.main import ejecutar_tareas_periodicas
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
    cliente: httpx.AsyncClient, escenario: Escenario, push: CanalPushEnMemoria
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
    # Sin push activo, el aviso inmediato sale por correo (README, sección 9).
    assert push.enviados == []
    assert escenario.consultar(
        "SELECT array_agg(destinatario::text) FROM envios_correo WHERE tipo = 'VISITA_EN_PORTERIA'",
        (),
    ) == [residente.email]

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
    cliente: httpx.AsyncClient, escenario: Escenario, push: CanalPushEnMemoria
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
    # Un código ya usado deja de identificar una visita y cuenta como intento fallido.
    assert (otra_vez.status_code, otra_vez.json()["codigo"]) == (404, "VISITA_NO_ENCONTRADA")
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
