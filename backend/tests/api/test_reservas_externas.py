"""Reservas de zonas comunes y celdas de visitantes para externos (README, 6.31)."""

from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from typing import Any
from urllib.parse import parse_qs, urlparse
from uuid import UUID
from zoneinfo import ZoneInfo

import httpx
import pytest

from app.api.deps import Dependencias
from app.application import reservas_externas
from app.application.visitas import anonimizar_visitantes
from app.domain.enums import Rol, TipoHechoContable, TipoResidente
from app.domain.puertos import EstadoTransaccion
from app.infrastructure.repositories.postgres import UnidadDeTrabajoPostgres
from tests.api.test_comunidad import _reserva, _zona
from tests.api.test_configuracion_parqueaderos import _celda
from tests.api.test_vitrina import _ficha
from tests.conftest import Escenario, Persona
from tests.dobles import PasarelaWompiEnMemoria, evento_wompi

ZONA = ZoneInfo("America/Bogota")
SECRETOS = {
    "llavePrivada": "prv_test_externos123456789",
    "secretoEventos": "test_events_externos",
    "secretoIntegridad": "test_integrity_externos",
}
VALOR_SALON = 200_000
VALOR_DIA_CELDA = 20_000
PUBLICO = "/api/v1/publico/conjuntos/los-pinos/reservas-externas"


class _Reloj:
    def __init__(self, instante: datetime) -> None:
        self.instante = instante

    def ahora(self) -> datetime:
        return self.instante

    def avanzar(self, **delta: float) -> None:
        self.instante += timedelta(**delta)


def _a_las(dia: date, hora: int) -> datetime:
    return datetime.combine(dia, time(hora, 0), tzinfo=ZONA)


@pytest.fixture
def reloj(dependencias: Dependencias, monkeypatch: pytest.MonkeyPatch) -> _Reloj:
    # Las 9:00 de mañana en el conjunto: posterior a todo lo que el escenario crea con la hora
    # real y sin depender de la hora en que corren las pruebas.
    fijo = _Reloj(_a_las(datetime.now(ZONA).date() + timedelta(days=1), 9).astimezone(UTC))
    monkeypatch.setattr(dependencias, "reloj", fijo)
    return fijo


@dataclass
class Conjunto:
    id: UUID
    admin: Persona
    guarda: Persona
    residente: Persona
    unidad: UUID
    salon: str
    bbq: str
    celdas: dict[str, str]

    def de(self, persona: Persona) -> dict[str, str]:
        return persona.encabezados(self.id)


