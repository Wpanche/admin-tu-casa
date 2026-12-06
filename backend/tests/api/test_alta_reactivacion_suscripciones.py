"""Alta de conjuntos con suscripción, prueba de los conjuntos sin suscripción y reactivación
de una suscripción cancelada sin deudas (README, Fase 8, migración 0032)."""

from datetime import date, timedelta
from typing import Any
from uuid import UUID

import httpx

from app.api.deps import Dependencias
from app.application.avisos import descartar_correos_inactivos
from app.domain.enums import EstadoFacturaSuscripcion, Periodicidad
from app.domain.suscripciones import (
    FacturaSuscripcion,
    ParametrosSuscripcion,
    PlanTarifario,
    fin_de_periodo,
    gracia_sin_suscripcion,
    reanudacion_del_cobro,
    sumar_meses,
)
from app.main import despachar_cola
from tests.api.test_revision_suscripciones import _Plataforma
from tests.api.test_suscripciones import _ok, suscripcion_inicial
from tests.conftest import ZONA_PRUEBAS, Escenario
from tests.dobles import EnviadorEnMemoria

_CONJUNTOS = "/api/v1/plataforma/conjuntos"
_SUSCRIPCIONES = "/api/v1/plataforma/suscripciones"
_FACTURAS = "/api/v1/plataforma/facturas-suscripcion"
_PARAMETROS = "/api/v1/plataforma/parametros-suscripcion"
_RENOMBRAR = {"actual": "T1", "nueva": "T9"}


def _datos_conjunto(nit: str) -> dict[str, str]:
    return {
        "nombre": f"Conjunto {nit}",
        "nit": nit,
        "direccion": "Dirección registrada",
        "ciudad": "Ciudad registrada",
    }


def _creado_el(escenario: Escenario, conjunto_id: UUID, dia: date) -> None:
    """Fecha de creación del conjunto: el mediodía local de ``dia`` (no depende de la hora en
    que corre la prueba)."""
    escenario.consultar(
        "UPDATE conjuntos SET creado_en = (%s::date + time '12:00') AT TIME ZONE %s "
        "WHERE id = %s RETURNING id",
        (dia, ZONA_PRUEBAS, conjunto_id),
    )


def _plan_desde(escenario: Escenario, dia: date, dias_prueba: int) -> None:
    """Versión de la tarifa vigente desde una fecha pasada (las versiones solo se insertan; por
    la API no pueden empezar antes de hoy)."""
    plan = escenario.consultar(
        "INSERT INTO planes_tarifarios (nombre, vigente_desde, valor_minimo_mensual, "
        "descuento_pago_anual_pct, dias_prueba, dias_gracia, dias_pago, creado_por_id) "
        "SELECT nombre, %s, valor_minimo_mensual, descuento_pago_anual_pct, %s, dias_gracia, "
        "dias_pago, creado_por_id FROM planes_tarifarios LIMIT 1 RETURNING id",
        (dia, dias_prueba),
    )
    escenario.consultar(
        "INSERT INTO tramos_tarifa (plan_tarifario_id, viviendas_desde, viviendas_hasta, "
        "valor_por_vivienda) SELECT DISTINCT ON (viviendas_desde) %s, viviendas_desde, "
        "viviendas_hasta, valor_por_vivienda FROM tramos_tarifa WHERE plan_tarifario_id <> %s "
        "RETURNING plan_tarifario_id",
        (plan, plan),
    )


async def _renombrar(cliente: httpx.AsyncClient, encabezados: dict[str, str]) -> httpx.Response:
    return await cliente.post("/api/v1/torres/renombrar", headers=encabezados, json=_RENOMBRAR)


# -- reglas puras --------------------------------------------------------------------------------


def _plan(vigente_desde: date, dias_prueba: int) -> PlanTarifario:
    return PlanTarifario(
        id=UUID(int=vigente_desde.toordinal()),
        nombre="Tarifa",
        vigente_desde=vigente_desde,
        valor_minimo_mensual=1,
        descuento_pago_anual_pct=0,  # type: ignore[arg-type]
        dias_prueba=dias_prueba,
        dias_gracia=1,
        dias_pago=1,
        tramos=(),
        creado_en=None,  # type: ignore[arg-type]
    )


