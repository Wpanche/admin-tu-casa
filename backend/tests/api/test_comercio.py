"""Fase 17: comercio vecinal. Las tiendas cercanas aparecen solo por cercanía y pago (la pauta la
recibe la plataforma), en lugares poco invasivos; los emprendimientos son gratis, los aprueba el
ADMIN y no exponen la unidad sin autorización; los reportes pausan la publicación en el conjunto."""

import io
from dataclasses import dataclass
from datetime import timedelta
from decimal import Decimal
from typing import Any
from uuid import UUID

import httpx
import psycopg
import pytest
from PIL import Image

from app.domain.enums import Rol, TipoResidente
from tests.api.test_transparencia import _hoy
from tests.conftest import Escenario, Persona

_PLATAFORMA = "/api/v1/plataforma/comercio"


def _png() -> bytes:
    """Una foto PNG real: las fotos publicadas se re-codifican para quitarles los metadatos."""
    salida = io.BytesIO()
    Image.new("RGB", (8, 8), (200, 120, 40)).save(salida, format="PNG")
    return salida.getvalue()


_PNG = _png()


@dataclass
class Comunidad:
    id: UUID
    super_admin: Persona
    admin: Persona
    consejero: Persona
    residentes: dict[str, Persona]
    unidades: dict[str, UUID]
    otro_conjunto: UUID
    vecino_lejano: Persona

    def de(self, persona: Persona) -> dict[str, str]:
        return persona.encabezados(self.id)

    @property
    def plataforma(self) -> dict[str, str]:
        return self.super_admin.encabezados()


def _comunidad(escenario: Escenario) -> Comunidad:
    super_admin = escenario.persona(super_admin=True, mfa=True)
    politica = escenario.politica(super_admin)
    escenario.acepta(super_admin, politica)
    conjunto = escenario.conjunto(super_admin)
    otro = escenario.conjunto(super_admin)

    def persona(mfa: bool = False) -> Persona:
        return escenario.con_consentimiento(escenario.persona(mfa=mfa), politica)

    unidades = {n: escenario.unidad(conjunto, n) for n in ("101", "102", "103")}
    residentes = {n: persona() for n in unidades}
    for numero, p in residentes.items():
        escenario.membresia(p, conjunto, Rol.RESIDENT, unidades[numero], TipoResidente.PROPIETARIO)
    admin, consejero = persona(mfa=True), persona(mfa=True)
    escenario.membresia(admin, conjunto, Rol.ADMIN)
    escenario.consejero(consejero, conjunto, super_admin)
    escenario.en_operacion(conjunto)
    vecino_lejano = persona()
    escenario.membresia(
        vecino_lejano,
        otro,
        Rol.RESIDENT,
        escenario.unidad(otro, "201"),
        TipoResidente.PROPIETARIO,
    )
    return Comunidad(
        conjunto, super_admin, admin, consejero, residentes, unidades, otro, vecino_lejano
    )


async def _configurar(cliente: httpx.AsyncClient, c: Comunidad, cambios: dict[str, Any]) -> None:
    """La administración propone y el consejo aprueba (unanimidad)."""
    propuesta = await cliente.post(
        "/api/v1/configuracion/cambios",
        headers=c.de(c.admin),
        json={
            "motivo": "Comercio vecinal",
            "cambios": [{"parametro": k, "valor": v} for k, v in cambios.items()],
        },
    )
    assert propuesta.status_code == 201, propuesta.text
    voto = await cliente.post(
        f"/api/v1/configuracion/solicitudes/{propuesta.json()['id']}/votos",
        headers=c.de(c.consejero),
        json={"voto": "APROBADA"},
    )
    assert voto.status_code == 200, voto.text
    assert voto.json()["estado"] == "APROBADA"


async def _categoria(cliente: httpx.AsyncClient, c: Comunidad, nombre: str) -> str:
    respuesta = await cliente.post(
        f"{_PLATAFORMA}/categorias", headers=c.plataforma, json={"nombre": nombre}
    )
    assert respuesta.status_code == 201, respuesta.text
    return str(respuesta.json()["id"])


async def _ubicar(
    cliente: httpx.AsyncClient, c: Comunidad, conjunto: UUID, latitud: str, longitud: str
) -> None:
    respuesta = await cliente.put(
        f"{_PLATAFORMA}/conjuntos/{conjunto}/ubicacion",
        headers=c.plataforma,
        json={"latitud": latitud, "longitud": longitud},
    )
    assert respuesta.status_code == 204, respuesta.text