async def _conjunto(cliente: httpx.AsyncClient, escenario: Escenario) -> Conjunto:
    sa = escenario.persona(super_admin=True, mfa=True)
    politica = escenario.politica(sa)
    escenario.acepta(sa, politica)
    conjunto = escenario.conjunto(sa)

    def persona(mfa: bool = False) -> Persona:
        return escenario.con_consentimiento(escenario.persona(mfa=mfa), politica)

    admin, guarda, residente = persona(True), persona(), persona()
    unidad = escenario.unidad(conjunto, "101", Decimal("100.0000"))
    escenario.membresia(admin, conjunto, Rol.ADMIN)
    escenario.membresia(guarda, conjunto, Rol.GUARD)
    escenario.membresia(residente, conjunto, Rol.RESIDENT, unidad, TipoResidente.PROPIETARIO)
    cambios: dict[str, object] = {
        "recaudo.wompi_activo": True,
        "recaudo.wompi_llave_publica": "pub_test_externos",
        "recaudo.wompi_secretos": SECRETOS,
        "recaudo.breb_activo": True,
        "recaudo.breb_tipo_llave": "CELULAR",
        "recaudo.breb_llave": "3001234567",
        "recaudo.breb_banco": "Banco de pruebas",
        "recaudo.breb_titular": "Conjunto de pruebas",
        "parqueaderos.modalidad": "MIXTO",
        "parqueaderos.valor_dia_externo": VALOR_DIA_CELDA,
        "parqueaderos.max_dias_externo": 3,
        "parqueaderos.celda.nueva.V-01": {**_celda("VISITANTE"), "reservableExternos": True},
        "parqueaderos.celda.nueva.V-02": {**_celda("VISITANTE"), "reservableExternos": True},
        "parqueaderos.celda.nueva.V-03": _celda("VISITANTE"),
        "zonas.zona.nueva.salon": _zona(
            "Salón social", alquilerExternos=True, valorExternos=VALOR_SALON
        ),
        "zonas.zona.nueva.bbq": _zona("Zona BBQ"),
    }
    respuesta = await cliente.post(
        "/api/v1/configuracion/cambios",
        headers=admin.encabezados(conjunto),
        json={
            "motivo": "Reservas para externos",
            "cambios": [{"parametro": k, "valor": v} for k, v in cambios.items()],
        },
    )
    assert respuesta.status_code == 201, respuesta.text
    escenario.en_operacion(conjunto)
    vitrina = await cliente.put(
        "/api/v1/vitrina", headers=admin.encabezados(conjunto), json=_ficha()
    )
    assert vitrina.status_code == 200, vitrina.text
    zonas = await cliente.get("/api/v1/zonas-comunes", headers=residente.encabezados(conjunto))
    assert zonas.status_code == 200, zonas.text
    por_nombre = {z["nombre"]: z["id"] for z in zonas.json()}
    celdas: dict[str, str] = escenario.consultar(
        "SELECT json_object_agg(codigo, id) FROM parqueaderos WHERE conjunto_id = %s", (conjunto,)
    )
    return Conjunto(
        id=conjunto,
        admin=admin,
        guarda=guarda,
        residente=residente,
        unidad=unidad,
        salon=por_nombre["Salón social"],
        bbq=por_nombre["Zona BBQ"],
        celdas=celdas,
    )


def _persona_externa(correo: str = "externo@correo.co", **extra: object) -> dict[str, object]:
    return {
        "nombre": "Laura Gómez",
        "tipoDocumento": "CC",
        "documento": "1020304050",
        "correo": correo,
        "telefono": "3109876543",
        "aceptaReglamento": True,
        "autorizaDatos": True,
        **extra,
    }


def _zona_externa(
    zona: str, dia: date, inicio: str = "10:00", fin: str = "14:00", **extra: object
) -> dict[str, object]:
    return {
        "recurso": "ZONA",
        "recursoId": zona,
        "fecha": dia.isoformat(),
        "horaInicio": inicio,
        "horaFin": fin,
        "asistentes": 20,
        **_persona_externa(),
        **extra,
    }


def _celda_externa(celda: str, dia: date, dias: int = 1, **extra: object) -> dict[str, object]:
    return {
        "recurso": "PARQUEADERO",
        "recursoId": celda,
        "fecha": dia.isoformat(),
        "dias": dias,
        "placa": "abc 123",
        **_persona_externa(),
        **extra,
    }


async def _solicitar(cliente: httpx.AsyncClient, cuerpo: dict[str, object]) -> str:
    respuesta = await cliente.post(PUBLICO, json=cuerpo)
    assert respuesta.status_code == 201, respuesta.text
    assert respuesta.json()["estado"] == "SOLICITADA"
    token: str = respuesta.json()["token"]
    return token


async def _consultar(cliente: httpx.AsyncClient, token: str) -> dict[str, Any]:
    respuesta = await cliente.get(f"/api/v1/publico/reservas-externas/{token}")
    assert respuesta.status_code == 200, respuesta.text
    datos: dict[str, Any] = respuesta.json()
    return datos


async def _panel(cliente: httpx.AsyncClient, c: Conjunto) -> list[dict[str, Any]]:
    respuesta = await cliente.get("/api/v1/reservas-externas", headers=c.de(c.admin))
    assert respuesta.status_code == 200, respuesta.text
    datos: list[dict[str, Any]] = respuesta.json()
    return datos


async def _id_por_token(cliente: httpx.AsyncClient, token: str) -> str:
    return str((await _consultar(cliente, token))["id"])


async def _aprobar(cliente: httpx.AsyncClient, c: Conjunto, reserva: str) -> dict[str, Any]:
    respuesta = await cliente.post(
        f"/api/v1/reservas-externas/{reserva}/aprobacion", headers=c.de(c.admin)
    )
    assert respuesta.status_code == 200, respuesta.text
    datos: dict[str, Any] = respuesta.json()
    return datos


