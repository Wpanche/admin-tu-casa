"""Hallazgos de dinero del QA: imputación del pago del arrendatario, pagos duplicados, topes de
monto y fecha, devoluciones de reservas con pago reportado, facturación de periodos pasados,
enlaces de Wompi repetidos, permisos de certificados y lo que ve el arrendatario de la cartera."""

from datetime import date, timedelta

import httpx

from app.api.deps import Dependencias
from app.domain.cartera import inicio_periodo, periodo_de
from app.domain.enums import Rol, TipoResidente
from app.main import ejecutar_tareas_periodicas, relevar_documentos
from tests.api import test_cartera as cartera
from tests.api import test_comunidad as comunidad
from tests.conftest import Escenario, Persona

PDF = b"%PDF-1.4 comprobante de pruebas"


def _hoy() -> date:
    return cartera._hoy()


def _anterior() -> str:
    return periodo_de(inicio_periodo(periodo_de(_hoy())) - timedelta(days=1))


async def _facturar_dos_meses(cliente: httpx.AsyncClient, c: cartera.Conjunto) -> None:
    for periodo in (_anterior(), periodo_de(_hoy())):
        respuesta = await cliente.post(
            "/api/v1/cartera/facturacion",
            headers=c.admin.encabezados(c.id),
            json={"periodo": periodo},
        )
        assert respuesta.status_code == 200, respuesta.text


def _arrendatario(escenario: Escenario, c: cartera.Conjunto) -> Persona:
    """Arrendatario de la unidad del residente desde hoy (el valor por defecto de la membresía)."""
    arrendatario = escenario.con_consentimiento(escenario.persona(), c.politica)
    escenario.consultar(
        "INSERT INTO membresias (usuario_id, conjunto_id, unidad_id, rol, tipo_residente, "
        "reside_en_unidad, fecha_fin) VALUES (%s, %s, %s, 'RESIDENT', 'ARRENDATARIO', true, "
        "current_date + 365) RETURNING id",
        (arrendatario.id, c.id, c.unidad),
    )
    return arrendatario


async def _comprobante(
    cliente: httpx.AsyncClient,
    persona: Persona,
    c: cartera.Conjunto,
    monto: int,
    referencia: str,
    fecha: date | None = None,
    **extra: str,
) -> httpx.Response:
    return await cliente.post(
        "/api/v1/cartera/pagos/comprobante",
        headers=persona.encabezados(c.id),
        data={
            "unidadId": str(c.unidad),
            "monto": str(monto),
            "fechaPago": (fecha or _hoy()).isoformat(),
            "metodo": "TRANSFERENCIA",
            "referencia": referencia,
            **extra,
        },
        files={"archivo": ("comprobante.pdf", PDF, "application/pdf")},
    )


async def _efectivo(
    cliente: httpx.AsyncClient, c: cartera.Conjunto, monto: int, fecha: date, **extra: object
) -> httpx.Response:
    return await cliente.post(
        "/api/v1/cartera/pagos/efectivo",
        headers=c.admin.encabezados(c.id),
        json={"unidadId": str(c.unidad), "monto": monto, "fechaPago": fecha.isoformat(), **extra},
    )


# -- 1 y 10. El arrendatario: imputación de su pago y lo que ve -------------------------------


