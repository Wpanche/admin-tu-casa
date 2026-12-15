from datetime import date, timedelta
from uuid import UUID

import httpx

from app.api.deps import Dependencias
from app.domain.enums import Rol, TipoResidente
from app.main import despachar_cola, ejecutar_tareas_periodicas
from tests.conftest import Escenario, Persona
from tests.dobles import EnviadorEnMemoria, ProveedorIdentidadEnMemoria


def _base(escenario: Escenario) -> tuple[Persona, UUID, UUID, UUID]:
    super_admin = escenario.persona(super_admin=True, mfa=True)
    politica = escenario.politica(super_admin)
    conjunto = escenario.conjunto(super_admin)
    admin = escenario.persona(mfa=True)
    escenario.acepta(admin, politica)
    escenario.membresia(admin, conjunto, Rol.ADMIN)
    return admin, conjunto, politica, escenario.unidad(conjunto, "101")


def _propietario(
    escenario: Escenario, conjunto: UUID, politica: UUID, unidad: UUID, reside: bool = True
) -> tuple[Persona, UUID]:
    persona = escenario.persona()
    escenario.acepta(persona, politica)
    membresia = escenario.membresia(
        persona, conjunto, Rol.RESIDENT, unidad, TipoResidente.PROPIETARIO
    )
    if not reside:
        escenario.consultar(
            "UPDATE membresias SET reside_en_unidad = false WHERE id = %s RETURNING id",
            (membresia,),
        )
    return persona, membresia


def _invitacion(tipo: str, **extra: object) -> dict[str, object]:
    return {
        "email": f"{tipo.lower()}-{len(extra)}@pruebas.example.com",
        "nombreCompleto": f"Persona {tipo.lower()}",
        "tipo": tipo,
        **extra,
    }


async def test_propietario_registra_arriendo_y_admin_recibe_aviso(
    cliente: httpx.AsyncClient,
    escenario: Escenario,
    dependencias: Dependencias,
    enviador: EnviadorEnMemoria,
) -> None:
    admin, conjunto, politica, unidad = _base(escenario)
    propietario, _ = _propietario(escenario, conjunto, politica, unidad, reside=False)
    url = f"/api/v1/unidades/{unidad}/ocupantes"
    fin = (date.today() + timedelta(days=365)).isoformat()

    sin_fecha = await cliente.post(
        url, headers=propietario.encabezados(conjunto), json=_invitacion("ARRENDATARIO")
    )
    assert sin_fecha.json()["codigo"] == "FECHA_FIN_REQUERIDA"

    no_propietario = await cliente.post(
        url, headers=propietario.encabezados(conjunto), json=_invitacion("PROPIETARIO")
    )
    assert no_propietario.json()["codigo"] == "SOLO_ADMIN"

    arriendo = await cliente.post(
        url,
        headers=propietario.encabezados(conjunto),
        json=_invitacion("ARRENDATARIO", fechaFin=fin),
    )
    assert arriendo.status_code == 201, arriendo.text
    assert arriendo.json()["fechaFin"] == fin

    segundo = await cliente.post(
        url,
        headers=propietario.encabezados(conjunto),
        json={**_invitacion("ARRENDATARIO", fechaFin=fin), "email": "otro@pruebas.example.com"},
    )
    assert segundo.json()["codigo"] == "ARRIENDO_ACTIVO"

    await despachar_cola(dependencias)
    avisos = [(d, a) for d, a, _ in enviador.enviados if "Cambio de ocupantes" in a]
    assert [d for d, _ in avisos] == [admin.email]

    # El propietario que no reside no tiene hogar propio.
    familiar = await cliente.post(
        url, headers=propietario.encabezados(conjunto), json=_invitacion("FAMILIAR")
    )
    assert familiar.json()["codigo"] == "SIN_HOGAR"