async def _pagar_wompi(
    cliente: httpx.AsyncClient,
    wompi: PasarelaWompiEnMemoria,
    c: Conjunto,
    token: str,
    estado: EstadoTransaccion = EstadoTransaccion.APPROVED,
) -> None:
    enlace = await cliente.post(f"/api/v1/publico/reservas-externas/{token}/wompi")
    assert enlace.status_code == 200, enlace.text
    consulta = parse_qs(urlparse(enlace.json()["url"]).query)
    transaccion = wompi.pagar_en_checkout(
        consulta["reference"][0], int(consulta["amount"][0]), estado
    )
    respuesta = await cliente.post(
        f"/api/v1/webhooks/wompi/{c.id}", json=evento_wompi(transaccion, SECRETOS["secretoEventos"])
    )
    assert respuesta.status_code == 200, respuesta.text


def _correos(escenario: Escenario, c: Conjunto, correo: str) -> list[str]:
    asuntos: list[str] = escenario.consultar(
        "SELECT coalesce(array_agg(asunto ORDER BY creado_en), '{}') FROM envios_correo "
        "WHERE conjunto_id = %s AND tipo = 'RESERVA_EXTERNA' AND destinatario = %s",
        (c.id, correo),
    )
    return asuntos


async def _ingreso_contable(
    dependencias: Dependencias, c: Conjunto, hoy: date, ahora: datetime
) -> None:
    """El ingreso entra a la contabilidad y a la facturación electrónica a nombre del externo."""
    async with dependencias.pool.connection() as conexion:
        uow = UnidadDeTrabajoPostgres(conexion)
        hechos = await uow.contabilidad.hechos(c.id, hoy, hoy, "America/Bogota")
        assert [(h.tipo, h.valor) for h in hechos] == [
            (TipoHechoContable.RESERVA_ZONA, VALOR_SALON)
        ]
        configuracion = replace(
            await uow.contabilidad.configuracion(c.id),
            gravar_zonas_comunes=True,
            facturacion_desde=ahora - timedelta(days=1),
        )
        [ingreso] = await uow.contabilidad.ingresos_sin_factura(configuracion)
        assert (ingreso.total, ingreso.adquiriente["documento"]) == (VALOR_SALON, "1020304050")
        assert ingreso.adquiriente["tipo"] == "PERSONA_NATURAL"


async def _devuelta_sin_factura(
    dependencias: Dependencias, c: Conjunto, hoy: date, ahora: datetime
) -> None:
    """Cancelada por la administración: el reembolso entra a la contabilidad y, devuelta toda,
    la reserva ya no se factura (si se hubiera facturado, la factura se anula)."""
    async with dependencias.pool.connection() as conexion:
        uow = UnidadDeTrabajoPostgres(conexion)
        hechos = await uow.contabilidad.hechos(c.id, hoy, hoy, "America/Bogota")
        assert sorted(h.tipo for h in hechos) == [
            TipoHechoContable.REEMBOLSO_RESERVA,
            TipoHechoContable.RESERVA_ZONA,
        ]
        configuracion = replace(
            await uow.contabilidad.configuracion(c.id),
            gravar_zonas_comunes=True,
            facturacion_desde=ahora - timedelta(days=1),
        )
        assert await uow.contabilidad.ingresos_sin_factura(configuracion) == []