async def test_pago_del_arrendatario_se_imputa_solo_a_las_cuentas_que_ve(
    cliente: httpx.AsyncClient, escenario: Escenario, dependencias: Dependencias
) -> None:
    c = await cartera._conjunto(cliente, escenario)
    await _facturar_dos_meses(cliente, c)
    admin = c.admin.encabezados(c.id)
    # Pago del propietario de hace 40 días, antes del arriendo.
    previo = await _comprobante(
        cliente, c.residente, c, 1_000, "DUENO-1", _hoy() - timedelta(days=40)
    )
    assert previo.status_code == 201, previo.text
    pago_dueno = previo.json()["id"]
    await cartera._aprobar(cliente, c, pago_dueno)
    await relevar_documentos(dependencias)

    arrendatario = _arrendatario(escenario, c)
    inquilino = arrendatario.encabezados(c.id)
    ruta_estado = f"/api/v1/cartera/unidades/{c.unidad}/estado-cuenta"
    [cuenta] = (await cliente.get(ruta_estado, headers=inquilino)).json()["cuentas"]
    assert cuenta["periodo"] == periodo_de(_hoy())

    # Paga lo que ve más 5.000, eligiendo su cuenta: va entera a ella y el resto queda a favor.
    pago = await _comprobante(
        cliente,
        arrendatario,
        c,
        cuenta["saldoPendiente"] + 5_000,
        "ARR-1",
        cuentaCobroId=cuenta["id"],
    )
    assert pago.status_code == 201, pago.text
    await cartera._aprobar(cliente, c, pago.json()["id"])
    aplicaciones = (
        await cliente.get(f"/api/v1/cartera/pagos/{pago.json()['id']}/aplicaciones", headers=admin)
    ).json()
    assert {a["periodo"] for a in aplicaciones} == {periodo_de(_hoy())}
    assert (
        sum(a["montoCapital"] + a["montoInteres"] for a in aplicaciones)
        == (cuenta["saldoPendiente"])
    )
    estado = (await cliente.get(ruta_estado, headers=inquilino)).json()
    assert (estado["saldoPendiente"], estado["saldoAFavor"]) == (0, 5_000)
    # La deuda vieja del propietario sigue intacta.
    propietario = (await cliente.get(ruta_estado, headers=admin)).json()
    vieja = next(x for x in propietario["cuentas"] if x["periodo"] == _anterior())
    assert vieja["saldoPendiente"] == vieja["valorTotal"] - 1_000

    # La administración recibe en efectivo la deuda vieja y 7.000 más (pago del propietario):
    # ese saldo a favor no lo ve el arrendatario.
    efectivo = await _efectivo(
        cliente, c, vieja["saldoPendiente"] + 7_000, _hoy() - timedelta(days=40)
    )
    assert efectivo.status_code == 201, efectivo.text
    assert (await cliente.get(ruta_estado, headers=admin)).json()["saldoAFavor"] == 12_000
    assert (await cliente.get(ruta_estado, headers=inquilino)).json()["saldoAFavor"] == 5_000

    # No ve los pagos del propietario anteriores a su arriendo, ni su comprobante o recibo.
    pagos = (
        await cliente.get("/api/v1/cartera/pagos", headers=inquilino, params={"unidadId": c.unidad})
    ).json()
    assert {p["referencia"] for p in pagos} == {"ARR-1"}
    for recurso in ("", "/comprobante", "/recibo", "/aplicaciones"):
        oculto = await cliente.get(
            f"/api/v1/cartera/pagos/{pago_dueno}{recurso}", headers=inquilino
        )
        assert oculto.status_code == 404, (recurso, oculto.text)
    recibo = escenario.consultar(
        "SELECT id FROM documentos_generados WHERE entidad_id = %s", (pago_dueno,)
    )
    descarga = await cliente.get(f"/api/v1/cartera/documentos/{recibo}/descarga", headers=inquilino)
    assert descarga.status_code == 404, descarga.text
    # El propietario sí lo ve todo.
    del_dueno = (
        await cliente.get(
            "/api/v1/cartera/pagos",
            headers=c.residente.encabezados(c.id),
            params={"unidadId": c.unidad},
        )
    ).json()
    assert {p["referencia"] for p in del_dueno} >= {"DUENO-1", "ARR-1"}
    # Tampoco puede elegir pagar una cuenta anterior a su arriendo.
    ajena = await _comprobante(
        cliente, arrendatario, c, 1_000, "ARR-2", cuentaCobroId=str(vieja["id"])
    )
    assert ajena.status_code == 404, ajena.text


