"""Revisión del módulo de suscripciones y plataforma: anulaciones que dejan huecos, tarea
diaria con punto de guardado y avisos después de confirmar, cancelación que desactiva el
conjunto, foto del emisor, pagos idempotentes, conjuntos sin suscripción, consultas del
SUPER_ADMIN registradas, prueba retroactiva, SSE y NIT normalizado."""

from datetime import date, timedelta
from typing import Any
from uuid import UUID

import httpx
import pytest

from app.api.deps import Dependencias
from app.application.notificaciones import ServicioNotificaciones
from app.domain.enums import Periodicidad, Rol
from app.domain.suscripciones import fin_de_periodo, sumar_meses
from app.infrastructure.repositories.suscripciones import RepositorioSuscripcionesPostgres
from app.main import ejecutar_tareas_periodicas, facturar_y_avisar_suscripciones
from tests.api.test_suscripciones import (
    _EMISOR,
    _Conjunto,
    _ok,
    _super_admin,
    _tarifa,
    suscripcion_inicial,
)
from tests.conftest import Escenario, Persona
from tests.dobles import AlmacenEnMemoria
from tests.pdf_texto import normalizado, texto_pdf

_FACTURAS = "/api/v1/plataforma/facturas-suscripcion"


class _Plataforma:
    """SUPER_ADMIN con la tarifa base y los datos de facturación registrados."""

    def __init__(
        self, cliente: httpx.AsyncClient, escenario: Escenario, dependencias: Dependencias
    ) -> None:
        self.cliente = cliente
        self.escenario = escenario
        self.dependencias = dependencias
        self.hoy = dependencias.hoy()
        self.super_admin, self.politica = _super_admin(escenario)
        self.sa = self.super_admin.encabezados()

    async def preparar(self, **tarifa: Any) -> None:
        await _ok(
            await self.cliente.post(
                "/api/v1/plataforma/tarifas", headers=self.sa, json=_tarifa(self.hoy, **tarifa)
            ),
            201,
        )
        await _ok(
            await self.cliente.put(
                "/api/v1/plataforma/datos-facturacion", headers=self.sa, json=_EMISOR
            )
        )

    def conjunto(self) -> _Conjunto:
        return _Conjunto(self.escenario, self.super_admin, self.politica)

    async def suscribir(self, c: _Conjunto, inicio: date | None = None) -> str:
        suscripcion = await _ok(
            await self.cliente.post(
                "/api/v1/plataforma/suscripciones",
                headers=self.sa,
                json={
                    "conjuntoId": str(c.id),
                    "periodicidad": "MENSUAL",
                    "fechaInicio": (inicio or self.hoy).isoformat(),
                },
            ),
            201,
        )
        return str(suscripcion["id"])

    async def detalle(self, suscripcion_id: str) -> dict[str, Any]:
        return dict(
            await _ok(
                await self.cliente.get(
                    f"/api/v1/plataforma/suscripciones/{suscripcion_id}", headers=self.sa
                )
            )
        )

    async def tarea(self) -> int:
        return await facturar_y_avisar_suscripciones(
            self.dependencias, self.hoy, self.dependencias.reloj.ahora()
        )

    def correos(self, asunto: str, destinatario: str) -> int:
        return int(
            self.escenario.consultar(
                "SELECT count(*) FROM envios_correo "
                "WHERE tipo = 'SUSCRIPCION' AND asunto = %s AND destinatario = %s",
                (asunto, destinatario),
            )
        )


def _hace_dos_periodos(escenario: Escenario, suscripcion_id: str, hoy: date) -> date:
    """Mueve el inicio de la suscripción (y su primera factura) dos meses atrás, como si
    llevara tiempo facturando, con una versión de la tarifa vigente desde entonces (las
    versiones solo se insertan). Devuelve el nuevo inicio."""
    inicio = sumar_meses(hoy, -2)
    plan = escenario.consultar(
        "INSERT INTO planes_tarifarios (nombre, vigente_desde, valor_minimo_mensual, "
        "descuento_pago_anual_pct, dias_prueba, dias_gracia, dias_pago, creado_por_id) "
        "SELECT nombre, %s, valor_minimo_mensual, descuento_pago_anual_pct, dias_prueba, "
        "dias_gracia, dias_pago, creado_por_id FROM planes_tarifarios LIMIT 1 RETURNING id",
        (inicio,),
    )
    escenario.consultar(
        "INSERT INTO tramos_tarifa (plan_tarifario_id, viviendas_desde, viviendas_hasta, "
        "valor_por_vivienda) SELECT %s, viviendas_desde, viviendas_hasta, valor_por_vivienda "
        "FROM tramos_tarifa WHERE plan_tarifario_id <> %s RETURNING plan_tarifario_id",
        (plan, plan),
    )
    escenario.consultar(
        "UPDATE suscripciones SET fecha_inicio = %s WHERE id = %s RETURNING id",
        (inicio, suscripcion_id),
    )
    escenario.consultar(
        "UPDATE facturas_suscripcion SET periodo_desde = %s, periodo_hasta = %s, "
        "fecha_emision = %s WHERE suscripcion_id = %s RETURNING id",
        (inicio, fin_de_periodo(inicio, Periodicidad.MENSUAL, inicio), inicio, suscripcion_id),
    )
    return inicio