async def test_terminar_arriendo_termina_su_hogar(
    cliente: httpx.AsyncClient, escenario: Escenario, identidad: ProveedorIdentidadEnMemoria
) -> None:
    admin, conjunto, politica, unidad = _base(escenario)
    propietario, _ = _propietario(escenario, conjunto, politica, unidad, reside=False)
    url = f"/api/v1/unidades/{unidad}/ocupantes"
    fin = (date.today() + timedelta(days=180)).isoformat()
    arriendo = await cliente.post(
        url, headers=admin.encabezados(conjunto), json=_invitacion("ARRENDATARIO", fechaFin=fin)
    )
    arrendatario_id = arriendo.json()["membresiaId"]
    familiar = await cliente.post(
        url,
        headers=admin.encabezados(conjunto),
        json=_invitacion("FAMILIAR", hogarDeId=arrendatario_id),
    )
    assert familiar.status_code == 201, familiar.text
    assert familiar.json()["hogarDeId"] == arrendatario_id
    assert familiar.json()["fechaFin"] == fin

    # El familiar de un arrendatario nunca ve la información financiera.
    sin_finanzas = await cliente.put(
        f"/api/v1/ocupantes/{familiar.json()['membresiaId']}/ve-finanzas",
        headers=propietario.encabezados(conjunto),
        json={"veFinanzas": True},
    )
    assert sin_finanzas.status_code == 403

    terminado = await cliente.post(
        f"/api/v1/ocupantes/{arrendatario_id}/terminar", headers=propietario.encabezados(conjunto)
    )
    assert terminado.status_code == 204
    activos = await cliente.get(url, headers=admin.encabezados(conjunto))
    assert [o["tipoResidente"] for o in activos.json()] == ["PROPIETARIO"]
    # Sus cuentas quedan inactivas (sin conjunto) con las sesiones cerradas, pero conservan
    # el ingreso a «Mis datos» (Ley 1581): no se deshabilitan en el proveedor de identidad.
    assert all(c.habilitada for c in identidad.cuentas.values())
    assert len([ll for ll in identidad.llamadas if ll[0] == "cerrar_sesiones"]) == 2


