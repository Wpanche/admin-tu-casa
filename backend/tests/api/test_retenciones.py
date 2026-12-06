"""Plazos de retención configurables (migración 0036).

- Por conjunto (sección RETENCION, la propone la administración y la aprueba el consejo): días
  para borrar el contacto y las fotos de los emprendimientos rechazados o retirados.
- De la plataforma (SUPER_ADMIN, auditada con el antes y el después): días de los eventos de
  domicilios, del cuerpo de los correos y de los avisos push cerrados.

Las tareas periódicas leen el valor vigente en cada corrida: cambiarlo cambia lo que se borra.
"""

from typing import Any

import httpx
import psycopg
import pytest
from psycopg import sql

from app.api.deps import Dependencias
from app.application import domicilios as domicilios_casos
from app.application.avisos import depurar_correos
from app.application.comercio import anonimizar_emprendimientos
from app.application.notificaciones import purgar_avisos_push
from tests.api import test_domicilios as dom
from tests.api.test_comercio import (
    Comunidad,
    _categoria,
    _comunidad,
    _configurar,
    _emprendimiento,
)
from tests.conftest import Escenario
from tests.dobles import AlmacenEnMemoria

_CONFIGURACION = "/api/v1/configuracion"
_PLATAFORMA = "/api/v1/plataforma/retencion"
_PARAMETRO = "retencion.dias_emprendimientos_cerrados"


def _valor(dsn: str, sql: str, parametros: tuple[Any, ...] = ()) -> Any:
    with psycopg.connect(dsn, autocommit=True) as conexion:
        fila = conexion.execute(sql, parametros).fetchone()
        return fila[0] if fila else None


def _parametro(configuracion: dict[str, Any], parametro: str) -> Any:
    for seccion in configuracion["secciones"]:
        for p in seccion["parametros"]:
            if p["parametro"] == parametro:
                return p["valor"]
    raise AssertionError(f"No está el parámetro {parametro}")


# -- por conjunto ---------------------------------------------------------------------------


async def _rechazado_hace(
    cliente: httpx.AsyncClient, c: Comunidad, categoria: str, dias: int, dsn: str
) -> str:
    creado = await _emprendimiento(cliente, c, c.residentes["101"], categoria, origen="VECINDARIO")
    assert creado.status_code == 201, creado.text
    emprendimiento_id = str(creado.json()["id"])
    rechazo = await cliente.post(
        f"/api/v1/comercio/emprendimientos/{emprendimiento_id}/rechazo",
        headers=c.de(c.admin),
        json={"motivo": "No cumple las normas"},
    )
    assert rechazo.status_code == 200, rechazo.text
    with psycopg.connect(dsn, autocommit=True) as conexion:
        conexion.execute(
            "UPDATE emprendimientos SET actualizado_en = now() - make_interval(days => %s) "
            "WHERE id = %s",
            (dias, emprendimiento_id),
        )
    return emprendimiento_id


def _anonimizado(dsn: str, emprendimiento_id: str) -> bool:
    return bool(
        _valor(
            dsn,
            "SELECT anonimizado_en IS NOT NULL AND whatsapp IS NULL "
            "AND cardinality(foto_ids) = 0 FROM emprendimientos WHERE id = %s",
            (emprendimiento_id,),
        )
    )


async def _anonimizar(dependencias: Dependencias, almacen: AlmacenEnMemoria) -> int:
    async with dependencias.transaccion() as uow:
        return await anonimizar_emprendimientos(uow, almacen, dependencias.reloj.ahora())


async def test_el_conjunto_cambia_los_dias_de_los_emprendimientos_cerrados(
    cliente: httpx.AsyncClient,
    escenario: Escenario,
    dependencias: Dependencias,
    almacen: AlmacenEnMemoria,
    dsn: str,
) -> None:
    c = _comunidad(escenario)
    categoria = await _categoria(cliente, c, "Comida casera")
    await _configurar(cliente, c, {"comercio.emprendimientos_habilitados": True})
    vigente = await cliente.get(_CONFIGURACION, headers=c.de(c.admin))
    assert vigente.status_code == 200, vigente.text
    # Valor por defecto de la migración.
    assert _parametro(vigente.json(), _PARAMETRO) == 90
    hace_veinte = await _rechazado_hace(cliente, c, categoria, 20, dsn)
    hace_cinco = await _rechazado_hace(cliente, c, categoria, 5, dsn)

    # Con 90 días ninguno se toca.
    assert await _anonimizar(dependencias, almacen) == 0
    assert not _anonimizado(dsn, hace_veinte)

    # El consejo aprueba 10 días: la siguiente corrida toma el valor nuevo.
    await _configurar(cliente, c, {_PARAMETRO: 10})
    vigente = await cliente.get(_CONFIGURACION, headers=c.de(c.admin))
    assert _parametro(vigente.json(), _PARAMETRO) == 10
    assert await _anonimizar(dependencias, almacen) == 1
    assert _anonimizado(dsn, hace_veinte)
    assert not _anonimizado(dsn, hace_cinco)
    # El otro conjunto conserva el valor por defecto.
    assert (
        _valor(
            dsn,
            "SELECT dias_emprendimientos_cerrados FROM configuracion_retencion "
            "WHERE conjunto_id = %s",
            (c.otro_conjunto,),
        )
        == 90
    )


