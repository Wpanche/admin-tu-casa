"""Fin del arriendo (hallazgos del QA de arrendatario, prioridad 4).

- Al terminar el arriendo salen los vehículos registrados durante él (aunque los registrara la
  administración), dejan el sorteo de parqueaderos y su celda asignada queda libre, con la
  asignación cerrada en el historial. Un compromiso de sorteo con un vehículo dado de baja ya no
  se ejecuta.
- El trasteo de entrada de un arriendo que aún no empieza lo agendan, a nombre del arrendatario,
  la administración o un propietario de la unidad; él lo ve cuando empieza su arriendo.
- El propietario o la administración prorrogan el arriendo (con su hogar), con auditoría.
- Unos días antes del fin, el arrendatario, el propietario y la administración reciben un aviso,
  una sola vez por cada fecha de fin.
- El ex arrendatario conserva el ingreso a «Mis datos», sin acceso al conjunto.
"""

from datetime import timedelta
from uuid import UUID

import httpx

from app.api.deps import Dependencias
from app.application.residentes import DIAS_AVISO_FIN_ARRIENDO
from app.application.trasteos import DIAS_TRASTEO_ANTES_DEL_ARRIENDO
from app.domain.enums import Rol, TipoResidente
from app.main import ejecutar_tareas_periodicas
from tests.api.test_cartera import _hoy
from tests.api.test_comunidad import _conjunto as _conjunto_comunidad
from tests.api.test_parqueaderos import _conjunto as _conjunto_parqueaderos
from tests.api.test_parqueaderos import inscribir_vehiculo
from tests.api.test_qa_privacidad import (
    _arrendatario,
    _politica,
    _trasteo,
    _trasteos_libres,
)
from tests.conftest import Escenario, Persona
from tests.dobles import ProveedorIdentidadEnMemoria

COMPROMISOS = "/api/v1/parqueaderos/sorteos/compromisos"


def _arriendo_sql(
    escenario: Escenario, conjunto: UUID, unidad: UUID, *, inicio: int, fin: int
) -> tuple[Persona, UUID]:
    p = escenario.con_consentimiento(escenario.persona(), _politica(escenario))
    m = escenario.consultar(
        "INSERT INTO membresias (usuario_id, conjunto_id, unidad_id, rol, tipo_residente, "
        "reside_en_unidad, fecha_inicio, fecha_fin) VALUES (%s, %s, %s, 'RESIDENT', "
        "'ARRENDATARIO', true, current_date + %s, current_date + %s) RETURNING id",
        (p.id, conjunto, unidad, inicio, fin),
    )
    return p, UUID(str(m))


# -- vehículos y celdas ------------------------------------------------------------------------