def test_la_gracia_sin_suscripcion_usa_la_tarifa_del_dia_de_creacion_o_el_parametro() -> None:
    creado = date(2026, 3, 10)
    params = ParametrosSuscripcion(dias_gracia_sin_suscripcion=20, dias_aviso_fin_gracia=5)
    # Tarifa vigente ese día: sus días de prueba.
    con_tarifa = gracia_sin_suscripcion(creado, [_plan(date(2026, 1, 1), 15)], params)
    assert (con_tarifa.de_tarifa, con_tarifa.hasta) == (True, date(2026, 3, 24))
    assert not con_tarifa.vencida(date(2026, 3, 24))
    assert con_tarifa.vencida(date(2026, 3, 25))
    assert con_tarifa.por_vencer(date(2026, 3, 20), params.dias_aviso_fin_gracia)
    assert not con_tarifa.por_vencer(date(2026, 3, 19), params.dias_aviso_fin_gracia)
    # Una versión posterior a la creación no aplica: cuenta el parámetro de la plataforma.
    sin_tarifa = gracia_sin_suscripcion(creado, [_plan(date(2026, 4, 1), 15)], params)
    assert (sin_tarifa.de_tarifa, sin_tarifa.hasta) == (False, date(2026, 3, 29))
    # Sin días de prueba, la administración queda en solo lectura desde el primer día.
    assert gracia_sin_suscripcion(creado, [_plan(creado, 0)], params).vencida(creado)


def _factura(desde: date, hasta: date, estado: EstadoFacturaSuscripcion) -> FacturaSuscripcion:
    return FacturaSuscripcion(  # type: ignore[call-arg]
        **{
            campo: None
            for campo in FacturaSuscripcion.__dataclass_fields__
            if campo not in {"periodo_desde", "periodo_hasta", "estado"}
        },
        periodo_desde=desde,
        periodo_hasta=hasta,
        estado=estado,
    )


def test_la_reactivacion_cobra_desde_hoy_o_tras_el_periodo_ya_facturado() -> None:
    hoy = date(2026, 6, 15)
    antigua = _factura(date(2026, 1, 1), date(2026, 1, 31), EstadoFacturaSuscripcion.PAGADA)
    assert reanudacion_del_cobro(hoy, [antigua]) == hoy
    cubre = _factura(date(2026, 6, 1), date(2026, 6, 30), EstadoFacturaSuscripcion.PAGADA)
    assert reanudacion_del_cobro(hoy, [antigua, cubre]) == date(2026, 7, 1)
    anulada = _factura(date(2026, 6, 1), date(2026, 6, 30), EstadoFacturaSuscripcion.ANULADA)
    assert reanudacion_del_cobro(hoy, [anulada]) == hoy


# -- decisión 1: alta con suscripción ------------------------------------------------------------


async def test_el_alta_crea_el_conjunto_con_su_suscripcion_en_prueba(
    cliente: httpx.AsyncClient, escenario: Escenario, dependencias: Dependencias
) -> None:
    p = _Plataforma(cliente, escenario, dependencias)
    await p.preparar(diasPrueba=30)
    inicial = await suscripcion_inicial(cliente, p.sa, p.hoy)
    creado = await _ok(
        await cliente.post(
            _CONJUNTOS, headers=p.sa, json={**_datos_conjunto("900111222-3"), **inicial}
        ),
        201,
    )
    [suscripcion] = await _ok(await cliente.get(_SUSCRIPCIONES, headers=p.sa))
    assert suscripcion["conjuntoId"] == creado["id"]
    assert suscripcion["estado"] == "PRUEBA"
    assert suscripcion["periodicidad"] == "MENSUAL"
    assert suscripcion["finPrueba"] == (p.hoy + timedelta(days=29)).isoformat()
    assert suscripcion["inicioCobro"] == (p.hoy + timedelta(days=30)).isoformat()
    auditado = escenario.consultar(
        "SELECT datos FROM audit_log WHERE accion = 'CREAR_SUSCRIPCION' AND conjunto_id = %s",
        (UUID(creado["id"]),),
    )
    assert auditado["tarifa"] == inicial["tarifaId"]
    metricas = await _ok(await cliente.get("/api/v1/plataforma/metricas", headers=p.sa))
    assert metricas["sinSuscripcion"] == []


