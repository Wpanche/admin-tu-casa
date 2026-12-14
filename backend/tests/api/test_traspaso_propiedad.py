"""Traspaso de propiedad (venta) y la regla de al menos un propietario por unidad."""

from datetime import date, timedelta
from uuid import UUID

import httpx

from app.domain.enums import Rol, TipoResidente
from tests.conftest import Escenario, Persona
from tests.dobles import ProveedorIdentidadEnMemoria


def _base(escenario: Escenario) -> tuple[Persona, UUID, UUID, UUID]:
    super_admin = escenario.persona(super_admin=True, mfa=True)
    politica = escenario.politica(super_admin)
    conjunto = escenario.conjunto(super_admin)
    admin = escenario.persona(mfa=True)
    escenario.acepta(admin, politica)
    escenario.membresia(admin, conjunto, Rol.ADMIN)
    return admin, conjunto, politica, escenario.unidad(conjunto, "101")


def _propietario(
    escenario: Escenario, conjunto: UUID, politica: UUID, unidad: UUID, desde: date | None = None
) -> tuple[Persona, UUID]:
    persona = escenario.persona()
    escenario.acepta(persona, politica)
    membresia = escenario.membresia(
        persona, conjunto, Rol.RESIDENT, unidad, TipoResidente.PROPIETARIO
    )
    if desde is not None:
        escenario.consultar(
            "UPDATE membresias SET fecha_inicio = %s WHERE id = %s RETURNING id",
            (desde, membresia),
        )
    return persona, membresia


async def test_retirar_propietario_exige_que_quede_otro(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    admin, conjunto, politica, unidad = _base(escenario)
    unico, unico_id = _propietario(escenario, conjunto, politica, unidad)

    # Nadie retira al último propietario, ni la administración ni él mismo.
    for quien in (admin, unico):
        respuesta = await cliente.post(
            f"/api/v1/ocupantes/{unico_id}/terminar", headers=quien.encabezados(conjunto)
        )
        assert respuesta.status_code == 409, respuesta.text
        assert respuesta.json()["codigo"] == "ULTIMO_PROPIETARIO"

    # Con un copropietario, un propietario retira al otro (o a sí mismo) desde su cuenta.
    copropietario, copropietario_id = _propietario(escenario, conjunto, politica, unidad)
    retirado = await cliente.post(
        f"/api/v1/ocupantes/{copropietario_id}/terminar", headers=unico.encabezados(conjunto)
    )
    assert retirado.status_code == 204, retirado.text
    # Ahora vuelve a ser el único.
    ultimo = await cliente.post(
        f"/api/v1/ocupantes/{unico_id}/terminar", headers=admin.encabezados(conjunto)
    )
    assert ultimo.json()["codigo"] == "ULTIMO_PROPIETARIO"

    # Un propietario de otra unidad no retira propietarios ajenos.
    otra = escenario.unidad(conjunto, "102")
    vecino, _ = _propietario(escenario, conjunto, politica, otra)
    _, segundo_id = _propietario(escenario, conjunto, politica, unidad)
    ajeno = await cliente.post(
        f"/api/v1/ocupantes/{segundo_id}/terminar", headers=vecino.encabezados(conjunto)
    )
    # La unidad ajena ni siquiera se le revela.
    assert ajeno.status_code == 404
    assert copropietario  # se usó solo para crear su membresía


async def test_traspaso_de_propiedad_con_fecha_de_venta(
    cliente: httpx.AsyncClient, escenario: Escenario, identidad: ProveedorIdentidadEnMemoria
) -> None:
    admin, conjunto, politica, unidad = _base(escenario)
    hace_un_ano = date.today() - timedelta(days=365)
    vendedor, vendedor_id = _propietario(escenario, conjunto, politica, unidad, desde=hace_un_ano)
    # Un familiar en el hogar del vendedor sale con él.
    alta = await cliente.post(
        f"/api/v1/unidades/{unidad}/ocupantes",
        headers=admin.encabezados(conjunto),
        json={
            "email": "familiar@pruebas.example.com",
            "nombreCompleto": "Familiar del vendedor",
            "tipo": "FAMILIAR",
            "hogarDeId": str(vendedor_id),
        },
    )
    assert alta.status_code == 201, alta.text
    familiar_id = alta.json()["membresiaId"]
    escenario.consultar(
        "UPDATE membresias SET fecha_inicio = %s WHERE id = %s RETURNING id",
        (hace_un_ano, familiar_id),
    )
    familiar_sub = escenario.consultar(
        "SELECT cognito_sub FROM usuarios WHERE email = %s", ("familiar@pruebas.example.com",)
    )
    venta = date.today() - timedelta(days=10)
    url = f"/api/v1/unidades/{unidad}/traspaso"
    nuevo = {"email": "compradora@pruebas.example.com", "nombreCompleto": "Ana Compradora"}

    # Solo la administración registra el traspaso.
    del_propietario = await cliente.post(
        url,
        headers=vendedor.encabezados(conjunto),
        json={"fecha": venta.isoformat(), "salientes": [str(vendedor_id)], "nuevos": [nuevo]},
    )
    assert del_propietario.status_code == 403

    futura = await cliente.post(
        url,
        headers=admin.encabezados(conjunto),
        json={
            "fecha": (date.today() + timedelta(days=1)).isoformat(),
            "salientes": [str(vendedor_id)],
            "nuevos": [nuevo],
        },
    )
    assert futura.json()["codigo"] == "FECHA_FUTURA"
    mismo = await cliente.post(
        url,
        headers=admin.encabezados(conjunto),
        json={
            "fecha": venta.isoformat(),
            "salientes": [str(vendedor_id)],
            "nuevos": [{"email": vendedor.email, "nombreCompleto": "El mismo"}],
        },
    )
    assert mismo.json()["codigo"] == "PROPIETARIO_SALIENTE"
    no_propietario = await cliente.post(
        url,
        headers=admin.encabezados(conjunto),
        json={"fecha": venta.isoformat(), "salientes": [str(familiar_id)], "nuevos": [nuevo]},
    )
    assert no_propietario.json()["codigo"] == "PROPIETARIO_NO_ENCONTRADO"

    traspaso = await cliente.post(
        url,
        headers=admin.encabezados(conjunto),
        json={"fecha": venta.isoformat(), "salientes": [str(vendedor_id)], "nuevos": [nuevo]},
    )
    assert traspaso.status_code == 201, traspaso.text
    [compradora] = traspaso.json()
    assert compradora["tipoResidente"] == "PROPIETARIO"
    assert compradora["fechaInicio"] == venta.isoformat()

    ocupantes = await cliente.get(
        f"/api/v1/unidades/{unidad}/ocupantes", headers=admin.encabezados(conjunto)
    )
    assert [o["nombreCompleto"] for o in ocupantes.json()] == ["Ana Compradora"]
    # Vendedor y familiar cierran su periodo en la fecha de la venta y pierden el acceso.
    for membresia in (vendedor_id, familiar_id):
        assert (
            escenario.consultar("SELECT fecha_fin FROM membresias WHERE id = %s", (membresia,))
            == venta
        )
    # Sin conjuntos, conservan solo el ingreso a «Mis datos» (Ley 1581).
    for sub in (vendedor.sub, familiar_sub):
        assert ("cerrar_sesiones", sub) in identidad.llamadas
    assert (
        escenario.consultar(
            "SELECT count(*) FROM audit_log WHERE accion = 'TRASPASO_PROPIEDAD' "
            "AND entidad_id = %s",
            (str(unidad),),
        )
        == 1
    )