async def test_terminar_arriendo_retira_vehiculos_y_libera_su_celda(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    c = await _conjunto_parqueaderos(cliente, escenario)
    admin = c.admin.encabezados(c.id)
    unidad = c.unidad_vecino
    _, t_id = _arriendo_sql(escenario, c.id, unidad, inicio=-50, fin=30)
    # Del propietario, registrado antes del arriendo: no es del hogar que sale.
    anterior = await inscribir_vehiculo(cliente, admin, unidad, "ANT101")
    escenario.consultar(
        "UPDATE vehiculos SET creado_en = now() - interval '90 days', "
        "solicita_parqueadero = false WHERE id = %s RETURNING id",
        (anterior,),
    )
    # Del arrendatario, aunque lo registró la administración: inscrito al sorteo y con celda.
    del_arriendo = await inscribir_vehiculo(cliente, admin, unidad, "FIN101")
    asignada = await cliente.put(
        f"/api/v1/parqueaderos/celdas/{c.celdas['C-01']}/asignacion",
        headers=admin,
        json={"unidadId": str(unidad), "vehiculoId": del_arriendo},
    )
    assert asignada.status_code == 200, asignada.text
    # Compromiso de sorteo publicado con ese vehículo en la lista.
    compromiso = await cliente.post(
        COMPROMISOS,
        headers=admin,
        json={
            "celdaIds": [str(c.celdas["C-02"])],
            "vigenciaHasta": (_hoy() + timedelta(days=365)).isoformat(),
        },
    )
    assert compromiso.status_code == 201, compromiso.text
    assert del_arriendo in compromiso.json()["participantes"]

    fin = await cliente.post(
        f"/api/v1/ocupantes/{t_id}/terminar", headers=c.vecino.encabezados(c.id)
    )
    assert fin.status_code == 204, fin.text

    vehiculo = escenario.consultar(
        "SELECT json_build_object('activo', activo, 'solicita', solicita_parqueadero) "
        "FROM vehiculos WHERE id = %s",
        (del_arriendo,),
    )
    assert vehiculo == {"activo": False, "solicita": False}
    assert escenario.consultar("SELECT activo FROM vehiculos WHERE id = %s", (anterior,)) is True
    # La celda queda libre; la asignación cerrada sigue en el historial.
    asignacion = escenario.consultar(
        "SELECT json_build_object('n', count(*), 'cerradas', count(fecha_fin)) "
        "FROM asignaciones_parqueadero WHERE parqueadero_id = %s",
        (c.celdas["C-01"],),
    )
    assert asignacion == {"n": 1, "cerradas": 1}
    vigentes = await cliente.get("/api/v1/parqueaderos/asignaciones", headers=admin)
    assert str(c.celdas["C-01"]) not in {
        a["parqueaderoId"] for a in vigentes.json()["asignaciones"]
    }
    motivos = escenario.consultar(
        "SELECT json_object_agg(accion, datos->>'motivo') FROM audit_log "
        "WHERE conjunto_id = %s AND accion IN ('RETIRAR_VEHICULO', 'LIBERAR_PARQUEADERO') "
        "AND (entidad_id = %s OR entidad_id = %s)",
        (c.id, del_arriendo, str(c.celdas["C-01"])),
    )
    assert motivos == {
        "RETIRAR_VEHICULO": "FIN_DEL_ARRIENDO",
        "LIBERAR_PARQUEADERO": "FIN_DEL_ARRIENDO",
    }
    # El vehículo dado de baja no puede ganar una celda: el compromiso ya no se ejecuta.
    ejecucion = await cliente.post(
        f"{COMPROMISOS}/{compromiso.json()['id']}/ejecucion", headers=admin
    )
    assert ejecucion.status_code == 409, ejecucion.text
    assert ejecucion.json()["codigo"] == "COMPROMISO_INVALIDO"
    assert "se dio de baja" in ejecucion.json()["mensaje"]


# -- trasteo de entrada ------------------------------------------------------------------------


async def test_trasteo_de_entrada_antes_del_inicio_a_nombre_del_arrendatario(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    c = await _conjunto_comunidad(cliente, escenario)
    await _trasteos_libres(cliente, escenario, c)
    unidad = c.unidad_no_residente
    inicio = 10
    t, t_id = _arriendo_sql(escenario, c.id, unidad, inicio=inicio, fin=365)
    propietario = c.propietario_no_residente.encabezados(c.id)
    primer_dia = inicio - DIAS_TRASTEO_ANTES_DEL_ARRIENDO

    muy_pronto = await cliente.post(
        "/api/v1/trasteos",
        headers=propietario,
        json=_trasteo(unidad, _hoy() + timedelta(days=primer_dia - 1), "ENTRADA"),
    )
    assert muy_pronto.status_code == 422, muy_pronto.text
    assert muy_pronto.json()["codigo"] == "FECHA_FUERA_DEL_ARRIENDO"
    del_propietario = await cliente.post(
        "/api/v1/trasteos",
        headers=propietario,
        json=_trasteo(unidad, _hoy() + timedelta(days=primer_dia), "ENTRADA"),
    )
    assert del_propietario.status_code == 201, del_propietario.text
    de_la_admin = await cliente.post(
        "/api/v1/trasteos",
        headers=c.admin.encabezados(c.id),
        json=_trasteo(unidad, _hoy() + timedelta(days=inicio), "ENTRADA"),
    )
    assert de_la_admin.status_code == 201, de_la_admin.text
    # Solo la entrada, y solo la unidad propia.
    salida = await cliente.post(
        "/api/v1/trasteos",
        headers=propietario,
        json=_trasteo(unidad, _hoy() + timedelta(days=inicio + 1), "SALIDA"),
    )
    assert (salida.status_code, salida.json()["codigo"]) == (403, "SOLO_RESIDENTES")
    ajeno = await cliente.post(
        "/api/v1/trasteos",
        headers=c.vecino.encabezados(c.id),
        json=_trasteo(unidad, _hoy() + timedelta(days=inicio + 1), "ENTRADA"),
    )
    assert (ajeno.status_code, ajeno.json()["codigo"]) == (403, "SOLO_RESIDENTES")

    ids = (del_propietario.json()["id"], de_la_admin.json()["id"])
    solicitantes = escenario.consultar(
        "SELECT array_agg(DISTINCT solicitado_por_id::text) FROM trasteos WHERE id = ANY(%s)",
        (list(ids),),
    )
    assert solicitantes == [str(t.id)]
    actores = escenario.consultar(
        "SELECT count(*) FROM audit_log WHERE accion = 'TRASTEO_A_NOMBRE_DEL_ARRENDATARIO' "
        "AND datos->>'arrendatario' = %s",
        (str(t.id),),
    )
    assert actores == 2

    # Cuando empieza su arriendo los ve, aunque se agendaron antes.
    escenario.consultar(
        "UPDATE membresias SET fecha_inicio = current_date WHERE id = %s RETURNING id", (t_id,)
    )
    escenario.consultar(
        "UPDATE trasteos SET creado_en = now() - interval '3 days' WHERE id = ANY(%s) RETURNING id",
        (list(ids),),
    )
    vistos = await cliente.get("/api/v1/trasteos", headers=t.encabezados(c.id))
    assert vistos.status_code == 200, vistos.text
    assert {x["id"] for x in vistos.json()} == set(ids)
    uno = await cliente.get(f"/api/v1/trasteos/{ids[0]}", headers=t.encabezados(c.id))
    assert uno.status_code == 200, uno.text


# -- prórroga ----------------------------------------------------------------------------------


async def test_propietario_y_administracion_prorrogan_el_arriendo(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    c = await _conjunto_comunidad(cliente, escenario)
    unidad = c.unidad_no_residente
    t, t_id = _arrendatario(escenario, c, unidad, inicio=-30, fin=5)
    familiar = escenario.con_consentimiento(escenario.persona(), _politica(escenario))
    f_id = escenario.consultar(
        "INSERT INTO membresias (usuario_id, conjunto_id, unidad_id, rol, tipo_residente, "
        "reside_en_unidad, fecha_inicio, fecha_fin, hogar_de_id) VALUES (%s, %s, %s, "
        "'RESIDENT', 'FAMILIAR', true, current_date - 30, current_date + 5, %s) RETURNING id",
        (familiar.id, c.id, unidad, t_id),
    )
    url = f"/api/v1/ocupantes/{t_id}/fin-arriendo"
    propietario = c.propietario_no_residente.encabezados(c.id)

    def fecha(dias: int) -> str:
        return (_hoy() + timedelta(days=dias)).isoformat()

    propio = await cliente.put(url, headers=t.encabezados(c.id), json={"fechaFin": fecha(400)})
    assert (propio.status_code, propio.json()["codigo"]) == (403, "SOLO_PROPIETARIO")
    ajeno = await cliente.put(url, headers=c.vecino.encabezados(c.id), json={"fechaFin": fecha(9)})
    assert ajeno.status_code == 404, ajeno.text
    pasada = await cliente.put(url, headers=propietario, json={"fechaFin": fecha(-1)})
    assert (pasada.status_code, pasada.json()["codigo"]) == (422, "PERIODO_INVALIDO")
    larga = await cliente.put(url, headers=propietario, json={"fechaFin": fecha(-30 + 3700)})
    assert (larga.status_code, larga.json()["codigo"]) == (422, "PERIODO_MUY_LARGO")

    prorroga = await cliente.put(url, headers=propietario, json={"fechaFin": fecha(400)})
    assert prorroga.status_code == 200, prorroga.text
    assert prorroga.json()["fechaFin"] == fecha(400)
    assert escenario.consultar(
        "SELECT fecha_fin FROM membresias WHERE id = %s", (f_id,)
    ) == _hoy() + timedelta(days=400)
    auditoria = escenario.consultar(
        "SELECT json_build_object('usuario', usuario_id, 'datos', datos) FROM audit_log "
        "WHERE accion = 'CAMBIAR_FIN_ARRIENDO' AND entidad_id = %s",
        (str(t_id),),
    )
    assert auditoria["usuario"] == str(c.propietario_no_residente.id)
    assert (auditoria["datos"]["anterior"], auditoria["datos"]["nuevo"]) == (fecha(5), fecha(400))
    # La administración se entera del cambio que hizo el propietario.
    assert (
        escenario.consultar(
            "SELECT count(*) FROM envios_correo WHERE conjunto_id = %s "
            "AND tipo = 'CAMBIO_OCUPANTES' AND destinatario = %s",
            (c.id, c.admin.email),
        )
        == 1
    )
    # El arrendatario sigue con acceso.
    assert (await cliente.get("/api/v1/reservas", headers=t.encabezados(c.id))).status_code == 200

    acorta = await cliente.put(
        url, headers=c.admin.encabezados(c.id), json={"fechaFin": fecha(200)}
    )
    assert acorta.status_code == 200, acorta.text
    assert escenario.consultar(
        "SELECT fecha_fin FROM membresias WHERE id = %s", (f_id,)
    ) == _hoy() + timedelta(days=200)

    terminado = await cliente.post(f"/api/v1/ocupantes/{t_id}/terminar", headers=propietario)
    assert terminado.status_code == 204, terminado.text
    tarde = await cliente.put(url, headers=propietario, json={"fechaFin": fecha(500)})
    assert (tarde.status_code, tarde.json()["codigo"]) == (409, "ARRIENDO_TERMINADO")


# -- aviso de vencimiento ----------------------------------------------------------------------


async def test_aviso_de_vencimiento_una_vez_por_fecha_de_fin(
    cliente: httpx.AsyncClient, escenario: Escenario, dependencias: Dependencias
) -> None:
    c = await _conjunto_comunidad(cliente, escenario)
    t, t_id = _arrendatario(escenario, c, c.unidad_no_residente, inicio=-30, fin=10)
    # Fuera de la ventana del aviso: no se avisa todavía.
    _arrendatario(escenario, c, c.unidad_vecino, inicio=-30, fin=DIAS_AVISO_FIN_ARRIENDO + 5)

    def avisos() -> list[str]:
        return list(
            escenario.consultar(
                "SELECT array_agg(destinatario::text ORDER BY destinatario) "
                "FROM envios_correo WHERE conjunto_id = %s AND tipo = 'ARRIENDO_POR_VENCER'",
                (c.id,),
            )
            or []
        )

    assert (await ejecutar_tareas_periodicas(dependencias))["arriendosPorVencer"] == 1
    esperados = sorted([t.email, c.propietario_no_residente.email, c.admin.email])
    assert avisos() == esperados
    asunto = escenario.consultar(
        "SELECT asunto FROM envios_correo WHERE tipo = 'ARRIENDO_POR_VENCER' LIMIT 1", ()
    )
    assert f"termina el {_hoy() + timedelta(days=10):%d/%m/%Y}" in asunto
    # No se repite.
    assert (await ejecutar_tareas_periodicas(dependencias))["arriendosPorVencer"] == 0
    assert avisos() == esperados
    # Si se prorroga, la nueva fecha de fin tiene su propio aviso.
    escenario.consultar(
        "UPDATE membresias SET fecha_fin = current_date + 12 WHERE id = %s RETURNING id", (t_id,)
    )
    assert (await ejecutar_tareas_periodicas(dependencias))["arriendosPorVencer"] == 1
    assert len(avisos()) == 6


# -- «Mis datos» del ex arrendatario -----------------------------------------------------------


async def test_ex_arrendatario_conserva_mis_datos_sin_acceso_al_conjunto(
    cliente: httpx.AsyncClient, escenario: Escenario, identidad: ProveedorIdentidadEnMemoria
) -> None:
    c = await _conjunto_comunidad(cliente, escenario)
    t, t_id = _arrendatario(escenario, c, c.unidad_no_residente, inicio=-30, fin=30)
    assert (await cliente.get("/api/v1/me/datos", headers=t.encabezados())).status_code == 200
    fin = await cliente.post(
        f"/api/v1/ocupantes/{t_id}/terminar",
        headers=c.propietario_no_residente.encabezados(c.id),
    )
    assert fin.status_code == 204, fin.text
    assert escenario.consultar("SELECT activo FROM usuarios WHERE id = %s", (t.id,)) is False
    # Conserva el ingreso (las sesiones se cerraron), pero solo a lo suyo.
    assert identidad.cuentas[t.sub].habilitada is True
    assert ("cerrar_sesiones", t.sub) in identidad.llamadas

    perfil = await cliente.get("/api/v1/me", headers=t.encabezados())
    assert perfil.status_code == 200, perfil.text
    assert perfil.json()["membresias"] == []
    assert perfil.json()["arriendoTerminadoEl"] == _hoy().isoformat()
    datos = await cliente.get("/api/v1/me/datos", headers=t.encabezados())
    assert datos.status_code == 200, datos.text
    assert str(c.id) in {a["conjuntoId"] for a in datos.json()["ambitos"]}
    copia = await cliente.post("/api/v1/me/datos/copias", headers=t.encabezados())
    assert copia.status_code == 202, copia.text
    reclamo = await cliente.post(
        "/api/v1/me/datos/solicitudes",
        headers=t.encabezados(),
        json={
            "conjuntoId": str(c.id),
            "tipo": "CONSULTA",
            "descripcion": "¿Qué datos míos guardan?",
        },
    )
    assert reclamo.status_code == 201, reclamo.text

    # Nada del conjunto ni del resto de la cuenta.
    for metodo, ruta in (("GET", "/api/v1/reservas"), ("GET", "/api/v1/trasteos")):
        r = await cliente.request(metodo, ruta, headers=t.encabezados(c.id))
        assert (r.status_code, r.json()["codigo"]) == (403, "USUARIO_INACTIVO"), ruta
    editar = await cliente.put(
        "/api/v1/me", headers=t.encabezados(), json={"nombreCompleto": "Otro nombre"}
    )
    assert (editar.status_code, editar.json()["codigo"]) == (403, "USUARIO_INACTIVO")


async def test_desactivar_la_membresia_si_deshabilita_la_cuenta(
    cliente: httpx.AsyncClient, escenario: Escenario, identidad: ProveedorIdentidadEnMemoria
) -> None:
    """La desactivación de la administración no es un fin de residencia: la cuenta sí se
    deshabilita en el proveedor de identidad."""
    c = await _conjunto_comunidad(cliente, escenario)
    otro = escenario.con_consentimiento(escenario.persona(), _politica(escenario))
    m = escenario.membresia(
        otro, c.id, Rol.RESIDENT, c.unidad_no_residente, TipoResidente.PROPIETARIO
    )
    r = await cliente.post(f"/api/v1/usuarios/{m}/desactivar", headers=c.admin.encabezados(c.id))
    assert r.status_code == 204, r.text
    assert identidad.cuentas[otro.sub].habilitada is False
