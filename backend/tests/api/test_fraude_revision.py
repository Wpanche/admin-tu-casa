"""Revisión del módulo antifraude contra la base: gasto guardado llamada por llamada aunque el
worker se caiga, intentos acotados, cierre tardío de otro worker, apagado que cancela lo
pendiente y detiene lo que corre, señales ocultas para el consejero involucrado y calendario
que siempre encola, reintenta lo fallido y lo detenido por el tope."""

import json
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import replace
from decimal import Decimal
from typing import Any

import httpx
import pytest

from app.api.deps import Dependencias
from app.application import fraude
from app.domain.enums import EstadoRevisionIA
from app.domain.fraude import ResultadoRevision
from app.domain.puertos_fraude import DocumentoIA, RespuestaIA
from app.infrastructure.repositories.postgres import UnidadDeTrabajoPostgres
from app.main import procesar_revision_ia
from tests.api.test_fraude import (
    PRECIO_ENTRADA,
    PRECIO_SALIDA,
    _egresos_del_periodo,
    _habilitar,
    _respuesta,
    _revisiones,
    _senal_ia,
    _solicitar,
)
from tests.api.test_transparencia import Conjunto, _conjunto
from tests.conftest import Escenario
from tests.dobles import AnalizadorIAEnMemoria


class _AnalizadorConPausa(AnalizadorIAEnMemoria):
    """Antes de cada llamada corre lo que la prueba le programe (por ejemplo, que el worker se
    caiga o que el SUPER_ADMIN apague el módulo)."""

    def __init__(self) -> None:
        super().__init__(PRECIO_ENTRADA, PRECIO_SALIDA)
        self.antes: list[Callable[[], Awaitable[None]] | None] = []

    async def analizar(
        self,
        instrucciones: str,
        contexto: str,
        documentos: Sequence[DocumentoIA],
        esquema: Any,
    ) -> RespuestaIA:
        paso = self.antes.pop(0) if self.antes else None
        if paso is not None:
            await paso()
        return await super().analizar(instrucciones, contexto, documentos, esquema)


async def _caida() -> None:
    raise RuntimeError("El contenedor del worker se detuvo")


def _fila_revision(escenario: Escenario, c: Conjunto, campo: str) -> Any:
    return escenario.consultar(
        f"SELECT {campo} FROM revisiones_ia WHERE conjunto_id = %s ORDER BY encolada_en DESC "  # noqa: S608
        "LIMIT 1",
        (c.id,),
    )


def _correos_revision(escenario: Escenario, c: Conjunto) -> int:
    return int(
        escenario.consultar(
            "SELECT count(*) FROM envios_correo WHERE tipo = 'REVISION_IA' AND destinatario = %s",
            (c.super_admin.email,),
        )
    )


async def _apagar(cliente: httpx.AsyncClient, c: Conjunto) -> None:
    apagada = await cliente.post(
        f"/api/v1/plataforma/ia/habilitaciones/{c.id}/deshabilitacion",
        headers=c.super_admin.encabezados(),
        json={"motivo": "Fin del piloto"},
    )
    assert apagada.status_code == 200, apagada.text