async def test_oferta_solo_con_vitrina_y_medio_de_pago(
    cliente: httpx.AsyncClient, escenario: Escenario, reloj: _Reloj
) -> None:
    c = await _conjunto(cliente, escenario)
    oferta = await cliente.get(PUBLICO)
    assert oferta.status_code == 200, oferta.text
    cuerpo = oferta.json()
    assert [z["nombre"] for z in cuerpo["zonas"]] == ["Salón social"]
    assert cuerpo["zonas"][0]["valor"] == VALOR_SALON
    assert sorted(celda["codigo"] for celda in cuerpo["celdas"]) == ["V-01", "V-02"]
    assert (cuerpo["valorDiaCelda"], cuerpo["maxDiasCelda"]) == (VALOR_DIA_CELDA, 3)
    assert (cuerpo["wompi"], cuerpo["breb"]) == (True, True)

    # Sin medios de pago en línea no se ofrece nada ni se reciben solicitudes.
    escenario.consultar(
        "UPDATE configuracion_recaudo SET wompi_activo = false, breb_activo = false "
        "WHERE conjunto_id = %s RETURNING conjunto_id",
        (c.id,),
    )
    vacia = (await cliente.get(PUBLICO)).json()
    assert (vacia["zonas"], vacia["celdas"]) == ([], [])
    manana = reloj.ahora().astimezone(ZONA).date() + timedelta(days=1)
    rechazada = await cliente.post(PUBLICO, json=_zona_externa(c.salon, manana))
    assert (rechazada.status_code, rechazada.json()["codigo"]) == (404, "SIN_RESERVAS_EXTERNAS")

    # Sin vitrina publicada el conjunto no existe para el público.
    escenario.consultar(
        "UPDATE vitrinas SET publicada = false WHERE conjunto_id = %s RETURNING conjunto_id",
        (c.id,),
    )
    assert (await cliente.get(PUBLICO)).status_code == 404


async def test_zona_aprobada_pagada_con_wompi_y_cancelada_por_la_administracion(
    cliente: httpx.AsyncClient,
    escenario: Escenario,
    reloj: _Reloj,
    wompi: PasarelaWompiEnMemoria,
    dependencias: Dependencias,
) -> None:
    c = await _conjunto(cliente, escenario)
    manana = reloj.ahora().astimezone(ZONA).date() + timedelta(days=1)
    token = await _solicitar(cliente, _zona_externa(c.salon, manana, observaciones="Cumpleaños"))
    nombre = escenario.consultar("SELECT nombre FROM conjuntos WHERE id = %s", (c.id,))
    assert _correos(escenario, c, "externo@correo.co") == [
        f"Recibimos tu solicitud de reserva en {nombre}"
    ]
    publica = await _consultar(cliente, token)
    assert (publica["estado"], publica["valor"], publica["recursoNombre"]) == (
        "SOLICITADA",
        VALOR_SALON,
        "Salón social",
    )
    assert (publica["puedePagar"], publica["puedeCancelar"]) == (False, True)
    assert publica["llaveBreb"] is None

    # El calendario público y el de residentes muestran la franja tomada, sin datos.
    ocupacion = await cliente.get(
        f"{PUBLICO}/ocupacion",
        params={
            "recurso": "ZONA",
            "recursoId": c.salon,
            "desde": manana.isoformat(),
            "hasta": manana.isoformat(),
        },
    )
    assert ocupacion.status_code == 200, ocupacion.text
    assert [datetime.fromisoformat(f["desde"]) for f in ocupacion.json()] == [_a_las(manana, 10)]
    calendario = await cliente.get(
        f"/api/v1/zonas-comunes/{c.salon}/ocupacion",
        headers=c.de(c.residente),
        params={"desde": manana.isoformat(), "hasta": manana.isoformat()},
    )
    assert calendario.status_code == 200, calendario.text
    assert [(f["horaInicio"], f["estado"], f["propia"]) for f in calendario.json()] == [
        ("10:00:00", "PENDIENTE_PAGO", False)
    ]
    # Un residente no puede tomar la misma franja.
    cruce = await cliente.post(
        "/api/v1/reservas",
        headers=c.de(c.residente),
        json=_reserva(c.salon, c.unidad, manana, "12:00", "15:00"),
    )
    assert cruce.status_code == 409, cruce.text

    # Solo la administración ve el panel y resuelve.
    assert (
        await cliente.get("/api/v1/reservas-externas", headers=c.de(c.residente))
    ).status_code == 403
    [fila] = await _panel(cliente, c)
    assert (fila["nombre"], fila["documento"], fila["observaciones"]) == (
        "Laura Gómez",
        "1020304050",
        "Cumpleaños",
    )
    aprobada = await _aprobar(cliente, c, fila["id"])
    assert aprobada["estado"] == "APROBADA"
    assert datetime.fromisoformat(aprobada["pagarAntes"]) <= _a_las(manana, 10)
    repetida = await cliente.post(
        f"/api/v1/reservas-externas/{fila['id']}/aprobacion", headers=c.de(c.admin)
    )
    assert (repetida.status_code, repetida.json()["codigo"]) == (409, "YA_RESUELTA")

    publica = await _consultar(cliente, token)
    assert publica["puedePagar"] is True
    assert publica["llaveBreb"]["llave"] == "3001234567"

    # Un pago rechazado en Wompi no confirma; uno aprobado sí.
    await _pagar_wompi(cliente, wompi, c, token, EstadoTransaccion.DECLINED)
    assert (await _consultar(cliente, token))["estado"] == "APROBADA"
    await _pagar_wompi(cliente, wompi, c, token)
    publica = await _consultar(cliente, token)
    assert (publica["estado"], publica["puedePagar"], publica["puedeCancelar"]) == (
        "CONFIRMADA",
        False,
        False,
    )
    assert sorted(p["estado"] for p in publica["pagos"]) == ["APROBADO", "RECHAZADO"]
    assert (
        await cliente.post(f"/api/v1/publico/reservas-externas/{token}/cancelacion")
    ).status_code == 409

    hoy = reloj.ahora().astimezone(ZONA).date()
    await _ingreso_contable(dependencias, c, hoy, reloj.ahora())

    # La administración cancela: la devolución es total y queda en la contabilidad.
    sin_motivo = await cliente.post(
        f"/api/v1/reservas-externas/{fila['id']}/cancelacion",
        headers=c.de(c.admin),
        json={"motivo": " "},
    )
    assert sin_motivo.status_code == 422, sin_motivo.text
    cancelada = await cliente.post(
        f"/api/v1/reservas-externas/{fila['id']}/cancelacion",
        headers=c.de(c.admin),
        json={"motivo": "Mantenimiento urgente del salón"},
    )
    assert cancelada.status_code == 200, cancelada.text
    assert (cancelada.json()["estado"], cancelada.json()["canceladaPor"]) == (
        "CANCELADA",
        "ADMINISTRACION",
    )
    assert "devolverá" in escenario.consultar(
        "SELECT cuerpo FROM envios_correo WHERE conjunto_id = %s AND tipo = "
        "'RESERVA_EXTERNA' ORDER BY creado_en DESC LIMIT 1",
        (c.id,),
    )
    await _devuelta_sin_factura(dependencias, c, hoy, reloj.ahora())
    # La franja quedó libre para un residente.
    libre = await cliente.post(
        "/api/v1/reservas",
        headers=c.de(c.residente),
        json=_reserva(c.salon, c.unidad, manana, "12:00", "15:00"),
    )
    assert libre.status_code == 201, libre.text


