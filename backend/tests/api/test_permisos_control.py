"""Lectura para los órganos de control y lo que el perfil le dice al menú.

- La bandeja de pagos por revisar la consultan el consejo, el auditor y el revisor fiscal; solo
  la administración aprueba o rechaza.
- La ficha de una unidad (ocupantes, vehículos y mascotas) la consultan esos mismos roles, sin
  correos ni estado de cuenta de los ocupantes, sin documentos de vehículos ni adjuntos de
  mascotas y sin poder cambiar nada. El guarda sigue sin ficha (403).
- El auditor lee la configuración y las solicitudes al consejo, pero no vota ni propone.
- ``/me`` dice si cada membresía ve las finanzas de su unidad y en qué conjuntos la persona
  tiene un poder vigente para una asamblea.
"""

from uuid import UUID

import httpx

from app.domain.enums import Rol, TipoResidente
from tests.api.test_asambleas import _convocatoria, _copropiedad, _Reloj, reloj  # noqa: F401
from tests.api.test_cartera import PDF, Conjunto, _comprobante, _conjunto, _facturar
from tests.conftest import Escenario, Persona

ROLES_CONTROL = (Rol.CONSEJO, Rol.AUDITOR, Rol.REVISOR_FISCAL)


def _con_rol(
    escenario: Escenario, conjunto: UUID, politica: UUID, rol: Rol, registra: Persona
) -> Persona:
    persona = escenario.con_consentimiento(escenario.persona(), politica)
    if rol in (Rol.CONSEJO, Rol.REVISOR_FISCAL):
        # Los nombra un acta (lo exige la base).
        escenario.consultar(
            "INSERT INTO membresias (usuario_id, conjunto_id, rol, acta_documento_id) "
            "VALUES (%s, %s, %s, %s) RETURNING id",
            (persona.id, conjunto, str(rol), escenario.documento(conjunto, registra)),
        )
    else:
        escenario.membresia(persona, conjunto, rol)
    return persona


# -- bandeja de pagos por revisar -------------------------------------------------------------