async def test_gasto_guardado_por_llamada_y_reintento_sin_releer(
    cliente: httpx.AsyncClient, escenario: Escenario, dependencias: Dependencias
) -> None:
    c = await _conjunto(cliente, escenario)
    analizador = _AnalizadorConPausa()
    dependencias.analizador_ia = analizador
    assert (await _habilitar(cliente, c, limite="100")).status_code == 200
    await _egresos_del_periodo(cliente, c)
    assert (await _solicitar(cliente, c)).status_code == 201

    # La primera llamada responde; antes de la segunda, el worker se cae.
    analizador.programadas = [_respuesta([_senal_ia("E1")], 4_000, 500)]
    analizador.antes = [None, _caida]
    with pytest.raises(RuntimeError):
        await procesar_revision_ia(dependencias)
    assert _fila_revision(escenario, c, "estado") == "EN_PROCESO"
    # Lo gastado quedó guardado y el tope del mes lo ve.
    assert _fila_revision(escenario, c, "tokens_entrada") == 4_000
    assert _fila_revision(escenario, c, "documentos_leidos") == 1
    habilitaciones = await cliente.get(
        "/api/v1/plataforma/ia/habilitaciones", headers=c.super_admin.encabezados()
    )
    [estado] = [h for h in habilitaciones.json() if h["conjuntoId"] == str(c.id)]
    assert Decimal(estado["costoMesUsd"]) == Decimal("0.0195")

    # Con el latido reciente, nadie la retoma.
    assert await procesar_revision_ia(dependencias) == 0
    # Abandonada: se retoma y no se vuelve a pagar por el soporte ya leído.
    escenario.consultar(
        "UPDATE revisiones_ia SET latido_en = now() - interval '2 hours' WHERE conjunto_id = %s "
        "RETURNING id",
        (c.id,),
    )
    llamadas = len(analizador.llamadas)
    analizador.programadas = [_respuesta([], 3_000, 200)]
    assert await procesar_revision_ia(dependencias) == 1
    assert len(analizador.llamadas) == llamadas + 1
    revision = (await _revisiones(cliente, c))[0]
    assert revision["estado"] == "COMPLETADA"
    assert revision["intentos"] == 2
    assert revision["tokensEntrada"] == 7_000
    assert revision["documentosLeidos"] == 2
    # La señal de la IA del primer intento (ya pagada) se guardó.
    senales = (await cliente.get("/api/v1/senales", headers=c.de(c.auditor))).json()
    assert len([s for s in senales if s["origen"] == "IA"]) == 1

    # Un worker atrasado (del primer intento) que intenta cerrarla no hace nada.
    async with dependencias.pool.connection() as conexion, conexion.transaction():
        uow = UnidadDeTrabajoPostgres(conexion)
        actual = await uow.fraude.revision(revision["id"])
        assert actual is not None
        atrasado = fraude.TrabajoRevision(
            replace(actual, intentos=1), await uow.fraude.habilitacion(c.id), None, Decimal(0)
        )
        cerrada = await fraude.cerrar(
            uow,
            dependencias.notificaciones,
            _sin_correos,
            "https://app",
            atrasado,
            EstadoRevisionIA.FALLIDA,
            ResultadoRevision((), 0, 0, 0, 0, Decimal(0), "", None, None, False, "Tarde"),
            dependencias.hoy(),
            dependencias.reloj.ahora(),
        )
        assert cerrada is None
    assert (await _revisiones(cliente, c))[0]["estado"] == "COMPLETADA"


async def _sin_correos() -> Sequence[str]:
    return []


async def test_revision_abandonada_sin_intentos_queda_fallida(
    cliente: httpx.AsyncClient, escenario: Escenario, dependencias: Dependencias
) -> None:
    c = await _conjunto(cliente, escenario)
    analizador = _AnalizadorConPausa()
    dependencias.analizador_ia = analizador
    assert (await _habilitar(cliente, c, limite="100")).status_code == 200
    await _egresos_del_periodo(cliente, c)
    assert (await _solicitar(cliente, c)).status_code == 201
    analizador.antes = [_caida]
    with pytest.raises(RuntimeError):
        await procesar_revision_ia(dependencias)
    escenario.consultar(
        "UPDATE revisiones_ia SET latido_en = now() - interval '2 hours', intentos = %s "
        "WHERE conjunto_id = %s RETURNING id",
        (dependencias.ia_max_intentos, c.id),
    )
    assert await procesar_revision_ia(dependencias) == 0
    revision = (await _revisiones(cliente, c))[0]
    assert revision["estado"] == "FALLIDA"
    assert "intentos" in revision["error"]
    assert _correos_revision(escenario, c) == 1
    assert len(analizador.llamadas) == 0


