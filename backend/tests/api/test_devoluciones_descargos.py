"""Política de devolución de reservas y descargos sin consejo habilitado (migración 0034).

Las pruebas de devoluciones fijan el reloj al mediodía local de mañana: las horas de
anticipación de cada cancelación no dependen de la hora en que corre la prueba. Las de
convivencia usan el reloj real y solo fechas relativas a hoy."""

import hashlib
from datetime import UTC, date, datetime, time, timedelta
from uuid import UUID

import httpx
import pytest

from app.api.deps import Dependencias
from app.application.convivencia import sumar_dias_habiles
from app.domain.enums import TipoHechoContable, TipoResidente
from app.infrastructure.repositories.postgres import UnidadDeTrabajoPostgres
from app.main import ejecutar_tareas_periodicas
from tests.api import test_comunidad as comunidad
from tests.api import test_gestion as gestion
from tests.api.test_revision_comunidad import _a_decision, _residente, _votar
from tests.api.test_revision_comunidad import _pagar as _pagar_alquiler
from tests.conftest import Escenario, Persona

PDF = b"%PDF-1.4 soporte de pruebas"
POLITICA = [
    {"horasMinimas": 72, "porcentaje": 100},
    {"horasMinimas": 0, "porcentaje": 0},
    {"horasMinimas": 24, "porcentaje": 50},
]


class _RelojFijo:
    def __init__(self, instante: datetime) -> None:
        self._instante = instante

    def ahora(self) -> datetime:
        return self._instante


@pytest.fixture
def mediodia(dependencias: Dependencias, monkeypatch: pytest.MonkeyPatch) -> datetime:
    """Fija el reloj al mediodía local de mañana (como en ``test_porteria``) y lo devuelve."""
    manana = dependencias.hoy() + timedelta(days=1)
    instante = datetime.combine(manana, time(12), dependencias.zona_horaria)
    monkeypatch.setattr(dependencias, "reloj", _RelojFijo(instante.astimezone(UTC)))
    return instante


def _correos(escenario: Escenario, conjunto: UUID, asunto: str, persona: Persona) -> list[str]:
    fila = escenario.consultar(
        "SELECT coalesce(array_agg(cuerpo ORDER BY creado_en), '{}') FROM envios_correo "
        "WHERE conjunto_id = %s AND asunto LIKE %s AND destinatario = %s",
        (conjunto, f"{asunto}%", persona.email),
    )
    return list(fila)


def _auditoria(escenario: Escenario, conjunto: UUID, accion: str) -> list[dict[str, object]]:
    fila = escenario.consultar(
        "SELECT coalesce(array_agg(datos ORDER BY creado_en), '{}') FROM audit_log "
        "WHERE conjunto_id = %s AND accion = %s",
        (conjunto, accion),
    )
    return list(fila)


async def _cambiar_politica(
    cliente: httpx.AsyncClient, c: comunidad.Conjunto, tramos: object
) -> httpx.Response:
    return await comunidad._cambios(cliente, c, {"zonas.tramos_devolucion": tramos})


async def _reserva_pagada(
    cliente: httpx.AsyncClient, c: comunidad.Conjunto, zona: str, dia: date, inicio: str, fin: str
) -> str:
    creada = await cliente.post(
        "/api/v1/reservas",
        headers=c.residente.encabezados(c.id),
        json=comunidad._reserva(zona, c.unidad, dia, inicio, fin),
    )
    assert creada.status_code == 201, creada.text
    reserva_id: str = creada.json()["id"]
    confirmada = await _pagar_alquiler(cliente, c, reserva_id)
    assert confirmada.status_code == 200, confirmada.text
    assert confirmada.json()["pagadaEn"] is not None
    return reserva_id


async def _cancelar(
    cliente: httpx.AsyncClient, persona: Persona, c: comunidad.Conjunto, reserva_id: str
) -> httpx.Response:
    return await cliente.post(
        f"/api/v1/reservas/{reserva_id}/cancelar",
        headers=persona.encabezados(c.id),
        json={"motivo": "Cambio de planes"},
    )


