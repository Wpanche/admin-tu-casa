"""Privacidad y permisos entre ocupantes (hallazgos del QA de arrendatario y residente).

- Retiro de copropietarios: el que no reside no saca al que vive en la unidad; la cuenta solo
  se deshabilita si no le queda otra membresía; el retiro queda en la auditoría.
- El arriendo no empieza más de 60 días antes de hoy ni dura más de 10 años.
- El residente no ve visitas, correspondencia, trasteos ni mascotas del ocupante anterior, ni
  los códigos de visitas que ya no sirven.
- Fin del arriendo: el trasteo de salida sigue en pie; se cancelan las reservas sin pago, se
  revocan los poderes y se dan de baja las mascotas del arriendo; no se agenda nada para
  después del último día.
- El arrendatario no ve el correo ni la cuenta del propietario, y si su arriendo terminó se le
  dice desde cuándo.
"""

from datetime import UTC, date, datetime, timedelta
from uuid import UUID

import httpx

from app.api.deps import Dependencias
from app.domain.enums import Rol, TipoResidente
from app.main import ejecutar_tareas_periodicas
from tests.api.test_asambleas import _convocatoria, _copropiedad, _Reloj, reloj  # noqa: F401
from tests.api.test_cartera import _hoy
from tests.api.test_comunidad import Conjunto, _reserva, _zonas
from tests.api.test_comunidad import _conjunto as _conjunto_comunidad
from tests.api.test_porteria import _configurar_porteria
from tests.conftest import Escenario, Persona
from tests.dobles import ProveedorIdentidadEnMemoria


def _politica(escenario: Escenario) -> UUID:
    return UUID(
        str(
            escenario.consultar(
                "SELECT id FROM politicas_datos ORDER BY vigente_desde DESC LIMIT 1", ()
            )
        )
    )


def _arrendatario(
    escenario: Escenario, c: Conjunto, unidad: UUID, *, inicio: int = 0, fin: int = 365
) -> tuple[Persona, UUID]:
    """Arrendatario con su periodo relativo a hoy (en días)."""
    p = escenario.con_consentimiento(escenario.persona(), _politica(escenario))
    m = escenario.consultar(
        "INSERT INTO membresias (usuario_id, conjunto_id, unidad_id, rol, tipo_residente, "
        "reside_en_unidad, fecha_inicio, fecha_fin) VALUES (%s, %s, %s, 'RESIDENT', "
        "'ARRENDATARIO', true, current_date + %s, current_date + %s) RETURNING id",
        (p.id, c.id, unidad, inicio, fin),
    )
    return p, UUID(str(m))


def _membresia_de(escenario: Escenario, persona: Persona, conjunto: UUID) -> UUID:
    return UUID(
        str(
            escenario.consultar(
                "SELECT id FROM membresias WHERE usuario_id = %s AND conjunto_id = %s",
                (persona.id, conjunto),
            )
        )
    )


def _visita(unidad: UUID, inicio: datetime, fin: datetime) -> dict[str, object]:
    return {
        "unidadId": str(unidad),
        "nombreVisitante": "Visitante Uno",
        "documentoVisitante": "1020304050",
        "telefonoVisitante": "3001234567",
        "fechaInicio": inicio.isoformat(),
        "fechaFin": fin.isoformat(),
        "avisoPrivacidadInformado": True,
    }


def _trasteo(unidad: UUID, dia: date, tipo: str) -> dict[str, object]:
    return {
        "unidadId": str(unidad),
        "tipo": tipo,
        "fecha": dia.isoformat(),
        "horaInicio": "08:00" if tipo == "SALIDA" else "13:00",
        "horaFin": "12:00" if tipo == "SALIDA" else "17:00",
        "placaVehiculo": "TRK321",
        "personal": [{"nombre": "Operario Uno", "documento": "1111111"}],
    }


async def _trasteos_libres(cliente: httpx.AsyncClient, escenario: Escenario, c: Conjunto) -> None:
    """Trasteos todos los días, a cualquier hora y sin aprobación."""
    escenario.consultar(
        "UPDATE conjuntos SET etapa = 'CONFIGURACION_INICIAL' WHERE id = %s RETURNING id", (c.id,)
    )
    respuesta = await _configurar_porteria(
        cliente,
        c.admin,
        c.id,
        {
            "trasteo_hora_inicio": "00:00",
            "trasteo_hora_fin": "23:30",
            "trasteo_dias": [1, 2, 3, 4, 5, 6, 7],
            "trasteo_requiere_aprobacion": False,
        },
    )
    assert respuesta.status_code == 201, respuesta.text
    escenario.en_operacion(c.id)


