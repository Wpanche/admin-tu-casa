import httpx

from app.api.deps import Dependencias
from app.domain.enums import Rol
from tests.api.test_suscripciones import _EMISOR, _tarifa, suscripcion_inicial
from tests.conftest import Escenario, Persona
from tests.dobles import ProveedorIdentidadEnMemoria


def _super_admin(escenario: Escenario, *, mfa: bool = True) -> Persona:
    persona = escenario.persona(super_admin=True, mfa=mfa)
    escenario.acepta(persona, escenario.politica(persona))
    return persona


async def test_super_admin_sin_mfa_no_opera(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    persona = _super_admin(escenario, mfa=False)
    respuesta = await cliente.get("/api/v1/plataforma/conjuntos", headers=persona.encabezados())
    assert respuesta.status_code == 403
    assert respuesta.json()["codigo"] == "MFA_REQUERIDO"


async def test_usuario_comun_no_accede_a_la_plataforma(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    super_admin = _super_admin(escenario)
    persona = escenario.persona(mfa=True)
    escenario.acepta(persona, escenario.politica(super_admin))
    respuesta = await cliente.get("/api/v1/plataforma/conjuntos", headers=persona.encabezados())
    assert respuesta.status_code == 403
    assert respuesta.json()["codigo"] == "SOLO_SUPER_ADMIN"


async def test_crea_conjunto_e_invita_a_su_administrador(
    cliente: httpx.AsyncClient,
    escenario: Escenario,
    identidad: ProveedorIdentidadEnMemoria,
    dependencias: Dependencias,
) -> None:
    super_admin = _super_admin(escenario)
    sa = super_admin.encabezados()
    hoy = dependencias.hoy()
    await cliente.post("/api/v1/plataforma/tarifas", headers=sa, json=_tarifa(hoy, diasPrueba=30))
    await cliente.put("/api/v1/plataforma/datos-facturacion", headers=sa, json=_EMISOR)
    creado = await cliente.post(
        "/api/v1/plataforma/conjuntos",
        json={
            "nombre": "Conjunto registrado en la prueba",
            "nit": "900123456-7",
            "direccion": "Dirección registrada",
            "ciudad": "Ciudad registrada",
            **await suscripcion_inicial(cliente, sa, hoy),
        },
        headers=sa,
    )
    assert creado.status_code == 201, creado.text
    conjunto_id = creado.json()["id"]
    assert creado.json()["etapa"] == "CONFIGURACION_INICIAL"

    duplicado = await cliente.post(
        "/api/v1/plataforma/conjuntos",
        json={**creado.json(), **await suscripcion_inicial(cliente, sa, hoy)},
        headers=super_admin.encabezados(),
    )
    assert duplicado.status_code == 409

    invitacion = await cliente.post(
        f"/api/v1/plataforma/conjuntos/{conjunto_id}/administradores",
        json={"email": "administracion@pruebas.example.com", "nombreCompleto": "Administración"},
        headers=super_admin.encabezados(),
    )
    assert invitacion.status_code == 201, invitacion.text
    assert invitacion.json()["rol"] == Rol.ADMIN
    assert [accion for accion, _ in identidad.llamadas] == ["invitar"]

    repetida = await cliente.post(
        f"/api/v1/plataforma/conjuntos/{conjunto_id}/administradores",
        json={"email": "administracion@pruebas.example.com", "nombreCompleto": "Administración"},
        headers=super_admin.encabezados(),
    )
    assert repetida.status_code == 409
    assert repetida.json()["codigo"] == "MEMBRESIA_EXISTENTE"


async def test_perfil_indica_super_admin_y_mfa_requerido(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    super_admin = _super_admin(escenario)
    perfil = (await cliente.get("/api/v1/me", headers=super_admin.encabezados())).json()
    assert perfil["superAdmin"] is True
    assert perfil["mfaRequerido"] is True
    assert perfil["politicaDatosAceptada"] is True