@pytest.mark.parametrize("valor", [0, 3651, "30", True, None])
async def test_los_dias_del_conjunto_se_validan(
    cliente: httpx.AsyncClient, escenario: Escenario, valor: object
) -> None:
    c = _comunidad(escenario)
    respuesta = await cliente.post(
        f"{_CONFIGURACION}/cambios",
        headers=c.de(c.admin),
        json={"motivo": "Retención", "cambios": [{"parametro": _PARAMETRO, "valor": valor}]},
    )
    assert respuesta.status_code == 422, respuesta.text


def test_la_base_rechaza_dias_fuera_de_rango(escenario: Escenario, dsn: str) -> None:
    super_admin = escenario.persona(super_admin=True)
    conjunto = escenario.conjunto(super_admin)
    with psycopg.connect(dsn, autocommit=True) as conexion:
        with pytest.raises(psycopg.errors.CheckViolation):
            conexion.execute(
                "UPDATE configuracion_retencion SET dias_emprendimientos_cerrados = 0 "
                "WHERE conjunto_id = %s",
                (conjunto,),
            )
        conexion.execute("INSERT INTO retencion_plataforma DEFAULT VALUES ON CONFLICT DO NOTHING")
        for columna in ("dias_eventos_domicilios", "dias_cuerpo_correos", "dias_avisos_push"):
            with pytest.raises(psycopg.errors.CheckViolation):
                conexion.execute(
                    sql.SQL("UPDATE retencion_plataforma SET {} = 3651").format(
                        sql.Identifier(columna)
                    )
                )