async def test_pago_en_linea_del_arrendatario_es_solo_por_lo_que_ve(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    c = await cartera._conjunto(cliente, escenario)
    await _facturar_dos_meses(cliente, c)
    arrendatario = _arrendatario(escenario, c)
    estado = (
        await cliente.get(
            f"/api/v1/cartera/unidades/{c.unidad}/estado-cuenta",
            headers=arrendatario.encabezados(c.id),
        )
    ).json()
    enlace = await cliente.post(
        "/api/v1/cartera/pagos/wompi",
        headers=arrendatario.encabezados(c.id),
        json={"unidadId": str(c.unidad)},
    )
    assert enlace.status_code == 201, enlace.text
    assert enlace.json()["pago"]["monto"] == estado["saldoPendiente"]
    assert escenario.consultar(
        "SELECT imputar_desde_periodo FROM pagos_cuota WHERE id = %s",
        (enlace.json()["pago"]["id"],),
    ) == periodo_de(_hoy())


async def test_certificados_del_arrendatario_y_paz_y_salvo_con_deuda_anterior(
    cliente: httpx.AsyncClient, escenario: Escenario, dependencias: Dependencias
) -> None:
    c = await cartera._conjunto(cliente, escenario)
    respuesta = await cliente.post(
        "/api/v1/cartera/facturacion",
        headers=c.admin.encabezados(c.id),
        json={"periodo": _anterior()},
    )
    assert respuesta.status_code == 200, respuesta.text
    previo = await cliente.post(
        "/api/v1/cartera/certificados",
        headers=c.residente.encabezados(c.id),
        json={"unidadId": str(c.unidad), "tipo": "CERTIFICADO_DEUDA"},
    )
    assert previo.status_code == 201, previo.text
    certificado = previo.json()["id"]
    # Lo pidió el propietario hace un mes, antes del arriendo.
    escenario.consultar(
        "UPDATE certificados_cartera SET solicitado_en = now() - interval '30 days' "
        "WHERE id = %s RETURNING id",
        (certificado,),
    )
    emitido = await cliente.post(
        f"/api/v1/cartera/certificados/{certificado}/aprobacion",
        headers=c.admin.encabezados(c.id),
    )
    assert emitido.status_code == 200, emitido.text
    await relevar_documentos(dependencias)
    arrendatario = _arrendatario(escenario, c)
    inquilino = arrendatario.encabezados(c.id)

    lista = await cliente.get("/api/v1/cartera/certificados", headers=inquilino)
    assert lista.status_code == 200, lista.text
    assert lista.json() == []
    pdf = await cliente.get(f"/api/v1/cartera/certificados/{certificado}/pdf", headers=inquilino)
    assert pdf.status_code == 404, pdf.text
    del_dueno = await cliente.get(
        f"/api/v1/cartera/certificados/{certificado}/pdf", headers=c.residente.encabezados(c.id)
    )
    assert del_dueno.status_code == 200, del_dueno.text

    # Al día desde su arriendo, pero la unidad debe meses anteriores: se le explica.
    paz = await cliente.post(
        "/api/v1/cartera/certificados",
        headers=inquilino,
        json={"unidadId": str(c.unidad), "tipo": "PAZ_Y_SALVO"},
    )
    assert paz.status_code == 409, paz.text
    assert paz.json()["codigo"] == "DEUDA_ANTERIOR_AL_ARRIENDO"
    # Al propietario se le sigue diciendo que la unidad tiene saldo.
    paz = await cliente.post(
        "/api/v1/cartera/certificados",
        headers=c.residente.encabezados(c.id),
        json={"unidadId": str(c.unidad), "tipo": "PAZ_Y_SALVO"},
    )
    assert paz.json()["codigo"] == "UNIDAD_CON_SALDO"


# -- 2. Pagos duplicados ------------------------------------------------------------------------


async def test_pago_posiblemente_duplicado_pide_confirmacion(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    c = await cartera._conjunto(cliente, escenario)
    await cartera._facturar(cliente, c)
    hoy = _hoy()
    assert (await _efectivo(cliente, c, 50_000, hoy)).status_code == 201
    repetido = await _efectivo(cliente, c, 50_000, hoy)
    assert repetido.status_code == 409, repetido.text
    assert repetido.json()["codigo"] == "PAGO_POSIBLEMENTE_DUPLICADO"
    assert "50.000" in repetido.json()["mensaje"]
    # Otro día u otro valor no es duplicado; si de verdad es otro pago, se confirma.
    assert (await _efectivo(cliente, c, 50_000, hoy - timedelta(days=1))).status_code == 201
    assert (await _efectivo(cliente, c, 50_001, hoy)).status_code == 201
    confirmado = await _efectivo(cliente, c, 50_000, hoy, confirmarDuplicado=True)
    assert confirmado.status_code == 201, confirmado.text

    # Comprobante: misma referencia (sin distinguir mayúsculas) y monto, aunque lo reporte otro
    # copropietario.
    assert (await _comprobante(cliente, c.residente, c, 80_000, "TRF-77")).status_code == 201
    copropietario = escenario.con_consentimiento(escenario.persona(), c.politica)
    escenario.membresia(copropietario, c.id, Rol.RESIDENT, c.unidad, TipoResidente.PROPIETARIO)
    repetido = await _comprobante(cliente, copropietario, c, 80_000, " trf-77 ")
    assert repetido.status_code == 409, repetido.text
    assert repetido.json()["codigo"] == "PAGO_POSIBLEMENTE_DUPLICADO"
    otra = await _comprobante(cliente, copropietario, c, 80_000, "TRF-78")
    assert otra.status_code == 201, otra.text
    confirmado = await _comprobante(
        cliente, copropietario, c, 80_000, "TRF-77", confirmarDuplicado="true"
    )
    assert confirmado.status_code == 201, confirmado.text
    # Bre-B: la referencia es obligatoria y también se revisa.
    datos = {"unidadId": str(c.unidad), "monto": "80000", "fechaPago": hoy.isoformat()}
    llave = await cliente.post(
        "/api/v1/cartera/pagos/llave",
        headers=c.residente.encabezados(c.id),
        data={**datos, "referencia": "TRF-78"},
    )
    assert llave.status_code == 409, llave.text
    sin_referencia = await cliente.post(
        "/api/v1/cartera/pagos/llave", headers=c.residente.encabezados(c.id), data=datos
    )
    assert sin_referencia.status_code == 422, sin_referencia.text


# -- 3. Topes de monto y fecha --------------------------------------------------------------


async def test_topes_de_monto_y_fecha_del_pago(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    c = await cartera._conjunto(cliente, escenario)
    hoy = _hoy()
    for monto in (10**19, 10_000_000_001, 0):
        assert (await _efectivo(cliente, c, monto, hoy)).status_code == 422, monto
        respuesta = await _comprobante(cliente, c.residente, c, monto, f"TOPE-{monto}")
        assert respuesta.status_code == 422, monto
    futura = await _efectivo(cliente, c, 1_000, hoy + timedelta(days=1))
    assert futura.json()["codigo"] == "FECHA_FUTURA"
    antigua = await _efectivo(cliente, c, 1_000, hoy - timedelta(days=366))
    assert (antigua.status_code, antigua.json()["codigo"]) == (422, "FECHA_MUY_ANTIGUA")
    antigua = await _comprobante(cliente, c.residente, c, 1_000, "VIEJO", hoy - timedelta(days=400))
    assert antigua.json()["codigo"] == "FECHA_MUY_ANTIGUA"
    # Exactamente un año atrás y el tope máximo sí se aceptan.
    assert (await _efectivo(cliente, c, 10_000_000_000, hoy - timedelta(days=365))).status_code == (
        201
    )
    # Un número que no cabe en la base (aquí, en el fondo) es un 422 y no un error del servidor.
    fuera = await cliente.post(
        "/api/v1/cartera/fondo/movimientos",
        headers=c.admin.encabezados(c.id),
        data={
            "tipo": "RENDIMIENTO",
            "valor": str(10**19),
            "fecha": hoy.isoformat(),
            "descripcion": "Rendimientos",
        },
    )
    assert fuera.status_code == 422, fuera.text
    assert fuera.json()["codigo"] == "VALOR_FUERA_DE_RANGO"


# -- 4. Reservas con pago reportado ---------------------------------------------------------


async def _reserva_con_pago_reportado(
    cliente: httpx.AsyncClient, c: comunidad.Conjunto, inicio: str, fin: str, dias: int = 3
) -> str:
    zonas = await comunidad._zonas(cliente, c)
    creada = await cliente.post(
        "/api/v1/reservas",
        headers=c.residente.encabezados(c.id),
        json=comunidad._reserva(
            zonas["Salón social"], c.unidad, _hoy() + timedelta(days=dias), inicio, fin
        ),
    )
    assert creada.status_code == 201, creada.text
    reserva_id: str = creada.json()["id"]
    aprobada = await cliente.post(
        f"/api/v1/reservas/{reserva_id}/resolucion",
        headers=c.admin.encabezados(c.id),
        json={"aprobar": True},
    )
    assert aprobada.json()["estado"] == "APROBADA", aprobada.text
    reportado = await cliente.post(
        f"/api/v1/reservas/{reserva_id}/pago",
        headers=c.residente.encabezados(c.id),
        files={"comprobante": ("pago.pdf", PDF, "application/pdf")},
    )
    assert reportado.status_code == 200, reportado.text
    return reserva_id


def _devolucion(escenario: Escenario, reserva_id: str) -> tuple[object, ...]:
    fila = escenario.consultar(
        "SELECT row(valor, porcentaje, estado)::text FROM devoluciones_reserva "
        "WHERE reserva_id = %s",
        (reserva_id,),
    )
    return (fila,)


async def test_rechazar_cancelar_o_vencer_con_pago_reportado_registra_la_devolucion(
    cliente: httpx.AsyncClient, escenario: Escenario, dependencias: Dependencias
) -> None:
    c = await comunidad._conjunto(cliente, escenario)
    admin = c.admin.encabezados(c.id)
    completa = ("(150000,100,PENDIENTE)",)

    rechazada = await _reserva_con_pago_reportado(cliente, c, "18:00", "21:00")
    respuesta = await cliente.post(
        f"/api/v1/reservas/{rechazada}/resolucion",
        headers=admin,
        json={"aprobar": False, "motivo": "La zona se cerró por daño"},
    )
    assert respuesta.status_code == 200, respuesta.text
    assert respuesta.json()["estado"] == "RECHAZADA"
    assert respuesta.json()["devolucion"]["valor"] == 150_000
    assert _devolucion(escenario, rechazada) == completa

    cancelada = await _reserva_con_pago_reportado(cliente, c, "14:00", "17:00")
    respuesta = await cliente.post(
        f"/api/v1/reservas/{cancelada}/cancelar", headers=admin, json={"motivo": "Mantenimiento"}
    )
    assert respuesta.status_code == 200, respuesta.text
    assert respuesta.json()["devolucion"]["estado"] == "PENDIENTE"
    assert _devolucion(escenario, cancelada) == completa

    # Quien reservó cancela con el pago reportado sin confirmar: la reserva nunca quedó en
    # firme, así que se le devuelve todo (no aplica la política de cancelación).
    await comunidad._cambios(
        cliente, c, {"zonas.tramos_devolucion": [{"horasMinimas": 0, "porcentaje": 0}]}
    )
    propia = await _reserva_con_pago_reportado(cliente, c, "09:00", "11:00", dias=4)
    respuesta = await cliente.post(
        f"/api/v1/reservas/{propia}/cancelar",
        headers=c.residente.encabezados(c.id),
        json={"motivo": "Cambio de planes"},
    )
    assert respuesta.status_code == 200, respuesta.text
    assert _devolucion(escenario, propia) == completa

    # La franja empieza sin que la administración confirme el pago: la tarea la vence.
    vencida = await _reserva_con_pago_reportado(cliente, c, "08:00", "10:00", dias=5)
    escenario.consultar(
        "UPDATE reservas_zona SET fecha_reserva = current_date - 1 WHERE id = %s RETURNING id",
        (vencida,),
    )
    assert (await ejecutar_tareas_periodicas(dependencias))["reservasVencidas"] == 1
    assert _devolucion(escenario, vencida) == completa
    devoluciones = await cliente.get(
        "/api/v1/reservas/devoluciones", headers=admin, params={"estado": "PENDIENTE"}
    )
    assert devoluciones.status_code == 200, devoluciones.text
    assert {r["id"] for r in devoluciones.json()} == {rechazada, cancelada, propia, vencida}
    # Se avisa a quien reservó (con el valor) y a la administración.
    assert comunidad._avisos(escenario, c.id, "Reserva rechazada") == 1
    assert comunidad._avisos(escenario, c.id, "Reserva vencida") == 1
    assert comunidad._avisos(escenario, c.id, "Devolución pendiente") >= 4
    cuerpo = escenario.consultar(
        "SELECT cuerpo FROM envios_correo WHERE conjunto_id = %s AND asunto LIKE "
        "'Reserva vencida%%' AND destinatario = %s",
        (c.id, c.residente.email),
    )
    assert "150.000" in str(cuerpo)


# -- 5. Facturación de periodos pasados ---------------------------------------------------------


async def test_solo_se_factura_el_mes_actual_o_el_anterior(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    c = await cartera._conjunto(cliente, escenario)
    admin = c.admin.encabezados(c.id)
    hace_dos = periodo_de(inicio_periodo(_anterior()) - timedelta(days=1))
    for periodo in ("2001-01", hace_dos):
        respuesta = await cliente.post(
            "/api/v1/cartera/facturacion", headers=admin, json={"periodo": periodo}
        )
        assert respuesta.status_code == 422, respuesta.text
        assert respuesta.json()["codigo"] == "PERIODO_NO_PERMITIDO"
        vista = await cliente.get(
            "/api/v1/cartera/facturacion/vista-previa", headers=admin, params={"periodo": periodo}
        )
        assert vista.json()["codigo"] == "PERIODO_NO_PERMITIDO"
    ruta = "/api/v1/cartera/facturacion/vista-previa"
    vista = await cliente.get(ruta, headers=admin, params={"periodo": _anterior()})
    assert vista.status_code == 200, vista.text
    assert vista.json() == {"periodo": _anterior(), "unidadesPorFacturar": 2, "existentes": 0}
    respuesta = await cliente.post(
        "/api/v1/cartera/facturacion", headers=admin, json={"periodo": _anterior()}
    )
    assert respuesta.json()["creadas"] == 2
    vista = await cliente.get(ruta, headers=admin, params={"periodo": _anterior()})
    assert (vista.json()["unidadesPorFacturar"], vista.json()["existentes"]) == (0, 2)
    residente = await cliente.get(
        ruta, headers=c.residente.encabezados(c.id), params={"periodo": _anterior()}
    )
    assert residente.status_code == 403


# -- 7. Wompi: un enlace por clic ---------------------------------------------------------------


async def test_pagar_en_linea_reutiliza_el_enlace_pendiente(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    c = await cartera._conjunto(cliente, escenario)
    await cartera._facturar(cliente, c)

    async def enlace() -> dict[str, object]:
        respuesta = await cliente.post(
            "/api/v1/cartera/pagos/wompi",
            headers=c.residente.encabezados(c.id),
            json={"unidadId": str(c.unidad)},
        )
        assert respuesta.status_code == 201, respuesta.text
        cuerpo: dict[str, object] = respuesta.json()
        return cuerpo

    primero = await enlace()
    segundo = await enlace()
    assert segundo["pago"]["id"] == primero["pago"]["id"]  # type: ignore[index]
    assert (segundo["url"], segundo["expira"]) == (primero["url"], primero["expira"])
    pendientes = "SELECT count(*) FROM pagos_cuota WHERE unidad_id = %s AND estado = %s"
    assert escenario.consultar(pendientes, (c.unidad, "PENDIENTE_PASARELA")) == 1
    # Pasados 30 minutos se crea otro.
    escenario.consultar(
        "UPDATE pagos_cuota SET creado_en = now() - interval '31 minutes' WHERE id = %s "
        "RETURNING id",
        (primero["pago"]["id"],),  # type: ignore[index]
    )
    tercero = await enlace()
    assert tercero["pago"]["id"] != primero["pago"]["id"]  # type: ignore[index]
    # Con una transacción en curso en ese enlace, no se abre otro checkout.
    escenario.consultar(
        "UPDATE pagos_cuota SET id_externo = 'tx-en-curso' WHERE id = %s RETURNING id",
        (tercero["pago"]["id"],),  # type: ignore[index]
    )
    respuesta = await cliente.post(
        "/api/v1/cartera/pagos/wompi",
        headers=c.residente.encabezados(c.id),
        json={"unidadId": str(c.unidad)},
    )
    assert respuesta.status_code == 409, respuesta.text
    assert respuesta.json()["codigo"] == "PAGO_EN_PROCESO"


# -- 8. Certificados: los órganos de control leen pero no solicitan ---------------------------


async def test_consejo_y_auditor_no_solicitan_certificados_pero_los_leen(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    c = await cartera._conjunto(cliente, escenario)
    consejero = escenario.con_consentimiento(escenario.persona(mfa=True), c.politica)
    escenario.consejero(consejero, c.id, c.super_admin)
    auditor = escenario.con_consentimiento(escenario.persona(mfa=True), c.politica)
    escenario.membresia(auditor, c.id, Rol.AUDITOR)
    del_residente = await cliente.post(
        "/api/v1/cartera/certificados",
        headers=c.residente.encabezados(c.id),
        json={"unidadId": str(c.unidad), "tipo": "CERTIFICADO_DEUDA"},
    )
    assert del_residente.status_code == 201, del_residente.text
    for persona in (consejero, auditor):
        for unidad in (c.unidad, c.unidad_vecino):
            respuesta = await cliente.post(
                "/api/v1/cartera/certificados",
                headers=persona.encabezados(c.id),
                json={"unidadId": str(unidad), "tipo": "CERTIFICADO_DEUDA"},
            )
            assert respuesta.status_code == 403, respuesta.text
        lista = await cliente.get("/api/v1/cartera/certificados", headers=persona.encabezados(c.id))
        assert [x["id"] for x in lista.json()] == [del_residente.json()["id"]]
    # La administración sí solicita para cualquier unidad.
    del_admin = await cliente.post(
        "/api/v1/cartera/certificados",
        headers=c.admin.encabezados(c.id),
        json={"unidadId": str(c.unidad_vecino), "tipo": "CERTIFICADO_DEUDA"},
    )
    assert del_admin.status_code == 201, del_admin.text


# -- 9. El guarda no consulta la cartera ------------------------------------------------------


async def test_guarda_recibe_403_en_la_cartera_sin_acceso_sensible(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    c = await cartera._conjunto(cliente, escenario)
    guarda = escenario.con_consentimiento(escenario.persona(), c.politica)
    escenario.membresia(guarda, c.id, Rol.GUARD)
    for ruta in (
        "/api/v1/cartera/cuentas",
        "/api/v1/cartera/pagos",
        "/api/v1/cartera/certificados",
    ):
        respuesta = await cliente.get(ruta, headers=guarda.encabezados(c.id))
        assert respuesta.status_code == 403, (ruta, respuesta.text)
        con_unidad = await cliente.get(
            ruta, headers=guarda.encabezados(c.id), params={"unidadId": str(c.unidad)}
        )
        assert con_unidad.status_code == 403, (ruta, con_unidad.text)
    accesos = escenario.consultar(
        "SELECT count(*) FROM accesos_datos_sensibles WHERE usuario_id = %s", (guarda.id,)
    )
    assert accesos == 0