async def test_celda_con_transferencia_bre_b_y_porteria(
    cliente: httpx.AsyncClient, escenario: Escenario, reloj: _Reloj
) -> None:
    c = await _conjunto(cliente, escenario)
    manana = reloj.ahora().astimezone(ZONA).date() + timedelta(days=1)
    token = await _solicitar(cliente, _celda_externa(c.celdas["V-01"], manana, dias=2))
    publica = await _consultar(cliente, token)
    assert (publica["valor"], publica["placa"], publica["dias"]) == (
        2 * VALOR_DIA_CELDA,
        "ABC123",
        2,
    )
    assert datetime.fromisoformat(publica["hasta"]) == _a_las(manana + timedelta(days=2), 0)
    reserva = publica["id"]

    # Sin aprobar no se puede reportar un pago.
    temprano = await cliente.post(
        f"/api/v1/publico/reservas-externas/{token}/transferencia", json={"referencia": "M1"}
    )
    assert (temprano.status_code, temprano.json()["codigo"]) == (409, "NO_PAGABLE")
    await _aprobar(cliente, c, reserva)

    reporte = await cliente.post(
        f"/api/v1/publico/reservas-externas/{token}/transferencia",
        json={"referencia": "M12345"},
    )
    assert reporte.status_code == 200, reporte.text
    assert (reporte.json()["estado"], reporte.json()["puedeCancelar"]) == (
        "PAGO_EN_REVISION",
        False,
    )
    [pago] = reporte.json()["pagos"]

    # La administración no reconoce la transferencia: vuelve a esperar el pago.
    rechazo = await cliente.post(
        f"/api/v1/reservas-externas/pagos/{pago['id']}/revision",
        headers=c.de(c.admin),
        json={"aprobado": False, "motivo": "No aparece en el extracto"},
    )
    assert rechazo.status_code == 200, rechazo.text
    assert rechazo.json()["estado"] == "APROBADA"
    # Una nueva transferencia entra a revisión y se aprueba.
    otra = await cliente.post(
        f"/api/v1/publico/reservas-externas/{token}/transferencia",
        json={"referencia": "M67890"},
    )
    assert otra.status_code == 200, otra.text
    nuevo = next(p for p in otra.json()["pagos"] if p["estado"] == "EN_REVISION")
    aprobado = await cliente.post(
        f"/api/v1/reservas-externas/pagos/{nuevo['id']}/revision",
        headers=c.de(c.admin),
        json={"aprobado": True},
    )
    assert aprobado.status_code == 200, aprobado.text
    assert aprobado.json()["estado"] == "CONFIRMADA"
    revisado = await cliente.post(
        f"/api/v1/reservas-externas/pagos/{nuevo['id']}/revision",
        headers=c.de(c.admin),
        json={"aprobado": True},
    )
    assert (revisado.status_code, revisado.json()["codigo"]) == (409, "PAGO_YA_REVISADO")

    # Portería: hoy no hay reservas; mañana la ve y la celda aparece reservada.
    assert (
        await cliente.get("/api/v1/reservas-externas/hoy", headers=c.de(c.residente))
    ).status_code == 403
    hoy = await cliente.get("/api/v1/reservas-externas/hoy", headers=c.de(c.guarda))
    assert (hoy.status_code, hoy.json()) == (200, [])
    reloj.avanzar(days=1)
    [del_dia] = (await cliente.get("/api/v1/reservas-externas/hoy", headers=c.de(c.guarda))).json()
    assert (del_dia["placa"], del_dia["nombre"]) == ("ABC123", "Laura Gómez")
    # Portería identifica al externo, pero no recibe su correo ni su teléfono.
    assert (del_dia["correo"], del_dia["telefono"]) == (None, None)
    mapa = await cliente.get("/api/v1/parqueaderos/mapa", headers=c.de(c.guarda))
    assert mapa.status_code == 200, mapa.text
    estados = {m["celda"]["codigo"]: m["estado"] for m in mapa.json()["celdas"]}
    assert (estados["V-01"], estados["V-02"]) == ("RESERVADA", "LIBRE")


