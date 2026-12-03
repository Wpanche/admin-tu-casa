from datetime import date, timedelta
from uuid import UUID

import httpx

from app.api.deps import Dependencias
from app.domain.enums import Rol, TipoResidente
from app.main import ejecutar_tareas_periodicas
from tests.conftest import Escenario, Persona
from tests.dobles import EnviadorEnMemoria

PDF = b"%PDF-1.7\n% documento de prueba\n"
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 16


def _base(escenario: Escenario) -> tuple[Persona, UUID, UUID, UUID]:
    super_admin = escenario.persona(super_admin=True, mfa=True)
    politica = escenario.politica(super_admin)
    conjunto = escenario.conjunto(super_admin)
    admin = escenario.persona(mfa=True)
    escenario.acepta(admin, politica)
    escenario.membresia(admin, conjunto, Rol.ADMIN)
    return admin, conjunto, politica, escenario.unidad(conjunto, "101")


def _residente(
    escenario: Escenario, conjunto: UUID, politica: UUID, unidad: UUID, tipo: TipoResidente
) -> Persona:
    persona = escenario.persona()
    escenario.acepta(persona, politica)
    if tipo == TipoResidente.ARRENDATARIO:
        escenario.consultar(
            "INSERT INTO membresias (usuario_id, conjunto_id, unidad_id, rol, tipo_residente, "
            "reside_en_unidad, fecha_fin) VALUES (%s, %s, %s, 'RESIDENT', 'ARRENDATARIO', true, "
            "current_date + 100) RETURNING id",
            (persona.id, conjunto, unidad),
        )
    else:
        escenario.membresia(persona, conjunto, Rol.RESIDENT, unidad, tipo)
    return persona


async def test_vehiculos_por_unidad(cliente: httpx.AsyncClient, escenario: Escenario) -> None:
    admin, conjunto, politica, unidad = _base(escenario)
    residente = _residente(escenario, conjunto, politica, unidad, TipoResidente.PROPIETARIO)
    otra = escenario.unidad(conjunto, "102")

    creado = await cliente.post(
        f"/api/v1/unidades/{unidad}/vehiculos",
        headers=residente.encabezados(conjunto),
        json={"placa": "abc-123", "tipo": "CARRO", "marcaColor": "Gris"},
    )
    assert creado.status_code == 201, creado.text
    assert creado.json()["placa"] == "ABC123"

    duplicado = await cliente.post(
        f"/api/v1/unidades/{unidad}/vehiculos",
        headers=admin.encabezados(conjunto),
        json={"placa": "ABC 123", "tipo": "CARRO"},
    )
    assert duplicado.status_code == 409

    ajena = await cliente.post(
        f"/api/v1/unidades/{otra}/vehiculos",
        headers=residente.encabezados(conjunto),
        json={"placa": "XYZ987", "tipo": "MOTO"},
    )
    assert ajena.status_code == 404

    todos = await cliente.get("/api/v1/vehiculos", headers=admin.encabezados(conjunto))
    assert [v["placa"] for v in todos.json()] == ["ABC123"]
    borrado = await cliente.delete(
        f"/api/v1/vehiculos/{creado.json()['id']}", headers=residente.encabezados(conjunto)
    )
    assert borrado.status_code == 204


