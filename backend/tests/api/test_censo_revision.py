"""Revisión del módulo de censo y configuración: cuentas, salida de residentes, consejo,
vehículos, auditoría y reglas del motor de configuración."""

from datetime import date, timedelta
from decimal import Decimal
from typing import Any
from uuid import UUID

import httpx
import psycopg
import pytest

from app.api.deps import Dependencias
from app.domain.enums import Rol, TipoResidente
from app.main import despachar_cola, ejecutar_tareas_periodicas
from tests.conftest import Escenario, Persona
from tests.dobles import EnviadorEnMemoria, ProveedorIdentidadEnMemoria

# Fechas lejanas: las pruebas no dependen de la hora del día ni de la zona horaria.
LEJOS = timedelta(days=200)


def _base(escenario: Escenario) -> tuple[Persona, Persona, UUID, UUID]:
    super_admin = escenario.persona(super_admin=True, mfa=True)
    politica = escenario.politica(super_admin)
    conjunto = escenario.conjunto(super_admin)
    admin = escenario.persona(mfa=True)
    escenario.acepta(admin, politica)
    escenario.membresia(admin, conjunto, Rol.ADMIN)
    return super_admin, admin, conjunto, politica


def _residente(
    escenario: Escenario,
    conjunto: UUID,
    politica: UUID,
    unidad: UUID,
    tipo: TipoResidente,
    *,
    reside: bool = True,
    hogar_de: UUID | None = None,
) -> tuple[Persona, UUID]:
    persona = escenario.persona()
    escenario.acepta(persona, politica)
    fin = date.today() + LEJOS if tipo != TipoResidente.PROPIETARIO else None
    membresia = escenario.consultar(
        "INSERT INTO membresias (usuario_id, conjunto_id, unidad_id, rol, tipo_residente, "
        "reside_en_unidad, hogar_de_id, fecha_fin) VALUES (%s, %s, %s, 'RESIDENT', %s, %s, %s, %s) "
        "RETURNING id",
        (persona.id, conjunto, unidad, str(tipo), reside, hogar_de, fin),
    )
    return persona, UUID(str(membresia))


def _consejero(escenario: Escenario, conjunto: UUID, politica: UUID, sa: Persona) -> Persona:
    persona = escenario.persona()
    escenario.acepta(persona, politica)
    escenario.consejero(persona, conjunto, sa)
    return persona


async def _proponer(
    cliente: httpx.AsyncClient, admin: Persona, conjunto: UUID, cambios: list[dict[str, object]]
) -> httpx.Response:
    return await cliente.post(
        "/api/v1/configuracion/cambios",
        headers=admin.encabezados(conjunto),
        json={"motivo": "Revisión del censo", "cambios": cambios},
    )


async def _votar(
    cliente: httpx.AsyncClient, consejero: Persona, conjunto: UUID, solicitud_id: str
) -> httpx.Response:
    return await cliente.post(
        f"/api/v1/configuracion/solicitudes/{solicitud_id}/votos",
        headers=consejero.encabezados(conjunto),
        json={"voto": "APROBADA"},
    )


def _auditoria(escenario: Escenario, accion: str, entidad_id: object) -> Any:
    return escenario.consultar(
        "SELECT coalesce(jsonb_agg(datos), '[]'::jsonb) FROM audit_log "
        "WHERE accion = %s AND entidad_id = %s",
        (accion, str(entidad_id)),
    )


# -- cuentas -----------------------------------------------------------------------------


async def test_reinvitar_a_una_persona_rehabilita_su_cuenta(
    cliente: httpx.AsyncClient, escenario: Escenario, identidad: ProveedorIdentidadEnMemoria
) -> None:
    _, admin, conjunto, _ = _base(escenario)
    datos = {"email": "guarda.rehabilitada@pruebas.example.com", "nombreCompleto": "Guarda"}
    invitada = await cliente.post(
        "/api/v1/usuarios/guardas", headers=admin.encabezados(conjunto), json=datos
    )
    assert invitada.status_code == 201, invitada.text
    membresia = invitada.json()["membresiaId"]
    sub = escenario.consultar(
        "SELECT cognito_sub FROM usuarios WHERE email = %s", (datos["email"],)
    )
    desactivada = await cliente.post(
        f"/api/v1/usuarios/{membresia}/desactivar", headers=admin.encabezados(conjunto)
    )
    assert desactivada.status_code == 204
    assert identidad.cuentas[sub].habilitada is False
    assert (
        escenario.consultar("SELECT activo FROM usuarios WHERE cognito_sub = %s", (sub,)) is False
    )

    de_nuevo = await cliente.post(
        "/api/v1/usuarios/guardas", headers=admin.encabezados(conjunto), json=datos
    )
    assert de_nuevo.status_code == 201, de_nuevo.text
    assert de_nuevo.json()["cuentaActiva"] is True
    assert identidad.cuentas[sub].habilitada is True
    assert escenario.consultar("SELECT activo FROM usuarios WHERE cognito_sub = %s", (sub,)) is True