async def test_familiar_del_propietario_y_permiso_financiero(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    _, conjunto, politica, unidad = _base(escenario)
    propietario, propietario_id = _propietario(escenario, conjunto, politica, unidad)
    familiar = await cliente.post(
        f"/api/v1/unidades/{unidad}/ocupantes",
        headers=propietario.encabezados(conjunto),
        json=_invitacion("FAMILIAR"),
    )
    assert familiar.status_code == 201, familiar.text
    assert familiar.json()["hogarDeId"] == str(propietario_id)
    permiso = await cliente.put(
        f"/api/v1/ocupantes/{familiar.json()['membresiaId']}/ve-finanzas",
        headers=propietario.encabezados(conjunto),
        json={"veFinanzas": True},
    )
    assert permiso.status_code == 204
    ocupantes = await cliente.get(
        f"/api/v1/unidades/{unidad}/ocupantes", headers=propietario.encabezados(conjunto)
    )
    assert {o["tipoResidente"]: o["veFinanzas"] for o in ocupantes.json()} == {
        "PROPIETARIO": False,
        "FAMILIAR": True,
    }


async def test_residente_no_ve_ocupantes_de_otra_unidad(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    _, conjunto, politica, unidad = _base(escenario)
    otra = escenario.unidad(conjunto, "102")
    propietario, _ = _propietario(escenario, conjunto, politica, unidad)
    respuesta = await cliente.get(
        f"/api/v1/unidades/{otra}/ocupantes", headers=propietario.encabezados(conjunto)
    )
    assert respuesta.status_code == 404


async def test_guarda_y_estado_de_cuenta(cliente: httpx.AsyncClient, escenario: Escenario) -> None:
    admin, conjunto, _, _ = _base(escenario)
    guarda = await cliente.post(
        "/api/v1/usuarios/guardas",
        headers=admin.encabezados(conjunto),
        json={"email": "guarda@pruebas.example.com", "nombreCompleto": "Guarda de turno"},
    )
    assert guarda.status_code == 201
    assert guarda.json()["rol"] == "GUARD"
    cuenta = await cliente.get(
        f"/api/v1/usuarios/{guarda.json()['membresiaId']}/cuenta",
        headers=admin.encabezados(conjunto),
    )
    assert cuenta.status_code == 200
    assert cuenta.json()["habilitada"] is True


async def test_invitar_guarda_rechaza_al_propio_admin_y_a_ocupantes(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    admin, conjunto, politica, unidad = _base(escenario)
    url = "/api/v1/usuarios/guardas"

    a_si_mismo = await cliente.post(
        url,
        headers=admin.encabezados(conjunto),
        json={"email": admin.email.upper(), "nombreCompleto": "Yo mismo"},
    )
    assert a_si_mismo.status_code == 409
    assert a_si_mismo.json()["codigo"] == "GUARDA_ES_ADMINISTRADOR"

    for reside in (True, False):
        propietario, _ = _propietario(escenario, conjunto, politica, unidad, reside=reside)
        ocupante = await cliente.post(
            url,
            headers=admin.encabezados(conjunto),
            json={"email": propietario.email, "nombreCompleto": "Otro nombre"},
        )
        assert ocupante.status_code == 409
        assert ocupante.json()["codigo"] == "GUARDA_ES_RESIDENTE"

    total = escenario.consultar(
        "SELECT count(*) FROM membresias WHERE conjunto_id = %s AND rol = 'GUARD'", (conjunto,)
    )
    assert total == 0


async def test_invitar_guarda_usa_el_nombre_y_audita_a_quien(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    admin, conjunto, _, _ = _base(escenario)
    nuevo = await cliente.post(
        "/api/v1/usuarios/guardas",
        headers=admin.encabezados(conjunto),
        json={"email": "nuevo-guarda@pruebas.example.com", "nombreCompleto": "  Pedro Pérez "},
    )
    assert nuevo.status_code == 201
    assert nuevo.json()["nombreCompleto"] == "Pedro Pérez"
    datos = escenario.consultar(
        "SELECT datos FROM audit_log WHERE accion = 'INVITAR_GUARDA' AND entidad_id = %s",
        (nuevo.json()["membresiaId"],),
    )
    assert datos["email"] == "nuevo-guarda@pruebas.example.com"
    assert datos["nombreIndicado"] == "Pedro Pérez"
    assert datos["cuentaExistente"] is False
    assert datos["usuarioId"]

    # Una persona con cuenta (de otro conjunto) conserva su nombre; la auditoría guarda el
    # nombre que escribió el administrador.
    otra = escenario.persona()
    existente = await cliente.post(
        "/api/v1/usuarios/guardas",
        headers=admin.encabezados(conjunto),
        json={"email": otra.email, "nombreCompleto": "Nombre distinto"},
    )
    assert existente.status_code == 201
    assert existente.json()["nombreCompleto"] == "Persona de prueba"
    datos = escenario.consultar(
        "SELECT datos FROM audit_log WHERE accion = 'INVITAR_GUARDA' AND entidad_id = %s",
        (existente.json()["membresiaId"],),
    )
    assert datos["cuentaExistente"] is True
    assert datos["nombreIndicado"] == "Nombre distinto"


async def test_tarea_periodica_cierra_arriendos_vencidos(
    cliente: httpx.AsyncClient,
    escenario: Escenario,
    dependencias: Dependencias,
    enviador: EnviadorEnMemoria,
) -> None:
    admin, conjunto, _, unidad = _base(escenario)
    arrendatario = escenario.persona()
    membresia = escenario.consultar(
        "INSERT INTO membresias (usuario_id, conjunto_id, unidad_id, rol, tipo_residente, "
        "reside_en_unidad, fecha_inicio, fecha_fin) VALUES (%s, %s, %s, 'RESIDENT', "
        "'ARRENDATARIO', true, current_date - 30, current_date - 1) RETURNING id",
        (arrendatario.id, conjunto, unidad),
    )
    resultado = await ejecutar_tareas_periodicas(dependencias)
    assert resultado["arriendosCerrados"] == 1
    assert resultado["correosEnviados"] >= 1
    activo = escenario.consultar("SELECT activo FROM membresias WHERE id = %s", (membresia,))
    assert activo is False
    assert any(d == admin.email for d, _, _ in enviador.enviados)