async def test_mascota_peligrosa_exige_poliza_y_recordatorios(
    cliente: httpx.AsyncClient,
    escenario: Escenario,
    dependencias: Dependencias,
    enviador: EnviadorEnMemoria,
) -> None:
    admin, conjunto, politica, unidad = _base(escenario)
    residente = _residente(escenario, conjunto, politica, unidad, TipoResidente.PROPIETARIO)
    url = f"/api/v1/unidades/{unidad}/mascotas"
    datos = {
        "nombre": "Rocco",
        "especie": "Perro",
        "raza": "Pitbull",
        "potencialmentePeligrosa": True,
    }

    sin_poliza = await cliente.post(url, headers=residente.encabezados(conjunto), json=datos)
    assert sin_poliza.json()["codigo"] == "POLIZA_REQUERIDA"

    pronto = (date.today() + timedelta(days=5)).isoformat()
    creada = await cliente.post(
        url,
        headers=residente.encabezados(conjunto),
        json={**datos, "polizaVence": pronto, "vacunasVigentesHasta": "2030-01-01"},
    )
    assert creada.status_code == 201, creada.text
    mascota_id = creada.json()["id"]

    adjunto = await cliente.post(
        f"/api/v1/mascotas/{mascota_id}/archivos/POLIZA",
        headers=residente.encabezados(conjunto),
        files={"archivo": ("poliza.png", PNG, "image/png")},
    )
    assert adjunto.status_code == 200, adjunto.text
    assert adjunto.json()["poliza"]["tipoContenido"] == "image/png"
    descarga = await cliente.get(
        f"/api/v1/mascotas/{mascota_id}/archivos/POLIZA", headers=residente.encabezados(conjunto)
    )
    assert descarga.json()["url"].startswith("https://almacen-de-pruebas.invalid/")

    vencimientos = await cliente.get(
        "/api/v1/mascotas/vencimientos", headers=admin.encabezados(conjunto)
    )
    assert [(v["nombre"], v["tipo"]) for v in vencimientos.json()] == [("Rocco", "POLIZA")]

    primera = await ejecutar_tareas_periodicas(dependencias)
    assert primera["recordatoriosMascotas"] == 1
    segunda = await ejecutar_tareas_periodicas(dependencias)
    assert segunda["recordatoriosMascotas"] == 0
    destinatarios = {d for d, a, _ in enviador.enviados if "Rocco" in a}
    assert destinatarios == {admin.email, residente.email}


async def test_visibilidad_de_documentos(cliente: httpx.AsyncClient, escenario: Escenario) -> None:
    admin, conjunto, politica, unidad = _base(escenario)
    propietario = _residente(escenario, conjunto, politica, unidad, TipoResidente.PROPIETARIO)
    arrendatario = _residente(escenario, conjunto, politica, unidad, TipoResidente.ARRENDATARIO)
    guarda = escenario.persona()
    escenario.acepta(guarda, politica)
    escenario.membresia(guarda, conjunto, Rol.GUARD)

    async def publicar(titulo: str, categoria: str, visible: bool) -> str:
        respuesta = await cliente.post(
            "/api/v1/documentos",
            headers=admin.encabezados(conjunto),
            files={"archivo": (f"{titulo}.pdf", PDF, "application/pdf")},
            data={
                "titulo": titulo,
                "categoria": categoria,
                "visibleParaResidentes": str(visible).lower(),
            },
        )
        assert respuesta.status_code == 201, respuesta.text
        return str(respuesta.json()["id"])

    reglamento = await publicar("Reglamento", "REGLAMENTO_PH", True)
    estados = await publicar("Estados 2026", "ESTADOS_FINANCIEROS", True)
    borrador = await publicar("Borrador manual", "MANUAL_CONVIVENCIA", False)

    async def titulos(persona: Persona) -> set[str]:
        respuesta = await cliente.get("/api/v1/documentos", headers=persona.encabezados(conjunto))
        assert respuesta.status_code == 200, respuesta.text
        return {d["titulo"] for d in respuesta.json()}

    assert await titulos(admin) == {"Reglamento", "Estados 2026", "Borrador manual"}
    assert await titulos(propietario) == {"Reglamento", "Estados 2026"}
    assert await titulos(arrendatario) == {"Reglamento"}
    sin_acceso = await cliente.get("/api/v1/documentos", headers=guarda.encabezados(conjunto))
    assert sin_acceso.status_code == 403

    oculto = await cliente.get(
        f"/api/v1/documentos/{estados}/descarga", headers=arrendatario.encabezados(conjunto)
    )
    assert oculto.status_code == 404
    permitido = await cliente.get(
        f"/api/v1/documentos/{reglamento}/descarga", headers=arrendatario.encabezados(conjunto)
    )
    assert permitido.status_code == 200

    retirado = await cliente.delete(
        f"/api/v1/documentos/{borrador}", headers=admin.encabezados(conjunto)
    )
    assert retirado.status_code == 204
    assert await titulos(admin) == {"Reglamento", "Estados 2026"}