# -- retiro de copropietarios ------------------------------------------------------------------


async def test_copropietario_no_residente_no_retira_al_que_vive_en_la_unidad(
    cliente: httpx.AsyncClient, escenario: Escenario, identidad: ProveedorIdentidadEnMemoria
) -> None:
    c = await _conjunto_comunidad(cliente, escenario)
    # Segundo propietario de la unidad 101, que no vive en ella.
    otro = escenario.con_consentimiento(escenario.persona(), _politica(escenario))
    escenario.membresia(otro, c.id, Rol.RESIDENT, c.unidad, TipoResidente.PROPIETARIO)
    escenario.consultar(
        "UPDATE membresias SET reside_en_unidad = false WHERE usuario_id = %s RETURNING id",
        (otro.id,),
    )
    m_residente = _membresia_de(escenario, c.residente, c.id)
    m_otro = _membresia_de(escenario, otro, c.id)

    no = await cliente.post(
        f"/api/v1/ocupantes/{m_residente}/terminar", headers=otro.encabezados(c.id)
    )
    assert no.status_code == 403, no.text
    assert no.json()["codigo"] == "SIN_PERMISO"
    assert "administración" in no.json()["mensaje"]
    assert escenario.consultar("SELECT activo FROM membresias WHERE id = %s", (m_residente,))

    # El que vive en la unidad sí retira al copropietario que no vive en ella; queda en la
    # auditoría con quién lo hizo y con qué calidad.
    si = await cliente.post(
        f"/api/v1/ocupantes/{m_otro}/terminar", headers=c.residente.encabezados(c.id)
    )
    assert si.status_code == 204, si.text
    auditoria = escenario.consultar(
        "SELECT json_build_object('usuario', usuario_id, 'datos', datos) FROM audit_log "
        "WHERE accion = 'TERMINAR_OCUPANTE' AND entidad_id = %s",
        (str(m_otro),),
    )
    assert auditoria["usuario"] == str(c.residente.id)
    assert auditoria["datos"]["retiradoPor"] == "COPROPIETARIO"
    assert auditoria["datos"]["usuarioId"] == str(otro.id)
    # Sin otra membresía, su cuenta queda inactiva: solo conserva el ingreso a «Mis datos».
    assert escenario.consultar("SELECT activo FROM usuarios WHERE id = %s", (otro.id,)) is False
    assert ("cerrar_sesiones", otro.sub) in identidad.llamadas