def _periodos(detalle: dict[str, Any]) -> list[tuple[str, str, str]]:
    return sorted((f["periodoDesde"], f["periodoHasta"], f["estado"]) for f in detalle["facturas"])


# -- 1. anulación de una factura que no es la última --------------------------------------------


async def test_anular_una_factura_intermedia_reemite_el_mismo_periodo(
    cliente: httpx.AsyncClient, escenario: Escenario, dependencias: Dependencias
) -> None:
    p = _Plataforma(cliente, escenario, dependencias)
    await p.preparar()
    c = p.conjunto()
    suscripcion_id = await p.suscribir(c)
    inicio = _hace_dos_periodos(escenario, suscripcion_id, p.hoy)
    assert await p.tarea() == 2
    facturas = (await p.detalle(suscripcion_id))["facturas"]
    assert len(facturas) == 3
    segundo_desde = sumar_meses(inicio, 1)
    [intermedia] = [f for f in facturas if f["periodoDesde"] == segundo_desde.isoformat()]

    anulada = await _ok(
        await cliente.post(
            f"{_FACTURAS}/{intermedia['id']}/anulacion",
            headers=p.sa,
            json={"motivo": "Corregir el periodo intermedio"},
        )
    )
    assert anulada["factura"]["estado"] == "ANULADA"
    periodos = _periodos(await p.detalle(suscripcion_id))
    vigentes = [(d, h) for d, h, e in periodos if e != "ANULADA"]
    # El periodo anulado se factura de nuevo con exactamente las mismas fechas.
    assert (intermedia["periodoDesde"], intermedia["periodoHasta"]) in vigentes
    assert len(vigentes) == 3
    assert len({d for d, _ in vigentes}) == 3
    # La tarea no duplica nada.
    assert await p.tarea() == 0


async def test_la_tarea_rellena_el_hueco_que_dejo_una_anulacion_anterior(
    cliente: httpx.AsyncClient, escenario: Escenario, dependencias: Dependencias
) -> None:
    """Datos de antes de la corrección: una factura intermedia anulada sin reemitir."""
    p = _Plataforma(cliente, escenario, dependencias)
    await p.preparar()
    c = p.conjunto()
    suscripcion_id = await p.suscribir(c)
    inicio = _hace_dos_periodos(escenario, suscripcion_id, p.hoy)
    await p.tarea()
    segundo_desde = sumar_meses(inicio, 1)
    escenario.consultar(
        "UPDATE facturas_suscripcion SET estado = 'ANULADA', anulada_en = now(), "
        "motivo_anulacion = 'Anulada antes de la corrección' "
        "WHERE suscripcion_id = %s AND periodo_desde = %s RETURNING id",
        (suscripcion_id, segundo_desde),
    )
    assert await p.tarea() == 1
    periodos = _periodos(await p.detalle(suscripcion_id))
    assert [d for d, _, e in periodos if e != "ANULADA"] == [
        inicio.isoformat(),
        segundo_desde.isoformat(),
        sumar_meses(inicio, 2).isoformat(),
    ]


