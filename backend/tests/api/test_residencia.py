"""Residencia: «Cambiar residencia», arriendo ⇒ propietario no residente, historial en la ficha
de la unidad y familiares que heredan el historial del titular de su hogar."""

from datetime import date, timedelta
from typing import Any
from uuid import UUID

import httpx

from app.api.deps import Dependencias
from app.application.identidad import contexto_en_conjunto
from app.domain.enums import Rol, TipoResidente
from app.infrastructure.repositories.postgres import UnidadDeTrabajoPostgres
from app.main import despachar_cola, ejecutar_tareas_periodicas
from tests.conftest import Escenario, Persona
from tests.dobles import EnviadorEnMemoria


def _base(escenario: Escenario) -> tuple[Persona, UUID, UUID, UUID]:
    super_admin = escenario.persona(super_admin=True, mfa=True)
    politica = escenario.politica(super_admin)
    conjunto = escenario.conjunto(super_admin)
    admin = escenario.persona(mfa=True)
    escenario.acepta(admin, politica)
    escenario.membresia(admin, conjunto, Rol.ADMIN)
    return admin, conjunto, politica, escenario.unidad(conjunto, "101")


def _residente(
    escenario: Escenario,
    conjunto: UUID,
    politica: UUID,
    unidad: UUID,
    tipo: TipoResidente,
    desde: date,
    hasta: date | None = None,
    hogar_de: UUID | None = None,
) -> tuple[Persona, UUID]:
    persona = escenario.con_consentimiento(escenario.persona(), politica)
    membresia = escenario.consultar(
        "INSERT INTO membresias (usuario_id, conjunto_id, unidad_id, rol, tipo_residente, "
        "reside_en_unidad, hogar_de_id, fecha_inicio, fecha_fin) "
        "VALUES (%s, %s, %s, 'RESIDENT', %s, true, %s, %s, %s) RETURNING id",
        (persona.id, conjunto, unidad, str(tipo), hogar_de, desde, hasta),
    )
    return persona, membresia


def _reside(escenario: Escenario, membresia: UUID | str) -> bool:
    return bool(
        escenario.consultar("SELECT reside_en_unidad FROM membresias WHERE id = %s", (membresia,))
    )


def _auditoria(escenario: Escenario, accion: str, membresia: UUID | str) -> Any:
    return escenario.consultar(
        "SELECT datos FROM audit_log WHERE accion = %s AND entidad_id = %s "
        "ORDER BY id DESC LIMIT 1",
        (accion, str(membresia)),
    )