async def test_visitante_sale_antes_de_la_reserva_de_un_externo(
    cliente: httpx.AsyncClient, escenario: Escenario, reloj: _Reloj
) -> None:
    c = await _conjunto(cliente, escenario)
    hoy = reloj.ahora().astimezone(ZONA).date()
    manana = hoy + timedelta(days=1)
    token = await _solicitar(cliente, _celda_externa(c.celdas["V-02"], manana))
    await _aprobar(cliente, c, await _id_por_token(cliente, token))
    reporte = await cliente.post(
        f"/api/v1/publico/reservas-externas/{token}/transferencia", json={"referencia": "n-12 345"}
    )
    assert reporte.status_code == 200, reporte.text
    [pago] = reporte.json()["pagos"]
    # La referencia se guarda sin espacios ni guiones: la misma transferencia no se repite.
    assert pago["referenciaTransferencia"] == "N12345"
    # Con una transferencia por revisar, la administración la revisa antes de cancelar.
    cancelada = await cliente.post(
        f"/api/v1/reservas-externas/{await _id_por_token(cliente, token)}/cancelacion",
        headers=c.de(c.admin),
        json={"motivo": "Mantenimiento de la celda"},
    )
    assert (cancelada.status_code, cancelada.json()["codigo"]) == (409, "PAGO_EN_REVISION")
    await cliente.post(
        f"/api/v1/reservas-externas/pagos/{pago['id']}/revision",
        headers=c.de(c.admin),
        json={"aprobado": True},
    )
    assert (await _consultar(cliente, token))["estado"] == "CONFIRMADA"

    # A las 22:00 entra un visitante: su hora límite es la medianoche, no las 2:00.
    reloj.instante = _a_las(hoy, 22).astimezone(UTC)
    registro = escenario.consultar(
        "INSERT INTO registros_acceso (conjunto_id, unidad_id, guarda_id, tipo, "
        "nombre_persona, placa, metodo_validacion, documento_verificado) "
        "VALUES (%s, %s, %s, 'VISITANTE', 'Visitante', 'XYZ987', 'PROTOCOLO_CONJUNTO', true) "
        "RETURNING id",
        (c.id, c.unidad, c.guarda.id),
    )
    ocupacion = await cliente.post(
        "/api/v1/parqueaderos/visitantes",
        headers=c.de(c.guarda),
        json={
            "registroAccesoId": str(registro),
            "parqueaderoId": c.celdas["V-02"],
            "tipoVehiculo": "CARRO",
            "placa": "XYZ987",
        },
    )
    assert ocupacion.status_code == 201, ocupacion.text
    assert datetime.fromisoformat(ocupacion.json()["finPrevisto"]) == _a_las(manana, 0)


