from decimal import Decimal
from uuid import UUID

import httpx

from app.api.deps import Dependencias
from app.domain.enums import Rol, TipoResidente
from app.main import despachar_cola, ejecutar_tareas_periodicas
from tests.conftest import Escenario, Persona
from tests.dobles import EnviadorEnMemoria


def _base(escenario: Escenario) -> tuple[Persona, Persona, UUID, UUID]:
    super_admin = escenario.persona(super_admin=True, mfa=True)
    politica = escenario.politica(super_admin)
    conjunto = escenario.conjunto(super_admin)
    admin = escenario.persona(mfa=True)
    escenario.acepta(admin, politica)
    escenario.membresia(admin, conjunto, Rol.ADMIN)
    return super_admin, admin, conjunto, politica


def _consejero(escenario: Escenario, conjunto: UUID, politica: UUID, sa: Persona) -> Persona:
    persona = escenario.persona()
    escenario.acepta(persona, politica)
    escenario.consejero(persona, conjunto, sa)
    return persona


async def _proponer(
    cliente: httpx.AsyncClient, admin: Persona, conjunto: UUID, cambios: list[dict[str, object]]
) -> httpx.Response:
    return await cliente.post(
        "/api/v1/configuracion/cambios",
        headers=admin.encabezados(conjunto),
        json={"motivo": "Actualización del censo", "cambios": cambios},
    )