async def test_admin_cambia_la_residencia_del_propietario_con_motivo_y_auditoria(
    cliente: httpx.AsyncClient, escenario: Escenario, dependencias: Dependencias
) -> None:
    admin, conjunto, politica, unidad = _base(escenario)
    hoy = dependencias.hoy()
    propietario, propiedad = _residente(
        escenario, conjunto, politica, unidad, TipoResidente.PROPIETARIO, hoy - timedelta(days=90)
    )
    arrendatario, arriendo = _residente(
        escenario,
        conjunto,
        politica,
        unidad,
        TipoResidente.ARRENDATARIO,
        hoy - timedelta(days=5),
        hoy + timedelta(days=300),
    )
    url = f"/api/v1/ocupantes/{propiedad}/residencia"
    cuerpo = {
        "resideEnUnidad": False,
        "motivo": "Se mudó a otra ciudad",
        "fechaEfectiva": (hoy - timedelta(days=10)).isoformat(),
    }

    # Solo la administración.
    ajeno = await cliente.put(url, headers=propietario.encabezados(conjunto), json=cuerpo)
    assert ajeno.status_code == 403
    # Motivo obligatorio.
    sin_motivo = await cliente.put(
        url, headers=admin.encabezados(conjunto), json={**cuerpo, "motivo": "   "}
    )
    assert sin_motivo.status_code == 422
    # La fecha efectiva no es futura ni anterior a la membresía.
    futura = await cliente.put(
        url,
        headers=admin.encabezados(conjunto),
        json={**cuerpo, "fechaEfectiva": (hoy + timedelta(days=1)).isoformat()},
    )
    assert futura.json()["codigo"] == "FECHA_EFECTIVA_FUTURA"
    antigua = await cliente.put(
        url,
        headers=admin.encabezados(conjunto),
        json={**cuerpo, "fechaEfectiva": (hoy - timedelta(days=91)).isoformat()},
    )
    assert antigua.json()["codigo"] == "FECHA_EFECTIVA_INVALIDA"
    # No aplica al arrendatario ni al familiar.
    a_arrendatario = await cliente.put(
        f"/api/v1/ocupantes/{arriendo}/residencia", headers=admin.encabezados(conjunto), json=cuerpo
    )
    assert a_arrendatario.status_code == 409
    assert a_arrendatario.json()["codigo"] == "RESIDENCIA_SOLO_PROPIETARIO"

    cambio = await cliente.put(url, headers=admin.encabezados(conjunto), json=cuerpo)
    assert cambio.status_code == 204, cambio.text
    assert _reside(escenario, propiedad) is False
    datos = _auditoria(escenario, "CAMBIAR_RESIDENCIA", propiedad)
    assert datos["antes"] == {"resideEnUnidad": True}
    assert datos["despues"] == {"resideEnUnidad": False}
    assert datos["motivo"] == "Se mudó a otra ciudad"
    assert datos["fechaEfectiva"] == cuerpo["fechaEfectiva"]

    repetido = await cliente.put(url, headers=admin.encabezados(conjunto), json=cuerpo)
    assert repetido.json()["codigo"] == "RESIDENCIA_SIN_CAMBIO"

    ficha = await cliente.get(
        f"/api/v1/unidades/{unidad}/residencia", headers=admin.encabezados(conjunto)
    )
    assert ficha.status_code == 200, ficha.text
    assert [r["membresiaId"] for r in ficha.json()["residentes"]] == [str(arriendo)]
    assert ficha.json()["porConfirmar"] == []
    [periodo] = ficha.json()["historial"]
    assert periodo["membresiaId"] == str(propiedad)
    assert periodo["reside"] is False
    assert periodo["origen"] == "ADMIN"
    assert periodo["desde"] == cuerpo["fechaEfectiva"]
    assert periodo["hasta"] is None
    assert periodo["motivo"] == "Se mudó a otra ciudad"

    # El propietario ve la residencia de su unidad; el arrendatario no.
    del_propietario = await cliente.get(
        f"/api/v1/unidades/{unidad}/residencia", headers=propietario.encabezados(conjunto)
    )
    assert del_propietario.status_code == 200
    del_arrendatario = await cliente.get(
        f"/api/v1/unidades/{unidad}/residencia", headers=arrendatario.encabezados(conjunto)
    )
    assert del_arrendatario.status_code == 403
    otra = escenario.unidad(conjunto, "102")
    ajena = await cliente.get(
        f"/api/v1/unidades/{otra}/residencia", headers=propietario.encabezados(conjunto)
    )
    assert ajena.status_code == 404