async def test_quedar_al_dia_por_anulacion_no_avisa_un_pago(
    cliente: httpx.AsyncClient, escenario: Escenario, dependencias: Dependencias
) -> None:
    p = _Plataforma(cliente, escenario, dependencias)
    await p.preparar()
    c = p.conjunto()
    suscripcion_id = await p.suscribir(c)
    [factura] = (await p.detalle(suscripcion_id))["facturas"]
    escenario.consultar(
        "UPDATE facturas_suscripcion SET fecha_emision = %s, fecha_vencimiento = %s "
        "WHERE id = %s RETURNING id",
        (p.hoy - timedelta(days=20), p.hoy - timedelta(days=2), factura["id"]),
    )
    await p.tarea()
    assert (await p.detalle(suscripcion_id))["suscripcion"]["estado"] == "EN_MORA"
    assert p.correos("Suscripción de tuCasa en mora", c.admin.email) == 1

    await _ok(
        await cliente.post(
            f"{_FACTURAS}/{factura['id']}/anulacion",
            headers=p.sa,
            json={"motivo": "Valor mal calculado"},
        )
    )
    detalle = await p.detalle(suscripcion_id)
    assert detalle["suscripcion"]["estado"] == "ACTIVA"
    assert p.correos("Suscripción de tuCasa al día", c.admin.email) == 0

    # Un pago real sí lo avisa.
    vigente = next(f for f in detalle["facturas"] if f["estado"] == "PENDIENTE")
    escenario.consultar(
        "UPDATE facturas_suscripcion SET fecha_vencimiento = %s, fecha_emision = %s "
        "WHERE id = %s RETURNING id",
        (p.hoy - timedelta(days=1), p.hoy - timedelta(days=15), vigente["id"]),
    )
    await p.tarea()
    assert (await p.detalle(suscripcion_id))["suscripcion"]["estado"] == "EN_MORA"
    await _ok(
        await cliente.post(
            f"{_FACTURAS}/{vigente['id']}/pagos",
            headers=p.sa,
            json={
                "monto": vigente["valorTotal"],
                "metodo": "TRANSFERENCIA",
                "referencia": "TRF-REAL",
                "fechaPago": p.hoy.isoformat(),
            },
        ),
        201,
    )
    assert p.correos("Suscripción de tuCasa al día", c.admin.email) == 1


# -- 2. tarea diaria ----------------------------------------------------------------------------


