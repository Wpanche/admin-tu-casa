from typing import Any
from uuid import UUID

import httpx

from app.domain.enums import Rol, TipoResidente
from app.main import contrato_openapi
from tests.conftest import Escenario, Persona
from tests.dobles import ProveedorIdentidadEnMemoria


def _conjunto_con_admin(escenario: Escenario, *, mfa: bool = True) -> tuple[Persona, UUID, UUID]:
    super_admin = escenario.persona(super_admin=True, mfa=True)
    politica = escenario.politica(super_admin)
    conjunto = escenario.conjunto(super_admin)
    admin = escenario.persona(mfa=mfa)
    escenario.acepta(admin, politica)
    escenario.membresia(admin, conjunto, Rol.ADMIN)
    return admin, conjunto, politica


async def test_admin_sin_mfa_no_gestiona_usuarios(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    admin, conjunto, _ = _conjunto_con_admin(escenario, mfa=False)
    respuesta = await cliente.get("/api/v1/usuarios", headers=admin.encabezados(conjunto))
    assert respuesta.status_code == 403
    assert respuesta.json()["codigo"] == "MFA_REQUERIDO"


async def test_desactivar_residente_deshabilita_su_cuenta_y_cierra_sesiones(
    cliente: httpx.AsyncClient, escenario: Escenario, identidad: ProveedorIdentidadEnMemoria
) -> None:
    admin, conjunto, politica = _conjunto_con_admin(escenario)
    unidad = escenario.unidad(conjunto, "401")
    residente = escenario.persona()
    escenario.acepta(residente, politica)
    membresia = escenario.membresia(
        residente, conjunto, Rol.RESIDENT, unidad, TipoResidente.PROPIETARIO
    )

    lista = await cliente.get("/api/v1/usuarios", headers=admin.encabezados(conjunto))
    fila = next(m for m in lista.json() if m["membresiaId"] == str(membresia))
    # La planilla de propietarios cruza cada miembro con su unidad por el identificador.
    assert fila["unidadId"] == str(unidad)
    assert fila["tipoResidente"] == "PROPIETARIO"

    respuesta = await cliente.post(
        f"/api/v1/usuarios/{membresia}/desactivar", headers=admin.encabezados(conjunto)
    )
    assert respuesta.status_code == 204
    assert identidad.cuentas[residente.sub].habilitada is False
    assert ("cerrar_sesiones", residente.sub) in identidad.llamadas

    # La cuenta queda inactiva en la base: pierde el acceso sin esperar a que venza su token.
    sin_acceso = await cliente.get("/api/v1/unidades", headers=residente.encabezados(conjunto))
    assert sin_acceso.status_code == 403
    assert sin_acceso.json()["codigo"] == "USUARIO_INACTIVO"
    lista = await cliente.get("/api/v1/usuarios", headers=admin.encabezados(conjunto))
    fila = next(m for m in lista.json() if m["membresiaId"] == str(membresia))
    assert fila["activo"] is False
    assert fila["cuentaActiva"] is False

    reactivada = await cliente.post(
        f"/api/v1/usuarios/{membresia}/reactivar", headers=admin.encabezados(conjunto)
    )
    assert reactivada.status_code == 204
    assert identidad.cuentas[residente.sub].habilitada is True
    con_acceso = await cliente.get("/api/v1/unidades", headers=residente.encabezados(conjunto))
    assert con_acceso.status_code == 200


async def test_admin_no_gestiona_otros_administradores(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    admin, conjunto, _ = _conjunto_con_admin(escenario)
    otro_admin = escenario.persona(mfa=True)
    membresia = escenario.membresia(otro_admin, conjunto, Rol.ADMIN)
    respuesta = await cliente.post(
        f"/api/v1/usuarios/{membresia}/desactivar", headers=admin.encabezados(conjunto)
    )
    assert respuesta.status_code == 403
    assert respuesta.json()["codigo"] == "ROL_NO_GESTIONABLE"


async def test_no_restablece_mfa_de_una_cuenta_con_rol_de_control(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    admin, conjunto, _ = _conjunto_con_admin(escenario)
    guarda = escenario.persona(mfa=True)
    membresia = escenario.membresia(guarda, conjunto, Rol.GUARD)
    escenario.membresia(guarda, escenario.conjunto(admin), Rol.ADMIN)
    respuesta = await cliente.post(
        f"/api/v1/usuarios/{membresia}/restablecer-mfa", headers=admin.encabezados(conjunto)
    )
    assert respuesta.status_code == 403
    assert respuesta.json()["codigo"] == "CUENTA_DE_CONTROL"


def _esquemas_de_entrada(contrato: dict[str, Any]) -> list[tuple[str, dict[str, Any]]]:
    """Esquemas de los cuerpos de entrada (JSON o formulario) y parámetros de cada operación."""
    componentes = contrato["components"]["schemas"]
    vistos: set[str] = set()
    encontrados: list[tuple[str, dict[str, Any]]] = []

    def recorrer(origen: str, esquema: Any) -> None:
        if isinstance(esquema, list):
            for elemento in esquema:
                recorrer(origen, elemento)
            return
        if not isinstance(esquema, dict):
            return
        referencia = esquema.get("$ref")
        if isinstance(referencia, str):
            nombre = referencia.rsplit("/", 1)[-1]
            if nombre not in vistos:
                vistos.add(nombre)
                recorrer(f"{origen} → {nombre}", componentes[nombre])
            return
        encontrados.append((origen, esquema))
        for valor in esquema.values():
            recorrer(origen, valor)

    for ruta, operaciones in contrato["paths"].items():
        for metodo, operacion in operaciones.items():
            origen = f"{metodo.upper()} {ruta}"
            recorrer(origen, operacion.get("requestBody", {}))
            recorrer(origen, operacion.get("parameters", []))
    return encontrados


def test_ningun_endpoint_recibe_el_rol_de_una_membresia() -> None:
    """Los roles CONSEJO y AUDITOR no se asignan a mano: ninguna entrada del API acepta un rol.
    El consejo lo registra el SUPER_ADMIN con el acta (endpoint propio) y el auditor sale del
    sorteo."""
    roles = {str(r) for r in Rol}
    entradas = _esquemas_de_entrada(contrato_openapi())
    # El recorrido sí llega a los cuerpos de entrada: el registro de consejeros pide el acta.
    assert any(
        origen.startswith("POST /api/v1/plataforma/conjuntos/{conjunto_id}/consejeros")
        and {"usuarioId", "actaId"} <= set(esquema.get("properties", {}))
        for origen, esquema in entradas
    )
    con_rol = [
        origen
        for origen, esquema in entradas
        if {"rol", "roles"} & set(esquema.get("properties", {}))
        or (esquema.get("enum") and roles <= set(esquema["enum"]))
    ]
    assert con_rol == []


async def test_admin_no_crea_ni_asigna_el_rol_consejo(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    admin, conjunto, politica = _conjunto_con_admin(escenario)
    unidad = escenario.unidad(conjunto, "501")
    propietario = escenario.con_consentimiento(escenario.persona(), politica)
    escenario.membresia(propietario, conjunto, Rol.RESIDENT, unidad, TipoResidente.PROPIETARIO)
    acta = escenario.documento(conjunto, admin)
    de_admin = admin.encabezados(conjunto)

    def consejeros() -> int:
        return int(
            escenario.consultar(
                "SELECT count(*) FROM membresias WHERE conjunto_id = %s AND rol = 'CONSEJO'",
                (conjunto,),
            )
        )

    # El registro del consejo (con acta) es exclusivo del SUPER_ADMIN.
    registro = await cliente.post(
        f"/api/v1/plataforma/conjuntos/{conjunto}/consejeros",
        headers=de_admin,
        json={"usuarioId": str(propietario.id), "actaId": str(acta)},
    )
    assert registro.status_code == 403

    # Invitar residentes o guardas pidiendo el rol CONSEJO no lo otorga.
    ocupante = await cliente.post(
        f"/api/v1/unidades/{unidad}/ocupantes",
        headers=de_admin,
        json={
            "email": "familiar.consejo@pruebas.example.com",
            "nombreCompleto": "Familiar invitado",
            "tipo": "PROPIETARIO",
            "rol": "CONSEJO",
        },
    )
    assert ocupante.status_code == 201, ocupante.text
    assert ocupante.json()["rol"] == "RESIDENT"
    guarda = await cliente.post(
        "/api/v1/usuarios/guardas",
        headers=de_admin,
        json={
            "email": "guarda.consejo@pruebas.example.com",
            "nombreCompleto": "Guarda invitado",
            "rol": "CONSEJO",
        },
    )
    assert guarda.status_code == 201, guarda.text
    assert guarda.json()["rol"] == "GUARD"

    # Ni por la configuración del conjunto.
    configuracion = await cliente.post(
        "/api/v1/configuracion/cambios",
        headers=de_admin,
        json={
            "motivo": "Nuevo consejero",
            "cambios": [{"parametro": f"consejo.agregar.{propietario.email}", "valor": True}],
        },
    )
    assert configuracion.status_code == 422
    assert consejeros() == 0

    # Tampoco reactiva ni retira a un consejero registrado por el SUPER_ADMIN.
    consejero = escenario.con_consentimiento(escenario.persona(), politica)
    membresia = escenario.consejero(consejero, conjunto, admin)
    escenario.consultar(
        "UPDATE membresias SET activo = false WHERE id = %s RETURNING id", (membresia,)
    )
    for accion in ("reactivar", "desactivar"):
        respuesta = await cliente.post(f"/api/v1/usuarios/{membresia}/{accion}", headers=de_admin)
        assert respuesta.status_code == 403, accion
        assert respuesta.json()["codigo"] == "ROL_NO_GESTIONABLE"
    activo = escenario.consultar("SELECT activo FROM membresias WHERE id = %s", (membresia,))
    assert activo is False


async def test_admin_con_otro_rol_sin_mfa_no_entra_al_conjunto(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    admin, conjunto, _ = _conjunto_con_admin(escenario, mfa=False)
    escenario.membresia(admin, conjunto, Rol.GUARD)
    respuesta = await cliente.get("/api/v1/unidades", headers=admin.encabezados(conjunto))
    assert respuesta.status_code == 403
    assert respuesta.json()["codigo"] == "MFA_REQUERIDO"


async def test_no_reenvia_invitacion_a_una_cuenta_con_rol_de_control(
    cliente: httpx.AsyncClient, escenario: Escenario, identidad: ProveedorIdentidadEnMemoria
) -> None:
    admin, conjunto, _ = _conjunto_con_admin(escenario)
    guarda = escenario.persona(mfa=True)
    membresia = escenario.membresia(guarda, conjunto, Rol.GUARD)
    escenario.membresia(guarda, escenario.conjunto(admin), Rol.ADMIN)
    respuesta = await cliente.post(
        f"/api/v1/usuarios/{membresia}/reenviar-invitacion", headers=admin.encabezados(conjunto)
    )
    assert respuesta.status_code == 403
    assert respuesta.json()["codigo"] == "CUENTA_DE_CONTROL"
    assert ("reenviar_invitacion", guarda.sub) not in identidad.llamadas


async def test_desactivar_deshabilita_la_cuenta_si_solo_quedan_membresias_vencidas(
    cliente: httpx.AsyncClient, escenario: Escenario, identidad: ProveedorIdentidadEnMemoria
) -> None:
    admin, conjunto, _ = _conjunto_con_admin(escenario)
    guarda = escenario.persona()
    membresia = escenario.membresia(guarda, conjunto, Rol.GUARD)
    vencida = escenario.membresia(
        guarda,
        conjunto,
        Rol.RESIDENT,
        escenario.unidad(conjunto, "501"),
        TipoResidente.PROPIETARIO,
    )
    escenario.consultar(
        "UPDATE membresias SET fecha_inicio = current_date - 400, "
        "fecha_fin = current_date - 30 WHERE id = %s RETURNING id",
        (vencida,),
    )
    respuesta = await cliente.post(
        f"/api/v1/usuarios/{membresia}/desactivar", headers=admin.encabezados(conjunto)
    )
    assert respuesta.status_code == 204
    assert identidad.cuentas[guarda.sub].habilitada is False


async def test_perfil_no_lista_membresias_que_aun_no_empiezan(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    _, conjunto, politica = _conjunto_con_admin(escenario)
    guarda = escenario.persona()
    escenario.acepta(guarda, politica)
    futura = escenario.membresia(guarda, conjunto, Rol.GUARD)
    escenario.consultar(
        "UPDATE membresias SET fecha_inicio = current_date + 7 WHERE id = %s RETURNING id",
        (futura,),
    )
    perfil = await cliente.get("/api/v1/me", headers=guarda.encabezados())
    assert perfil.status_code == 200, perfil.text
    assert perfil.json()["membresias"] == []


async def test_sincronizar_un_correo_de_otra_cuenta_es_un_conflicto(
    cliente: httpx.AsyncClient, escenario: Escenario, identidad: ProveedorIdentidadEnMemoria
) -> None:
    persona = escenario.persona()
    otra = escenario.persona()
    identidad.cuentas[persona.sub].email = otra.email
    respuesta = await cliente.post("/api/v1/me/sincronizar-email", headers=persona.encabezados())
    assert respuesta.status_code == 409
    assert respuesta.json()["codigo"] == "EMAIL_EN_USO"