async def test_arriendo_saca_al_propietario_y_su_fin_queda_por_confirmar(
    cliente: httpx.AsyncClient,
    escenario: Escenario,
    dependencias: Dependencias,
    enviador: EnviadorEnMemoria,
) -> None:
    admin, conjunto, politica, unidad = _base(escenario)
    hoy = dependencias.hoy()
    _, propiedad = _residente(
        escenario, conjunto, politica, unidad, TipoResidente.PROPIETARIO, hoy - timedelta(days=400)
    )
    _, familiar = _residente(
        escenario,
        conjunto,
        politica,
        unidad,
        TipoResidente.FAMILIAR,
        hoy - timedelta(days=400),
        hogar_de=propiedad,
    )
    ocupantes = f"/api/v1/unidades/{unidad}/ocupantes"
    ficha_url = f"/api/v1/unidades/{unidad}/residencia"

    arriendo = await cliente.post(
        ocupantes,
        headers=admin.encabezados(conjunto),
        json={
            "email": "arrendatario@pruebas.example.com",
            "nombreCompleto": "Ana Arrendataria",
            "tipo": "ARRENDATARIO",
            "fechaFin": (hoy + timedelta(days=180)).isoformat(),
        },
    )
    assert arriendo.status_code == 201, arriendo.text
    arriendo_id = arriendo.json()["membresiaId"]

    # El propietario y su hogar dejan de residir; queda auditado y en el historial.
    assert _reside(escenario, propiedad) is False
    assert _reside(escenario, familiar) is False
    datos = _auditoria(escenario, "RESIDENCIA_POR_ARRIENDO", propiedad)
    assert datos["arriendoId"] == arriendo_id
    assert datos["despues"] == {"resideEnUnidad": False}
    assert datos["familiares"] == [str(familiar)]
    ficha = (await cliente.get(ficha_url, headers=admin.encabezados(conjunto))).json()
    assert [r["membresiaId"] for r in ficha["residentes"]] == [arriendo_id]
    origenes = {(p["membresiaId"], p["origen"], p["reside"]) for p in ficha["historial"]}
    assert origenes == {
        (arriendo_id, "REGISTRO", True),
        (str(propiedad), "ARRIENDO", False),
        (str(familiar), "HOGAR", False),
    }
    assert ficha["porConfirmar"] == []

    # Termina el arriendo: no se revierte solo; queda por confirmar y se avisa al ADMIN.
    terminado = await cliente.post(
        f"/api/v1/ocupantes/{arriendo_id}/terminar", headers=admin.encabezados(conjunto)
    )
    assert terminado.status_code == 204
    assert _reside(escenario, propiedad) is False
    ficha = (await cliente.get(ficha_url, headers=admin.encabezados(conjunto))).json()
    assert ficha["residentes"] == []
    assert [p["membresiaId"] for p in ficha["porConfirmar"]] == [str(propiedad)]
    [cerrado] = [p for p in ficha["historial"] if p["membresiaId"] == arriendo_id]
    assert cerrado["hasta"] == hoy.isoformat()
    await despachar_cola(dependencias)
    avisos = [d for d, a, _ in enviador.enviados if "Confirma la residencia" in a]
    assert avisos == [admin.email]

    # La administración confirma que vuelve a vivir ahí: su hogar vuelve con él.
    vuelve = await cliente.put(
        f"/api/v1/ocupantes/{propiedad}/residencia",
        headers=admin.encabezados(conjunto),
        json={"resideEnUnidad": True, "motivo": "Terminó el arriendo", "fechaEfectiva": str(hoy)},
    )
    assert vuelve.status_code == 204, vuelve.text
    assert _reside(escenario, propiedad) is True
    assert _reside(escenario, familiar) is True
    assert _auditoria(escenario, "CAMBIAR_RESIDENCIA", propiedad)["confirmaFinDeArriendo"]
    ficha = (await cliente.get(ficha_url, headers=admin.encabezados(conjunto))).json()
    assert ficha["porConfirmar"] == []
    assert {r["membresiaId"] for r in ficha["residentes"]} == {str(propiedad), str(familiar)}


async def test_confirmar_que_el_propietario_sigue_sin_residir(
    cliente: httpx.AsyncClient, escenario: Escenario, dependencias: Dependencias
) -> None:
    admin, conjunto, politica, unidad = _base(escenario)
    hoy = dependencias.hoy()
    _, propiedad = _residente(
        escenario, conjunto, politica, unidad, TipoResidente.PROPIETARIO, hoy - timedelta(days=60)
    )
    arriendo = await cliente.post(
        f"/api/v1/unidades/{unidad}/ocupantes",
        headers=admin.encabezados(conjunto),
        json={
            "email": "arrendatario@pruebas.example.com",
            "nombreCompleto": "Ana Arrendataria",
            "tipo": "ARRENDATARIO",
            "fechaFin": (hoy + timedelta(days=30)).isoformat(),
        },
    )
    await cliente.post(
        f"/api/v1/ocupantes/{arriendo.json()['membresiaId']}/terminar",
        headers=admin.encabezados(conjunto),
    )
    sigue = await cliente.put(
        f"/api/v1/ocupantes/{propiedad}/residencia",
        headers=admin.encabezados(conjunto),
        json={"resideEnUnidad": False, "motivo": "La va a vender", "fechaEfectiva": str(hoy)},
    )
    assert sigue.status_code == 204, sigue.text
    ficha = await cliente.get(
        f"/api/v1/unidades/{unidad}/residencia", headers=admin.encabezados(conjunto)
    )
    assert ficha.json()["porConfirmar"] == []
    assert _reside(escenario, propiedad) is False
    # Ya confirmado, repetir el mismo estado no es un cambio.
    repetido = await cliente.put(
        f"/api/v1/ocupantes/{propiedad}/residencia",
        headers=admin.encabezados(conjunto),
        json={"resideEnUnidad": False, "motivo": "Otra vez", "fechaEfectiva": str(hoy)},
    )
    assert repetido.json()["codigo"] == "RESIDENCIA_SIN_CAMBIO"