async def _tienda(
    cliente: httpx.AsyncClient,
    c: Comunidad,
    categoria: str,
    nombre: str,
    documento: str,
    latitud: str,
) -> str:
    respuesta = await cliente.post(
        f"{_PLATAFORMA}/tiendas",
        headers=c.plataforma,
        json={
            "razonSocial": f"{nombre} S.A.S.",
            "nombreComercial": nombre,
            "tipoDocumento": "NIT",
            "documento": documento,
            "direccion": "Calle de prueba 1 # 2-3",
            "latitud": latitud,
            "longitud": "-74.050000",
            "categoriaId": categoria,
            "descripcion": "Tienda de barrio para las pruebas",
            "horario": "Lunes a sábado",
            "contacto": {"whatsapp": "3001234567"},
        },
    )
    assert respuesta.status_code == 201, respuesta.text
    assert respuesta.json()["estado"] == "BORRADOR"
    return str(respuesta.json()["id"])


async def _plan(
    cliente: httpx.AsyncClient, c: Comunidad, radio: str, valor: int, descuento: str = "0"
) -> str:
    respuesta = await cliente.post(
        f"{_PLATAFORMA}/planes",
        headers=c.plataforma,
        json={
            "nombre": f"Radio {radio} km",
            "radioKm": radio,
            "valorMensual": valor,
            "descuentoAnualPct": descuento,
            "vigenteDesde": _hoy().isoformat(),
        },
    )
    assert respuesta.status_code == 201, respuesta.text
    return str(respuesta.json()["id"])


async def _pauta_pagada(
    cliente: httpx.AsyncClient, c: Comunidad, tienda: str, plan: str
) -> dict[str, Any]:
    verificada = await cliente.post(
        f"{_PLATAFORMA}/tiendas/{tienda}/verificacion", headers=c.plataforma
    )
    assert verificada.status_code == 200, verificada.text
    pauta = await cliente.post(
        f"{_PLATAFORMA}/tiendas/{tienda}/pautas",
        headers=c.plataforma,
        json={"planId": plan, "periodicidad": "MENSUAL", "desde": _hoy().isoformat()},
    )
    assert pauta.status_code == 201, pauta.text
    assert pauta.json()["estado"] == "PENDIENTE_PAGO"
    pagada = await cliente.post(
        f"{_PLATAFORMA}/pautas/{pauta.json()['id']}/pago",
        headers=c.plataforma,
        json={"referencia": "Transferencia 001"},
    )
    assert pagada.status_code == 200, pagada.text
    assert pagada.json()["vigente"] is True
    resultado: dict[str, Any] = pagada.json()
    return resultado


async def _cerca(cliente: httpx.AsyncClient, c: Comunidad, persona: Persona) -> list[str]:
    respuesta = await cliente.get("/api/v1/comercio/tiendas", headers=c.de(persona))
    assert respuesta.status_code == 200, respuesta.text
    return [t["nombreComercial"] for t in respuesta.json()]