async def test_sin_suscripcion_posible_no_se_crea_el_conjunto(
    cliente: httpx.AsyncClient, escenario: Escenario, dependencias: Dependencias
) -> None:
    p = _Plataforma(cliente, escenario, dependencias)
    datos = _datos_conjunto("900222333-4")
    incompleto = await cliente.post(_CONJUNTOS, headers=p.sa, json=datos)
    assert incompleto.status_code == 422
    falsa = {"tarifaId": str(UUID(int=1)), "periodicidad": "MENSUAL"}
    sin_tarifa = await cliente.post(
        _CONJUNTOS, headers=p.sa, json={**datos, **falsa, "fechaInicio": p.hoy.isoformat()}
    )
    assert (sin_tarifa.status_code, sin_tarifa.json()["codigo"]) == (409, "SIN_TARIFA_BASE")

    await p.preparar(diasPrueba=15)
    inicial = await suscripcion_inicial(cliente, p.sa, p.hoy)
    otra = await cliente.post(_CONJUNTOS, headers=p.sa, json={**datos, **inicial, **falsa})
    assert (otra.status_code, otra.json()["codigo"]) == (409, "TARIFA_NO_VIGENTE")
    pasado = (p.hoy - timedelta(days=1)).isoformat()
    antes = await cliente.post(
        _CONJUNTOS, headers=p.sa, json={**datos, **inicial, "fechaInicio": pasado}
    )
    assert antes.json()["codigo"] in {"SIN_TARIFA_BASE", "INICIO_PASADO"}
    # La versión futura de la tarifa no es la vigente hoy.
    manana = (p.hoy + timedelta(days=1)).isoformat()
    futura = await _ok(
        await cliente.post(
            "/api/v1/plataforma/tarifas",
            headers=p.sa,
            json={
                "nombre": "Tarifa siguiente",
                "vigenteDesde": manana,
                "valorMinimoMensual": 1,
                "descuentoPagoAnualPct": "0",
                "diasPrueba": 5,
                "diasGracia": 5,
                "diasPago": 5,
                "tramos": [{"viviendasDesde": 1, "viviendasHasta": None, "valorPorVivienda": 1}],
            },
        ),
        201,
    )
    no_vigente = await cliente.post(
        _CONJUNTOS, headers=p.sa, json={**datos, **inicial, "tarifaId": futura["id"]}
    )
    assert no_vigente.json()["codigo"] == "TARIFA_NO_VIGENTE"
    assert escenario.consultar("SELECT count(*) FROM conjuntos", ()) == 0
    assert escenario.consultar("SELECT count(*) FROM suscripciones", ()) == 0
    # Con la versión futura y la fecha de inicio en su vigencia, sí.
    await _ok(
        await cliente.post(
            _CONJUNTOS,
            headers=p.sa,
            json={**datos, **inicial, "tarifaId": futura["id"], "fechaInicio": manana},
        ),
        201,
    )
    [suscripcion] = await _ok(await cliente.get(_SUSCRIPCIONES, headers=p.sa))
    assert suscripcion["finPrueba"] == (p.hoy + timedelta(days=5)).isoformat()


async def test_sin_datos_de_facturacion_no_se_crea_el_conjunto(
    cliente: httpx.AsyncClient, escenario: Escenario, dependencias: Dependencias
) -> None:
    p = _Plataforma(cliente, escenario, dependencias)
    await p.preparar()
    escenario.consultar("DELETE FROM datos_facturacion_plataforma RETURNING unica", ())
    respuesta = await cliente.post(
        _CONJUNTOS,
        headers=p.sa,
        json={**_datos_conjunto("900333444-5"), **await suscripcion_inicial(cliente, p.sa, p.hoy)},
    )
    assert (respuesta.status_code, respuesta.json()["codigo"]) == (409, "SIN_DATOS_FACTURACION")
    assert escenario.consultar("SELECT count(*) FROM conjuntos", ()) == 0


# -- decisión 1: conjuntos que ya existían sin suscripción ---------------------------------------