async def test_una_cuenta_huerfana_del_proveedor_se_recupera(
    cliente: httpx.AsyncClient, escenario: Escenario, identidad: ProveedorIdentidadEnMemoria
) -> None:
    _, admin, conjunto, _ = _base(escenario)
    email = "huerfana@pruebas.example.com"
    # Un registro anterior creó la cuenta en el proveedor pero no llegó a la base.
    sub = identidad.registrar(email, "Persona huérfana")
    invitada = await cliente.post(
        "/api/v1/usuarios/guardas",
        headers=admin.encabezados(conjunto),
        json={"email": email, "nombreCompleto": "Persona huérfana"},
    )
    assert invitada.status_code == 201, invitada.text
    assert escenario.consultar("SELECT cognito_sub FROM usuarios WHERE email = %s", (email,)) == sub
    assert [s for s, c in identidad.cuentas.items() if c.email == email] == [sub]


async def test_fechas_invalidas_no_crean_cuentas(
    cliente: httpx.AsyncClient, escenario: Escenario, identidad: ProveedorIdentidadEnMemoria
) -> None:
    _, admin, conjunto, politica = _base(escenario)
    unidad = escenario.unidad(conjunto, "101")
    _, arriendo = _residente(escenario, conjunto, politica, unidad, TipoResidente.ARRENDATARIO)
    url = f"/api/v1/unidades/{unidad}/ocupantes"
    cuentas_antes = set(identidad.cuentas)

    familiar = await cliente.post(
        url,
        headers=admin.encabezados(conjunto),
        json={
            "email": "familiar.tarde@pruebas.example.com",
            "nombreCompleto": "Familiar",
            "tipo": "FAMILIAR",
            "hogarDeId": str(arriendo),
            "fechaInicio": (date.today() + LEJOS + timedelta(days=30)).isoformat(),
        },
    )
    assert familiar.status_code == 422
    assert familiar.json()["codigo"] == "PERIODO_INVALIDO"

    propietario = await cliente.post(
        url,
        headers=admin.encabezados(conjunto),
        json={
            "email": "propietario.fechas@pruebas.example.com",
            "nombreCompleto": "Propietario",
            "tipo": "PROPIETARIO",
            "fechaInicio": (date.today() + LEJOS).isoformat(),
            "fechaFin": (date.today() + timedelta(days=30)).isoformat(),
        },
    )
    assert propietario.status_code == 422
    assert propietario.json()["codigo"] == "PERIODO_INVALIDO"

    assert set(identidad.cuentas) == cuentas_antes
    assert not [llamada for llamada in identidad.llamadas if llamada[0] == "invitar"]


# -- salida de residentes ----------------------------------------------------------------