async def test_la_tarea_periodica_aplica_los_arriendos_que_empiezan(
    cliente: httpx.AsyncClient, escenario: Escenario, dependencias: Dependencias
) -> None:
    admin, conjunto, politica, unidad = _base(escenario)
    hoy = dependencias.hoy()
    _, propiedad = _residente(
        escenario, conjunto, politica, unidad, TipoResidente.PROPIETARIO, hoy - timedelta(days=60)
    )
    # Un arriendo que empieza más adelante no cambia nada al registrarse.
    futuro = await cliente.post(
        f"/api/v1/unidades/{unidad}/ocupantes",
        headers=admin.encabezados(conjunto),
        json={
            "email": "futuro@pruebas.example.com",
            "nombreCompleto": "Arrendatario futuro",
            "tipo": "ARRENDATARIO",
            "fechaInicio": (hoy + timedelta(days=10)).isoformat(),
            "fechaFin": (hoy + timedelta(days=200)).isoformat(),
        },
    )
    assert futuro.status_code == 201, futuro.text
    assert _reside(escenario, propiedad) is True
    assert (await ejecutar_tareas_periodicas(dependencias))["arriendosAplicados"] == 0
    # Llega el día en que empieza: la tarea periódica lo aplica.
    escenario.consultar(
        "UPDATE membresias SET fecha_inicio = %s WHERE id = %s RETURNING id",
        (hoy, futuro.json()["membresiaId"]),
    )
    assert (await ejecutar_tareas_periodicas(dependencias))["arriendosAplicados"] == 1
    assert _reside(escenario, propiedad) is False
    assert (await ejecutar_tareas_periodicas(dependencias))["arriendosAplicados"] == 0

    # Si la administración dice que sí reside, el mismo arriendo no lo vuelve a sacar.
    vuelve = await cliente.put(
        f"/api/v1/ocupantes/{propiedad}/residencia",
        headers=admin.encabezados(conjunto),
        json={
            "resideEnUnidad": True,
            "motivo": "Vive con el arrendatario",
            "fechaEfectiva": str(hoy),
        },
    )
    assert vuelve.status_code == 204, vuelve.text
    assert (await ejecutar_tareas_periodicas(dependencias))["arriendosAplicados"] == 0
    assert _reside(escenario, propiedad) is True


async def test_familiar_hereda_el_historial_del_titular_de_su_hogar(
    escenario: Escenario, dependencias: Dependencias
) -> None:
    _, conjunto, politica, unidad = _base(escenario)
    hoy = dependencias.hoy()
    inicio_arriendo = hoy - timedelta(days=100)
    _, arriendo = _residente(
        escenario,
        conjunto,
        politica,
        unidad,
        TipoResidente.ARRENDATARIO,
        inicio_arriendo,
        hoy + timedelta(days=200),
    )
    del_arrendatario, _ = _residente(
        escenario,
        conjunto,
        politica,
        unidad,
        TipoResidente.FAMILIAR,
        hoy - timedelta(days=10),
        hogar_de=arriendo,
    )
    otra = escenario.unidad(conjunto, "102")
    _, propiedad = _residente(
        escenario, conjunto, politica, otra, TipoResidente.PROPIETARIO, hoy - timedelta(days=50)
    )
    del_propietario, _ = _residente(
        escenario,
        conjunto,
        politica,
        otra,
        TipoResidente.FAMILIAR,
        hoy - timedelta(days=10),
        hogar_de=propiedad,
    )
    async with dependencias.pool.connection() as conexion, conexion.transaction():
        uow = UnidadDeTrabajoPostgres(conexion)
        familiar_arriendo = await uow.usuarios.por_id(del_arrendatario.id)
        familiar_propiedad = await uow.usuarios.por_id(del_propietario.id)
        assert familiar_arriendo is not None and familiar_propiedad is not None
        contexto = await contexto_en_conjunto(uow, familiar_arriendo, conjunto)
        assert contexto.historial_desde(unidad) == inicio_arriendo
        contexto = await contexto_en_conjunto(uow, familiar_propiedad, conjunto)
        assert contexto.historial_desde(otra) is None