async def test_apagar_cancela_lo_pendiente_y_detiene_lo_que_corre(
    cliente: httpx.AsyncClient, escenario: Escenario, dependencias: Dependencias
) -> None:
    c = await _conjunto(cliente, escenario)
    analizador = _AnalizadorConPausa()
    dependencias.analizador_ia = analizador
    assert (await _habilitar(cliente, c, limite="100")).status_code == 200
    await _egresos_del_periodo(cliente, c)

    # En cola: queda CANCELADA, sin aviso de falla y el worker no la toma.
    assert (await _solicitar(cliente, c)).status_code == 201
    await _apagar(cliente, c)
    assert (await _revisiones(cliente, c))[0]["estado"] == "CANCELADA"
    assert await procesar_revision_ia(dependencias) == 0

    # En proceso: el SUPER_ADMIN la apaga durante la primera llamada; la segunda no se hace,
    # no se guardan señales y lo gastado sí cuenta.
    assert (await _habilitar(cliente, c, limite="100")).status_code == 200
    assert (await _solicitar(cliente, c)).status_code == 201

    async def apagar() -> None:
        await _apagar(cliente, c)

    analizador.antes = [apagar]
    analizador.programadas = [_respuesta([_senal_ia("E1")], 4_000, 500), _respuesta([], 1, 1)]
    assert await procesar_revision_ia(dependencias) == 1
    assert len(analizador.llamadas) == 1
    revision = (await _revisiones(cliente, c))[0]
    assert revision["estado"] == "CANCELADA"
    assert revision["senales"] == 0
    assert revision["tokensEntrada"] == 4_000
    assert _correos_revision(escenario, c) == 0


async def test_el_consejero_involucrado_no_ve_ni_resuelve_la_senal(
    cliente: httpx.AsyncClient, escenario: Escenario, dependencias: Dependencias
) -> None:
    c = await _conjunto(cliente, escenario)
    dependencias.analizador_ia = AnalizadorIAEnMemoria(PRECIO_ENTRADA, PRECIO_SALIDA)
    assert (await _habilitar(cliente, c)).status_code == 200
    dependencias.analizador_ia = None
    nit = escenario.consultar("SELECT nit FROM proveedores WHERE id = %s", (c.proveedor,))
    involucrado, otro = c.consejeros
    escenario.consultar(
        "UPDATE usuarios SET documento_identidad = %s WHERE id = %s RETURNING id",
        (str(nit).split("-")[0], involucrado.id),
    )
    await _egresos_del_periodo(cliente, c)
    assert (await _solicitar(cliente, c)).status_code == 201
    assert await procesar_revision_ia(dependencias) == 1

    def vinculadas(senales: list[dict[str, Any]]) -> list[dict[str, Any]]:
        return [s for s in senales if s["tipo"] == "PROVEEDOR_VINCULADO"]

    [senal] = vinculadas((await cliente.get("/api/v1/senales", headers=c.de(otro))).json())
    assert vinculadas((await cliente.get("/api/v1/senales", headers=c.de(c.auditor))).json())
    assert not vinculadas((await cliente.get("/api/v1/senales", headers=c.de(involucrado))).json())
    ruta = f"/api/v1/senales/{senal['id']}"
    assert (await cliente.get(ruta, headers=c.de(involucrado))).status_code == 404
    for accion, cuerpo in (
        ("revision", None),
        ("descarte", {"motivo": "Es un proveedor de confianza"}),
    ):
        respuesta = await cliente.post(f"{ruta}/{accion}", headers=c.de(involucrado), json=cuerpo)
        assert respuesta.status_code == 404, respuesta.text
    assert (await cliente.get(ruta, headers=c.de(otro))).json()["estado"] == "NUEVA"
    # El dato no sale en la API.
    assert "involucrados" not in json.dumps(senal)


async def _programar(
    dependencias: Dependencias, correos: fraude.CorreosSuperAdmin = _sin_correos
) -> int:
    async with dependencias.pool.connection() as conexion, conexion.transaction():
        return await fraude.programar(
            UnidadDeTrabajoPostgres(conexion),
            correos,
            "https://app",
            dependencias.hoy(),
            dependencias.reloj.ahora(),
            dependencias.zona_horaria,
            dependencias.ia_max_intentos,
        )


def _automaticas(escenario: Escenario, c: Conjunto, condicion: str = "true") -> int:
    return int(
        escenario.consultar(
            f"SELECT count(*) FROM revisiones_ia WHERE conjunto_id = %s AND NOT manual "  # noqa: S608
            f"AND {condicion}",
            (c.id,),
        )
    )