async def test_cruces_limites_y_validaciones(
    cliente: httpx.AsyncClient, escenario: Escenario, reloj: _Reloj
) -> None:
    c = await _conjunto(cliente, escenario)
    hoy = reloj.ahora().astimezone(ZONA).date()
    manana = hoy + timedelta(days=1)

    async def rechazo(cuerpo: dict[str, object]) -> tuple[int, str]:
        respuesta = await cliente.post(PUBLICO, json=cuerpo)
        return respuesta.status_code, respuesta.json()["codigo"]

    # Zona que no se alquila, celda no ofrecida y consentimiento.
    assert (await rechazo(_zona_externa(c.bbq, manana)))[0] == 404
    assert (await rechazo(_celda_externa(c.celdas["V-03"], manana)))[0] == 404
    assert await rechazo(_zona_externa(c.salon, manana, autorizaDatos=False)) == (
        422,
        "CONSENTIMIENTO_REQUERIDO",
    )
    # Celda: desde mañana, máximo de días y placa.
    assert await rechazo(_celda_externa(c.celdas["V-01"], hoy)) == (422, "FECHA_PASADA")
    assert await rechazo(_celda_externa(c.celdas["V-01"], manana, dias=4)) == (
        422,
        "DIAS_INVALIDOS",
    )
    assert await rechazo(_celda_externa(c.celdas["V-01"], manana, placa=None)) == (
        422,
        "PLACA_REQUERIDA",
    )

    # Una reserva de un residente bloquea la franja para externos.
    residente = await cliente.post(
        "/api/v1/reservas",
        headers=c.de(c.residente),
        json=_reserva(c.salon, c.unidad, manana, "16:00", "18:00"),
    )
    assert residente.status_code == 201, residente.text
    assert await rechazo(_zona_externa(c.salon, manana, "17:00", "19:00")) == (
        409,
        "FRANJA_OCUPADA",
    )
    # Y la de un externo bloquea a otro externo (en la zona y en la celda).
    await _solicitar(cliente, _zona_externa(c.salon, manana))
    assert await rechazo(_zona_externa(c.salon, manana, "13:00", "15:00", correo="b@b.co")) == (
        409,
        "FRANJA_OCUPADA",
    )
    await _solicitar(cliente, _celda_externa(c.celdas["V-01"], manana, dias=3))
    pasado = manana + timedelta(days=2)
    assert await rechazo(_celda_externa(c.celdas["V-01"], pasado, correo="b@b.co")) == (
        409,
        "FRANJA_OCUPADA",
    )
    # Máximo de solicitudes abiertas por correo.
    await _solicitar(cliente, _celda_externa(c.celdas["V-02"], manana))
    assert await rechazo(_zona_externa(c.salon, manana, "19:00", "21:00")) == (
        429,
        "DEMASIADAS_SOLICITUDES",
    )


