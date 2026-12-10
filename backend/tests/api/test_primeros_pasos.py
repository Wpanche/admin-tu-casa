"""Primeros pasos: el estado de cada paso sale de los datos reales."""

from datetime import date, datetime
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo

import httpx

from app.domain.enums import Rol, TipoResidente
from tests.api.test_suscripciones import _EMISOR, _tarifa
from tests.conftest import ZONA_PRUEBAS, Escenario


def _estados(respuesta: httpx.Response) -> dict[str, str]:
    assert respuesta.status_code == 200, respuesta.text
    return {p["clave"]: p["estado"] for p in respuesta.json()["pasos"]}


def _paso(respuesta: httpx.Response, clave: str) -> dict[str, Any]:
    return next(p for p in respuesta.json()["pasos"] if p["clave"] == clave)


def _hoy() -> date:
    return datetime.now(ZoneInfo(ZONA_PRUEBAS)).date()


async def test_la_plataforma_recien_instalada_empieza_por_la_politica(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    sa = escenario.persona(super_admin=True, mfa=True)
    # Responde aunque no haya política: es lo primero que señala.
    respuesta = await cliente.get("/api/v1/plataforma/primeros-pasos", headers=sa.encabezados())
    assert _estados(respuesta) == {
        "POLITICA_PUBLICADA": "PENDIENTE",
        "POLITICA_ACEPTADA": "PENDIENTE",
        "TARIFA_BASE": "PENDIENTE",
        "DATOS_FACTURACION": "PENDIENTE",
        "TASA_REFERENCIA": "PENDIENTE",
        "PRIMER_CONJUNTO": "PENDIENTE",
        "ADMINISTRADORES": "PENDIENTE",
    }
    assert respuesta.json()["completos"] is False
    assert _paso(respuesta, "TASA_REFERENCIA")["obligatorio"] is False


async def test_la_plataforma_queda_lista_con_los_datos_obligatorios(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    sa = escenario.persona(super_admin=True, mfa=True)
    escenario.acepta(sa, escenario.politica(sa))
    encabezados = sa.encabezados()
    hoy = _hoy()
    tarifa = await cliente.post(
        "/api/v1/plataforma/tarifas", headers=encabezados, json=_tarifa(hoy)
    )
    assert tarifa.status_code == 201, tarifa.text
    emisor = await cliente.put(
        "/api/v1/plataforma/datos-facturacion", headers=encabezados, json=_EMISOR
    )
    assert emisor.status_code == 200, emisor.text
    con_admin = escenario.conjunto(sa)
    sin_admin = escenario.conjunto(sa)
    escenario.membresia(escenario.persona(mfa=True), con_admin, Rol.ADMIN)

    respuesta = await cliente.get("/api/v1/plataforma/primeros-pasos", headers=encabezados)
    estados = _estados(respuesta)
    assert estados["POLITICA_ACEPTADA"] == "HECHO"
    assert estados["TARIFA_BASE"] == "HECHO"
    assert estados["DATOS_FACTURACION"] == "HECHO"
    assert estados["PRIMER_CONJUNTO"] == "HECHO"
    administradores = _paso(respuesta, "ADMINISTRADORES")
    assert (administradores["estado"], administradores["hechos"], administradores["total"]) == (
        "EN_CURSO",
        1,
        2,
    )
    assert respuesta.json()["completos"] is False

    escenario.membresia(escenario.persona(mfa=True), sin_admin, Rol.ADMIN)
    listo = await cliente.get("/api/v1/plataforma/primeros-pasos", headers=encabezados)
    assert _estados(listo)["ADMINISTRADORES"] == "HECHO"
    # La tasa de referencia es opcional: no impide que la plataforma quede lista.
    assert _estados(listo)["TASA_REFERENCIA"] == "PENDIENTE"
    assert listo.json()["completos"] is True


async def test_los_pasos_del_conjunto_siguen_su_configuracion(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    sa = escenario.persona(super_admin=True, mfa=True)
    politica = escenario.politica(sa)
    escenario.acepta(sa, politica)
    conjunto = escenario.conjunto(sa)
    admin = escenario.con_consentimiento(escenario.persona(mfa=True), politica)
    escenario.membresia(admin, conjunto, Rol.ADMIN)
    ruta = "/api/v1/configuracion/primeros-pasos"

    inicial = await cliente.get(ruta, headers=admin.encabezados(conjunto))
    assert _estados(inicial) == {
        "UNIDADES": "PENDIENTE",
        "COEFICIENTES": "PENDIENTE",
        "PROPIETARIOS": "PENDIENTE",
        "ADMINISTRADOR": "HECHO",
        "CONSEJO": "PENDIENTE",
        "REVISOR_FISCAL": "PENDIENTE",
        "RECAUDO": "PENDIENTE",
        "OPERACION": "PENDIENTE",
    }
    assert _paso(inicial, "CONSEJO")["responsable"] == "ADMINISTRADOR"
    assert _paso(inicial, "REVISOR_FISCAL")["responsable"] == "TUCASA"

    una = escenario.unidad(conjunto, "101", Decimal("60.0000"))
    escenario.unidad(conjunto, "102", Decimal("40.0000"))
    propietario = escenario.persona()
    escenario.membresia(propietario, conjunto, Rol.RESIDENT, una, TipoResidente.PROPIETARIO)
    # El administrador no cuenta como aprobador aunque también sea consejero.
    escenario.consejero(admin, conjunto, sa)

    parcial = await cliente.get(ruta, headers=admin.encabezados(conjunto))
    estados = _estados(parcial)
    assert estados["UNIDADES"] == "HECHO"
    assert estados["COEFICIENTES"] == "HECHO"
    assert estados["CONSEJO"] == "PENDIENTE"
    propietarios = _paso(parcial, "PROPIETARIOS")
    assert (propietarios["estado"], propietarios["hechos"], propietarios["total"]) == (
        "EN_CURSO",
        1,
        2,
    )

    escenario.consejero(propietario, conjunto, sa)
    escenario.en_operacion(conjunto)
    # El SUPER_ADMIN ve los mismos pasos desde la plataforma.
    final = await cliente.get(
        f"/api/v1/plataforma/conjuntos/{conjunto}/primeros-pasos", headers=sa.encabezados()
    )
    estados = _estados(final)
    assert estados["CONSEJO"] == "HECHO"
    assert estados["OPERACION"] == "HECHO"


async def test_un_residente_no_ve_los_primeros_pasos_del_conjunto(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    sa = escenario.persona(super_admin=True, mfa=True)
    politica = escenario.politica(sa)
    conjunto = escenario.conjunto(sa)
    residente = escenario.con_consentimiento(escenario.persona(), politica)
    unidad = escenario.unidad(conjunto, "101")
    escenario.membresia(residente, conjunto, Rol.RESIDENT, unidad, TipoResidente.PROPIETARIO)
    respuesta = await cliente.get(
        "/api/v1/configuracion/primeros-pasos", headers=residente.encabezados(conjunto)
    )
    assert respuesta.status_code == 403