async def test_tiendas_por_cercania_y_pago(  # noqa: PLR0915
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    c = _comunidad(escenario)
    residente = c.residentes["101"]
    categoria = await _categoria(cliente, c, "Panaderías")
    plan = await _plan(cliente, c, "2", 80_000)
    cercana = await _tienda(
        cliente, c, categoria, "Panadería La Esquina", "900111222-1", "4.709000"
    )
    lejana = await _tienda(cliente, c, categoria, "Panadería Lejana", "900333444-2", "4.790000")
    # Sin verificar no puede pautar.
    sin_verificar = await cliente.post(
        f"{_PLATAFORMA}/tiendas/{cercana}/pautas",
        headers=c.plataforma,
        json={"planId": plan, "periodicidad": "MENSUAL", "desde": _hoy().isoformat()},
    )
    assert sin_verificar.status_code == 409
    assert sin_verificar.json()["codigo"] == "TIENDA_NO_VERIFICADA"

    # Sin la ubicación del conjunto no hay tiendas cercanas.
    disponibilidad = await cliente.get("/api/v1/comercio/disponibilidad", headers=c.de(residente))
    assert disponibilidad.json() == {
        "emprendimientos": False,
        "tiendas": False,
        "ocultaTarjeta": False,
    }
    await _ubicar(cliente, c, c.id, "4.700000", "-74.050000")
    await _ubicar(cliente, c, c.otro_conjunto, "4.600000", "-74.050000")
    assert (await cliente.get("/api/v1/comercio/disponibilidad", headers=c.de(residente))).json()[
        "tiendas"
    ]

    # Verificada pero con la pauta sin pagar: no aparece.
    assert (
        await cliente.post(f"{_PLATAFORMA}/tiendas/{cercana}/verificacion", headers=c.plataforma)
    ).status_code == 200
    pendiente = await cliente.post(
        f"{_PLATAFORMA}/tiendas/{cercana}/pautas",
        headers=c.plataforma,
        json={"planId": plan, "periodicidad": "MENSUAL", "desde": _hoy().isoformat()},
    )
    assert pendiente.status_code == 201, pendiente.text
    assert await _cerca(cliente, c, residente) == []
    pagada = await cliente.post(
        f"{_PLATAFORMA}/pautas/{pendiente.json()['id']}/pago",
        headers=c.plataforma,
        json={"referencia": "Transferencia 001"},
    )
    assert pagada.status_code == 200, pagada.text
    # La lejana paga lo mismo, pero el conjunto queda fuera de su radio de 2 km.
    await _pauta_pagada(cliente, c, lejana, plan)
    tiendas = (await cliente.get("/api/v1/comercio/tiendas", headers=c.de(residente))).json()
    assert [t["nombreComercial"] for t in tiendas] == ["Panadería La Esquina"]
    assert Decimal("0.9") < Decimal(tiendas[0]["distanciaKm"]) < Decimal("1.1")
    assert tiendas[0]["documento"] == "900111222-1"
    # El otro conjunto está a más de 2 km de las dos.
    assert (
        await cliente.get(
            "/api/v1/comercio/tiendas", headers=c.vecino_lejano.encabezados(c.otro_conjunto)
        )
    ).json() == []

    # Solo los residentes ven la publicidad; la administración ve las tiendas para bloquearlas.
    assert (await cliente.get("/api/v1/comercio/tiendas", headers=c.de(c.admin))).status_code == 403
    assert (await cliente.get("/api/v1/comercio/tarjeta", headers=c.de(c.admin))).json() == []
    del_conjunto = await cliente.get("/api/v1/comercio/tiendas-del-conjunto", headers=c.de(c.admin))
    assert [(t["nombreComercial"], t["bloqueada"]) for t in del_conjunto.json()] == [
        ("Panadería La Esquina", False)
    ]

    # Tarjeta del inicio, clic de contacto y conteos agregados para la tienda.
    tarjeta = await cliente.get("/api/v1/comercio/tarjeta", headers=c.de(residente))
    assert [t["id"] for t in tarjeta.json()] == [cercana]
    contacto = await cliente.post(
        f"/api/v1/comercio/tiendas/{cercana}/contacto", headers=c.de(residente)
    )
    assert contacto.status_code == 204
    no_visible = await cliente.post(
        f"/api/v1/comercio/tiendas/{lejana}/contacto", headers=c.de(residente)
    )
    assert no_visible.status_code == 404
    [estadistica] = (
        await cliente.get(f"{_PLATAFORMA}/tiendas/{cercana}/estadisticas", headers=c.plataforma)
    ).json()
    assert estadistica["conjuntoId"] == str(c.id)
    assert estadistica["impresiones"] >= 2
    assert estadistica["clicsContacto"] == 1
    # El residente oculta la tarjeta: queda oculta para él, la lista sigue disponible.
    oculta = await cliente.put(
        "/api/v1/comercio/preferencias",
        headers=c.de(residente),
        json={"ocultaTarjetaInicio": True},
    )
    assert oculta.status_code == 200, oculta.text
    assert (await cliente.get("/api/v1/comercio/tarjeta", headers=c.de(residente))).json() == []
    assert await _cerca(cliente, c, residente) == ["Panadería La Esquina"]
    assert (await cliente.get("/api/v1/comercio/tarjeta", headers=c.de(c.residentes["102"]))).json()

    # El conjunto la bloquea con aprobación del consejo.
    await _configurar(cliente, c, {"comercio.tiendas_bloqueadas": [cercana]})
    assert await _cerca(cliente, c, residente) == []
    del_conjunto = await cliente.get(
        "/api/v1/comercio/tiendas-del-conjunto", headers=c.de(c.consejero)
    )
    assert [t["bloqueada"] for t in del_conjunto.json()] == [True]
    await _configurar(cliente, c, {"comercio.tiendas_bloqueadas": []})
    assert await _cerca(cliente, c, residente) == ["Panadería La Esquina"]

    # El conjunto apaga toda la publicidad de tiendas: ni menú, ni lista, ni tarjeta, ni clics.
    async def _conteos() -> tuple[int, int]:
        [fila] = (
            await cliente.get(f"{_PLATAFORMA}/tiendas/{cercana}/estadisticas", headers=c.plataforma)
        ).json()
        return fila["impresiones"], fila["clicsContacto"]

    antes = await _conteos()
    await _configurar(cliente, c, {"comercio.tiendas_habilitadas": False})
    disponibilidad = await cliente.get("/api/v1/comercio/disponibilidad", headers=c.de(residente))
    assert disponibilidad.json()["tiendas"] is False
    assert await _cerca(cliente, c, residente) == []
    otro = c.residentes["102"]
    assert (await cliente.get("/api/v1/comercio/tarjeta", headers=c.de(otro))).json() == []
    apagada = await cliente.post(
        f"/api/v1/comercio/tiendas/{cercana}/contacto", headers=c.de(residente)
    )
    assert apagada.status_code == 404
    assert await _conteos() == antes
    await _configurar(cliente, c, {"comercio.tiendas_habilitadas": True})
    assert await _cerca(cliente, c, residente) == ["Panadería La Esquina"]

    # Pauta vencida o tienda suspendida: deja de aparecer.
    escenario.consultar(
        "UPDATE pautas_tienda SET desde = %s, hasta = %s WHERE id = %s RETURNING id",
        (_hoy() - timedelta(days=40), _hoy() - timedelta(days=10), pendiente.json()["id"]),
    )
    assert await _cerca(cliente, c, residente) == []
    escenario.consultar(
        "UPDATE pautas_tienda SET desde = %s, hasta = %s WHERE id = %s RETURNING id",
        (_hoy(), _hoy() + timedelta(days=30), pendiente.json()["id"]),
    )
    suspendida = await cliente.post(
        f"{_PLATAFORMA}/tiendas/{cercana}/suspension",
        headers=c.plataforma,
        json={"motivo": "Quejas de los residentes"},
    )
    assert suspendida.status_code == 200, suspendida.text
    assert await _cerca(cliente, c, residente) == []

    # El dinero de la pauta es de la plataforma: no hay pagos ni movimientos en el conjunto.
    pagos = escenario.consultar(
        "SELECT (SELECT count(*) FROM pagos_cuota WHERE conjunto_id = %s) "
        "+ (SELECT count(*) FROM cobros_parqueadero WHERE conjunto_id = %s)",
        (c.id, c.id),
    )
    assert pagos == 0


async def test_reportes_pausan_una_tienda_en_el_conjunto(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    c = _comunidad(escenario)
    categoria = await _categoria(cliente, c, "Droguerías")
    plan = await _plan(cliente, c, "3", 50_000)
    tienda = await _tienda(cliente, c, categoria, "Droguería Central", "800555666-3", "4.705000")
    await _ubicar(cliente, c, c.id, "4.700000", "-74.050000")
    await _pauta_pagada(cliente, c, tienda, plan)
    await _configurar(cliente, c, {"comercio.reportes_para_pausar": 2})
    reporte = {"tipoPublicacion": "TIENDA", "publicacionId": tienda, "motivo": "No atiende"}
    for numero in ("101", "102"):
        assert await _cerca(cliente, c, c.residentes[numero]) == ["Droguería Central"]
        respuesta = await cliente.post(
            "/api/v1/comercio/reportes", headers=c.de(c.residentes[numero]), json=reporte
        )
        assert respuesta.status_code == 204, respuesta.text
    # Con dos reportes de usuarios distintos deja de verse en el conjunto.
    assert await _cerca(cliente, c, c.residentes["103"]) == []
    abiertos = (await cliente.get(f"{_PLATAFORMA}/reportes", headers=c.plataforma)).json()
    assert len(abiertos) == 2
    # Los reportes no dicen quién reportó.
    assert all("usuarioId" not in r for r in abiertos)
    for r in abiertos:
        atendido = await cliente.post(
            f"{_PLATAFORMA}/reportes/{r['id']}/atencion",
            headers=c.plataforma,
            json={"estado": "DESCARTADO", "respuesta": "Se habló con la tienda"},
        )
        assert atendido.status_code == 200, atendido.text
    assert await _cerca(cliente, c, c.residentes["103"]) == ["Droguería Central"]


async def test_planes_y_pautas(cliente: httpx.AsyncClient, escenario: Escenario) -> None:
    c = _comunidad(escenario)
    categoria = await _categoria(cliente, c, "Ferreterías")
    plan = await _plan(cliente, c, "5", 100_000, descuento="10")
    tienda = await _tienda(cliente, c, categoria, "Ferretería El Tornillo", "700777888", "4.7")
    assert (
        await cliente.post(f"{_PLATAFORMA}/tiendas/{tienda}/verificacion", headers=c.plataforma)
    ).status_code == 200
    anual = await cliente.post(
        f"{_PLATAFORMA}/tiendas/{tienda}/pautas",
        headers=c.plataforma,
        json={"planId": plan, "periodicidad": "ANUAL", "desde": _hoy().isoformat()},
    )
    assert anual.status_code == 201, anual.text
    # 12 meses con el 10 % de descuento anual.
    assert anual.json()["valor"] == 1_080_000
    # Una segunda pauta que se cruza con la anterior se rechaza.
    cruce = await cliente.post(
        f"{_PLATAFORMA}/tiendas/{tienda}/pautas",
        headers=c.plataforma,
        json={"planId": plan, "periodicidad": "MENSUAL", "desde": _hoy().isoformat()},
    )
    assert cruce.status_code == 409
    # Las condiciones de un plan no cambian ni se borra.
    with pytest.raises(psycopg.errors.RaiseException):
        escenario.consultar(
            "UPDATE planes_publicidad SET valor_mensual = 1 WHERE id = %s RETURNING id", (plan,)
        )
    retirado = await cliente.post(f"{_PLATAFORMA}/planes/{plan}/retiro", headers=c.plataforma)
    assert retirado.status_code == 200, retirado.text
    assert retirado.json()["vigenteHasta"] == _hoy().isoformat()
    # El ADMIN de un conjunto no entra a la consola de plataforma.
    assert (await cliente.get(f"{_PLATAFORMA}/tiendas", headers=c.de(c.admin))).status_code == 403


async def _emprendimiento(
    cliente: httpx.AsyncClient,
    c: Comunidad,
    persona: Persona,
    categoria: str,
    **campos: str,
) -> httpx.Response:
    datos = {
        "origen": "CONJUNTO",
        "nombre": "Postres de la 101",
        "responsableNombre": "Persona de prueba",
        "categoriaId": categoria,
        "descripcion": "Postres caseros por encargo",
        "whatsapp": "3009876543",
        "aceptaDatos": "true",
        "declaraCumplimiento": "true",
        **campos,
    }
    return await cliente.post(
        "/api/v1/comercio/emprendimientos",
        headers=c.de(persona),
        data=datos,
        files=[("fotos", ("postre.png", _PNG, "image/png"))],
    )


async def test_emprendimientos(  # noqa: PLR0915
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    c = _comunidad(escenario)
    autor, vecino, otro = (c.residentes[n] for n in ("101", "102", "103"))
    categoria = await _categoria(cliente, c, "Comida casera")

    # Apagada, la sección no existe para el conjunto.
    for persona in (autor, c.admin):
        listado = await cliente.get("/api/v1/comercio/emprendimientos", headers=c.de(persona))
        assert listado.status_code == 404
        assert listado.json()["codigo"] == "COMERCIO_NO_DISPONIBLE"
    apagada = await _emprendimiento(cliente, c, autor, categoria, unidadId=str(c.unidades["101"]))
    assert apagada.status_code == 404

    await _configurar(
        cliente,
        c,
        {"comercio.emprendimientos_habilitados": True, "comercio.reportes_para_pausar": 2},
    )
    disponibilidad = await cliente.get("/api/v1/comercio/disponibilidad", headers=c.de(autor))
    assert disponibilidad.json()["emprendimientos"] is True

    # Sin aceptar los datos, con una unidad ajena o del vecindario con unidad: se rechaza.
    sin_aceptar = await _emprendimiento(
        cliente, c, autor, categoria, unidadId=str(c.unidades["101"]), aceptaDatos="false"
    )
    assert sin_aceptar.status_code == 422
    ajena = await _emprendimiento(cliente, c, autor, categoria, unidadId=str(c.unidades["102"]))
    assert ajena.json()["codigo"] == "UNIDAD_INVALIDA"
    vecindario_con_unidad = await _emprendimiento(
        cliente, c, autor, categoria, origen="VECINDARIO", unidadId=str(c.unidades["101"])
    )
    assert vecindario_con_unidad.json()["codigo"] == "UNIDAD_INVALIDA"
    # La administración no publica emprendimientos.
    assert (await _emprendimiento(cliente, c, c.admin, categoria)).status_code == 403

    creado = await _emprendimiento(cliente, c, autor, categoria, unidadId=str(c.unidades["101"]))
    assert creado.status_code == 201, creado.text
    emprendimiento = creado.json()
    assert emprendimiento["estado"] == "PENDIENTE"
    assert emprendimiento["unidadEtiqueta"] == "T1 101"
    ruta = f"/api/v1/comercio/emprendimientos/{emprendimiento['id']}"
    # Pendiente: el vecino no lo ve.
    assert (
        await cliente.get("/api/v1/comercio/emprendimientos", headers=c.de(vecino))
    ).json() == []
    assert (await cliente.get(ruta, headers=c.de(vecino))).status_code == 404
    pendientes = await cliente.get(
        "/api/v1/comercio/emprendimientos?estado=PENDIENTE", headers=c.de(c.admin)
    )
    assert [e["id"] for e in pendientes.json()] == [emprendimiento["id"]]

    aprobado = await cliente.post(f"{ruta}/aprobacion", headers=c.de(c.admin))
    assert aprobado.status_code == 200, aprobado.text
    [visto] = (await cliente.get("/api/v1/comercio/emprendimientos", headers=c.de(vecino))).json()
    # La unidad no se muestra sin autorización y el vecino no ve quién lo publicó.
    assert visto["unidadEtiqueta"] is None
    assert visto["publicadoPorNombre"] is None
    assert visto["propio"] is False
    foto = await cliente.get(f"{ruta}/fotos/{visto['fotoIds'][0]}", headers=c.de(vecino))
    assert foto.status_code == 200, foto.text
    assert foto.json()["url"]

    # Dos reportes de usuarios distintos lo pausan; uno repetido se rechaza.
    reporte = {
        "tipoPublicacion": "EMPRENDIMIENTO",
        "publicacionId": emprendimiento["id"],
        "motivo": "Contenido engañoso",
    }
    primero = await cliente.post("/api/v1/comercio/reportes", headers=c.de(vecino), json=reporte)
    assert primero.status_code == 204, primero.text
    repetido = await cliente.post("/api/v1/comercio/reportes", headers=c.de(vecino), json=reporte)
    assert repetido.status_code == 409
    segundo = await cliente.post("/api/v1/comercio/reportes", headers=c.de(otro), json=reporte)
    assert segundo.status_code == 204, segundo.text
    assert (
        await cliente.get("/api/v1/comercio/emprendimientos", headers=c.de(vecino))
    ).json() == []
    [mio] = (await cliente.get("/api/v1/comercio/emprendimientos/mios", headers=c.de(autor))).json()
    assert mio["estado"] == "PAUSADO"
    abiertos = await cliente.get("/api/v1/comercio/reportes", headers=c.de(c.admin))
    assert len(abiertos.json()) == 2

    # La administración lo revisa y lo publica de nuevo: los reportes quedan atendidos.
    assert (await cliente.post(f"{ruta}/aprobacion", headers=c.de(c.admin))).status_code == 200
    assert (await cliente.get("/api/v1/comercio/reportes", headers=c.de(c.admin))).json() == []
    assert (
        len((await cliente.get("/api/v1/comercio/emprendimientos", headers=c.de(vecino))).json())
        == 1
    )

    # El autor lo retira.
    retirado = await cliente.post(f"{ruta}/retiro", headers=c.de(autor))
    assert retirado.status_code == 200, retirado.text
    assert (
        await cliente.get("/api/v1/comercio/emprendimientos", headers=c.de(vecino))
    ).json() == []
    # Otro conjunto nunca ve los emprendimientos de este.
    ajeno = await cliente.get(ruta, headers=c.vecino_lejano.encabezados(c.otro_conjunto))
    assert ajeno.status_code == 404
