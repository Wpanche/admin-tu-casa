"""Zonas comunes y reservas, muro de comunicados y PQRS (criterios de aceptación de la Fase 6)."""

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal
from uuid import UUID
from zoneinfo import ZoneInfo

import httpx

from app.domain.cartera import periodo_de
from app.domain.enums import Rol, TipoResidente
from tests.conftest import Escenario, Persona

PDF = b"%PDF-1.4 evidencia de pruebas"


def _avisos(escenario: Escenario, conjunto: UUID, prefijo: str) -> int:
    """Avisos enviados por correo (las personas de prueba no tienen suscripción push)."""
    return int(
        escenario.consultar(
            "SELECT count(*) FROM envios_correo WHERE conjunto_id = %s AND asunto LIKE %s",
            (conjunto, f"{prefijo}%"),
        )
    )


def _hoy() -> date:
    return datetime.now(ZoneInfo("America/Bogota")).date()


@dataclass
class Conjunto:
    id: UUID
    admin: Persona
    consejero: Persona
    auditor: Persona
    residente: Persona
    unidad: UUID
    vecino: Persona
    unidad_vecino: UUID
    propietario_no_residente: Persona
    unidad_no_residente: UUID
    guarda: Persona


def _zona(nombre: str, **extra: object) -> dict[str, object]:
    return {
        "nombre": nombre,
        "descripcion": "Zona de pruebas",
        "capacidad": 30,
        "valorAlquiler": 0,
        "requiereAprobacion": False,
        "bloquearSiEnMora": True,
        "horarioApertura": "08:00",
        "horarioCierre": "22:00",
        "maxHoras": 4,
        "anticipacionDias": 30,
        **extra,
    }


async def _cambios(
    cliente: httpx.AsyncClient, c: Conjunto, cambios: dict[str, object]
) -> httpx.Response:
    return await cliente.post(
        "/api/v1/configuracion/cambios",
        headers=c.admin.encabezados(c.id),
        json={
            "motivo": "Zonas comunes",
            "cambios": [{"parametro": k, "valor": v} for k, v in cambios.items()],
        },
    )


async def _conjunto(cliente: httpx.AsyncClient, escenario: Escenario) -> Conjunto:
    super_admin = escenario.persona(super_admin=True, mfa=True)
    politica = escenario.politica(super_admin)
    escenario.acepta(super_admin, politica)
    conjunto = escenario.conjunto(super_admin)

    def persona(
        rol: Rol,
        unidad: UUID | None = None,
        mfa: bool = False,
        tipo: TipoResidente | None = None,
    ) -> Persona:
        p = escenario.con_consentimiento(escenario.persona(mfa=mfa), politica)
        if rol == Rol.CONSEJO:
            escenario.consejero(p, conjunto, super_admin)
        else:
            escenario.membresia(p, conjunto, rol, unidad, tipo)
        return p

    unidad = escenario.unidad(conjunto, "101", Decimal("60.0000"))
    unidad_vecino = escenario.unidad(conjunto, "102", Decimal("30.0000"))
    unidad_arrendada = escenario.unidad(conjunto, "103", Decimal("10.0000"))
    admin = persona(Rol.ADMIN, mfa=True)
    no_residente = persona(Rol.RESIDENT, unidad_arrendada, tipo=TipoResidente.PROPIETARIO)
    escenario.consultar(
        "UPDATE membresias SET reside_en_unidad = false WHERE usuario_id = %s RETURNING id",
        (no_residente.id,),
    )
    c = Conjunto(
        id=conjunto,
        admin=admin,
        consejero=persona(Rol.CONSEJO, mfa=True),
        auditor=persona(Rol.AUDITOR, mfa=True),
        residente=persona(Rol.RESIDENT, unidad, tipo=TipoResidente.PROPIETARIO),
        unidad=unidad,
        vecino=persona(Rol.RESIDENT, unidad_vecino, tipo=TipoResidente.PROPIETARIO),
        unidad_vecino=unidad_vecino,
        propietario_no_residente=no_residente,
        unidad_no_residente=unidad_arrendada,
        guarda=persona(Rol.GUARD),
    )
    respuesta = await _cambios(
        cliente,
        c,
        {
            "zonas.zona.nueva.salon": _zona(
                "Salón social", valorAlquiler=150_000, requiereAprobacion=True
            ),
            "zonas.zona.nueva.bbq": _zona("Zona BBQ"),
            # Abre a las 6:00 y cierra a las 3:00 del día siguiente.
            "zonas.zona.nueva.nocturna": _zona(
                "Salón nocturno", horarioApertura="06:00", horarioCierre="03:00", maxHoras=6
            ),
            "cartera.concepto.nuevo.ordinaria": {
                "nombre": "Cuota de administración",
                "tipo": "ORDINARIA",
                "porCoeficiente": True,
                "valorBase": 500_000,
            },
        },
    )
    assert respuesta.status_code == 201, respuesta.text
    escenario.en_operacion(conjunto)
    return c