def _marcar(escenario: Escenario, c: Conjunto, sql: str) -> None:
    escenario.consultar(
        f"UPDATE revisiones_ia SET {sql} WHERE id = (SELECT id FROM revisiones_ia "  # noqa: S608
        "WHERE conjunto_id = %s AND NOT manual ORDER BY encolada_en DESC LIMIT 1) RETURNING id",
        (c.id,),
    )


async def test_calendario_siempre_encola_y_reintenta_acotado(
    cliente: httpx.AsyncClient, escenario: Escenario, dependencias: Dependencias
) -> None:
    dependencias.analizador_ia = AnalizadorIAEnMemoria(PRECIO_ENTRADA, PRECIO_SALIDA)
    caro, normal = await _conjunto(cliente, escenario), await _conjunto(cliente, escenario)
    # Cada conjunto publica su política; el SUPER_ADMIN del segundo aceptó la vigente.
    caro = replace(caro, super_admin=normal.super_admin)
    for c in (caro, normal):
        habilitada = await _habilitar(cliente, c, limite="5")
        assert habilitada.status_code == 200, habilitada.text
        escenario.consultar(
            "UPDATE habilitaciones_ia SET habilitada_en = now() - interval '30 days' "
            "WHERE conjunto_id = %s RETURNING conjunto_id",
            (c.id,),
        )
    # El conjunto caro ya gastó más que su tope este mes.
    escenario.consultar(
        "INSERT INTO revisiones_ia (conjunto_id, periodo_desde, periodo_hasta, estado, manual, "
        "solicitada_por_id, encolada_en, iniciada_en, terminada_en, costo_estimado_usd) "
        "VALUES (%s, current_date - 40, current_date - 35, 'COMPLETADA', true, %s, now(), now(), "
        "now(), 50) RETURNING id",
        (caro.id, caro.super_admin.id),
    )

    # Si avisar al SUPER_ADMIN falla en un conjunto, los demás se programan igual.
    async def correos_caidos() -> Sequence[str]:
        raise RuntimeError("Cognito no responde")

    assert await _programar(dependencias, correos_caidos) == 1
    assert _automaticas(escenario, normal) == 1
    assert _automaticas(escenario, caro) == 0

    # Con el tope alcanzado igual se encola (reglas y estadística no cuestan); la pausa se
    # registra y se avisa una sola vez.
    async def correos() -> Sequence[str]:
        return [caro.super_admin.email]

    assert await _programar(dependencias, correos) == 1
    assert _automaticas(escenario, caro, "estado = 'EN_COLA'") == 1
    assert await _programar(dependencias, correos) == 0
    assert _correos_revision(escenario, caro) == 1

    # Un periodo FALLIDA se reintenta con espera creciente y hasta el máximo de intentos.
    _marcar(escenario, normal, "estado = 'FALLIDA', error = 'x', terminada_en = now()")
    assert await _programar(dependencias) == 0  # aún no pasa un día
    _marcar(escenario, normal, "terminada_en = now() - interval '25 hours'")
    assert await _programar(dependencias) == 1
    for _ in range(dependencias.ia_max_intentos - 2):
        _marcar(
            escenario,
            normal,
            "estado = 'FALLIDA', error = 'x', terminada_en = now() - interval '30 days'",
        )
        assert await _programar(dependencias) == 1
    _marcar(
        escenario,
        normal,
        "estado = 'FALLIDA', error = 'x', terminada_en = now() - interval '30 days'",
    )
    assert await _programar(dependencias) == 0
    assert _automaticas(escenario, normal, "estado = 'FALLIDA'") == dependencias.ia_max_intentos

    # Detenida por el tope: se vuelve a correr solo cuando hay presupuesto.
    _marcar(escenario, caro, "estado = 'COMPLETADA', limite_alcanzado = true, terminada_en = now()")
    assert await _programar(dependencias, correos) == 0
    assert (await _habilitar(cliente, caro, limite="100")).status_code == 200
    assert await _programar(dependencias, correos) == 1
    assert _automaticas(escenario, caro, "estado = 'EN_COLA'") == 1
    # La nueva no corre de inmediato otra vez.
    assert await _programar(dependencias, correos) == 0