async def test_cancelacion_del_externo_vencimiento_y_pago_tardio(
    cliente: httpx.AsyncClient,
    escenario: Escenario,
    reloj: _Reloj,
    wompi: PasarelaWompiEnMemoria,
    dependencias: Dependencias,
) -> None:
    c = await _conjunto(cliente, escenario)
    manana = reloj.ahora().astimezone(ZONA).date() + timedelta(days=1)
    # El externo cancela su solicitud y la franja se libera.
    token = await _solicitar(cliente, _zona_externa(c.salon, manana))
    cancelada = await cliente.post(f"/api/v1/publico/reservas-externas/{token}/cancelacion")
    assert cancelada.status_code == 200, cancelada.text
    assert (cancelada.json()["estado"], cancelada.json()["puedeCancelar"]) == ("CANCELADA", False)

    # Otra se aprueba, se abre el checkout y vence sin pago.
    token = await _solicitar(cliente, _zona_externa(c.salon, manana))
    reserva = await _id_por_token(cliente, token)
    aprobada = await _aprobar(cliente, c, reserva)
    enlace = await cliente.post(f"/api/v1/publico/reservas-externas/{token}/wompi")
    assert enlace.status_code == 200, enlace.text
    referencia = parse_qs(urlparse(enlace.json()["url"]).query)["reference"][0]
    reloj.instante = datetime.fromisoformat(aprobada["pagarAntes"]) + timedelta(minutes=1)
    async with dependencias.pool.connection() as conexion, conexion.transaction():
        uow = UnidadDeTrabajoPostgres(conexion)
        vencidas = await reservas_externas.vencer(
            uow, dependencias.avisos, dependencias.ahora_local()
        )
    assert vencidas == 1
    assert (await _consultar(cliente, token))["estado"] == "VENCIDA"
    assert _correos(escenario, c, "externo@correo.co")[-1].endswith("venció")

    # El pago llega tarde, pero la franja sigue libre: la reserva se recupera.
    transaccion = wompi.pagar_en_checkout(referencia, VALOR_SALON * 100, EstadoTransaccion.APPROVED)
    respuesta = await cliente.post(
        f"/api/v1/webhooks/wompi/{c.id}", json=evento_wompi(transaccion, SECRETOS["secretoEventos"])
    )
    assert respuesta.status_code == 200, respuesta.text
    assert (await _consultar(cliente, token))["estado"] == "CONFIRMADA"


async def test_rechazo_y_anonimizacion(
    cliente: httpx.AsyncClient,
    escenario: Escenario,
    reloj: _Reloj,
    dependencias: Dependencias,
) -> None:
    c = await _conjunto(cliente, escenario)
    manana = reloj.ahora().astimezone(ZONA).date() + timedelta(days=1)
    token = await _solicitar(cliente, _celda_externa(c.celdas["V-01"], manana))
    reserva = await _id_por_token(cliente, token)
    rechazada = await cliente.post(
        f"/api/v1/reservas-externas/{reserva}/rechazo",
        headers=c.de(c.admin),
        json={"motivo": "La celda está en mantenimiento"},
    )
    assert rechazada.status_code == 200, rechazada.text
    assert (rechazada.json()["estado"], rechazada.json()["motivo"]) == (
        "RECHAZADA",
        "La celda está en mantenimiento",
    )
    assert _correos(escenario, c, "externo@correo.co")[-1].startswith("Tu solicitud de reserva")

    # Cumplida la retención se borran los datos personales y el enlace deja de servir; los
    # correos ya despachados también se purgan.
    escenario.consultar(
        "UPDATE envios_correo SET estado = 'ENVIADO' WHERE conjunto_id = %s RETURNING id",
        (c.id,),
    )
    async with dependencias.pool.connection() as conexion, conexion.transaction():
        await anonimizar_visitantes(
            UnidadDeTrabajoPostgres(conexion), reloj.ahora() + timedelta(days=5 * 365)
        )
    [fila] = await _panel(cliente, c)
    assert (fila["nombre"], fila["documento"], fila["correo"], fila["placa"]) == (
        None,
        None,
        None,
        None,
    )
    assert (await cliente.get(f"/api/v1/publico/reservas-externas/{token}")).status_code == 404
    assert _correos(escenario, c, "externo@correo.co") == []