async def _zonas(cliente: httpx.AsyncClient, c: Conjunto) -> dict[str, str]:
    respuesta = await cliente.get("/api/v1/zonas-comunes", headers=c.residente.encabezados(c.id))
    assert respuesta.status_code == 200, respuesta.text
    return {z["nombre"]: z["id"] for z in respuesta.json()}


def _reserva(
    zona: str, unidad: UUID, dia: date, inicio: str, fin: str, **extra: object
) -> dict[str, object]:
    return {
        "zonaId": zona,
        "unidadId": str(unidad),
        "fecha": dia.isoformat(),
        "horaInicio": inicio,
        "horaFin": fin,
        "asistentes": 10,
        "aceptoReglamento": True,
        **extra,
    }


async def test_reservas_validan_horario_cruces_y_aprobacion(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    c = await _conjunto(cliente, escenario)
    zonas = await _zonas(cliente, c)
    manana = _hoy() + timedelta(days=1)
    bbq, salon = zonas["Zona BBQ"], zonas["Salón social"]

    async def reservar(persona: Persona, cuerpo: dict[str, object]) -> httpx.Response:
        return await cliente.post(
            "/api/v1/reservas", headers=persona.encabezados(c.id), json=cuerpo
        )

    # Sin aceptar el reglamento, fuera de horario, muy larga, en el pasado o muy lejana: 422.
    casos = [
        (_reserva(bbq, c.unidad, manana, "10:00", "12:00", aceptoReglamento=False), 422),
        (_reserva(bbq, c.unidad, manana, "06:00", "09:00"), 422),
        (_reserva(bbq, c.unidad, manana, "10:00", "15:00"), 422),
        (_reserva(bbq, c.unidad, _hoy() - timedelta(days=1), "10:00", "12:00"), 422),
        (_reserva(bbq, c.unidad, _hoy() + timedelta(days=40), "10:00", "12:00"), 422),
        (_reserva(bbq, c.unidad, manana, "10:00", "12:00", asistentes=31), 422),
    ]
    for cuerpo, codigo in casos:
        respuesta = await reservar(c.residente, cuerpo)
        assert respuesta.status_code == codigo, (cuerpo, respuesta.text)

    # El propietario que no reside no reserva; quien reside en otra unidad tampoco por esta.
    no_reside = await reservar(
        c.propietario_no_residente,
        _reserva(bbq, c.unidad_no_residente, manana, "10:00", "12:00"),
    )
    assert no_reside.status_code == 403
    ajena = await reservar(c.vecino, _reserva(bbq, c.unidad, manana, "10:00", "12:00"))
    assert ajena.status_code == 403

    # Zona sin valor ni aprobación: nace confirmada.
    confirmada = await reservar(c.residente, _reserva(bbq, c.unidad, manana, "10:00", "12:00"))
    assert confirmada.status_code == 201, confirmada.text
    assert confirmada.json()["estado"] == "CONFIRMADA"

    # Cruce con una reserva activa de la misma zona: 409.
    cruce = await reservar(c.vecino, _reserva(bbq, c.unidad_vecino, manana, "11:00", "13:00"))
    assert cruce.status_code == 409
    assert cruce.json()["codigo"] == "FRANJA_OCUPADA"
    contigua = await reservar(c.vecino, _reserva(bbq, c.unidad_vecino, manana, "12:00", "14:00"))
    assert contigua.status_code == 201, contigua.text

    # El calendario muestra las franjas sin datos personales.
    ocupacion = await cliente.get(
        f"/api/v1/zonas-comunes/{bbq}/ocupacion",
        headers=c.vecino.encabezados(c.id),
        params={"desde": manana.isoformat(), "hasta": manana.isoformat()},
    )
    assert ocupacion.status_code == 200
    assert [(f["horaInicio"], f["propia"]) for f in ocupacion.json()] == [
        ("10:00:00", False),
        ("12:00:00", True),
    ]
    assert "unidadEtiqueta" not in ocupacion.json()[0]

    # Zona con aprobación y alquiler: nace por aprobar y avisa al ADMIN, que la aprueba (se
    # habilita el pago) o la rechaza; sin el pago verificado no la confirma.
    pendiente = await reservar(c.residente, _reserva(salon, c.unidad, manana, "18:00", "21:00"))
    assert pendiente.status_code == 201, pendiente.text
    assert pendiente.json()["estado"] == "PENDIENTE_PAGO"
    assert pendiente.json()["valor"] == 150_000
    assert _avisos(escenario, c.id, "Reserva por aprobar") == 1

    reserva_id = pendiente.json()["id"]
    sin_rol = await cliente.post(
        f"/api/v1/reservas/{reserva_id}/resolucion",
        headers=c.residente.encabezados(c.id),
        json={"aprobar": True},
    )
    assert sin_rol.status_code == 403
    sin_motivo = await cliente.post(
        f"/api/v1/reservas/{reserva_id}/resolucion",
        headers=c.admin.encabezados(c.id),
        json={"aprobar": False},
    )
    assert sin_motivo.status_code == 422
    aprobada = await cliente.post(
        f"/api/v1/reservas/{reserva_id}/resolucion",
        headers=c.admin.encabezados(c.id),
        json={"aprobar": True},
    )
    assert aprobada.status_code == 200, aprobada.text
    assert (aprobada.json()["estado"], aprobada.json()["pagadaEn"]) == ("APROBADA", None)
    sin_pago = await cliente.post(
        f"/api/v1/reservas/{reserva_id}/resolucion",
        headers=c.admin.encabezados(c.id),
        json={"aprobar": True},
    )
    assert (sin_pago.status_code, sin_pago.json()["codigo"]) == (409, "PAGO_SIN_VERIFICAR")

    # El residente cancela la suya; la franja queda libre.
    cancelada = await cliente.post(
        f"/api/v1/reservas/{confirmada.json()['id']}/cancelar",
        headers=c.residente.encabezados(c.id),
        json={},
    )
    assert cancelada.status_code == 200, cancelada.text
    assert cancelada.json()["estado"] == "CANCELADA"
    libre = await reservar(c.vecino, _reserva(bbq, c.unidad_vecino, manana, "09:00", "11:00"))
    assert libre.status_code == 201, libre.text

    # Cada residente solo lista las de su unidad; la administración ve todas.
    propias = await cliente.get("/api/v1/reservas", headers=c.residente.encabezados(c.id))
    assert {r["unidadId"] for r in propias.json()} == {str(c.unidad)}
    todas = await cliente.get("/api/v1/reservas", headers=c.admin.encabezados(c.id))
    assert len(todas.json()) == 4


async def test_zona_que_cierra_despues_de_medianoche(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    c = await _conjunto(cliente, escenario)
    nocturna = (await _zonas(cliente, c))["Salón nocturno"]
    manana = _hoy() + timedelta(days=1)
    pasado = manana + timedelta(days=1)

    async def reservar(persona: Persona, cuerpo: dict[str, object]) -> httpx.Response:
        return await cliente.post(
            "/api/v1/reservas", headers=persona.encabezados(c.id), json=cuerpo
        )

    # De 22:00 a 2:00 del día siguiente cabe en el horario y pertenece a la fecha en que empieza.
    noche = await reservar(c.residente, _reserva(nocturna, c.unidad, manana, "22:00", "02:00"))
    assert noche.status_code == 201, noche.text
    assert (noche.json()["fecha"], noche.json()["horaFin"]) == (manana.isoformat(), "02:00:00")

    # La madrugada siguiente ya está ocupada hasta las 2:00; desde las 2:00 queda libre.
    cruce = await reservar(c.vecino, _reserva(nocturna, c.unidad_vecino, pasado, "01:00", "03:00"))
    assert (cruce.status_code, cruce.json()["codigo"]) == (409, "FRANJA_OCUPADA")
    contigua = await reservar(
        c.vecino, _reserva(nocturna, c.unidad_vecino, pasado, "02:00", "03:00")
    )
    assert contigua.status_code == 201, contigua.text

    # Entre las 3:00 y las 6:00 la zona está cerrada; tampoco se pasa de la hora de cierre.
    for inicio, fin in (("03:00", "05:00"), ("23:00", "04:00"), ("10:00", "10:00")):
        fuera = await reservar(c.vecino, _reserva(nocturna, c.unidad_vecino, pasado, inicio, fin))
        assert fuera.status_code == 422, (inicio, fin, fuera.text)
    larga = await reservar(c.vecino, _reserva(nocturna, c.unidad_vecino, pasado, "18:00", "01:00"))
    assert larga.json()["codigo"] == "DURACION_EXCEDIDA"

    # La duración máxima se mide contra la jornada real: de 22:00 a 2:00 son 4 horas.
    corta = await _cambios(
        cliente,
        c,
        {
            "zonas.zona.nueva.discoteca": _zona(
                "Terraza", horarioApertura="22:00", horarioCierre="02:00", maxHoras=6
            )
        },
    )
    assert corta.status_code == 422, corta.text


async def test_residente_reporta_el_pago_del_alquiler_con_comprobante(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    c = await _conjunto(cliente, escenario)
    salon = (await _zonas(cliente, c))["Salón social"]
    manana = _hoy() + timedelta(days=1)
    creada = await cliente.post(
        "/api/v1/reservas",
        headers=c.residente.encabezados(c.id),
        json=_reserva(salon, c.unidad, manana, "10:00", "12:00"),
    )
    assert creada.json()["estado"] == "PENDIENTE_PAGO", creada.text
    reserva = creada.json()["id"]

    # Sin llave Bre-B configurada, la consulta responde vacío (el residente paga como indique
    # la administración).
    llave = await cliente.get("/api/v1/reservas/pago/llave", headers=c.residente.encabezados(c.id))
    assert (llave.status_code, llave.json()) == (200, None)

    async def reportar(persona: Persona, referencia: str = "abc-123") -> httpx.Response:
        return await cliente.post(
            f"/api/v1/reservas/{reserva}/pago",
            headers=persona.encabezados(c.id),
            data={"referencia": referencia},
            files={"comprobante": ("pago.pdf", PDF, "application/pdf")},
        )

    # Antes de que la administración la apruebe no se paga.
    antes = await reportar(c.residente)
    assert (antes.status_code, antes.json()["codigo"]) == (409, "RESERVA_SIN_APROBAR")
    aprobada = await cliente.post(
        f"/api/v1/reservas/{reserva}/resolucion",
        headers=c.admin.encabezados(c.id),
        json={"aprobar": True},
    )
    assert aprobada.json()["estado"] == "APROBADA", aprobada.text

    # Otra unidad no reporta el pago de una reserva ajena; sin comprobante no hay reporte.
    assert (await reportar(c.vecino)).status_code == 404
    sin_archivo = await cliente.post(
        f"/api/v1/reservas/{reserva}/pago",
        headers=c.residente.encabezados(c.id),
        data={"referencia": "123"},
    )
    assert sin_archivo.status_code == 422

    reportado = await reportar(c.residente)
    assert reportado.status_code == 200, reportado.text
    cuerpo = reportado.json()
    assert cuerpo["estado"] == "APROBADA"
    assert cuerpo["pagoReportadoEn"] is not None
    assert cuerpo["pagoReferencia"] == "ABC123"

    # «Mis pagos»: la unidad ve su alquiler con el pago reportado; la otra unidad no lo ve.
    alquileres = await cliente.get(
        "/api/v1/reservas/alquileres", headers=c.residente.encabezados(c.id)
    )
    assert alquileres.status_code == 200, alquileres.text
    assert [(r["id"], r["pagoReportadoEn"] is not None) for r in alquileres.json()] == [
        (reserva, True)
    ]
    ajenos = await cliente.get("/api/v1/reservas/alquileres", headers=c.vecino.encabezados(c.id))
    assert ajenos.json() == []

    # La administración ve el comprobante y, si no puede verificarlo, lo devuelve con motivo.
    comprobante = await cliente.get(
        f"/api/v1/reservas/{reserva}/pago/comprobante", headers=c.admin.encabezados(c.id)
    )
    assert comprobante.status_code == 200, comprobante.text
    assert comprobante.json()["url"]
    devuelto = await cliente.post(
        f"/api/v1/reservas/{reserva}/pago/devolucion",
        headers=c.admin.encabezados(c.id),
        json={"motivo": "No llegó la transferencia"},
    )
    assert devuelto.status_code == 200, devuelto.text
    assert devuelto.json()["pagoReportadoEn"] is None
    assert devuelto.json()["pagoDevueltoMotivo"] == "No llegó la transferencia"
    residente_devuelve = await cliente.post(
        f"/api/v1/reservas/{reserva}/pago/devolucion",
        headers=c.residente.encabezados(c.id),
        json={"motivo": "x"},
    )
    assert residente_devuelve.status_code == 403

    # Lo reporta de nuevo y la administración confirma la reserva.
    otra_vez = await reportar(c.residente, "XYZ-789")
    assert otra_vez.json()["pagoDevueltoMotivo"] is None
    confirmada = await cliente.post(
        f"/api/v1/reservas/{reserva}/resolucion",
        headers=c.admin.encabezados(c.id),
        json={"aprobar": True},
    )
    assert confirmada.json()["estado"] == "CONFIRMADA", confirmada.text
    assert confirmada.json()["pagadaEn"] is not None
    tarde = await reportar(c.residente)
    assert (tarde.status_code, tarde.json()["codigo"]) == (409, "SIN_PAGO_PENDIENTE")


async def test_reserva_bloqueada_por_mora(cliente: httpx.AsyncClient, escenario: Escenario) -> None:
    c = await _conjunto(cliente, escenario)
    zonas = await _zonas(cliente, c)
    facturacion = await cliente.post(
        "/api/v1/cartera/facturacion",
        headers=c.admin.encabezados(c.id),
        json={"periodo": periodo_de(_hoy())},
    )
    assert facturacion.status_code == 200, facturacion.text
    escenario.consultar(
        "UPDATE cuentas_cobro SET fecha_emision = %s, fecha_vencimiento = %s "
        "WHERE unidad_id = %s RETURNING id",
        (_hoy() - timedelta(days=20), _hoy() - timedelta(days=5), c.unidad),
    )
    manana = _hoy() + timedelta(days=1)
    bloqueada = await cliente.post(
        "/api/v1/reservas",
        headers=c.residente.encabezados(c.id),
        json=_reserva(zonas["Zona BBQ"], c.unidad, manana, "10:00", "12:00"),
    )
    assert bloqueada.status_code == 409
    assert bloqueada.json()["mensaje"] == (
        "Tu unidad presenta saldo vencido; ponte al día para reservar"
    )
    # La zona sin bloqueo por mora sí se puede reservar.
    respuesta = await _cambios(
        cliente,
        c,
        {f"zonas.zona.{zonas['Zona BBQ']}": _zona("Zona BBQ", bloquearSiEnMora=False)},
    )
    assert respuesta.status_code == 201, respuesta.text
    solicitud = respuesta.json()["id"]
    aprobacion = await cliente.post(
        f"/api/v1/configuracion/solicitudes/{solicitud}/votos",
        headers=c.consejero.encabezados(c.id),
        json={"voto": "APROBADA"},
    )
    assert aprobacion.status_code == 200, aprobacion.text
    permitida = await cliente.post(
        "/api/v1/reservas",
        headers=c.residente.encabezados(c.id),
        json=_reserva(zonas["Zona BBQ"], c.unidad, manana, "10:00", "12:00"),
    )
    assert permitida.status_code == 201, permitida.text


async def test_portero_ve_reservas_del_dia(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    c = await _conjunto(cliente, escenario)
    zonas = await _zonas(cliente, c)
    respuesta = await cliente.get("/api/v1/porteria/reservas", headers=c.guarda.encabezados(c.id))
    assert respuesta.status_code == 200
    assert respuesta.json() == []
    prohibido = await cliente.get(
        "/api/v1/porteria/reservas", headers=c.residente.encabezados(c.id)
    )
    assert prohibido.status_code == 403
    assert zonas


async def test_muro_de_comunicados(cliente: httpx.AsyncClient, escenario: Escenario) -> None:
    c = await _conjunto(cliente, escenario)
    prohibido = await cliente.post(
        "/api/v1/comunicados",
        headers=c.residente.encabezados(c.id),
        data={"titulo": "Hola", "contenido": "Texto", "categoria": "GENERAL"},
    )
    assert prohibido.status_code == 403
    normal = await cliente.post(
        "/api/v1/comunicados",
        headers=c.admin.encabezados(c.id),
        data={
            "titulo": "Corte de agua",
            "contenido": "Mañana\nde 8 a 12",
            "categoria": "MANTENIMIENTO",
        },
        files={"adjunto": ("aviso.pdf", PDF, "application/pdf")},
    )
    assert normal.status_code == 201, normal.text
    assert normal.json()["adjuntoNombre"] == "aviso.pdf"
    assert _avisos(escenario, c.id, "Corte de agua") == 7  # todos los miembros
    fijado = await cliente.post(
        "/api/v1/comunicados",
        headers=c.admin.encabezados(c.id),
        data={
            "titulo": "Asamblea",
            "contenido": "Convocatoria",
            "categoria": "ASAMBLEA",
            "fijado": "true",
        },
    )
    assert fijado.status_code == 201, fijado.text

    muro = await cliente.get("/api/v1/comunicados", headers=c.residente.encabezados(c.id))
    assert [m["titulo"] for m in muro.json()] == ["Asamblea", "Corte de agua"]
    # El texto plano se guarda como HTML, con sus saltos de línea.
    assert muro.json()[1]["contenido"] == "<p>Mañana<br>de 8 a 12</p>"
    descarga = await cliente.get(
        f"/api/v1/comunicados/{normal.json()['id']}/adjunto",
        headers=c.guarda.encabezados(c.id),
    )
    assert descarga.status_code == 200
    assert descarga.json()["url"]

    editado = await cliente.put(
        f"/api/v1/comunicados/{fijado.json()['id']}",
        headers=c.admin.encabezados(c.id),
        json={
            "titulo": "Asamblea ordinaria",
            "contenido": "Convocatoria",
            "categoria": "ASAMBLEA",
            "fijado": False,
        },
    )
    assert editado.status_code == 200, editado.text
    assert editado.json()["editadoEn"] is not None
    retirado = await cliente.delete(
        f"/api/v1/comunicados/{normal.json()['id']}", headers=c.admin.encabezados(c.id)
    )
    assert retirado.status_code == 204
    muro = await cliente.get("/api/v1/comunicados", headers=c.residente.encabezados(c.id))
    assert [m["titulo"] for m in muro.json()] == ["Asamblea ordinaria"]


async def test_flujo_pqrs(cliente: httpx.AsyncClient, escenario: Escenario) -> None:  # noqa: PLR0915
    c = await _conjunto(cliente, escenario)

    async def radicar(persona: Persona, unidad: UUID, asunto: str) -> httpx.Response:
        return await cliente.post(
            "/api/v1/pqrs",
            headers=persona.encabezados(c.id),
            data={
                "unidadId": str(unidad),
                "tipo": "QUEJA",
                "asunto": asunto,
                "descripcion": "Ruido en la noche",
            },
            files={"evidencia": ("foto.pdf", PDF, "application/pdf")},
        )

    ajena = await radicar(c.residente, c.unidad_vecino, "Ruido")
    assert ajena.status_code == 403
    primera = await radicar(c.residente, c.unidad, "Ruido")
    assert primera.status_code == 201, primera.text
    segunda = await radicar(c.propietario_no_residente, c.unidad_no_residente, "Humedad")
    assert segunda.status_code == 201, segunda.text
    anio = _hoy().year
    assert primera.json()["radicado"] == f"PQRS-{anio}-0001"
    assert segunda.json()["radicado"] == f"PQRS-{anio}-0002"
    assert primera.json()["estado"] == "ABIERTO"
    assert _avisos(escenario, c.id, "Nueva PQRS") == 2
    pqrs_id = primera.json()["id"]

    # Aislamiento: el vecino no la ve; el consejo la lee pero no responde.
    oculta = await cliente.get(f"/api/v1/pqrs/{pqrs_id}", headers=c.vecino.encabezados(c.id))
    assert oculta.status_code == 404
    lista_vecino = await cliente.get("/api/v1/pqrs", headers=c.vecino.encabezados(c.id))
    assert lista_vecino.json() == []
    lista_dueno = await cliente.get(
        "/api/v1/pqrs", headers=c.propietario_no_residente.encabezados(c.id)
    )
    assert [p["radicado"] for p in lista_dueno.json()] == [f"PQRS-{anio}-0002"]
    lectura = await cliente.get(f"/api/v1/pqrs/{pqrs_id}", headers=c.consejero.encabezados(c.id))
    assert lectura.status_code == 200
    consejo_responde = await cliente.post(
        f"/api/v1/pqrs/{pqrs_id}/mensajes",
        headers=c.consejero.encabezados(c.id),
        data={"mensaje": "Opinión"},
    )
    assert consejo_responde.status_code == 403

    # La administración responde (EN_PROCESO) y luego da la respuesta oficial (RESUELTO).
    async def mensaje(persona: Persona, texto: str, oficial: bool = False) -> httpx.Response:
        return await cliente.post(
            f"/api/v1/pqrs/{pqrs_id}/mensajes",
            headers=persona.encabezados(c.id),
            data={"mensaje": texto, "respuestaOficial": str(oficial).lower()},
        )

    oficial_residente = await mensaje(c.residente, "Lo doy por resuelto", oficial=True)
    assert oficial_residente.status_code == 403
    sin_resolver = await cliente.post(
        f"/api/v1/pqrs/{pqrs_id}/cerrar", headers=c.residente.encabezados(c.id)
    )
    assert sin_resolver.status_code == 409
    en_proceso = await mensaje(c.admin, "Estamos revisando")
    assert en_proceso.json()["pqrs"]["estado"] == "EN_PROCESO"
    resuelta = await mensaje(c.admin, "Se habló con el vecino", oficial=True)
    assert resuelta.json()["pqrs"]["estado"] == "RESUELTO"
    assert resuelta.json()["mensajes"][-1]["esRespuestaOficial"] is True
    # El residente responde y la reabre; la administración resuelve otra vez y se cierra.
    reabierta = await mensaje(c.residente, "El ruido continúa")
    assert reabierta.json()["pqrs"]["estado"] == "EN_PROCESO"
    await mensaje(c.admin, "Se impuso un llamado de atención", oficial=True)
    cerrada = await cliente.post(
        f"/api/v1/pqrs/{pqrs_id}/cerrar", headers=c.residente.encabezados(c.id)
    )
    assert cerrada.status_code == 200, cerrada.text
    assert cerrada.json()["pqrs"]["estado"] == "CERRADO"
    tarde = await mensaje(c.residente, "Otra cosa")
    assert tarde.status_code == 409

    evidencia = await cliente.get(
        f"/api/v1/pqrs/{pqrs_id}/evidencia", headers=c.residente.encabezados(c.id)
    )
    assert evidencia.status_code == 200

    # El auditor solo ve estadísticas, no el detalle.
    resumen = await cliente.get("/api/v1/pqrs/resumen", headers=c.auditor.encabezados(c.id))
    assert resumen.status_code == 200, resumen.text
    assert resumen.json()["cerradas"] == 1
    assert resumen.json()["abiertas"] == 1
    assert resumen.json()["horasPromedioRespuesta"] is not None
    detalle_auditor = await cliente.get("/api/v1/pqrs", headers=c.auditor.encabezados(c.id))
    assert detalle_auditor.status_code == 403
    resumen_residente = await cliente.get(
        "/api/v1/pqrs/resumen", headers=c.residente.encabezados(c.id)
    )
    assert resumen_residente.status_code == 403
