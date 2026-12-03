from decimal import Decimal
from uuid import UUID, uuid4

import httpx
import psycopg
import pytest

from app.domain.enums import Rol, TipoResidente
from tests.conftest import Escenario, Persona
from tests.dobles import AlmacenEnMemoria

PDF = b"%PDF-1.7\n% acta de prueba\n"


def _base(escenario: Escenario) -> tuple[Persona, Persona, UUID, UUID]:
    super_admin = escenario.persona(super_admin=True, mfa=True)
    politica = escenario.politica(super_admin)
    escenario.acepta(super_admin, politica)
    conjunto = escenario.conjunto(super_admin)
    admin = escenario.persona(mfa=True)
    escenario.acepta(admin, politica)
    escenario.membresia(admin, conjunto, Rol.ADMIN)
    return super_admin, admin, conjunto, politica


async def _subir_acta(cliente: httpx.AsyncClient, sa: Persona, conjunto: UUID) -> str:
    respuesta = await cliente.post(
        f"/api/v1/plataforma/conjuntos/{conjunto}/actas",
        headers=sa.encabezados(),
        files={"archivo": ("acta-asamblea.pdf", PDF, "application/pdf")},
        data={"titulo": "Acta asamblea ordinaria", "visibleParaResidentes": "true"},
    )
    assert respuesta.status_code == 201, respuesta.text
    return str(respuesta.json()["id"])


async def test_subir_acta_valida_el_contenido(
    cliente: httpx.AsyncClient, escenario: Escenario, almacen: AlmacenEnMemoria
) -> None:
    sa, _, conjunto, _ = _base(escenario)
    falso = await cliente.post(
        f"/api/v1/plataforma/conjuntos/{conjunto}/actas",
        headers=sa.encabezados(),
        files={"archivo": ("acta.pdf", b"MZ ejecutable", "application/pdf")},
        data={"titulo": "Acta"},
    )
    assert falso.json()["codigo"] == "TIPO_ARCHIVO_NO_PERMITIDO"
    acta = await _subir_acta(cliente, sa, conjunto)
    actas = await cliente.get(
        f"/api/v1/plataforma/conjuntos/{conjunto}/actas", headers=sa.encabezados()
    )
    assert [a["id"] for a in actas.json()] == [acta]
    assert len(almacen.objetos) == 1