async def test_en_configuracion_inicial_los_cambios_se_aplican_directo(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    _, admin, conjunto, _ = _base(escenario)
    respuesta = await _proponer(
        cliente,
        admin,
        conjunto,
        [
            {"parametro": "general.ciudad", "valor": "Medellín"},
            {
                "parametro": "unidad.nueva.T2|201",
                "valor": {"tipo": "APARTAMENTO", "coeficiente": "60,5"},
            },
            {"parametro": "unidad.nueva.T2|202", "valor": {"tipo": "CASA", "coeficiente": 39.5}},
        ],
    )
    assert respuesta.status_code == 201, respuesta.text
    cuerpo = respuesta.json()
    assert cuerpo["tipo"] == "DIRECTO"
    assert cuerpo["estado"] == "APROBADA"
    assert {c["parametro"] for c in cuerpo["cambios"]} == {
        "general.ciudad",
        "unidad.nueva.T2|201",
        "unidad.nueva.T2|202",
    }

    config = await cliente.get("/api/v1/configuracion", headers=admin.encabezados(conjunto))
    assert config.json()["sumaCoeficientes"] == "100.0000"
    assert config.json()["coeficientesCompletos"] is True
    conjunto_actual = await cliente.get("/api/v1/conjunto", headers=admin.encabezados(conjunto))
    assert conjunto_actual.json()["ciudad"] == "Medellín"

    sin_cambios = await _proponer(
        cliente, admin, conjunto, [{"parametro": "general.ciudad", "valor": "Medellín"}]
    )
    assert sin_cambios.status_code == 422
    assert sin_cambios.json()["codigo"] == "SIN_CAMBIOS"


async def test_parametros_invalidos_se_rechazan(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    _, admin, conjunto, _ = _base(escenario)
    for cambio in (
        {"parametro": "general.desconocido", "valor": "x"},
        {"parametro": "otra.cosa", "valor": "x"},
        {"parametro": "general.nit", "valor": "abc"},
        {"parametro": "unidad.nueva.T1|1", "valor": {"tipo": "CASA", "coeficiente": "0"}},
        {"parametro": "unidad.nueva.T1|1", "valor": {"tipo": "CASA", "coeficiente": "1.00001"}},
    ):
        respuesta = await _proponer(cliente, admin, conjunto, [cambio])
        assert respuesta.status_code == 422, cambio


async def test_solo_admin_propone(cliente: httpx.AsyncClient, escenario: Escenario) -> None:
    sa, _, conjunto, politica = _base(escenario)
    consejero = _consejero(escenario, conjunto, politica, sa)
    respuesta = await _proponer(
        cliente, consejero, conjunto, [{"parametro": "general.ciudad", "valor": "Cali"}]
    )
    assert respuesta.status_code == 403


async def test_paso_a_operacion_requiere_consejo_y_coeficientes_completos(
    cliente: httpx.AsyncClient,
    escenario: Escenario,
    dependencias: Dependencias,
    enviador: EnviadorEnMemoria,
) -> None:
    sa, admin, conjunto, politica = _base(escenario)
    escenario.unidad(conjunto, "101", Decimal("50.0000"))
    url = "/api/v1/configuracion/operacion"
    datos = {"motivo": "Configuración inicial lista"}

    incompleta = await cliente.post(url, headers=admin.encabezados(conjunto), json=datos)
    assert incompleta.json()["codigo"] == "SUMA_COEFICIENTES"

    escenario.unidad(conjunto, "102", Decimal("50.0000"))
    sin_consejo = await cliente.post(url, headers=admin.encabezados(conjunto), json=datos)
    assert sin_consejo.json()["codigo"] == "SIN_CONSEJO"

    c1 = _consejero(escenario, conjunto, politica, sa)
    c2 = _consejero(escenario, conjunto, politica, sa)
    solicitud = await cliente.post(url, headers=admin.encabezados(conjunto), json=datos)
    assert solicitud.status_code == 201, solicitud.text
    solicitud_id = solicitud.json()["id"]
    assert solicitud.json()["estado"] == "PENDIENTE"
    assert len(solicitud.json()["aprobadores"]) == 2

    # Mientras está en aprobación no se admiten cambios directos.
    bloqueado = await _proponer(
        cliente, admin, conjunto, [{"parametro": "general.ciudad", "valor": "Cali"}]
    )
    assert bloqueado.json()["codigo"] == "CONFIGURACION_EN_APROBACION"

    await despachar_cola(dependencias)
    destinatarios = {d for d, _, _ in enviador.enviados}
    assert {c1.email, c2.email} <= destinatarios

    votos = f"/api/v1/configuracion/solicitudes/{solicitud_id}/votos"
    primero = await cliente.post(votos, headers=c1.encabezados(conjunto), json={"voto": "APROBADA"})
    assert primero.json()["estado"] == "PENDIENTE"
    repetido = await cliente.post(
        votos, headers=c1.encabezados(conjunto), json={"voto": "APROBADA"}
    )
    assert repetido.json()["codigo"] == "VOTO_REGISTRADO"
    segundo = await cliente.post(votos, headers=c2.encabezados(conjunto), json={"voto": "APROBADA"})
    assert segundo.json()["estado"] == "APROBADA"

    actual = await cliente.get("/api/v1/conjunto", headers=admin.encabezados(conjunto))
    assert actual.json()["etapa"] == "EN_OPERACION"


async def test_en_operacion_un_rechazo_rechaza_la_solicitud(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    sa, admin, conjunto, politica = _base(escenario)
    u1 = escenario.unidad(conjunto, "101", Decimal("50.0000"))
    u2 = escenario.unidad(conjunto, "102", Decimal("50.0000"))
    c1 = _consejero(escenario, conjunto, politica, sa)
    c2 = _consejero(escenario, conjunto, politica, sa)
    escenario.en_operacion(conjunto)

    descuadre = await _proponer(
        cliente, admin, conjunto, [{"parametro": f"unidad.{u1}.coeficiente", "valor": "60"}]
    )
    assert descuadre.json()["codigo"] == "SUMA_COEFICIENTES"

    cambios = [
        {"parametro": f"unidad.{u1}.coeficiente", "valor": "60"},
        {"parametro": f"unidad.{u2}.coeficiente", "valor": "40"},
    ]
    solicitud = await _proponer(cliente, admin, conjunto, cambios)
    assert solicitud.status_code == 201
    assert solicitud.json()["tipo"] == "APROBACION"
    solicitud_id = solicitud.json()["id"]

    config = await cliente.get("/api/v1/configuracion", headers=c1.encabezados(conjunto))
    pendientes = {
        p["parametro"]
        for s in config.json()["secciones"]
        for p in s["parametros"]
        if p["pendiente"]
    }
    assert pendientes == {f"unidad.{u1}.coeficiente", f"unidad.{u2}.coeficiente"}

    duplicada = await _proponer(cliente, admin, conjunto, cambios)
    assert duplicada.json()["codigo"] == "PARAMETRO_EN_APROBACION"

    votos = f"/api/v1/configuracion/solicitudes/{solicitud_id}/votos"
    sin_comentario = await cliente.post(
        votos, headers=c1.encabezados(conjunto), json={"voto": "RECHAZADA"}
    )
    assert sin_comentario.json()["codigo"] == "COMENTARIO_REQUERIDO"
    await cliente.post(votos, headers=c1.encabezados(conjunto), json={"voto": "APROBADA"})
    rechazo = await cliente.post(
        votos,
        headers=c2.encabezados(conjunto),
        json={"voto": "RECHAZADA", "comentario": "Falta el soporte de la asamblea"},
    )
    assert rechazo.json()["estado"] == "RECHAZADA"
    coef = escenario.consultar("SELECT coeficiente FROM unidades WHERE id = %s", (u1,))
    assert coef == Decimal("50.0000")


async def test_aprobacion_unanime_aplica_y_proponente_cancela(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    sa, admin, conjunto, politica = _base(escenario)
    u1 = escenario.unidad(conjunto, "101", Decimal("100.0000"))
    c1 = _consejero(escenario, conjunto, politica, sa)
    escenario.en_operacion(conjunto)

    alta = await _proponer(
        cliente,
        admin,
        conjunto,
        [
            {"parametro": f"unidad.{u1}.coeficiente", "valor": "70"},
            {"parametro": "unidad.nueva.T1|102", "valor": {"tipo": "LOCAL", "coeficiente": "30"}},
        ],
    )
    assert alta.status_code == 201, alta.text
    aprobada = await cliente.post(
        f"/api/v1/configuracion/solicitudes/{alta.json()['id']}/votos",
        headers=c1.encabezados(conjunto),
        json={"voto": "APROBADA"},
    )
    assert aprobada.json()["estado"] == "APROBADA"
    assert aprobada.json()["aplicadaEn"] is not None
    unidades = await cliente.get("/api/v1/unidades", headers=admin.encabezados(conjunto))
    assert {(u["numero"], u["coeficiente"]) for u in unidades.json()} == {
        ("101", "70.0000"),
        ("102", "30.0000"),
    }

    otra = await _proponer(
        cliente, admin, conjunto, [{"parametro": "general.ciudad", "valor": "Pereira"}]
    )
    url = f"/api/v1/configuracion/solicitudes/{otra.json()['id']}/cancelar"
    ajeno = await cliente.post(url, headers=c1.encabezados(conjunto))
    assert ajeno.status_code == 403
    cancelada = await cliente.post(url, headers=admin.encabezados(conjunto))
    assert cancelada.json()["estado"] == "CANCELADA"
    historial = await cliente.get(
        "/api/v1/configuracion/solicitudes?estado=CANCELADA", headers=admin.encabezados(conjunto)
    )
    assert [s["id"] for s in historial.json()] == [otra.json()["id"]]


async def test_no_se_da_de_baja_una_unidad_con_residentes(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    _, admin, conjunto, _politica = _base(escenario)
    unidad = escenario.unidad(conjunto, "101")
    residente = escenario.persona()
    escenario.membresia(residente, conjunto, Rol.RESIDENT, unidad, TipoResidente.PROPIETARIO)
    respuesta = await _proponer(
        cliente, admin, conjunto, [{"parametro": f"unidad.{unidad}.activa", "valor": False}]
    )
    assert respuesta.status_code == 409
    assert respuesta.json()["codigo"] == "UNIDAD_CON_OCUPANTES"


async def test_agregar_y_retirar_administradores(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    _, admin, conjunto, _ = _base(escenario)
    config = await cliente.get("/api/v1/configuracion", headers=admin.encabezados(conjunto))
    seccion = next(s for s in config.json()["secciones"] if s["seccion"] == "ADMINISTRADORES")
    (parametro_actual,) = [p["parametro"] for p in seccion["parametros"]]

    ultimo = await _proponer(
        cliente, admin, conjunto, [{"parametro": f"{parametro_actual}.retirar", "valor": True}]
    )
    assert ultimo.json()["codigo"] == "SIN_ADMINISTRADOR"

    relevo = await _proponer(
        cliente,
        admin,
        conjunto,
        [
            {
                "parametro": "administrador.agregar.Nueva.Admin@Pruebas.example.com",
                "valor": "Nueva Admin",
            },
            {"parametro": f"{parametro_actual}.retirar", "valor": True},
        ],
    )
    assert relevo.status_code == 201, relevo.text
    usuarios = escenario.consultar(
        "SELECT count(*) FROM membresias m JOIN usuarios u ON u.id = m.usuario_id "
        "WHERE m.conjunto_id = %s AND m.rol = 'ADMIN' AND m.activo "
        "AND u.email = 'nueva.admin@pruebas.example.com'",
        (conjunto,),
    )
    assert usuarios == 1
    sin_acceso = await cliente.get("/api/v1/configuracion", headers=admin.encabezados(conjunto))
    assert sin_acceso.status_code == 404


async def test_tarea_periodica_recuerda_y_vence_solicitudes(
    cliente: httpx.AsyncClient,
    escenario: Escenario,
    dependencias: Dependencias,
    enviador: EnviadorEnMemoria,
) -> None:
    sa, admin, conjunto, politica = _base(escenario)
    c1 = _consejero(escenario, conjunto, politica, sa)
    escenario.en_operacion(conjunto)
    solicitud = await _proponer(
        cliente, admin, conjunto, [{"parametro": "general.ciudad", "valor": "Manizales"}]
    )
    solicitud_id = solicitud.json()["id"]

    escenario.consultar(
        "UPDATE solicitudes_cambio SET creada_en = now() - interval '3 days' WHERE id = %s "
        "RETURNING id",
        (solicitud_id,),
    )
    resultado = await ejecutar_tareas_periodicas(dependencias)
    assert resultado["recordatoriosSolicitudes"] == 1
    assert any(d == c1.email and "Recordatorio" in a for d, a, _ in enviador.enviados)
    assert (await ejecutar_tareas_periodicas(dependencias))["recordatoriosSolicitudes"] == 0

    escenario.consultar(
        "UPDATE solicitudes_cambio SET expira_en = now() - interval '1 minute' WHERE id = %s "
        "RETURNING id",
        (solicitud_id,),
    )
    assert (await ejecutar_tareas_periodicas(dependencias))["solicitudesVencidas"] == 1
    vencida = await cliente.get(
        f"/api/v1/configuracion/solicitudes/{solicitud_id}", headers=admin.encabezados(conjunto)
    )
    assert vencida.json()["estado"] == "VENCIDA"