async def _pagar(
    cliente: httpx.AsyncClient,
    persona: Persona,
    c: comunidad.Conjunto,
    reserva_id: str,
    fecha: date,
    soporte: bytes | None = None,
) -> httpx.Response:
    return await cliente.post(
        f"/api/v1/reservas/{reserva_id}/devolucion/pago",
        headers=persona.encabezados(c.id),
        data={"medio": "TRANSFERENCIA", "fecha": fecha.isoformat(), "referencia": "TRF-778"},
        files={"soporte": ("comprobante.pdf", soporte, "application/pdf")} if soporte else None,
    )


# --- 1. Política de devolución en la configuración de zonas ---------------------------------


async def test_la_politica_por_defecto_es_devolver_todo_y_se_valida_al_cambiarla(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    c = await comunidad._conjunto(cliente, escenario)
    politica = await cliente.get(
        "/api/v1/zonas-comunes/politica-devolucion", headers=c.residente.encabezados(c.id)
    )
    assert politica.status_code == 200, politica.text
    assert politica.json() == [{"horasMinimas": 0, "porcentaje": 100}]

    for invalida in (
        [],
        [{"horasMinimas": 24, "porcentaje": 50}],
        [{"horasMinimas": 0, "porcentaje": 100}, {"horasMinimas": 0, "porcentaje": 50}],
        [{"horasMinimas": 0, "porcentaje": 120}],
        [{"horasMinimas": 0, "porcentaje": 100, "otro": 1}],
        {"horasMinimas": 0, "porcentaje": 100},
    ):
        respuesta = await _cambiar_politica(cliente, c, invalida)
        assert respuesta.status_code == 422, respuesta.text
        assert respuesta.json()["codigo"] == "PARAMETRO_INVALIDO"

    # En operación el cambio pasa por el consejo y queda con el antes y el después.
    propuesta = await _cambiar_politica(cliente, c, POLITICA)
    assert propuesta.status_code == 201, propuesta.text
    [cambio] = propuesta.json()["cambios"]
    assert cambio["anterior"] == [{"horasMinimas": 0, "porcentaje": 100}]
    assert cambio["nuevo"] == sorted(POLITICA, key=lambda t: int(str(t["horasMinimas"])))
    voto = await cliente.post(
        f"/api/v1/configuracion/solicitudes/{propuesta.json()['id']}/votos",
        headers=c.consejero.encabezados(c.id),
        json={"voto": "APROBADA"},
    )
    assert voto.json()["estado"] == "APROBADA", voto.text
    politica = await cliente.get(
        "/api/v1/zonas-comunes/politica-devolucion", headers=c.residente.encabezados(c.id)
    )
    assert [t["porcentaje"] for t in politica.json()] == [0, 50, 100]
    # Proponer la misma política no es un cambio.
    repetida = await _cambiar_politica(cliente, c, POLITICA)
    assert repetida.json()["codigo"] == "SIN_CAMBIOS", repetida.text


# --- 2. Cancelación con tramos, pago de la devolución y contabilidad -----------------------


async def test_cancelar_aplica_el_tramo_y_la_administracion_paga_la_devolucion(  # noqa: PLR0915
    cliente: httpx.AsyncClient,
    escenario: Escenario,
    dependencias: Dependencias,
    mediodia: datetime,
) -> None:
    c = await comunidad._conjunto(cliente, escenario)
    escenario.consultar(
        "DELETE FROM tramos_devolucion_reserva WHERE conjunto_id = %s RETURNING conjunto_id",
        (c.id,),
    )
    for tramo in POLITICA:
        escenario.consultar(
            "INSERT INTO tramos_devolucion_reserva VALUES (%s, %s, %s) RETURNING conjunto_id",
            (c.id, tramo["horasMinimas"], tramo["porcentaje"]),
        )
    salon = (await comunidad._zonas(cliente, c))["Salón social"]
    hoy = mediodia.date()

    # 30 horas de anticipación: tramo de 24 horas, 50 % de 150.000.
    a_medias = await _reserva_pagada(cliente, c, salon, hoy + timedelta(days=1), "18:00", "21:00")
    cancelada = await _cancelar(cliente, c.residente, c, a_medias)
    assert cancelada.status_code == 200, cancelada.text
    devolucion = cancelada.json()["devolucion"]
    assert devolucion["estado"] == "PENDIENTE"
    assert devolucion["valor"] == 75_000
    assert devolucion["porcentaje"] == 50
    assert devolucion["horasAnticipacion"] == "30.00"
    assert devolucion["horasMinimasTramo"] == 24
    assert devolucion["motivo"] == "Cambio de planes"
    [aviso] = _correos(escenario, c.id, "Reserva cancelada", c.residente)
    assert "$75.000" in aviso
    assert len(_correos(escenario, c.id, "Devolución pendiente", c.admin)) == 1
    [calculo] = _auditoria(escenario, c.id, "RESERVA_DEVOLUCION_CALCULADA")
    assert calculo["porcentaje"] == 50
    assert calculo["valor"] == 75_000

    # 6 horas de anticipación: 0 %. Queda constancia, sin nada que pagar ni aviso a la
    # administración.
    sin_devolucion = await _reserva_pagada(cliente, c, salon, hoy, "18:00", "21:00")
    cancelada = await _cancelar(cliente, c.residente, c, sin_devolucion)
    assert cancelada.status_code == 200, cancelada.text
    assert cancelada.json()["devolucion"]["estado"] == "SIN_DEVOLUCION"
    assert cancelada.json()["devolucion"]["valor"] == 0
    avisos = _correos(escenario, c.id, "Reserva cancelada", c.residente)
    assert "no hay devolución" in avisos[-1]
    assert len(_correos(escenario, c.id, "Devolución pendiente", c.admin)) == 1

    # Si cancela la administración, la cancelación no es imputable al residente: 100 %.
    por_admin = await _reserva_pagada(cliente, c, salon, hoy + timedelta(days=2), "10:00", "12:00")
    cancelada = await cliente.post(
        f"/api/v1/reservas/{por_admin}/cancelar",
        headers=c.admin.encabezados(c.id),
        json={"motivo": "Mantenimiento del salón"},
    )
    assert cancelada.status_code == 200, cancelada.text
    assert cancelada.json()["devolucion"]["valor"] == 150_000
    assert (
        "Mantenimiento del salón" in _correos(escenario, c.id, "Reserva cancelada", c.residente)[-1]
    )

    # Lista de devoluciones pendientes: la administración y el consejo; el residente no.
    url = "/api/v1/reservas/devoluciones?estado=PENDIENTE"
    pendientes = await cliente.get(url, headers=c.admin.encabezados(c.id))
    assert pendientes.status_code == 200, pendientes.text
    assert [r["id"] for r in pendientes.json()] == [a_medias, por_admin]
    assert (await cliente.get(url, headers=c.consejero.encabezados(c.id))).status_code == 200
    assert (await cliente.get(url, headers=c.residente.encabezados(c.id))).status_code == 403

    # Marcar pagada: solo la administración, fecha ni futura ni anterior a la cancelación.
    assert (await _pagar(cliente, c.residente, c, a_medias, hoy)).status_code == 403
    futura = await _pagar(cliente, c.admin, c, a_medias, hoy + timedelta(days=1))
    assert futura.json()["codigo"] == "FECHA_FUTURA", futura.text
    anterior = await _pagar(cliente, c.admin, c, a_medias, hoy - timedelta(days=1))
    assert anterior.json()["codigo"] == "FECHA_ANTERIOR_A_CANCELACION", anterior.text
    nada = await _pagar(cliente, c.admin, c, sin_devolucion, hoy)
    assert nada.json()["codigo"] == "DEVOLUCION_NO_PENDIENTE", nada.text

    pagada = await _pagar(cliente, c.admin, c, a_medias, hoy, soporte=PDF)
    assert pagada.status_code == 200, pagada.text
    devolucion = pagada.json()["devolucion"]
    assert devolucion["estado"] == "PAGADA"
    assert devolucion["medio"] == "TRANSFERENCIA"
    assert devolucion["fechaPago"] == hoy.isoformat()
    assert devolucion["referencia"] == "TRF-778"
    assert devolucion["tieneSoporte"] is True
    assert devolucion["pagadaEn"] is not None
    repetida = await _pagar(cliente, c.admin, c, a_medias, hoy)
    assert repetida.json()["codigo"] == "DEVOLUCION_NO_PENDIENTE"
    [pago] = _auditoria(escenario, c.id, "RESERVA_DEVOLUCION_PAGADA")
    assert pago["antes"] == {"estado": "PENDIENTE"}
    assert pago["despues"]["valor"] == 75_000  # type: ignore[index]
    [aviso] = _correos(escenario, c.id, "Devolución pagada", c.residente)
    assert "$75.000" in aviso

    # El soporte es contable: se guarda tal como se recibió y lo descarga la unidad.
    hash_soporte = escenario.consultar(
        "SELECT a.hash_sha256 FROM devoluciones_reserva d JOIN archivos a "
        "ON a.id = d.soporte_archivo_id WHERE d.reserva_id = %s",
        (a_medias,),
    )
    assert hash_soporte == hashlib.sha256(PDF).hexdigest()
    descarga = await cliente.get(
        f"/api/v1/reservas/{a_medias}/devolucion/soporte", headers=c.residente.encabezados(c.id)
    )
    assert descarga.status_code == 200, descarga.text
    assert descarga.json()["url"]
    vista = await cliente.get(f"/api/v1/reservas/{a_medias}", headers=c.residente.encabezados(c.id))
    assert vista.json()["devolucion"]["estado"] == "PAGADA"

    # Contabilidad: el alquiler en el mes del recaudo y la devolución el día en que se marcó
    # pagada, por lo devuelto (la parte retenida sigue como ingreso). La pendiente no sale.
    escenario.consultar(
        "UPDATE reservas_zona SET pagada_en = '2025-03-20 10:00-05' WHERE conjunto_id = %s "
        "RETURNING conjunto_id",
        (c.id,),
    )
    escenario.consultar(
        "UPDATE devoluciones_reserva SET pagada_en = '2025-04-05 10:00-05' "
        "WHERE estado = 'PAGADA' AND conjunto_id = %s RETURNING conjunto_id",
        (c.id,),
    )
    zona = str(dependencias.zona_horaria)
    async with dependencias.pool.connection() as conexion:
        repositorio = UnidadDeTrabajoPostgres(conexion).contabilidad
        marzo = await repositorio.hechos(c.id, date(2025, 3, 1), date(2025, 3, 31), zona)
        abril = await repositorio.hechos(c.id, date(2025, 4, 1), date(2025, 4, 30), zona)
    assert (
        sorted((h.tipo, h.valor) for h in marzo) == [(TipoHechoContable.RESERVA_ZONA, 150_000)] * 3
    )
    [devuelta] = abril
    assert (devuelta.tipo, devuelta.valor, devuelta.fecha) == (
        TipoHechoContable.REEMBOLSO_RESERVA,
        75_000,
        date(2025, 4, 5),
    )
    assert devuelta.valor_recaudado == 150_000
    assert devuelta.efectivo is False


async def test_devolucion_en_efectivo_no_exige_referencia(
    cliente: httpx.AsyncClient, escenario: Escenario, mediodia: datetime
) -> None:
    c = await comunidad._conjunto(cliente, escenario)
    salon = (await comunidad._zonas(cliente, c))["Salón social"]
    hoy = mediodia.date()
    reserva = await _reserva_pagada(cliente, c, salon, hoy + timedelta(days=2), "10:00", "12:00")
    cancelada = await cliente.post(
        f"/api/v1/reservas/{reserva}/cancelar",
        headers=c.admin.encabezados(c.id),
        json={"motivo": "Mantenimiento del salón"},
    )
    assert cancelada.json()["devolucion"]["estado"] == "PENDIENTE", cancelada.text
    url = f"/api/v1/reservas/{reserva}/devolucion/pago"

    # Los demás medios sí la exigen.
    sin_referencia = await cliente.post(
        url,
        headers=c.admin.encabezados(c.id),
        data={"medio": "TRANSFERENCIA", "fecha": hoy.isoformat(), "referencia": "  "},
    )
    assert sin_referencia.status_code == 422, sin_referencia.text
    assert sin_referencia.json()["codigo"] == "REFERENCIA_REQUERIDA"

    efectivo = await cliente.post(
        url,
        headers=c.admin.encabezados(c.id),
        data={"medio": "EFECTIVO", "fecha": hoy.isoformat()},
    )
    assert efectivo.status_code == 200, efectivo.text
    devolucion = efectivo.json()["devolucion"]
    assert (devolucion["estado"], devolucion["medio"]) == ("PAGADA", "EFECTIVO")
    assert devolucion["referencia"] is None
    [aviso] = _correos(escenario, c.id, "Devolución pagada", c.residente)
    assert "en efectivo" in aviso


# --- 3. Descargos sin consejo: pendiente de instancia y reapertura -------------------------


def _consejo_impedido(escenario: Escenario, c: gestion.Conjunto) -> UUID:
    """Los dos consejeros viven en la unidad del proceso; devuelve la membresía del segundo."""
    hoy = gestion._hoy()
    _residente(escenario, c.id, c.unidad, TipoResidente.ARRENDATARIO, hoy, persona=c.consejeros[0])
    titular = escenario.consultar(
        "SELECT id FROM membresias WHERE usuario_id = %s", (c.residente.id,)
    )
    _, membresia = _residente(
        escenario,
        c.id,
        c.unidad,
        TipoResidente.FAMILIAR,
        hoy,
        hogar_de=titular,
        persona=c.consejeros[1],
    )
    return membresia


def _estado(escenario: Escenario, proceso_id: str) -> str:
    return str(
        escenario.consultar("SELECT estado FROM procesos_sancion WHERE id = %s", (proceso_id,))
    )


async def _accion(
    cliente: httpx.AsyncClient, c: gestion.Conjunto, proceso_id: str, accion: str, texto: str
) -> httpx.Response:
    return await cliente.post(
        f"/api/v1/convivencia/procesos/{proceso_id}/{accion}",
        headers=c.admin.encabezados(c.id),
        json={"texto": texto},
    )


async def test_descargos_sin_consejo_quedan_pendientes_de_instancia_y_se_reabre_la_votacion(
    cliente: httpx.AsyncClient, escenario: Escenario, dependencias: Dependencias
) -> None:
    c = await gestion._conjunto(cliente, escenario)
    membresia = _consejo_impedido(escenario, c)
    proceso_id, descargos = await _a_decision(cliente, c)
    # Los descargos se reciben y quedan en el expediente aunque nadie pueda votar.
    assert descargos.status_code == 200, descargos.text
    proceso = descargos.json()["proceso"]
    assert proceso["estado"] == "PENDIENTE_INSTANCIA"
    assert proceso["ronda"] == "DECISION"
    assert proceso["consejerosRequeridos"] == 0
    tipos = [a["tipo"] for a in descargos.json()["actuaciones"]]
    assert "DESCARGOS" in tipos
    [sin_instancia] = [a for a in descargos.json()["actuaciones"] if a["tipo"] == "SIN_INSTANCIA"]
    assert "no corre ningún plazo" in sin_instancia["texto"]
    assert len(_correos(escenario, c.id, "Proceso sin consejo que decida", c.admin)) == 1

    # Nadie vota y no corre ningún plazo: la tarea de firmeza no lo toca.
    votar = await _votar(cliente, c, proceso_id, c.consejeros[0])
    assert votar.status_code == 409, votar.text
    escenario.consultar(
        "UPDATE procesos_sancion SET plazo_recurso = %s WHERE id = %s RETURNING id",
        (gestion._hoy() - timedelta(days=30), proceso_id),
    )
    await ejecutar_tareas_periodicas(dependencias)
    assert _estado(escenario, proceso_id) == "PENDIENTE_INSTANCIA"

    # Reabrir exige motivo, y con el consejo aún impedido responde SIN_CONSEJO sin cambios.
    assert (await _accion(cliente, c, proceso_id, "reapertura", "")).status_code == 422
    sigue = await _accion(cliente, c, proceso_id, "reapertura", "Ya hay consejo")
    assert sigue.status_code == 409, sigue.text
    assert sigue.json()["codigo"] == "SIN_CONSEJO"
    assert _estado(escenario, proceso_id) == "PENDIENTE_INSTANCIA"
    no_admin = await cliente.post(
        f"/api/v1/convivencia/procesos/{proceso_id}/reapertura",
        headers=c.consejeros[0].encabezados(c.id),
        json={"texto": "Ya hay consejo"},
    )
    assert no_admin.status_code == 403

    # El segundo consejero se muda: la votación se reabre solo con él.
    escenario.consultar(
        "UPDATE membresias SET activo = false WHERE id = %s RETURNING id", (membresia,)
    )
    reabierta = await _accion(
        cliente, c, proceso_id, "reapertura", "El consejero ya no reside en la unidad"
    )
    assert reabierta.status_code == 200, reabierta.text
    assert reabierta.json()["proceso"]["estado"] == "EN_DECISION"
    assert reabierta.json()["proceso"]["consejerosRequeridos"] == 1
    tipos = [a["tipo"] for a in reabierta.json()["actuaciones"]]
    assert {"REAPERTURA", "IMPEDIMENTO"} <= set(tipos)
    decidido = await _votar(cliente, c, proceso_id, c.consejeros[1])
    proceso = decidido.json()["proceso"]
    assert proceso["estado"] == "SANCIONADO"
    # El plazo del recurso corre desde la decisión, no desde los descargos.
    assert proceso["plazoRecurso"] == sumar_dias_habiles(gestion._hoy(), 5).isoformat()


# --- 4. Remisión a la asamblea y archivo ----------------------------------------------------


async def _remitir(
    cliente: httpx.AsyncClient,
    c: gestion.Conjunto,
    proceso_id: str,
    sancionar: bool,
    fecha: date,
    **valores: int,
) -> httpx.Response:
    datos: dict[str, str] = {
        "sancionar": "true" if sancionar else "false",
        "fechaAsamblea": fecha.isoformat(),
        "motivo": "Todo el consejo reside en la unidad",
        "texto": "La asamblea aprobó la sanción por mayoría",
        **{k: str(v) for k, v in valores.items()},
    }
    return await cliente.post(
        f"/api/v1/convivencia/procesos/{proceso_id}/remision-asamblea",
        headers=c.admin.encabezados(c.id),
        data=datos,
        files={"acta": ("acta.pdf", PDF, "application/pdf")},
    )


async def test_remitir_a_la_asamblea_sigue_el_flujo_normal_hasta_la_firmeza(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    c = await gestion._conjunto(cliente, escenario)
    _consejo_impedido(escenario, c)
    proceso_id, descargos = await _a_decision(cliente, c)
    assert descargos.json()["proceso"]["estado"] == "PENDIENTE_INSTANCIA"
    hoy = gestion._hoy()

    # Dentro de los topes de la conducta copiados al abrir (800.000 y 0 días).
    excede = await _remitir(
        cliente, c, proceso_id, True, hoy, valorMulta=900_000, diasRestriccion=0
    )
    assert excede.json()["codigo"] == "MULTA_EXCEDE_CONDUCTA", excede.text
    dias = await _remitir(cliente, c, proceso_id, True, hoy, valorMulta=100_000, diasRestriccion=5)
    assert dias.json()["codigo"] == "DIAS_EXCEDEN_CONDUCTA", dias.text
    sin_multa = await _remitir(cliente, c, proceso_id, True, hoy)
    assert sin_multa.json()["codigo"] == "MULTA_REQUERIDA", sin_multa.text
    futura = await _remitir(
        cliente, c, proceso_id, True, hoy + timedelta(days=1), valorMulta=1, diasRestriccion=0
    )
    assert futura.json()["codigo"] == "FECHA_FUTURA", futura.text

    sancion = await _remitir(
        cliente, c, proceso_id, True, hoy, valorMulta=300_000, diasRestriccion=0
    )
    assert sancion.status_code == 200, sancion.text
    proceso = sancion.json()["proceso"]
    assert proceso["estado"] == "SANCIONADO"
    assert proceso["valorMulta"] == 300_000
    assert proceso["plazoRecurso"] == sumar_dias_habiles(hoy, 5).isoformat()
    actuaciones = {a["tipo"]: a for a in sancion.json()["actuaciones"]}
    assert actuaciones["REMISION_ASAMBLEA"]["tieneAdjunto"] is True
    assert actuaciones["DECISION"]["tieneAdjunto"] is True
    assert f"{hoy:%d/%m/%Y}" in actuaciones["DECISION"]["texto"]
    assert len(_correos(escenario, c.id, "Sanción impuesta", c.residente)) == 1
    acta = escenario.consultar(
        "SELECT a.hash_sha256 FROM actuaciones_sancion s JOIN archivos a "
        "ON a.id = s.adjunto_archivo_id WHERE s.proceso_id = %s AND s.tipo = 'REMISION_ASAMBLEA'",
        (proceso_id,),
    )
    assert acta == hashlib.sha256(PDF).hexdigest()

    # El recurso también se recibe aunque nadie pueda votarlo.
    recurso = await cliente.post(
        f"/api/v1/convivencia/procesos/{proceso_id}/recurso",
        headers=c.residente.encabezados(c.id),
        data={"texto": "Pido que se revise"},
    )
    assert recurso.status_code == 200, recurso.text
    assert recurso.json()["proceso"]["estado"] == "PENDIENTE_INSTANCIA"
    assert recurso.json()["proceso"]["ronda"] == "RECURSO"
    # En el recurso la asamblea confirma o revoca: no fija multa ni días nuevos.
    con_multa = await _remitir(
        cliente, c, proceso_id, True, hoy, valorMulta=100_000, diasRestriccion=0
    )
    assert con_multa.json()["codigo"] == "SIN_MULTA_NI_DIAS", con_multa.text
    confirmada = await _remitir(cliente, c, proceso_id, True, hoy)
    assert confirmada.status_code == 200, confirmada.text
    assert confirmada.json()["proceso"]["estado"] == "EN_FIRME"
    assert confirmada.json()["proceso"]["valorMulta"] == 300_000
    # Ya no está pendiente de instancia.
    otra = await _remitir(cliente, c, proceso_id, False, hoy)
    assert otra.json()["codigo"] == "ESTADO_INVALIDO", otra.text


async def test_archivar_un_proceso_pendiente_de_instancia_avisa_a_la_unidad(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    c = await gestion._conjunto(cliente, escenario)
    _consejo_impedido(escenario, c)
    proceso_id, descargos = await _a_decision(cliente, c)
    assert descargos.json()["proceso"]["estado"] == "PENDIENTE_INSTANCIA"
    archivado = await _accion(cliente, c, proceso_id, "archivo", "Conciliación entre vecinos")
    assert archivado.status_code == 200, archivado.text
    assert archivado.json()["proceso"]["estado"] == "ARCHIVADO"
    [archivo] = [a for a in archivado.json()["actuaciones"] if a["tipo"] == "ARCHIVO"]
    assert archivo["texto"] == "Conciliación entre vecinos"
    assert len(_correos(escenario, c.id, "Proceso archivado", c.residente)) == 1
    reabrir = await _accion(cliente, c, proceso_id, "reapertura", "Reabrir")
    assert reabrir.json()["codigo"] == "ESTADO_INVALIDO", reabrir.text