async def test_solo_la_administracion_propone_los_dias_del_conjunto(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    c = _comunidad(escenario)
    cuerpo = {"motivo": "Retención", "cambios": [{"parametro": _PARAMETRO, "valor": 10}]}
    for persona in (c.residentes["101"], c.consejero):
        respuesta = await cliente.post(
            f"{_CONFIGURACION}/cambios", headers=c.de(persona), json=cuerpo
        )
        assert respuesta.status_code == 403, respuesta.text


# -- plataforma -------------------------------------------------------------------------------


_DEFECTO = {"diasEventosDomicilios": 90, "diasCuerpoCorreos": 90, "diasAvisosPush": 30}


async def test_plataforma_solo_para_el_super_admin(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    c = _comunidad(escenario)
    for persona in (c.admin, c.consejero, c.residentes["101"]):
        for encabezados in (persona.encabezados(), c.de(persona)):
            leer = await cliente.get(_PLATAFORMA, headers=encabezados)
            assert leer.status_code == 403, leer.text
            guardar = await cliente.put(_PLATAFORMA, headers=encabezados, json=_DEFECTO)
            assert guardar.status_code == 403, guardar.text
    sin_sesion = await cliente.get(_PLATAFORMA)
    assert sin_sesion.status_code == 401


async def test_plataforma_guarda_y_audita_el_antes_y_el_despues(
    cliente: httpx.AsyncClient, escenario: Escenario, dsn: str
) -> None:
    c = _comunidad(escenario)
    vigente = await cliente.get(_PLATAFORMA, headers=c.plataforma)
    assert vigente.status_code == 200, vigente.text
    assert vigente.json() == {**_DEFECTO, "actualizadoEn": None}

    # Sin cambios no escribe ni audita.
    igual = await cliente.put(_PLATAFORMA, headers=c.plataforma, json=_DEFECTO)
    assert igual.status_code == 200, igual.text
    assert igual.json()["actualizadoEn"] is None

    nuevo = {**_DEFECTO, "diasCuerpoCorreos": 180, "diasAvisosPush": 7}
    guardado = await cliente.put(_PLATAFORMA, headers=c.plataforma, json=nuevo)
    assert guardado.status_code == 200, guardado.text
    assert {k: guardado.json()[k] for k in nuevo} == nuevo
    assert guardado.json()["actualizadoEn"] is not None
    assert (await cliente.get(_PLATAFORMA, headers=c.plataforma)).json() == guardado.json()

    auditoria = _valor(
        dsn,
        "SELECT json_agg(json_build_object('usuario', usuario_id, 'datos', datos)) "
        "FROM audit_log WHERE accion = 'RETENCION_PLATAFORMA_ACTUALIZADA'",
    )
    assert auditoria == [
        {
            "usuario": str(c.super_admin.id),
            "datos": {
                "antes": _DEFECTO,
                "despues": nuevo,
                "cambios": ["diasAvisosPush", "diasCuerpoCorreos"],
            },
        }
    ]


@pytest.mark.parametrize(
    "cambio",
    [
        {"diasEventosDomicilios": 0},
        {"diasCuerpoCorreos": 3651},
        {"diasAvisosPush": "30"},
        {"diasAvisosPush": 1.5},
        {"diasAvisosPush": None},
    ],
)
async def test_plataforma_valida_los_rangos(
    cliente: httpx.AsyncClient, escenario: Escenario, cambio: dict[str, Any]
) -> None:
    c = _comunidad(escenario)
    respuesta = await cliente.put(_PLATAFORMA, headers=c.plataforma, json={**_DEFECTO, **cambio})
    assert respuesta.status_code == 422, respuesta.text


async def test_correos_y_avisos_push_siguen_el_plazo_vigente(
    cliente: httpx.AsyncClient, escenario: Escenario, dependencias: Dependencias
) -> None:
    c = _comunidad(escenario)
    correo = escenario.consultar(
        "INSERT INTO envios_correo (conjunto_id, tipo, destinatario, asunto, cuerpo, estado, "
        "creado_en) VALUES (%s, 'PRUEBA', 'retencion@pruebas.example.com', 'Asunto', 'Cuerpo', "
        "'ENVIADO', now() - interval '10 days') RETURNING id",
        (c.id,),
    )
    residente = c.residentes["101"]
    escenario.consultar(
        "INSERT INTO avisos_push (usuario_id, conjunto_id, tipo, aviso, estado, "
        "siguiente_intento_en, creado_en, cerrado_en) VALUES (%s, %s, 'PRUEBA', '{}', "
        "'ENVIADO', now() - interval '10 days', now() - interval '10 days', "
        "now() - interval '10 days') RETURNING id",
        (residente.id, c.id),
    )

    async def correr() -> tuple[int, int]:
        async with dependencias.transaccion() as uow:
            ahora = dependencias.reloj.ahora()
            return await depurar_correos(uow, ahora), await purgar_avisos_push(uow, ahora)

    # Con los valores por defecto (90 y 30 días) nada se borra.
    assert await correr() == (0, 0)
    guardado = await cliente.put(
        _PLATAFORMA,
        headers=c.plataforma,
        json={**_DEFECTO, "diasCuerpoCorreos": 5, "diasAvisosPush": 5},
    )
    assert guardado.status_code == 200, guardado.text
    assert await correr() == (1, 1)
    assert (
        escenario.consultar(
            "SELECT asunto || cuerpo || ':' || (depurado_en IS NOT NULL)::text "
            "FROM envios_correo WHERE id = %s",
            (correo,),
        )
        == ":true"
    )
    assert (
        escenario.consultar(
            "SELECT count(*) FROM avisos_push WHERE usuario_id = %s", (residente.id,)
        )
        == 0
    )


async def test_eventos_de_domicilios_siguen_el_plazo_vigente(
    cliente: httpx.AsyncClient, escenario: Escenario, dependencias: Dependencias, dsn: str
) -> None:
    c, app = await dom._preparada(cliente, escenario)
    _, identificador = await dom._vincular(cliente, c, "101", app)
    await dom._evento(cliente, app, dom._en_camino(identificador, "PED-RET"))
    with psycopg.connect(dsn, autocommit=True) as conexion:
        conexion.execute(
            "UPDATE eventos_domicilios SET actualizado_en = now() - interval '10 days' "
            "WHERE proveedor_id = %s",
            (app.id,),
        )

    async def purgar() -> int:
        async with dependencias.transaccion() as uow:
            return await domicilios_casos.purgar_eventos(uow, dependencias.reloj.ahora())

    assert await purgar() == 0
    guardado = await cliente.put(
        _PLATAFORMA, headers=c.plataforma, json={**_DEFECTO, "diasEventosDomicilios": 5}
    )
    assert guardado.status_code == 200, guardado.text
    assert await purgar() >= 1
    assert (
        dom._valor(
            dsn, "SELECT count(*) FROM eventos_domicilios WHERE proveedor_id = %s", (app.id,)
        )
        == 0
    )