async def test_sin_suscripcion_y_prueba_vencida_la_administracion_queda_en_solo_lectura(
    cliente: httpx.AsyncClient, escenario: Escenario, dependencias: Dependencias
) -> None:
    p = _Plataforma(cliente, escenario, dependencias)
    await p.preparar(diasPrueba=30)
    c = p.conjunto()
    # Creado hace 40 días, cuando ya regía una tarifa con 15 días de prueba: venció.
    _plan_desde(escenario, p.hoy - timedelta(days=60), 15)
    _creado_el(escenario, c.id, p.hoy - timedelta(days=40))
    bloqueada = await _renombrar(cliente, c.admin.encabezados(c.id))
    assert (bloqueada.status_code, bloqueada.json()["codigo"]) == (403, "SIN_SUSCRIPCION")
    # Leer sigue permitido, y portería y residentes siguen operando.
    vista = await _ok(await cliente.get("/api/v1/suscripcion", headers=c.admin.encabezados(c.id)))
    assert vista["estado"] is None
    assert vista["graciaVencida"] is True
    assert vista["graciaHasta"] == (p.hoy - timedelta(days=26)).isoformat()
    unidades = await cliente.get("/api/v1/unidades", headers=c.admin.encabezados(c.id))
    assert unidades.status_code == 200, unidades.text
    metricas = await _ok(await cliente.get("/api/v1/plataforma/metricas", headers=p.sa))
    [sin] = metricas["sinSuscripcion"]
    assert (sin["id"], sin["graciaHasta"]) == (str(c.id), vista["graciaHasta"])
    # Al registrar la suscripción, la administración vuelve a escribir.
    await p.suscribir(c)
    assert (await _renombrar(cliente, c.admin.encabezados(c.id))).status_code == 200


async def test_sin_tarifa_al_crearlo_cuenta_el_parametro_de_la_plataforma(
    cliente: httpx.AsyncClient, escenario: Escenario, dependencias: Dependencias
) -> None:
    p = _Plataforma(cliente, escenario, dependencias)
    await p.preparar()
    c = p.conjunto()
    _creado_el(escenario, c.id, p.hoy - timedelta(days=10))
    parametros = await _ok(await cliente.get(_PARAMETROS, headers=p.sa))
    assert parametros["diasGraciaSinSuscripcion"] > 10
    assert (await _renombrar(cliente, c.admin.encabezados(c.id))).status_code == 200

    otros = {"diasGraciaSinSuscripcion": 5, "diasAvisoFinGracia": 3}
    assert await _ok(await cliente.put(_PARAMETROS, headers=p.sa, json=otros)) == otros
    auditado = escenario.consultar(
        "SELECT datos FROM audit_log WHERE accion = 'PARAMETROS_SUSCRIPCION'", ()
    )
    assert auditado["antes"] == parametros
    assert auditado["despues"] == otros
    bloqueada = await _renombrar(cliente, c.admin.encabezados(c.id))
    assert bloqueada.json()["codigo"] == "SIN_SUSCRIPCION"
    invalidos = await cliente.put(
        _PARAMETROS, headers=p.sa, json={**otros, "diasAvisoFinGracia": 0}
    )
    assert invalidos.status_code == 422
    sin_permiso = await cliente.get(_PARAMETROS, headers=c.admin.encabezados())
    assert sin_permiso.status_code == 403


async def test_la_tarea_avisa_una_vez_antes_de_vencer_y_al_vencer(
    cliente: httpx.AsyncClient, escenario: Escenario, dependencias: Dependencias
) -> None:
    p = _Plataforma(cliente, escenario, dependencias)
    await p.preparar()
    await _ok(
        await cliente.put(
            _PARAMETROS,
            headers=p.sa,
            json={"diasGraciaSinSuscripcion": 10, "diasAvisoFinGracia": 3},
        )
    )
    c, lejano = p.conjunto(), p.conjunto()
    # Creados antes de la tarifa (cuenta el parámetro). Al primero le quedan dos días de prueba
    # (hoy y mañana): por vencer. Al otro, nueve.
    _creado_el(escenario, c.id, p.hoy - timedelta(days=8))
    _creado_el(escenario, lejano.id, p.hoy - timedelta(days=1))
    por_vencer, vencida = "La prueba de tuCasa está por terminar", "Terminó la prueba de tuCasa"
    await p.tarea()
    await p.tarea()
    assert p.correos(por_vencer, c.admin.email) == 1
    assert p.correos(por_vencer, lejano.admin.email) == 0
    vista = await _ok(await cliente.get("/api/v1/suscripcion", headers=c.admin.encabezados(c.id)))
    assert (vista["graciaPorVencer"], vista["graciaVencida"]) == (True, False)

    _creado_el(escenario, c.id, p.hoy - timedelta(days=12))
    await p.tarea()
    await p.tarea()
    assert p.correos(vencida, c.admin.email) == 1
    assert p.correos(por_vencer, c.admin.email) == 1
    # Con suscripción ya no se avisa nada.
    await p.suscribir(lejano)
    _creado_el(escenario, lejano.id, p.hoy - timedelta(days=30))
    await p.tarea()
    assert p.correos(vencida, lejano.admin.email) == 0