async def test_consejero_debe_ser_propietario_y_su_retiro_reevalua_solicitudes(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    sa, admin, conjunto, politica = _base(escenario)
    unidad = escenario.unidad(conjunto, "101", Decimal("60.0000"))
    otra = escenario.unidad(conjunto, "102", Decimal("40.0000"))
    acta = await _subir_acta(cliente, sa, conjunto)
    base = f"/api/v1/plataforma/conjuntos/{conjunto}"

    externo = escenario.persona()
    rechazo = await cliente.post(
        f"{base}/consejeros",
        headers=sa.encabezados(),
        json={"usuarioId": str(externo.id), "actaId": acta},
    )
    assert rechazo.json()["codigo"] == "NO_ES_PROPIETARIO"

    consejeros = []
    for u in (unidad, otra):
        persona = escenario.persona()
        escenario.acepta(persona, politica)
        escenario.membresia(persona, conjunto, Rol.RESIDENT, u, TipoResidente.PROPIETARIO)
        registro = await cliente.post(
            f"{base}/consejeros",
            headers=sa.encabezados(),
            json={"usuarioId": str(persona.id), "actaId": acta},
        )
        assert registro.status_code == 201, registro.text
        consejeros.append((persona, registro.json()["membresiaId"]))

    escenario.en_operacion(conjunto)
    solicitud = await cliente.post(
        "/api/v1/configuracion/cambios",
        headers=admin.encabezados(conjunto),
        json={
            "motivo": "Teléfono",
            "cambios": [{"parametro": "general.telefono", "valor": "6041234567"}],
        },
    )
    solicitud_id = solicitud.json()["id"]
    (c1, _), (_, membresia_c2) = consejeros
    voto = await cliente.post(
        f"/api/v1/configuracion/solicitudes/{solicitud_id}/votos",
        headers=c1.encabezados(conjunto),
        json={"voto": "APROBADA"},
    )
    assert voto.json()["estado"] == "PENDIENTE"

    retiro = await cliente.post(f"{base}/organos/{membresia_c2}/retirar", headers=sa.encabezados())
    assert retiro.status_code == 204
    resuelta = await cliente.get(
        f"/api/v1/configuracion/solicitudes/{solicitud_id}", headers=admin.encabezados(conjunto)
    )
    assert resuelta.json()["estado"] == "APROBADA"
    organos = await cliente.get(f"{base}/organos", headers=sa.encabezados())
    assert [o["rol"] for o in organos.json()] == ["CONSEJO"]


async def test_un_solo_revisor_fiscal(cliente: httpx.AsyncClient, escenario: Escenario) -> None:
    sa, _, conjunto, _ = _base(escenario)
    acta = await _subir_acta(cliente, sa, conjunto)
    url = f"/api/v1/plataforma/conjuntos/{conjunto}/revisor-fiscal"
    datos = {"email": "revisor@pruebas.example.com", "nombreCompleto": "Revisora", "actaId": acta}
    primero = await cliente.post(url, headers=sa.encabezados(), json=datos)
    assert primero.status_code == 201, primero.text
    assert primero.json()["rol"] == "REVISOR_FISCAL"
    segundo = await cliente.post(
        url, headers=sa.encabezados(), json={**datos, "email": "otro@pruebas.example.com"}
    )
    assert segundo.json()["codigo"] == "REVISOR_EXISTENTE"


async def test_consejero_sin_acta_se_rechaza(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    sa, admin, conjunto, politica = _base(escenario)
    unidad = escenario.unidad(conjunto, "101", Decimal("100.0000"))
    propietario = escenario.con_consentimiento(escenario.persona(), politica)
    escenario.membresia(propietario, conjunto, Rol.RESIDENT, unidad, TipoResidente.PROPIETARIO)
    url = f"/api/v1/plataforma/conjuntos/{conjunto}/consejeros"
    usuario = {"usuarioId": str(propietario.id)}

    sin_acta = await cliente.post(url, headers=sa.encabezados(), json=usuario)
    assert sin_acta.status_code == 422
    nula = await cliente.post(url, headers=sa.encabezados(), json={**usuario, "actaId": None})
    assert nula.status_code == 422
    # Un documento que no es un acta de asamblea, o el acta de otro conjunto, no sirven.
    reglamento = escenario.documento(conjunto, sa, categoria="REGLAMENTO_PH")
    otro_conjunto = escenario.conjunto(sa)
    acta_ajena = escenario.documento(otro_conjunto, sa)
    for documento in (reglamento, acta_ajena, uuid4()):
        rechazo = await cliente.post(
            url, headers=sa.encabezados(), json={**usuario, "actaId": str(documento)}
        )
        assert rechazo.status_code == 404, documento
        assert rechazo.json()["codigo"] == "ACTA_NO_ENCONTRADA"

    # Tampoco por fuera del API: la base de datos exige el acta del consejero.
    with pytest.raises(psycopg.errors.CheckViolation):
        escenario.consultar(
            "INSERT INTO membresias (usuario_id, conjunto_id, rol) VALUES (%s, %s, 'CONSEJO') "
            "RETURNING id",
            (propietario.id, conjunto),
        )
    consejeros = escenario.consultar(
        "SELECT count(*) FROM membresias WHERE conjunto_id = %s AND rol = 'CONSEJO'", (conjunto,)
    )
    assert consejeros == 0

    # Sin consejo registrado el conjunto no pasa a operación.
    operacion = await cliente.post(
        "/api/v1/configuracion/operacion",
        headers=admin.encabezados(conjunto),
        json={"motivo": "Configuración inicial lista"},
    )
    assert operacion.json()["codigo"] == "SIN_CONSEJO"
    etapa = escenario.consultar("SELECT etapa FROM conjuntos WHERE id = %s", (conjunto,))
    assert etapa == "CONFIGURACION_INICIAL"