async def test_control_consulta_la_bandeja_sin_aprobar_ni_rechazar(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    c: Conjunto = await _conjunto(cliente, escenario)
    await _facturar(cliente, c)
    pago = await _comprobante(cliente, c, 300_000)

    for rol in ROLES_CONTROL:
        control = _con_rol(escenario, c.id, c.politica, rol, c.admin).encabezados(c.id)
        bandeja = await cliente.get("/api/v1/cartera/bandeja", headers=control)
        assert bandeja.status_code == 200, (rol, bandeja.text)
        assert [p["pago"]["id"] for p in bandeja.json()] == [pago["id"]]
        assert bandeja.json()[0]["pago"]["tieneComprobante"] is True
        # El comprobante es el mismo que ve la administración en la bandeja.
        comprobante = await cliente.get(
            f"/api/v1/cartera/pagos/{pago['id']}/comprobante", headers=control
        )
        assert comprobante.status_code == 200, (rol, comprobante.text)

        aprobar = await cliente.post(
            f"/api/v1/cartera/pagos/{pago['id']}/aprobacion", headers=control, json={}
        )
        assert aprobar.status_code == 403, rol
        rechazar = await cliente.post(
            f"/api/v1/cartera/pagos/{pago['id']}/rechazo",
            headers=control,
            json={"observacion": "No coincide con el extracto"},
        )
        assert rechazar.status_code == 403, rol
        extracto = await cliente.post(
            "/api/v1/cartera/extractos",
            headers=control,
            data={"formato": "GENERICO_CSV", "banco": "Banco"},
            files={"archivo": ("extracto.csv", b"fecha,valor\n", "text/csv")},
        )
        assert extracto.status_code == 403, rol

    # El residente y el guarda no ven la bandeja.
    guarda = _con_rol(escenario, c.id, c.politica, Rol.GUARD, c.admin)
    for persona in (c.residente, guarda):
        prohibido = await cliente.get("/api/v1/cartera/bandeja", headers=persona.encabezados(c.id))
        assert prohibido.status_code == 403

    # El pago sigue en revisión: nadie del control lo movió.
    pendientes = await cliente.get("/api/v1/cartera/bandeja", headers=c.admin.encabezados(c.id))
    assert [p["pago"]["estado"] for p in pendientes.json()] == ["EN_REVISION"]


# -- ficha de la unidad -----------------------------------------------------------------------


async def test_control_consulta_la_ficha_de_la_unidad_en_lectura(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    super_admin = escenario.persona(super_admin=True, mfa=True)
    politica = escenario.politica(super_admin)
    conjunto = escenario.conjunto(super_admin)
    admin = escenario.con_consentimiento(escenario.persona(mfa=True), politica)
    escenario.membresia(admin, conjunto, Rol.ADMIN)
    unidad = escenario.unidad(conjunto, "101")
    otra = escenario.unidad(conjunto, "102")
    propietario = escenario.con_consentimiento(escenario.persona(), politica)
    escenario.membresia(propietario, conjunto, Rol.RESIDENT, unidad, TipoResidente.PROPIETARIO)
    vecino = escenario.con_consentimiento(escenario.persona(), politica)
    escenario.membresia(vecino, conjunto, Rol.RESIDENT, otra, TipoResidente.PROPIETARIO)
    de_propietario = propietario.encabezados(conjunto)

    vehiculo = await cliente.post(
        f"/api/v1/unidades/{unidad}/vehiculos",
        headers=de_propietario,
        json={"placa": "ABC123", "tipo": "CARRO", "marcaColor": "Gris"},
    )
    assert vehiculo.status_code == 201, vehiculo.text
    mascota = await cliente.post(
        f"/api/v1/unidades/{unidad}/mascotas",
        headers=de_propietario,
        json={"nombre": "Luna", "especie": "Gato"},
    )
    assert mascota.status_code == 201, mascota.text
    vacunas = await cliente.post(
        f"/api/v1/mascotas/{mascota.json()['id']}/archivos/VACUNAS",
        headers=de_propietario,
        files={"archivo": ("vacunas.pdf", PDF, "application/pdf")},
    )
    assert vacunas.status_code == 200, vacunas.text
    membresia_propietario = escenario.consultar(
        "SELECT id FROM membresias WHERE usuario_id = %s AND conjunto_id = %s",
        (propietario.id, conjunto),
    )

    for rol in ROLES_CONTROL:
        control = _con_rol(escenario, conjunto, politica, rol, admin).encabezados(conjunto)
        ficha = await cliente.get(f"/api/v1/unidades/{unidad}", headers=control)
        assert ficha.status_code == 200, rol
        ocupantes = await cliente.get(f"/api/v1/unidades/{unidad}/ocupantes", headers=control)
        assert ocupantes.status_code == 200, (rol, ocupantes.text)
        [ocupante] = ocupantes.json()
        assert ocupante["usuarioId"] == str(propietario.id)
        # Privacidad (#100): el correo y el estado de la cuenta son de la administración y de
        # la propia persona.
        assert (ocupante["email"], ocupante["cuentaActiva"]) == (None, None), rol
        vehiculos = await cliente.get(
            "/api/v1/vehiculos", params={"unidad_id": str(unidad)}, headers=control
        )
        assert [v["placa"] for v in vehiculos.json()] == ["ABC123"], rol
        mascotas = await cliente.get(
            "/api/v1/mascotas", params={"unidad_id": str(unidad)}, headers=control
        )
        assert [m["nombre"] for m in mascotas.json()] == ["Luna"], rol
        # Sin unidad no hay listado general (eso es de la administración y la portería).
        sin_unidad = await cliente.get("/api/v1/vehiculos", headers=control)
        assert sin_unidad.status_code == 422, rol

        # Documentos del vehículo, adjuntos de la mascota y residencia: no.
        documentos = await cliente.get(
            f"/api/v1/vehiculos/{vehiculo.json()['id']}/documentos", headers=control
        )
        assert documentos.status_code == 404, rol
        adjunto = await cliente.get(
            f"/api/v1/mascotas/{mascota.json()['id']}/archivos/VACUNAS", headers=control
        )
        assert adjunto.status_code == 404, rol
        residencia = await cliente.get(f"/api/v1/unidades/{unidad}/residencia", headers=control)
        assert residencia.status_code == 404, rol

        # Ninguna escritura.
        escrituras = [
            await cliente.post(
                f"/api/v1/unidades/{unidad}/ocupantes",
                headers=control,
                json={
                    "email": "nuevo@pruebas.example.com",
                    "nombreCompleto": "Persona Nueva",
                    "tipo": "ARRENDATARIO",
                    "fechaFin": "2027-06-30",
                },
            ),
            await cliente.post(
                f"/api/v1/unidades/{unidad}/vehiculos",
                headers=control,
                json={"placa": "XYZ987", "tipo": "MOTO"},
            ),
            await cliente.post(
                f"/api/v1/unidades/{unidad}/mascotas",
                headers=control,
                json={"nombre": "Toby", "especie": "Perro"},
            ),
            await cliente.delete(f"/api/v1/vehiculos/{vehiculo.json()['id']}", headers=control),
            await cliente.delete(f"/api/v1/mascotas/{mascota.json()['id']}", headers=control),
            await cliente.post(
                f"/api/v1/ocupantes/{membresia_propietario}/terminar", headers=control
            ),
        ]
        for respuesta in escrituras:
            assert respuesta.status_code in (403, 404), (
                rol,
                respuesta.request.url,
                respuesta.text,
            )

    # El guarda ve el listado de unidades y los vehículos (portería), pero no la ficha.
    guarda = _con_rol(escenario, conjunto, politica, Rol.GUARD, admin).encabezados(conjunto)
    ocupantes = await cliente.get(f"/api/v1/unidades/{unidad}/ocupantes", headers=guarda)
    assert ocupantes.status_code == 403
    mascotas = await cliente.get(
        "/api/v1/mascotas", params={"unidad_id": str(unidad)}, headers=guarda
    )
    assert mascotas.status_code == 403
    # El residente de otra unidad sigue recibiendo 404 (no se revela qué unidades existen).
    ajena = await cliente.get(
        f"/api/v1/unidades/{unidad}/ocupantes", headers=vecino.encabezados(conjunto)
    )
    assert ajena.status_code == 404
    # Los vehículos y las mascotas siguen ahí: nadie del control los retiró.
    assert (
        escenario.consultar(
            "SELECT count(*) FROM vehiculos WHERE unidad_id = %s AND activo", (unidad,)
        )
        == 1
    )
    assert (
        escenario.consultar(
            "SELECT count(*) FROM mascotas WHERE unidad_id = %s AND activa", (unidad,)
        )
        == 1
    )


# -- configuración en lectura para el auditor -------------------------------------------------


async def test_auditor_lee_la_configuracion_sin_proponer_ni_votar(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    c: Conjunto = await _conjunto(cliente, escenario)
    auditor = _con_rol(escenario, c.id, c.politica, Rol.AUDITOR, c.admin).encabezados(c.id)
    # En operación, cada cambio va al consejo.
    _con_rol(escenario, c.id, c.politica, Rol.CONSEJO, c.admin)
    configuracion = await cliente.get("/api/v1/configuracion", headers=auditor)
    assert configuracion.status_code == 200, configuracion.text
    solicitudes = await cliente.get("/api/v1/configuracion/solicitudes", headers=auditor)
    assert solicitudes.status_code == 200
    propuesta = await cliente.post(
        "/api/v1/configuracion/cambios",
        headers=c.admin.encabezados(c.id),
        json={
            "motivo": "Prueba",
            "cambios": [{"parametro": "general.ciudad", "valor": "Medellín"}],
        },
    )
    assert propuesta.status_code == 201, propuesta.text
    solicitud = propuesta.json()["id"]
    detalle = await cliente.get(f"/api/v1/configuracion/solicitudes/{solicitud}", headers=auditor)
    assert detalle.status_code == 200
    # Las listas que la pantalla de configuración muestra en lectura.
    for url in ("/api/v1/comercio/tiendas-del-conjunto", "/api/v1/domicilios/apps"):
        assert (await cliente.get(url, headers=auditor)).status_code == 200, url

    voto = await cliente.post(
        f"/api/v1/configuracion/solicitudes/{solicitud}/votos",
        headers=auditor,
        json={"voto": "APROBADA"},
    )
    assert voto.status_code == 403
    cancelar = await cliente.post(
        f"/api/v1/configuracion/solicitudes/{solicitud}/cancelar", headers=auditor
    )
    assert cancelar.status_code == 403
    proponer = await cliente.post(
        "/api/v1/configuracion/cambios",
        headers=auditor,
        json={"motivo": "Prueba", "cambios": [{"parametro": "general.ciudad", "valor": "Cali"}]},
    )
    assert proponer.status_code == 403
    operacion = await cliente.post(
        "/api/v1/configuracion/operacion", headers=auditor, json={"motivo": "Listo"}
    )
    assert operacion.status_code == 403

    # El revisor fiscal no tiene la configuración (el backend no se la abre).
    revisor = _con_rol(escenario, c.id, c.politica, Rol.REVISOR_FISCAL, c.admin).encabezados(c.id)
    assert (await cliente.get("/api/v1/configuracion", headers=revisor)).status_code == 403


# -- /me: finanzas y poderes ------------------------------------------------------------------


async def test_perfil_dice_quien_ve_finanzas(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    super_admin = escenario.persona(super_admin=True, mfa=True)
    politica = escenario.politica(super_admin)
    conjunto = escenario.conjunto(super_admin)
    unidad = escenario.unidad(conjunto, "101")

    def persona() -> Persona:
        return escenario.con_consentimiento(escenario.persona(), politica)

    propietario, familiar, consejero = persona(), persona(), persona()
    titular = escenario.membresia(
        propietario, conjunto, Rol.RESIDENT, unidad, TipoResidente.PROPIETARIO
    )
    familia = escenario.consultar(
        "INSERT INTO membresias (usuario_id, conjunto_id, unidad_id, rol, tipo_residente, "
        "reside_en_unidad, hogar_de_id) VALUES (%s, %s, %s, 'RESIDENT', 'FAMILIAR', true, %s) "
        "RETURNING id",
        (familiar.id, conjunto, unidad, titular),
    )
    escenario.consejero(consejero, conjunto, super_admin)

    async def ve_finanzas(p: Persona) -> list[bool]:
        perfil = await cliente.get("/api/v1/me", headers=p.encabezados())
        assert perfil.status_code == 200, perfil.text
        return [m["veFinanzas"] for m in perfil.json()["membresias"]]

    assert await ve_finanzas(propietario) == [True]
    assert await ve_finanzas(familiar) == [False]
    # Los órganos de control ven la cartera por su rol, no por una unidad.
    assert await ve_finanzas(consejero) == [False]

    permiso = await cliente.put(
        f"/api/v1/ocupantes/{familia}/ve-finanzas",
        headers=propietario.encabezados(conjunto),
        json={"veFinanzas": True},
    )
    assert permiso.status_code == 204, permiso.text
    assert await ve_finanzas(familiar) == [True]
    # Coincide con lo que el API le deja ver.
    estado = await cliente.get(
        f"/api/v1/cartera/unidades/{unidad}/estado-cuenta",
        headers=familiar.encabezados(conjunto),
    )
    assert estado.status_code == 200


async def test_perfil_dice_donde_tiene_poderes_de_asamblea(
    cliente: httpx.AsyncClient,
    escenario: Escenario,
    reloj: _Reloj,  # noqa: F811
) -> None:
    c = _copropiedad(escenario)
    antes = await cliente.get("/api/v1/me", headers=c.arrendatario.encabezados())
    assert antes.json()["conjuntosConPoder"] == []

    convocada = await cliente.post(
        "/api/v1/asambleas", headers=c.de(c.admin), json=_convocatoria(reloj)
    )
    assert convocada.status_code == 201, convocada.text
    asamblea = convocada.json()["id"]
    # El propietario de la 101 le da su poder al arrendatario de la 104.
    poder = await cliente.post(
        f"/api/v1/asambleas/{asamblea}/poderes",
        headers=c.de(c.propietarios["101"]),
        json={
            "unidadId": str(c.unidades["101"]),
            "apoderadoNombre": "Arrendatario de la 104",
            "apoderadoDocumento": "52012345",
            "apoderadoCorreo": c.arrendatario.email,
        },
    )
    assert poder.status_code == 201, poder.text

    perfil = await cliente.get("/api/v1/me", headers=c.arrendatario.encabezados())
    assert perfil.json()["conjuntosConPoder"] == [str(c.id)]
    # Coincide con el API: el arrendatario apoderado entra a las asambleas.
    assert (await cliente.get("/api/v1/asambleas", headers=c.de(c.arrendatario))).status_code == 200
    # Quien otorgó el poder no lo recibe.
    otorgante = await cliente.get("/api/v1/me", headers=c.propietarios["101"].encabezados())
    assert otorgante.json()["conjuntosConPoder"] == []

    revocado = await cliente.delete(
        f"/api/v1/asambleas/{asamblea}/poderes/{poder.json()['id']}",
        headers=c.de(c.propietarios["101"]),
    )
    assert revocado.status_code == 204, revocado.text
    despues = await cliente.get("/api/v1/me", headers=c.arrendatario.encabezados())
    assert despues.json()["conjuntosConPoder"] == []