# -- decisión 2: reactivar sin deudas ------------------------------------------------------------


async def _cancelar(p: _Plataforma, suscripcion_id: str) -> None:
    await _ok(
        await p.cliente.post(
            f"{_SUSCRIPCIONES}/{suscripcion_id}/cancelacion",
            headers=p.sa,
            json={"motivo": "Fin del contrato"},
        )
    )


async def _reactivar(p: _Plataforma, suscripcion_id: str) -> httpx.Response:
    return await p.cliente.post(
        f"{_SUSCRIPCIONES}/{suscripcion_id}/reactivacion",
        headers=p.sa,
        json={"motivo": "El conjunto volvió a contratar"},
    )


async def test_reactivar_exige_estar_al_dia_y_no_cobra_el_tiempo_cancelado(
    cliente: httpx.AsyncClient,
    escenario: Escenario,
    dependencias: Dependencias,
    enviador: EnviadorEnMemoria,
) -> None:
    p = _Plataforma(cliente, escenario, dependencias)
    await p.preparar()
    c = p.conjunto()
    suscripcion_id = await p.suscribir(c)
    [factura] = (await p.detalle(suscripcion_id))["facturas"]
    # La suscripción empezó hace tres meses: su única factura (del primer mes) quedó vencida.
    inicio = sumar_meses(p.hoy, -3)
    escenario.consultar(
        "UPDATE suscripciones SET fecha_inicio = %s WHERE id = %s RETURNING id",
        (inicio, suscripcion_id),
    )
    escenario.consultar(
        "UPDATE facturas_suscripcion SET periodo_desde = %s, periodo_hasta = %s, "
        "fecha_emision = %s, fecha_vencimiento = %s WHERE id = %s RETURNING id",
        (
            inicio,
            fin_de_periodo(inicio, Periodicidad.MENSUAL, inicio),
            inicio,
            inicio + timedelta(days=10),
            factura["id"],
        ),
    )
    activa = await _reactivar(p, suscripcion_id)
    assert (activa.status_code, activa.json()["codigo"]) == (409, "SUSCRIPCION_NO_CANCELADA")
    await _cancelar(p, suscripcion_id)
    # Mientras estuvo inactivo, su correo en cola se descartó.
    correo = escenario.consultar(
        "INSERT INTO envios_correo (conjunto_id, tipo, destinatario, asunto, cuerpo) "
        "VALUES (%s, 'PRUEBA', 'descartado@pruebas.example.com', 'Asunto', 'Cuerpo') "
        "RETURNING id",
        (c.id,),
    )
    async with dependencias.transaccion() as uow:
        assert await descartar_correos_inactivos(uow, dependencias.reloj.ahora()) >= 1
    assert (
        escenario.consultar("SELECT estado FROM envios_correo WHERE id = %s", (correo,))
        == "DESCARTADO"
    )

    sin_motivo = await cliente.post(
        f"{_SUSCRIPCIONES}/{suscripcion_id}/reactivacion", headers=p.sa, json={}
    )
    assert sin_motivo.status_code == 422
    ajeno = await cliente.post(
        f"{_SUSCRIPCIONES}/{suscripcion_id}/reactivacion",
        headers=c.admin.encabezados(),
        json={"motivo": "Sin permiso"},
    )
    assert ajeno.status_code == 403
    con_deuda = await _reactivar(p, suscripcion_id)
    assert (con_deuda.status_code, con_deuda.json()["codigo"]) == (409, "FACTURAS_PENDIENTES")
    assert f"N.º {factura['numero']}" in con_deuda.json()["mensaje"]
    assert escenario.consultar("SELECT activo FROM conjuntos WHERE id = %s", (c.id,)) is False

    # Primero se paga (la suscripción sigue cancelada) y luego se reactiva.
    await _ok(
        await cliente.post(
            f"{_FACTURAS}/{factura['id']}/pagos",
            headers=p.sa,
            json={
                "monto": factura["saldo"],
                "metodo": "TRANSFERENCIA",
                "referencia": "REACTIVACION-1",
                "fechaPago": p.hoy.isoformat(),
            },
        ),
        201,
    )
    reactivada = await _ok(await _reactivar(p, suscripcion_id))
    assert reactivada["estado"] == "ACTIVA"
    assert reactivada["canceladaEn"] is None
    assert reactivada["reanudadaDesde"] == p.hoy.isoformat()
    assert reactivada["inicioCobro"] == p.hoy.isoformat()
    assert escenario.consultar("SELECT activo FROM conjuntos WHERE id = %s", (c.id,)) is True
    async with dependencias.transaccion() as uow:
        assert c.id in {a.id for a in await uow.conjuntos.activos()}

    # Sin cobrar el tiempo cancelado ni prorratear: la nueva factura empieza hoy.
    facturas = (await p.detalle(suscripcion_id))["facturas"]
    periodos = sorted((f["periodoDesde"], f["periodoHasta"], f["estado"]) for f in facturas)
    assert periodos == [
        (
            inicio.isoformat(),
            fin_de_periodo(inicio, Periodicidad.MENSUAL, inicio).isoformat(),
            "PAGADA",
        ),
        (
            p.hoy.isoformat(),
            fin_de_periodo(p.hoy, Periodicidad.MENSUAL, p.hoy).isoformat(),
            "PENDIENTE",
        ),
    ]
    assert await p.tarea() == 0

    # Auditada con el antes, el después y el motivo; queda en el historial.
    auditado = escenario.consultar(
        "SELECT datos FROM audit_log WHERE accion = 'REACTIVAR_SUSCRIPCION'", ()
    )
    assert auditado["motivo"] == "El conjunto volvió a contratar"
    assert auditado["antes"]["estado"] == "CANCELADA"
    assert auditado["antes"]["motivoCancelacion"] == "Fin del contrato"
    assert auditado["antes"]["conjuntoActivo"] is False
    assert auditado["despues"] == {
        "estado": "ACTIVA",
        "inicioCobro": p.hoy.isoformat(),
        "conjuntoActivo": True,
    }
    assert (
        escenario.consultar(
            "SELECT motivo_cancelacion FROM reactivaciones_suscripcion WHERE suscripcion_id = %s",
            (suscripcion_id,),
        )
        == "Fin del contrato"
    )
    # Aviso a la administración después de confirmar; el correo descartado no se reenvía.
    assert p.correos("Suscripción de tuCasa reactivada", c.admin.email) == 1
    await despachar_cola(dependencias)
    assert (
        escenario.consultar("SELECT estado FROM envios_correo WHERE id = %s", (correo,))
        == "DESCARTADO"
    )
    assert all(d != "descartado@pruebas.example.com" for d, _, _ in enviador.enviados)
    # La administración vuelve a operar.
    assert (await _renombrar(cliente, c.admin.encabezados(c.id))).status_code == 200