async def test_administracion_retira_al_copropietario_residente(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    c = await _conjunto_comunidad(cliente, escenario)
    otro = escenario.con_consentimiento(escenario.persona(), _politica(escenario))
    escenario.membresia(otro, c.id, Rol.RESIDENT, c.unidad, TipoResidente.PROPIETARIO)
    m_residente = _membresia_de(escenario, c.residente, c.id)
    r = await cliente.post(
        f"/api/v1/ocupantes/{m_residente}/terminar", headers=c.admin.encabezados(c.id)
    )
    assert r.status_code == 204, r.text
    retirado_por = escenario.consultar(
        "SELECT datos->>'retiradoPor' FROM audit_log "
        "WHERE accion = 'TERMINAR_OCUPANTE' AND entidad_id = %s",
        (str(m_residente),),
    )
    assert retirado_por == "ADMINISTRACION"


async def test_retiro_no_deshabilita_la_cuenta_si_tiene_otra_membresia(
    cliente: httpx.AsyncClient, escenario: Escenario, identidad: ProveedorIdentidadEnMemoria
) -> None:
    c = await _conjunto_comunidad(cliente, escenario)
    otro = escenario.con_consentimiento(escenario.persona(), _politica(escenario))
    escenario.membresia(otro, c.id, Rol.RESIDENT, c.unidad, TipoResidente.PROPIETARIO)
    # La misma persona es propietaria en otro conjunto.
    otro_conjunto = escenario.conjunto(c.admin)
    otra_unidad = escenario.unidad(otro_conjunto, "501")
    escenario.membresia(otro, otro_conjunto, Rol.RESIDENT, otra_unidad, TipoResidente.PROPIETARIO)

    r = await cliente.post(
        f"/api/v1/ocupantes/{_membresia_de(escenario, otro, c.id)}/terminar",
        headers=c.residente.encabezados(c.id),
    )
    assert r.status_code == 204, r.text
    assert escenario.consultar("SELECT activo FROM usuarios WHERE id = %s", (otro.id,)) is True
    assert identidad.cuentas[otro.sub].habilitada is True
    sigue = await cliente.get("/api/v1/me", headers=otro.encabezados())
    assert sigue.status_code == 200, sigue.text
    assert [m["conjuntoId"] for m in sigue.json()["membresias"]] == [str(otro_conjunto)]


# -- periodo del arriendo ----------------------------------------------------------------------


async def test_arriendo_con_inicio_muy_antiguo_o_demasiado_largo(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    c = await _conjunto_comunidad(cliente, escenario)
    url = f"/api/v1/unidades/{c.unidad_no_residente}/ocupantes"
    hoy = _hoy()

    def arriendo(correo: str, inicio: date, fin: date) -> dict[str, object]:
        return {
            "email": f"{correo}@pruebas.example.com",
            "nombreCompleto": "Arrendatario",
            "tipo": "ARRENDATARIO",
            "fechaInicio": inicio.isoformat(),
            "fechaFin": fin.isoformat(),
        }

    for quien in (c.propietario_no_residente, c.admin):
        antiguo = await cliente.post(
            url,
            headers=quien.encabezados(c.id),
            json=arriendo("antiguo", hoy - timedelta(days=61), hoy + timedelta(days=300)),
        )
        assert antiguo.status_code == 422, antiguo.text
        assert antiguo.json()["codigo"] == "FECHA_INICIO_MUY_ANTIGUA"
        assert (hoy - timedelta(days=60)).strftime("%d/%m/%Y") in antiguo.json()["mensaje"]
    largo = await cliente.post(
        url,
        headers=c.propietario_no_residente.encabezados(c.id),
        json=arriendo("largo", hoy, date(hoy.year + 10, hoy.month, 28) + timedelta(days=4)),
    )
    assert largo.status_code == 422, largo.text
    assert largo.json()["codigo"] == "PERIODO_MUY_LARGO"
    # En el límite se acepta.
    valido = await cliente.post(
        url,
        headers=c.propietario_no_residente.encabezados(c.id),
        json=arriendo("valido", hoy - timedelta(days=60), hoy + timedelta(days=365)),
    )
    assert valido.status_code == 201, valido.text


# -- historial del ocupante anterior ----------------------------------------------------------


async def test_nuevo_arrendatario_no_ve_el_historial_del_anterior(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    c = await _conjunto_comunidad(cliente, escenario)
    await _trasteos_libres(cliente, escenario, c)
    unidad = c.unidad_no_residente
    viejo, viejo_id = _arrendatario(escenario, c, unidad, inicio=-200, fin=30)
    hv = viejo.encabezados(c.id)
    ahora = datetime.now(UTC)
    visita = await cliente.post(
        "/api/v1/visitas", headers=hv, json=_visita(unidad, ahora, ahora + timedelta(hours=2))
    )
    assert visita.status_code == 201, visita.text
    corr = await cliente.post(
        "/api/v1/correspondencia",
        headers=c.guarda.encabezados(c.id),
        data={"unidadId": str(unidad), "tipo": "PAQUETE", "remitente": "Clínica XYZ"},
    )
    assert corr.status_code == 201, corr.text
    mascota = await cliente.post(
        f"/api/v1/unidades/{unidad}/mascotas",
        headers=hv,
        json={"nombre": "Michi", "especie": "Gato"},
    )
    assert mascota.status_code == 201, mascota.text
    trasteo = await cliente.post(
        "/api/v1/trasteos", headers=hv, json=_trasteo(unidad, _hoy() + timedelta(days=3), "SALIDA")
    )
    assert trasteo.status_code == 201, trasteo.text
    # Todo eso ocurrió hace 100 días.
    for tabla, columna, id_ in (
        ("autorizaciones_visita", "creada_en", visita.json()["id"]),
        ("correspondencia", "fecha_recepcion", corr.json()["id"]),
        ("mascotas", "creado_en", mascota.json()["id"]),
        ("trasteos", "creado_en", trasteo.json()["id"]),
    ):
        escenario.consultar(
            f"UPDATE {tabla} SET {columna} = {columna} - interval '100 days' "  # noqa: S608
            "WHERE id = %s RETURNING id",
            (id_,),
        )
    # El arriendo viejo termina por fecha (la mascota, de hace 100 días, es de antes de que la
    # base registrara su arriendo; aquí solo importa quién la ve).
    escenario.consultar(
        "UPDATE membresias SET activo = false, fecha_fin = current_date - 1, "
        "terminada_en = now() WHERE id = %s RETURNING id",
        (viejo_id,),
    )
    nuevo, _ = _arrendatario(escenario, c, unidad)
    hn = nuevo.encabezados(c.id)

    vis = await cliente.get("/api/v1/visitas", headers=hn, params={"unidad_id": str(unidad)})
    assert vis.status_code == 200, vis.text
    assert vis.json() == []
    detalle = await cliente.get(f"/api/v1/visitas/{visita.json()['id']}", headers=hn)
    assert detalle.status_code == 404
    correspondencia = await cliente.get("/api/v1/correspondencia", headers=hn)
    assert correspondencia.json() == []
    foto = await cliente.get(f"/api/v1/correspondencia/{corr.json()['id']}/foto", headers=hn)
    assert foto.status_code == 404
    trasteos = await cliente.get("/api/v1/trasteos", headers=hn)
    assert trasteos.json() == []
    otro_trasteo = await cliente.get(f"/api/v1/trasteos/{trasteo.json()['id']}", headers=hn)
    assert otro_trasteo.status_code == 404
    mascotas = await cliente.get("/api/v1/mascotas", headers=hn, params={"unidad_id": str(unidad)})
    assert mascotas.json() == []
    editar = await cliente.put(
        f"/api/v1/mascotas/{mascota.json()['id']}",
        headers=hn,
        json={"nombre": "Otro", "especie": "Gato"},
    )
    assert editar.status_code == 404

    # Lo suyo sí lo ve.
    propia = await cliente.post(
        "/api/v1/visitas", headers=hn, json=_visita(unidad, ahora, ahora + timedelta(hours=2))
    )
    assert propia.status_code == 201, propia.text
    vis = await cliente.get("/api/v1/visitas", headers=hn, params={"unidad_id": str(unidad)})
    assert [v["id"] for v in vis.json()] == [propia.json()["id"]]

    # El propietario ve todo el historial de su unidad; la administración y la portería, todo.
    ma = await cliente.get(
        "/api/v1/mascotas",
        headers=c.propietario_no_residente.encabezados(c.id),
        params={"unidad_id": str(unidad)},
    )
    assert [m["id"] for m in ma.json()] == [mascota.json()["id"]]
    admin = c.admin.encabezados(c.id)
    assert any(
        x["id"] == corr.json()["id"]
        for x in (await cliente.get("/api/v1/correspondencia", headers=admin)).json()
    )
    assert any(
        x["id"] == trasteo.json()["id"]
        for x in (await cliente.get("/api/v1/trasteos", headers=admin)).json()
    )
    guarda = c.guarda.encabezados(c.id)
    assert any(
        x["id"] == corr.json()["id"]
        for x in (await cliente.get("/api/v1/correspondencia", headers=guarda)).json()
    )


async def test_codigos_de_visitas_canceladas_o_vencidas_no_se_devuelven(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    c = await _conjunto_comunidad(cliente, escenario)
    h = c.residente.encabezados(c.id)
    ahora = datetime.now(UTC)
    vigente = await cliente.post(
        "/api/v1/visitas", headers=h, json=_visita(c.unidad, ahora, ahora + timedelta(hours=2))
    )
    assert vigente.status_code == 201, vigente.text
    assert vigente.json()["codigoQr"] and vigente.json()["codigoCorto"]
    cancelada = await cliente.post(
        "/api/v1/visitas", headers=h, json=_visita(c.unidad, ahora, ahora + timedelta(hours=3))
    )
    assert (
        await cliente.post(f"/api/v1/visitas/{cancelada.json()['id']}/cancelar", headers=h)
    ).status_code == 204
    vencida = await cliente.post(
        "/api/v1/visitas", headers=h, json=_visita(c.unidad, ahora, ahora + timedelta(hours=1))
    )
    escenario.consultar(
        "UPDATE autorizaciones_visita SET fecha_inicio = now() - interval '3 hours', "
        "fecha_fin = now() - interval '2 hours' WHERE id = %s RETURNING id",
        (vencida.json()["id"],),
    )

    lista = await cliente.get("/api/v1/visitas", headers=h, params={"unidad_id": str(c.unidad)})
    por_id = {v["id"]: v for v in lista.json()}
    assert por_id[vigente.json()["id"]]["codigoQr"] == vigente.json()["codigoQr"]
    for visita in (cancelada, vencida):
        assert por_id[visita.json()["id"]]["codigoQr"] is None
        assert por_id[visita.json()["id"]]["codigoCorto"] is None
        detalle = await cliente.get(f"/api/v1/visitas/{visita.json()['id']}", headers=h)
        assert detalle.json()["codigoQr"] is None
        assert detalle.json()["codigoCorto"] is None


# -- fin del arriendo -------------------------------------------------------------------------


async def test_terminar_arriendo_conserva_la_salida_y_cancela_lo_demas(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    c = await _conjunto_comunidad(cliente, escenario)
    await _trasteos_libres(cliente, escenario, c)
    unidad = c.unidad_no_residente
    t, t_id = _arrendatario(escenario, c, unidad, inicio=-50, fin=30)
    h = t.encabezados(c.id)
    zonas = await _zonas(cliente, c)
    dia = _hoy() + timedelta(days=5)
    sin_pago = await cliente.post(
        "/api/v1/reservas",
        headers=h,
        json=_reserva(zonas["Zona BBQ"], unidad, dia, "10:00", "12:00"),
    )
    assert sin_pago.status_code == 201, sin_pago.text
    pagada = await cliente.post(
        "/api/v1/reservas",
        headers=h,
        json=_reserva(zonas["Zona BBQ"], unidad, dia, "14:00", "16:00"),
    )
    assert pagada.status_code == 201, pagada.text
    # Esta ya tiene el alquiler recaudado: la decide la administración.
    escenario.consultar(
        "UPDATE reservas_zona SET valor = 150000, pagada_en = now() WHERE id = %s RETURNING id",
        (pagada.json()["id"],),
    )
    salida = await cliente.post("/api/v1/trasteos", headers=h, json=_trasteo(unidad, dia, "SALIDA"))
    assert salida.status_code == 201, salida.text
    entrada = await cliente.post(
        "/api/v1/trasteos", headers=h, json=_trasteo(unidad, dia, "ENTRADA")
    )
    assert entrada.status_code == 201, entrada.text
    del_arriendo = await cliente.post(
        f"/api/v1/unidades/{unidad}/mascotas",
        headers=h,
        json={"nombre": "Firulais", "especie": "Perro"},
    )
    assert del_arriendo.status_code == 201, del_arriendo.text
    # Una mascota registrada antes del arriendo (del propietario) no es del hogar que sale.
    anterior = await cliente.post(
        f"/api/v1/unidades/{unidad}/mascotas",
        headers=c.admin.encabezados(c.id),
        json={"nombre": "Lola", "especie": "Gata"},
    )
    escenario.consultar(
        "UPDATE mascotas SET creado_en = now() - interval '90 days' WHERE id = %s RETURNING id",
        (anterior.json()["id"],),
    )

    fin = await cliente.post(
        f"/api/v1/ocupantes/{t_id}/terminar",
        headers=c.propietario_no_residente.encabezados(c.id),
    )
    assert fin.status_code == 204, fin.text

    def valor(sql: str, id_: str) -> object:
        return escenario.consultar(sql, (id_,))

    estado_trasteo = "SELECT estado FROM trasteos WHERE id = %s"
    assert valor(estado_trasteo, salida.json()["id"]) == "APROBADO"
    assert valor(estado_trasteo, entrada.json()["id"]) == "CANCELADO"
    estado_reserva = "SELECT estado FROM reservas_zona WHERE id = %s"
    assert valor(estado_reserva, sin_pago.json()["id"]) == "CANCELADA"
    assert valor(estado_reserva, pagada.json()["id"]) == "CONFIRMADA"
    activa = "SELECT activa FROM mascotas WHERE id = %s"
    assert valor(activa, del_arriendo.json()["id"]) is False
    assert valor(activa, anterior.json()["id"]) is True
    # La portería sigue viendo la mudanza de salida ese día.
    trasteos = await cliente.get(
        "/api/v1/trasteos", headers=c.guarda.encabezados(c.id), params={"fecha": dia.isoformat()}
    )
    assert [x["id"] for x in trasteos.json() if x["estado"] == "APROBADO"] == [salida.json()["id"]]


async def test_cierre_automatico_conserva_el_trasteo_de_salida(
    cliente: httpx.AsyncClient, escenario: Escenario, dependencias: Dependencias
) -> None:
    c = await _conjunto_comunidad(cliente, escenario)
    await _trasteos_libres(cliente, escenario, c)
    unidad = c.unidad_no_residente
    t, t_id = _arrendatario(escenario, c, unidad, inicio=-50, fin=2)
    salida = await cliente.post(
        "/api/v1/trasteos",
        headers=t.encabezados(c.id),
        json=_trasteo(unidad, _hoy() + timedelta(days=1), "SALIDA"),
    )
    assert salida.status_code == 201, salida.text
    # El arriendo venció ayer y la tarea periódica lo cierra.
    escenario.consultar(
        "UPDATE membresias SET fecha_fin = current_date - 1 WHERE id = %s RETURNING id", (t_id,)
    )
    await ejecutar_tareas_periodicas(dependencias)
    assert escenario.consultar("SELECT activo FROM membresias WHERE id = %s", (t_id,)) is False
    estado = escenario.consultar(
        "SELECT estado FROM trasteos WHERE id = %s", (salida.json()["id"],)
    )
    assert estado == "APROBADO"


async def test_terminar_arriendo_revoca_los_poderes(
    cliente: httpx.AsyncClient,
    escenario: Escenario,
    reloj: _Reloj,  # noqa: F811
) -> None:
    c = _copropiedad(escenario)
    a = (
        await cliente.post("/api/v1/asambleas", headers=c.de(c.admin), json=_convocatoria(reloj))
    ).json()
    poder = await cliente.post(
        f"/api/v1/asambleas/{a['id']}/poderes",
        headers=c.de(c.propietarios["104"]),
        json={
            "unidadId": str(c.unidades["104"]),
            "apoderadoNombre": "Inquilino 104",
            "apoderadoDocumento": "80123456",
            "apoderadoCorreo": c.arrendatario.email,
        },
    )
    assert poder.status_code == 201, poder.text
    # Un poder de otra unidad a otra persona no se toca.
    ajeno = await cliente.post(
        f"/api/v1/asambleas/{a['id']}/poderes",
        headers=c.de(c.propietarios["101"]),
        json={
            "unidadId": str(c.unidades["101"]),
            "apoderadoNombre": "Vecino 102",
            "apoderadoDocumento": "80999888",
            "apoderadoCorreo": c.propietarios["102"].email,
        },
    )
    assert ajeno.status_code == 201, ajeno.text
    m = _membresia_de(escenario, c.arrendatario, c.id)
    fin = await cliente.post(f"/api/v1/ocupantes/{m}/terminar", headers=c.de(c.propietarios["104"]))
    assert fin.status_code == 204, fin.text
    revocado = "SELECT revocado_en IS NOT NULL FROM poderes_asamblea WHERE id = %s"
    assert escenario.consultar(revocado, (poder.json()["id"],)) is True
    assert escenario.consultar(revocado, (ajeno.json()["id"],)) is False
    motivo = escenario.consultar(
        "SELECT datos->>'motivo' FROM audit_log WHERE accion = 'PODER_REVOCADO' "
        "AND entidad_id = %s",
        (poder.json()["id"],),
    )
    assert motivo == "SALIDA_DE_LA_UNIDAD"
    # El propietario puede otorgar un poder nuevo para su unidad.
    otro = await cliente.post(
        f"/api/v1/asambleas/{a['id']}/poderes",
        headers=c.de(c.propietarios["104"]),
        json={
            "unidadId": str(c.unidades["104"]),
            "apoderadoNombre": "Vecina 103",
            "apoderadoDocumento": "80777666",
            "apoderadoCorreo": c.propietarios["103"].email,
        },
    )
    assert otro.status_code == 201, otro.text


async def test_no_se_agenda_nada_despues_del_fin_del_arriendo(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    c = await _conjunto_comunidad(cliente, escenario)
    unidad = c.unidad_no_residente
    t, _ = _arrendatario(escenario, c, unidad, inicio=-60, fin=2)
    h = t.encabezados(c.id)
    fin = (_hoy() + timedelta(days=2)).strftime("%d/%m/%Y")
    zonas = await _zonas(cliente, c)
    reserva = await cliente.post(
        "/api/v1/reservas",
        headers=h,
        json=_reserva(zonas["Zona BBQ"], unidad, _hoy() + timedelta(days=10), "10:00", "12:00"),
    )
    assert reserva.status_code == 422, reserva.text
    assert reserva.json()["codigo"] == "FECHA_POSTERIOR_AL_ARRIENDO"
    assert f"Tu arriendo termina el {fin}" in reserva.json()["mensaje"]
    inicio = datetime.now(UTC) + timedelta(days=4)
    visita = await cliente.post(
        "/api/v1/visitas", headers=h, json=_visita(unidad, inicio, inicio + timedelta(hours=2))
    )
    assert visita.status_code == 422, visita.text
    assert visita.json()["codigo"] == "FECHA_POSTERIOR_AL_ARRIENDO"
    assert f"Tu arriendo termina el {fin}" in visita.json()["mensaje"]
    # Hasta el último día sí.
    dentro = await cliente.post(
        "/api/v1/reservas",
        headers=h,
        json=_reserva(zonas["Zona BBQ"], unidad, _hoy() + timedelta(days=2), "10:00", "12:00"),
    )
    assert dentro.status_code == 201, dentro.text
    ahora = datetime.now(UTC)
    hoy = await cliente.post(
        "/api/v1/visitas", headers=h, json=_visita(unidad, ahora, ahora + timedelta(hours=2))
    )
    assert hoy.status_code == 201, hoy.text


# -- lo que ve el arrendatario -----------------------------------------------------------------


async def test_arrendatario_no_ve_correo_ni_cuenta_del_propietario(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    c = await _conjunto_comunidad(cliente, escenario)
    unidad = c.unidad_no_residente
    t, _ = _arrendatario(escenario, c, unidad)
    url = f"/api/v1/unidades/{unidad}/ocupantes"

    vistos = (await cliente.get(url, headers=t.encabezados(c.id))).json()
    dueno = next(o for o in vistos if o["tipoResidente"] == "PROPIETARIO")
    assert dueno["nombreCompleto"]
    assert dueno["email"] is None
    assert dueno["cuentaActiva"] is None
    assert dueno["correoSuprimido"] is None
    propio = next(o for o in vistos if o["tipoResidente"] == "ARRENDATARIO")
    assert propio["email"] == t.email
    assert propio["cuentaActiva"] is True

    # El propietario tampoco ve el correo del arrendatario; la administración ve todo.
    del_dueno = (
        await cliente.get(url, headers=c.propietario_no_residente.encabezados(c.id))
    ).json()
    assert next(o for o in del_dueno if o["tipoResidente"] == "ARRENDATARIO")["email"] is None
    admin = (await cliente.get(url, headers=c.admin.encabezados(c.id))).json()
    assert {o["email"] for o in admin} == {t.email, c.propietario_no_residente.email}
    assert all(o["cuentaActiva"] is True for o in admin)


async def test_arrendatario_vencido_recibe_arriendo_terminado(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    c = await _conjunto_comunidad(cliente, escenario)
    # Venció ayer y la tarea periódica aún no lo cierra.
    t, _ = _arrendatario(escenario, c, c.unidad_no_residente, inicio=-30, fin=-1)
    ayer = _hoy() - timedelta(days=1)
    r = await cliente.get("/api/v1/reservas", headers=t.encabezados(c.id))
    assert r.status_code == 403, r.text
    assert r.json()["codigo"] == "ARRIENDO_TERMINADO"
    assert f"terminó el {ayer:%d/%m/%Y}" in r.json()["mensaje"]
    perfil = await cliente.get("/api/v1/me", headers=t.encabezados())
    assert perfil.status_code == 200, perfil.text
    assert perfil.json()["membresias"] == []
    assert perfil.json()["arriendoTerminadoEl"] == ayer.isoformat()

    # A quien nunca estuvo en el conjunto, el error de siempre (no revela que existe).
    extrano = escenario.con_consentimiento(escenario.persona(), _politica(escenario))
    r = await cliente.get("/api/v1/reservas", headers=extrano.encabezados(c.id))
    assert r.status_code == 404
    assert r.json()["codigo"] == "CONJUNTO_NO_ENCONTRADO"
    assert (await cliente.get("/api/v1/me", headers=extrano.encabezados())).json()[
        "arriendoTerminadoEl"
    ] is None