async def test_la_tarea_sigue_con_las_demas_si_una_suscripcion_falla(
    cliente: httpx.AsyncClient,
    escenario: Escenario,
    dependencias: Dependencias,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    p = _Plataforma(cliente, escenario, dependencias)
    await p.preparar()
    falla, sana = p.conjunto(), p.conjunto()
    manana = p.hoy + timedelta(days=1)
    ids = [await p.suscribir(c, manana) for c in (falla, sana)]
    # Ambas empiezan a cobrarse hoy.
    for suscripcion_id in ids:
        escenario.consultar(
            "UPDATE suscripciones SET fecha_inicio = %s WHERE id = %s RETURNING id",
            (p.hoy, suscripcion_id),
        )
    original = RepositorioSuscripcionesPostgres.viviendas_activas

    async def viviendas(self: RepositorioSuscripcionesPostgres, conjunto_id: UUID) -> int:
        if conjunto_id == falla.id:
            raise RuntimeError("Falla simulada al contar viviendas")
        return await original(self, conjunto_id)

    monkeypatch.setattr(RepositorioSuscripcionesPostgres, "viviendas_activas", viviendas)
    assert await p.tarea() == 1
    monkeypatch.undo()
    assert (await p.detalle(ids[0]))["facturas"] == []
    assert len((await p.detalle(ids[1]))["facturas"]) == 1


async def test_un_aviso_que_falla_no_revierte_el_cambio_de_estado(
    cliente: httpx.AsyncClient,
    escenario: Escenario,
    dependencias: Dependencias,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Los avisos salen después de confirmar la tarea: si fallan, el estado queda."""
    p = _Plataforma(cliente, escenario, dependencias)
    await p.preparar()
    c = p.conjunto()
    suscripcion_id = await p.suscribir(c)
    escenario.consultar(
        "UPDATE facturas_suscripcion SET fecha_emision = %s, fecha_vencimiento = %s "
        "WHERE suscripcion_id = %s RETURNING id",
        (p.hoy - timedelta(days=20), p.hoy - timedelta(days=2), suscripcion_id),
    )

    async def notificar(*_: object, **__: object) -> int:
        raise RuntimeError("Canal de avisos caído")

    monkeypatch.setattr(ServicioNotificaciones, "notificar", notificar)
    await p.tarea()
    assert (await p.detalle(suscripcion_id))["suscripcion"]["estado"] == "EN_MORA"


# -- 3. cancelación -----------------------------------------------------------------------------


async def test_cancelar_desactiva_el_conjunto_y_las_tareas_lo_saltan(
    cliente: httpx.AsyncClient, escenario: Escenario, dependencias: Dependencias
) -> None:
    p = _Plataforma(cliente, escenario, dependencias)
    await p.preparar()
    c, otro = p.conjunto(), p.conjunto()
    suscripcion_id = await p.suscribir(c)
    await p.suscribir(otro)
    antes = await _ok(await cliente.get("/api/v1/plataforma/metricas", headers=p.sa))
    await _ok(
        await cliente.post(
            f"/api/v1/plataforma/suscripciones/{suscripcion_id}/cancelacion",
            headers=p.sa,
            json={"motivo": "Fin del contrato"},
        )
    )
    assert escenario.consultar("SELECT activo FROM conjuntos WHERE id = %s", (c.id,)) is False
    despues = await _ok(await cliente.get("/api/v1/plataforma/metricas", headers=p.sa))
    assert despues["conjuntosActivos"] == antes["conjuntosActivos"] - 1
    assert despues["viviendasTotales"] == antes["viviendasTotales"] - 4
    # Quien pertenecía sigue viendo el motivo; las tareas del conjunto no corren.
    respuesta = await cliente.get("/api/v1/unidades", headers=c.guarda.encabezados(c.id))
    assert (respuesta.status_code, respuesta.json()["codigo"]) == (403, "SUSCRIPCION_CANCELADA")
    extrano = escenario.con_consentimiento(escenario.persona(), p.politica)
    ajeno = await cliente.get("/api/v1/unidades", headers=extrano.encabezados(c.id))
    assert ajeno.json()["codigo"] == "CONJUNTO_NO_ENCONTRADO"
    await ejecutar_tareas_periodicas(dependencias)
    liquidados = escenario.consultar(
        "SELECT intereses_liquidados_hasta FROM configuracion_cartera WHERE conjunto_id = %s",
        (c.id,),
    )
    assert liquidados is None
    assert (
        escenario.consultar(
            "SELECT intereses_liquidados_hasta FROM configuracion_cartera WHERE conjunto_id = %s",
            (otro.id,),
        )
        is not None
    )


# -- 4. datos de facturación --------------------------------------------------------------------


async def test_datos_de_facturacion_auditados_y_foto_del_emisor_en_la_factura(
    cliente: httpx.AsyncClient,
    escenario: Escenario,
    dependencias: Dependencias,
    almacen: AlmacenEnMemoria,
) -> None:
    p = _Plataforma(cliente, escenario, dependencias)
    await p.preparar()
    c = p.conjunto()
    suscripcion_id = await p.suscribir(c)
    [factura] = (await p.detalle(suscripcion_id))["facturas"]
    nuevos = {
        **_EMISOR,
        "razonSocial": "Razón social posterior SAS",
        "instruccionesPago": "Consignar en la cuenta posterior",
    }
    await _ok(await cliente.put("/api/v1/plataforma/datos-facturacion", headers=p.sa, json=nuevos))
    auditado = escenario.consultar(
        "SELECT datos FROM audit_log WHERE accion = 'DATOS_FACTURACION_PLATAFORMA' "
        "ORDER BY creado_en DESC, id DESC LIMIT 1",
        (),
    )
    assert auditado["antes"]["instruccionesPago"] == _EMISOR["instruccionesPago"]
    assert auditado["despues"]["instruccionesPago"] == "Consignar en la cuenta posterior"
    assert set(auditado["despues"]) == {
        "razonSocial",
        "nit",
        "direccion",
        "ciudad",
        "telefono",
        "email",
        "instruccionesPago",
    }
    assert auditado["cambios"] == ["instruccionesPago", "razonSocial"]

    emisor = escenario.consultar(
        "SELECT emisor FROM facturas_suscripcion WHERE id = %s", (factura["id"],)
    )
    assert emisor["razon_social"] == _EMISOR["razonSocial"]
    # El PDF (generado después del cambio) usa la foto tomada al emitir.
    await ejecutar_tareas_periodicas(dependencias)
    pdf = await _ok(await cliente.get(f"{_FACTURAS}/{factura['id']}/pdf", headers=p.sa))
    llave = pdf["url"].removeprefix("https://almacen-de-pruebas.invalid/").split("?", 1)[0]
    texto = normalizado(texto_pdf(almacen.objetos[llave][0]))
    assert _EMISOR["razonSocial"] in texto
    assert "posterior" not in texto


# -- 5. pagos idempotentes ----------------------------------------------------------------------


async def test_la_referencia_de_un_pago_no_se_repite(
    cliente: httpx.AsyncClient, escenario: Escenario, dependencias: Dependencias
) -> None:
    p = _Plataforma(cliente, escenario, dependencias)
    await p.preparar()
    c = p.conjunto()
    suscripcion_id = await p.suscribir(c)
    [factura] = (await p.detalle(suscripcion_id))["facturas"]
    ruta = f"{_FACTURAS}/{factura['id']}/pagos"
    pago = {
        "monto": 10_000,
        "metodo": "TRANSFERENCIA",
        "referencia": "TRF-UNICA",
        "fechaPago": p.hoy.isoformat(),
    }
    await _ok(await cliente.post(ruta, headers=p.sa, json=pago), 201)
    repetido = await cliente.post(ruta, headers=p.sa, json={**pago, "referencia": " trf-unica "})
    assert (repetido.status_code, repetido.json()["codigo"]) == (409, "PAGO_DUPLICADO")
    # La misma referencia con otro método es otro comprobante.
    await _ok(await cliente.post(ruta, headers=p.sa, json={**pago, "metodo": "CONSIGNACION"}), 201)
    detalle = await _ok(await cliente.get(f"{_FACTURAS}/{factura['id']}", headers=p.sa))
    assert len(detalle["pagos"]) == 2


# -- 6 y 11. métricas ---------------------------------------------------------------------------


async def test_metricas_senalan_conjuntos_sin_suscripcion_y_no_suman_suspendidas(
    cliente: httpx.AsyncClient, escenario: Escenario, dependencias: Dependencias
) -> None:
    p = _Plataforma(cliente, escenario, dependencias)
    await p.preparar()
    suscrito, sin_suscripcion = p.conjunto(), p.conjunto()
    suscripcion_id = await p.suscribir(suscrito)
    metricas = await _ok(await cliente.get("/api/v1/plataforma/metricas", headers=p.sa))
    assert [c["id"] for c in metricas["sinSuscripcion"]] == [str(sin_suscripcion.id)]
    assert metricas["ingresosRecurrentesMensuales"] == 160_000

    escenario.consultar(
        "UPDATE suscripciones SET estado = 'SUSPENDIDA' WHERE id = %s RETURNING id",
        (suscripcion_id,),
    )
    metricas = await _ok(await cliente.get("/api/v1/plataforma/metricas", headers=p.sa))
    assert metricas["ingresosRecurrentesMensuales"] == 0
    assert metricas["suscripciones"] == {"SUSPENDIDA": 1}


# -- 7. consultas del SUPER_ADMIN ---------------------------------------------------------------


async def test_las_consultas_de_propietarios_y_organos_quedan_registradas(
    cliente: httpx.AsyncClient, escenario: Escenario, dependencias: Dependencias
) -> None:
    p = _Plataforma(cliente, escenario, dependencias)
    c = p.conjunto()
    base = f"/api/v1/plataforma/conjuntos/{c.id}"
    propietarios = await _ok(await cliente.get(f"{base}/propietarios", headers=p.sa))
    assert len(propietarios) == 1
    await _ok(await cliente.get(f"{base}/organos", headers=p.sa))
    for accion, personas in (
        ("CONSULTAR_PROPIETARIOS_PLATAFORMA", 1),
        ("CONSULTAR_ORGANOS_PLATAFORMA", 0),
    ):
        datos = escenario.consultar(
            "SELECT datos FROM audit_log WHERE accion = %s AND conjunto_id = %s "
            "AND usuario_id = %s",
            (accion, c.id, p.super_admin.id),
        )
        assert datos == {"personas": personas}


# -- 8. días de prueba retroactivos -------------------------------------------------------------


async def test_negociar_dias_de_prueba_no_factura_periodos_pasados(
    cliente: httpx.AsyncClient, escenario: Escenario, dependencias: Dependencias
) -> None:
    p = _Plataforma(cliente, escenario, dependencias)
    await p.preparar(diasPrueba=30)
    c = p.conjunto()
    suscripcion_id = await p.suscribir(c)
    inicio = p.hoy - timedelta(days=20)
    escenario.consultar(
        "UPDATE suscripciones SET fecha_inicio = %s, fin_prueba = %s WHERE id = %s RETURNING id",
        (inicio, inicio + timedelta(days=29), suscripcion_id),
    )
    ruta = f"/api/v1/plataforma/suscripciones/{suscripcion_id}/condiciones"
    condicion = {
        "tipo": "DIAS_PRUEBA",
        "vigenteDesde": p.hoy.isoformat(),
        "motivo": "Prueba más corta acordada",
    }
    corta = await cliente.post(ruta, headers=p.sa, json={**condicion, "valor": "5"})
    assert (corta.status_code, corta.json()["codigo"]) == (422, "PRUEBA_RETROACTIVA")
    # Hasta ayer: el cobro empieza hoy, sin periodos pasados.
    await _ok(await cliente.post(ruta, headers=p.sa, json={**condicion, "valor": "20"}), 201)
    detalle = await p.detalle(suscripcion_id)
    assert detalle["suscripcion"]["estado"] == "ACTIVA"
    assert [f["periodoDesde"] for f in detalle["facturas"]] == [p.hoy.isoformat()]


# -- 9. tiempo real -----------------------------------------------------------------------------


async def test_eventos_exigen_mfa_al_admin_y_respetan_la_cancelacion(
    cliente: httpx.AsyncClient, escenario: Escenario, dependencias: Dependencias
) -> None:
    p = _Plataforma(cliente, escenario, dependencias)
    await p.preparar()
    c = p.conjunto()
    sin_mfa: Persona = escenario.con_consentimiento(escenario.persona(), p.politica)
    escenario.membresia(sin_mfa, c.id, Rol.ADMIN)
    respuesta = await cliente.get("/api/v1/eventos", headers=sin_mfa.encabezados(c.id))
    assert (respuesta.status_code, respuesta.json()["codigo"]) == (403, "MFA_REQUERIDO")

    suscripcion_id = await p.suscribir(c)
    await _ok(
        await cliente.post(
            f"/api/v1/plataforma/suscripciones/{suscripcion_id}/cancelacion",
            headers=p.sa,
            json={"motivo": "Fin del contrato"},
        )
    )
    cancelada = await cliente.get("/api/v1/eventos", headers=c.guarda.encabezados(c.id))
    assert (cancelada.status_code, cancelada.json()["codigo"]) == (403, "SUSCRIPCION_CANCELADA")


async def test_eventos_responden_cancelada_aunque_el_conjunto_siga_activo(
    cliente: httpx.AsyncClient, escenario: Escenario, dependencias: Dependencias
) -> None:
    """Datos de antes de la migración 0028: suscripción cancelada con el conjunto activo."""
    p = _Plataforma(cliente, escenario, dependencias)
    await p.preparar()
    c = p.conjunto()
    suscripcion_id = await p.suscribir(c)
    escenario.consultar(
        "UPDATE suscripciones SET estado = 'CANCELADA', cancelada_en = now(), "
        "motivo_cancelacion = 'Cancelada antes de la revisión' WHERE id = %s RETURNING id",
        (suscripcion_id,),
    )
    respuesta = await cliente.get("/api/v1/eventos", headers=c.guarda.encabezados(c.id))
    assert (respuesta.status_code, respuesta.json()["codigo"]) == (403, "SUSCRIPCION_CANCELADA")


# -- 10. NIT del conjunto -----------------------------------------------------------------------


async def test_el_nit_del_conjunto_se_compara_normalizado(
    cliente: httpx.AsyncClient, escenario: Escenario, dependencias: Dependencias
) -> None:
    p = _Plataforma(cliente, escenario, dependencias)
    await p.preparar()
    datos = {
        "nombre": "Conjunto NIT",
        "direccion": "Dirección",
        "ciudad": "Ciudad",
        **await suscripcion_inicial(cliente, p.sa, p.hoy),
    }
    await _ok(
        await cliente.post(
            "/api/v1/plataforma/conjuntos", headers=p.sa, json={**datos, "nit": "900123456-7"}
        ),
        201,
    )
    for nit in ("900123456", "0900123456-1"):
        repetido = await cliente.post(
            "/api/v1/plataforma/conjuntos",
            headers=p.sa,
            json={**datos, "nombre": f"Otro {nit}", "nit": nit},
        )
        assert (repetido.status_code, repetido.json()["codigo"]) == (409, "NIT_EXISTENTE"), nit