async def test_reactivar_respeta_el_periodo_ya_facturado_y_la_prueba_pendiente(
    cliente: httpx.AsyncClient, escenario: Escenario, dependencias: Dependencias
) -> None:
    p = _Plataforma(cliente, escenario, dependencias)
    await p.preparar()
    c = p.conjunto()
    suscripcion_id = await p.suscribir(c)
    [factura] = (await p.detalle(suscripcion_id))["facturas"]
    await _cancelar(p, suscripcion_id)
    # La factura del periodo en curso aún no vence: no impide reactivar y ese periodo no se
    # cobra dos veces.
    reactivada = await _ok(await _reactivar(p, suscripcion_id))
    siguiente = date.fromisoformat(factura["periodoHasta"]) + timedelta(days=1)
    assert (reactivada["estado"], reactivada["inicioCobro"]) == ("ACTIVA", siguiente.isoformat())
    assert len((await p.detalle(suscripcion_id))["facturas"]) == 1

    # Cancelada antes de empezar a cobrar: conserva sus fechas.
    en_prueba = p.conjunto()
    otra: dict[str, Any] = await _ok(
        await cliente.post(
            _SUSCRIPCIONES,
            headers=p.sa,
            json={
                "conjuntoId": str(en_prueba.id),
                "periodicidad": "MENSUAL",
                "fechaInicio": (p.hoy + timedelta(days=3)).isoformat(),
            },
        ),
        201,
    )
    await _cancelar(p, otra["id"])
    vuelta = await _ok(await _reactivar(p, otra["id"]))
    assert (vuelta["estado"], vuelta["reanudadaDesde"]) == ("ACTIVA", None)
    assert vuelta["inicioCobro"] == otra["inicioCobro"]
    assert (await p.detalle(otra["id"]))["facturas"] == []