async def test_desactivar_al_titular_da_de_baja_su_hogar_y_reactivar_lo_exige_activo(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    _, admin, conjunto, politica = _base(escenario)
    unidad = escenario.unidad(conjunto, "201")
    _, arriendo = _residente(escenario, conjunto, politica, unidad, TipoResidente.ARRENDATARIO)
    familiar, membresia_familiar = _residente(
        escenario, conjunto, politica, unidad, TipoResidente.FAMILIAR, hogar_de=arriendo
    )
    vehiculo = await cliente.post(
        f"/api/v1/unidades/{unidad}/vehiculos",
        headers=familiar.encabezados(conjunto),
        json={"placa": "FAM123", "tipo": "CARRO"},
    )
    assert vehiculo.status_code == 201, vehiculo.text
    de_admin = admin.encabezados(conjunto)

    assert (
        await cliente.post(f"/api/v1/usuarios/{arriendo}/desactivar", headers=de_admin)
    ).status_code == 204
    assert (
        escenario.consultar("SELECT activo FROM membresias WHERE id = %s", (membresia_familiar,))
        is False
    )
    assert (await cliente.get("/api/v1/vehiculos", headers=de_admin)).json() == []
    assert len(_auditoria(escenario, "DESACTIVAR_MEMBRESIA", membresia_familiar)) == 1

    sin_titular = await cliente.post(
        f"/api/v1/usuarios/{membresia_familiar}/reactivar", headers=de_admin
    )
    assert sin_titular.status_code == 409
    assert sin_titular.json()["codigo"] == "TITULAR_INACTIVO"
    assert (
        await cliente.post(f"/api/v1/usuarios/{arriendo}/reactivar", headers=de_admin)
    ).status_code == 204
    assert (
        await cliente.post(f"/api/v1/usuarios/{membresia_familiar}/reactivar", headers=de_admin)
    ).status_code == 204

    assert (
        await cliente.post(f"/api/v1/usuarios/{arriendo}/desactivar", headers=de_admin)
    ).status_code == 204
    escenario.consultar("UPDATE unidades SET activa = false WHERE id = %s RETURNING id", (unidad,))
    unidad_inactiva = await cliente.post(f"/api/v1/usuarios/{arriendo}/reactivar", headers=de_admin)
    assert unidad_inactiva.status_code == 409
    assert unidad_inactiva.json()["codigo"] == "UNIDAD_INACTIVA"


async def test_consejero_que_deja_de_ser_propietario_sale_del_consejo(
    cliente: httpx.AsyncClient,
    escenario: Escenario,
    dependencias: Dependencias,
    enviador: EnviadorEnMemoria,
    identidad: ProveedorIdentidadEnMemoria,
) -> None:
    sa, admin, conjunto, politica = _base(escenario)
    unidad = escenario.unidad(conjunto, "301")
    propietario, propiedad = _residente(
        escenario, conjunto, politica, unidad, TipoResidente.PROPIETARIO
    )
    # Un copropietario sigue: la unidad no se queda sin propietario.
    _residente(escenario, conjunto, politica, unidad, TipoResidente.PROPIETARIO)
    consejo_propietario = escenario.consejero(propietario, conjunto, sa)
    otro = _consejero(escenario, conjunto, politica, sa)
    escenario.en_operacion(conjunto)
    solicitud = await _proponer(
        cliente, admin, conjunto, [{"parametro": "general.ciudad", "valor": "Popayán"}]
    )
    assert solicitud.status_code == 201, solicitud.text
    assert (await _votar(cliente, otro, conjunto, solicitud.json()["id"])).json()[
        "estado"
    ] == "PENDIENTE"

    terminado = await cliente.post(
        f"/api/v1/ocupantes/{propiedad}/terminar", headers=admin.encabezados(conjunto)
    )
    assert terminado.status_code == 204, terminado.text

    assert (
        escenario.consultar("SELECT activo FROM membresias WHERE id = %s", (consejo_propietario,))
        is False
    )
    assert len(_auditoria(escenario, "RETIRAR_CONSEJO", consejo_propietario)) == 1
    # Su voto pendiente ya no cuenta: la solicitud se aplica con el voto del otro consejero.
    aplicada = await cliente.get(
        f"/api/v1/configuracion/solicitudes/{solicitud.json()['id']}",
        headers=admin.encabezados(conjunto),
    )
    assert aplicada.json()["estado"] == "APROBADA"
    # Sin conjuntos, conserva solo el ingreso a «Mis datos».
    assert ("cerrar_sesiones", propietario.sub) in identidad.llamadas
    await despachar_cola(dependencias)
    asuntos = {(d, a) for d, a, _ in enviador.enviados}
    assert (
        propietario.email,
        f"[Conjunto {_nit(escenario, conjunto)}] Cambio en el consejo de administración",
    ) in asuntos


def _nit(escenario: Escenario, conjunto: UUID) -> str:
    return str(escenario.consultar("SELECT nit FROM conjuntos WHERE id = %s", (conjunto,)))


async def test_al_retirar_un_consejero_una_solicitud_vencida_queda_vencida(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    sa, admin, conjunto, politica = _base(escenario)
    unidad = escenario.unidad(conjunto, "302")
    propietario, propiedad = _residente(
        escenario, conjunto, politica, unidad, TipoResidente.PROPIETARIO
    )
    # Un copropietario sigue: la unidad no se queda sin propietario.
    _residente(escenario, conjunto, politica, unidad, TipoResidente.PROPIETARIO)
    escenario.consejero(propietario, conjunto, sa)
    otro = _consejero(escenario, conjunto, politica, sa)
    escenario.en_operacion(conjunto)
    solicitud = await _proponer(
        cliente, admin, conjunto, [{"parametro": "general.ciudad", "valor": "Neiva"}]
    )
    solicitud_id = solicitud.json()["id"]
    await _votar(cliente, otro, conjunto, solicitud_id)
    escenario.consultar(
        "UPDATE solicitudes_cambio SET expira_en = now() - interval '1 minute' WHERE id = %s "
        "RETURNING id",
        (solicitud_id,),
    )
    terminado = await cliente.post(
        f"/api/v1/ocupantes/{propiedad}/terminar", headers=admin.encabezados(conjunto)
    )
    assert terminado.status_code == 204
    vencida = await cliente.get(
        f"/api/v1/configuracion/solicitudes/{solicitud_id}", headers=admin.encabezados(conjunto)
    )
    assert vencida.json()["estado"] == "VENCIDA"
    assert vencida.json()["aplicadaEn"] is None


# -- vehículos ---------------------------------------------------------------------------


async def test_solo_quien_reside_registra_vehiculos_y_salen_con_quien_los_registro(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    _, admin, conjunto, politica = _base(escenario)
    unidad = escenario.unidad(conjunto, "401")
    propietario, _ = _residente(
        escenario, conjunto, politica, unidad, TipoResidente.PROPIETARIO, reside=False
    )
    arrendatario, arriendo = _residente(
        escenario, conjunto, politica, unidad, TipoResidente.ARRENDATARIO
    )
    url = f"/api/v1/unidades/{unidad}/vehiculos"

    no_reside = await cliente.post(
        url, headers=propietario.encabezados(conjunto), json={"placa": "NOV111", "tipo": "CARRO"}
    )
    assert no_reside.status_code == 403
    assert no_reside.json()["codigo"] == "SOLO_QUIEN_RESIDE"

    propio = await cliente.post(
        url, headers=arrendatario.encabezados(conjunto), json={"placa": "ARR222", "tipo": "MOTO"}
    )
    assert propio.status_code == 201, propio.text
    del_admin = await cliente.post(
        url, headers=admin.encabezados(conjunto), json={"placa": "ADM333", "tipo": "CARRO"}
    )
    assert del_admin.status_code == 201
    # Registrado antes del arriendo: no es del hogar que sale. Los registrados durante el
    # arriendo salen con él aunque los registrara la administración (test_fin_arriendo).
    escenario.consultar(
        "UPDATE vehiculos SET creado_en = now() - interval '30 days' WHERE id = %s RETURNING id",
        (del_admin.json()["id"],),
    )

    editar = await cliente.put(
        f"/api/v1/vehiculos/{propio.json()['id']}",
        headers=propietario.encabezados(conjunto),
        json={"placa": "ARR999", "tipo": "MOTO"},
    )
    assert editar.status_code == 403

    editado = await cliente.put(
        f"/api/v1/vehiculos/{propio.json()['id']}",
        headers=arrendatario.encabezados(conjunto),
        json={"placa": "ARR999", "tipo": "MOTO", "marcaColor": "Roja"},
    )
    assert editado.status_code == 200, editado.text
    [actualizacion] = _auditoria(escenario, "ACTUALIZAR_VEHICULO", propio.json()["id"])
    assert actualizacion["anterior"]["placa"] == "ARR222"
    assert actualizacion["nuevo"]["placa"] == "ARR999"
    assert len(_auditoria(escenario, "REGISTRAR_VEHICULO", propio.json()["id"])) == 1

    terminado = await cliente.post(
        f"/api/v1/ocupantes/{arriendo}/terminar", headers=admin.encabezados(conjunto)
    )
    assert terminado.status_code == 204
    vigentes = await cliente.get(
        f"/api/v1/vehiculos?unidad_id={unidad}", headers=admin.encabezados(conjunto)
    )
    assert [v["placa"] for v in vigentes.json()] == ["ADM333"]


async def test_mascotas_quedan_auditadas(cliente: httpx.AsyncClient, escenario: Escenario) -> None:
    _, _, conjunto, politica = _base(escenario)
    unidad = escenario.unidad(conjunto, "402")
    residente, _ = _residente(escenario, conjunto, politica, unidad, TipoResidente.PROPIETARIO)
    creada = await cliente.post(
        f"/api/v1/unidades/{unidad}/mascotas",
        headers=residente.encabezados(conjunto),
        json={"nombre": "Luna", "especie": "Perro", "potencialmentePeligrosa": False},
    )
    assert creada.status_code == 201, creada.text
    mascota = creada.json()["id"]
    borrada = await cliente.delete(
        f"/api/v1/mascotas/{mascota}", headers=residente.encabezados(conjunto)
    )
    assert borrada.status_code == 204
    assert _auditoria(escenario, "REGISTRAR_MASCOTA", mascota)[0]["nombre"] == "Luna"
    assert len(_auditoria(escenario, "RETIRAR_MASCOTA", mascota)) == 1


# -- auditoría de residentes ---------------------------------------------------------------


async def test_cierre_de_arriendos_y_permiso_financiero_quedan_auditados(
    cliente: httpx.AsyncClient, escenario: Escenario, dependencias: Dependencias
) -> None:
    _, _, conjunto, politica = _base(escenario)
    unidad = escenario.unidad(conjunto, "501")
    propietario, propiedad = _residente(
        escenario, conjunto, politica, unidad, TipoResidente.PROPIETARIO
    )
    _, familiar = _residente(
        escenario, conjunto, politica, unidad, TipoResidente.FAMILIAR, hogar_de=propiedad
    )
    permiso = await cliente.put(
        f"/api/v1/ocupantes/{familiar}/ve-finanzas",
        headers=propietario.encabezados(conjunto),
        json={"veFinanzas": True},
    )
    assert permiso.status_code == 204, permiso.text
    [cambio] = _auditoria(escenario, "CAMBIAR_VE_FINANZAS", familiar)
    assert cambio == {"anterior": False, "nuevo": True}

    otra = escenario.unidad(conjunto, "502")
    arrendatario = escenario.persona()
    vencido = escenario.consultar(
        "INSERT INTO membresias (usuario_id, conjunto_id, unidad_id, rol, tipo_residente, "
        "reside_en_unidad, fecha_inicio, fecha_fin) VALUES (%s, %s, %s, 'RESIDENT', "
        "'ARRENDATARIO', true, current_date - 60, current_date - 30) RETURNING id",
        (arrendatario.id, conjunto, otra),
    )
    resultado = await ejecutar_tareas_periodicas(dependencias)
    assert resultado["arriendosCerrados"] == 1
    assert len(_auditoria(escenario, "CERRAR_ARRIENDO_VENCIDO", vencido)) == 1


# -- motor de configuración --------------------------------------------------------------


async def test_quien_propone_no_aprueba_su_propia_solicitud(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    sa, admin, conjunto, politica = _base(escenario)
    escenario.consejero(admin, conjunto, sa)
    escenario.en_operacion(conjunto)
    sola = await _proponer(
        cliente, admin, conjunto, [{"parametro": "general.ciudad", "valor": "Ibagué"}]
    )
    assert sola.status_code == 409
    assert sola.json()["codigo"] == "SIN_APROBADORES"

    otro = _consejero(escenario, conjunto, politica, sa)
    solicitud = await _proponer(
        cliente, admin, conjunto, [{"parametro": "general.ciudad", "valor": "Ibagué"}]
    )
    assert solicitud.status_code == 201, solicitud.text
    assert [a["usuarioId"] for a in solicitud.json()["aprobadores"]] == [str(otro.id)]
    propio = await _votar(cliente, admin, conjunto, solicitud.json()["id"])
    assert propio.status_code == 403
    assert (await _votar(cliente, otro, conjunto, solicitud.json()["id"])).json()[
        "estado"
    ] == "APROBADA"


async def test_al_aprobar_se_revalida_que_quede_un_administrador(
    cliente: httpx.AsyncClient, escenario: Escenario, identidad: ProveedorIdentidadEnMemoria
) -> None:
    sa, admin, conjunto, politica = _base(escenario)
    otro_admin = escenario.persona(mfa=True)
    escenario.acepta(otro_admin, politica)
    membresia_otro = escenario.membresia(otro_admin, conjunto, Rol.ADMIN)
    consejero = _consejero(escenario, conjunto, politica, sa)
    escenario.en_operacion(conjunto)
    membresia_admin = escenario.consultar(
        "SELECT id FROM membresias WHERE usuario_id = %s AND rol = 'ADMIN'", (admin.id,)
    )

    # Cada solicitud deja un administrador; las dos juntas no.
    primera = await _proponer(
        cliente,
        admin,
        conjunto,
        [{"parametro": f"administrador.{membresia_admin}.retirar", "valor": True}],
    )
    segunda = await _proponer(
        cliente,
        admin,
        conjunto,
        [{"parametro": f"administrador.{membresia_otro}.retirar", "valor": True}],
    )
    assert primera.status_code == 201, primera.text
    assert segunda.status_code == 201, segunda.text

    assert (await _votar(cliente, consejero, conjunto, primera.json()["id"])).json()[
        "estado"
    ] == "APROBADA"
    assert identidad.cuentas[admin.sub].habilitada is False

    rechazada = await _votar(cliente, consejero, conjunto, segunda.json()["id"])
    assert rechazada.status_code == 200, rechazada.text
    assert rechazada.json()["estado"] == "RECHAZADA"
    assert "administrador" in rechazada.json()["motivoResolucion"]
    assert (
        escenario.consultar("SELECT activo FROM membresias WHERE id = %s", (membresia_otro,))
        is True
    )
    assert identidad.cuentas[otro_admin.sub].habilitada is True


async def test_al_aprobar_se_revalida_la_suma_de_coeficientes(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    sa, admin, conjunto, politica = _base(escenario)
    u1 = escenario.unidad(conjunto, "101", Decimal("60.0000"))
    u2 = escenario.unidad(conjunto, "102", Decimal("40.0000"))
    consejero = _consejero(escenario, conjunto, politica, sa)
    escenario.en_operacion(conjunto)
    solicitud = await _proponer(
        cliente,
        admin,
        conjunto,
        [
            {"parametro": f"unidad.{u1}.coeficiente", "valor": "50"},
            {"parametro": f"unidad.{u2}.coeficiente", "valor": "50"},
        ],
    )
    assert solicitud.status_code == 201, solicitud.text
    # Mientras tanto aparece otra unidad activa (por ejemplo, cargada antes de esta regla).
    escenario.unidad(conjunto, "103", Decimal("10.0000"))

    resultado = await _votar(cliente, consejero, conjunto, solicitud.json()["id"])
    assert resultado.json()["estado"] == "RECHAZADA"
    assert "sumar 100" in resultado.json()["motivoResolucion"]
    assert escenario.consultar("SELECT coeficiente FROM unidades WHERE id = %s", (u1,)) == Decimal(
        "60.0000"
    )


async def test_las_solicitudes_resueltas_no_se_modifican_ni_se_borran(
    cliente: httpx.AsyncClient, escenario: Escenario, dsn: str
) -> None:
    sa, admin, conjunto, politica = _base(escenario)
    consejero = _consejero(escenario, conjunto, politica, sa)
    escenario.en_operacion(conjunto)
    solicitud = await _proponer(
        cliente, admin, conjunto, [{"parametro": "general.ciudad", "valor": "Sincelejo"}]
    )
    solicitud_id = solicitud.json()["id"]
    await _votar(cliente, consejero, conjunto, solicitud_id)
    [aplicacion] = _auditoria(escenario, "SOLICITUD_APROBADA", solicitud_id)
    assert aplicacion["cambios"][0]["nuevo"] == "Sincelejo"

    with psycopg.connect(dsn, autocommit=True) as conexion:
        for sql in (
            "UPDATE solicitudes_cambio SET motivo = 'otro' WHERE id = %s",
            "DELETE FROM solicitudes_cambio WHERE id = %s",
            "UPDATE solicitud_aprobadores SET comentario = 'otro' WHERE solicitud_id = %s",
            "DELETE FROM solicitud_aprobadores WHERE solicitud_id = %s",
        ):
            with pytest.raises(psycopg.errors.RaiseException):
                conexion.execute(sql, (solicitud_id,))


# -- ubicación de las unidades ------------------------------------------------------------


async def test_torre_y_numero_no_admiten_el_separador(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    _, admin, conjunto, _ = _base(escenario)
    unidad = escenario.unidad(conjunto, "101")
    alta = await _proponer(
        cliente,
        admin,
        conjunto,
        [{"parametro": "unidad.nueva.T1|1|2", "valor": {"tipo": "CASA", "coeficiente": "10"}}],
    )
    assert alta.status_code == 422
    edicion = await cliente.put(
        f"/api/v1/unidades/{unidad}",
        headers=admin.encabezados(conjunto),
        json={"torreBloque": "T|1", "numero": "101", "tipo": "APARTAMENTO"},
    )
    assert edicion.status_code == 422
    renombre = await cliente.post(
        "/api/v1/torres/renombrar",
        headers=admin.encabezados(conjunto),
        json={"actual": "T1", "nueva": "T|9"},
    )
    assert renombre.status_code == 422
