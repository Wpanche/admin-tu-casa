import io
from decimal import Decimal
from uuid import UUID

import httpx
from openpyxl import load_workbook

from app.domain.enums import Rol
from tests.conftest import Escenario, Persona


def _base(escenario: Escenario) -> tuple[Persona, UUID]:
    super_admin = escenario.persona(super_admin=True, mfa=True)
    politica = escenario.politica(super_admin)
    conjunto = escenario.conjunto(super_admin)
    admin = escenario.persona(mfa=True)
    escenario.acepta(admin, politica)
    escenario.membresia(admin, conjunto, Rol.ADMIN)
    return admin, conjunto


async def test_editar_unidad_y_renombrar_torre(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    admin, conjunto = _base(escenario)
    u1 = escenario.unidad(conjunto, "101")
    escenario.unidad(conjunto, "102")
    encabezados = admin.encabezados(conjunto)

    editada = await cliente.put(
        f"/api/v1/unidades/{u1}",
        headers=encabezados,
        json={"torreBloque": "T1", "numero": "101A", "tipo": "LOCAL"},
    )
    assert editada.status_code == 200
    assert editada.json()["numero"] == "101A"
    assert editada.json()["coeficiente"] == "1.0000"

    choque = await cliente.put(
        f"/api/v1/unidades/{u1}",
        headers=encabezados,
        json={"torreBloque": "T1", "numero": "102", "tipo": "LOCAL"},
    )
    assert choque.json()["codigo"] == "UNIDAD_EXISTENTE"

    renombrada = await cliente.post(
        "/api/v1/torres/renombrar", headers=encabezados, json={"actual": "T1", "nueva": "Torre 1"}
    )
    assert renombrada.json() == {"unidades": 2}
    torres = await cliente.get("/api/v1/torres", headers=encabezados)
    assert torres.json() == [{"nombre": "Torre 1", "unidades": 2}]


async def test_importacion_csv_con_vista_previa(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    admin, conjunto = _base(escenario)
    existente = escenario.unidad(conjunto, "101", Decimal("10.0000"), torre="A")
    encabezados = admin.encabezados(conjunto)
    csv = b"torre;numero;tipo;coeficiente\nA;101;CASA;50\nA;102;APARTAMENTO;50\n"

    previa = await cliente.post(
        "/api/v1/unidades/importacion/vista-previa",
        headers=encabezados,
        files={"archivo": ("censo.csv", csv, "text/csv")},
    )
    assert previa.status_code == 200, previa.text
    assert previa.json()["valido"] is True
    assert previa.json()["sumaProyectada"] == "100.0000"
    assert [f["accion"] for f in previa.json()["filas"]] == ["ACTUALIZAR", "CREAR"]

    aplicada = await cliente.post(
        "/api/v1/unidades/importacion",
        headers=encabezados,
        files={"archivo": ("censo.csv", csv, "text/csv")},
        data={"motivo": "Censo inicial"},
    )
    assert aplicada.status_code == 200, aplicada.text
    assert aplicada.json()["tiposCorregidos"] == 1
    assert aplicada.json()["solicitud"]["estado"] == "APROBADA"
    tipo = escenario.consultar("SELECT tipo FROM unidades WHERE id = %s", (existente,))
    assert tipo == "CASA"

    invalido = await cliente.post(
        "/api/v1/unidades/importacion",
        headers=encabezados,
        files={"archivo": ("censo.csv", b"torre,numero,tipo,coeficiente\nA,,CASA,1\n", "text/csv")},
        data={"motivo": "Censo"},
    )
    assert invalido.json()["codigo"] == "IMPORTACION_INVALIDA"


async def test_importacion_rechaza_archivos_grandes(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    admin, conjunto = _base(escenario)
    respuesta = await cliente.post(
        "/api/v1/unidades/importacion/vista-previa",
        headers=admin.encabezados(conjunto),
        files={"archivo": ("censo.csv", b"x" * 300_000, "text/csv")},
    )
    assert respuesta.json()["codigo"] == "ARCHIVO_MUY_GRANDE"
    # Con el límite de pruebas (menos de 1 MB) el mensaje no dice «0 MB».
    assert "0 MB" not in respuesta.json()["mensaje"]
    assert "KB" in respuesta.json()["mensaje"]


async def test_plantilla_de_unidades_y_carga_en_excel(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    admin, conjunto = _base(escenario)
    escenario.unidad(conjunto, "101", Decimal("40.0000"), torre="A")
    encabezados = admin.encabezados(conjunto)

    plantilla = await cliente.get("/api/v1/unidades/importacion/plantilla", headers=encabezados)
    assert plantilla.status_code == 200, plantilla.text
    assert plantilla.headers["content-type"].startswith("application/vnd.openxmlformats")
    assert "plantilla-unidades.xlsx" in plantilla.headers["content-disposition"]

    libro = load_workbook(io.BytesIO(plantilla.content))
    hoja = libro["Datos"]
    assert [c.value for c in hoja[2]] == ["A", "101", "APARTAMENTO", "40.0000"]
    hoja.append(["A", "102", "CASA", "60"])
    salida = io.BytesIO()
    libro.save(salida)

    previa = await cliente.post(
        "/api/v1/unidades/importacion/vista-previa",
        headers=encabezados,
        files={"archivo": ("censo.xlsx", salida.getvalue(), plantilla.headers["content-type"])},
    )
    assert previa.status_code == 200, previa.text
    assert previa.json()["valido"] is True
    assert [f["accion"] for f in previa.json()["filas"]] == ["SIN_CAMBIOS", "CREAR"]
    assert previa.json()["sumaProyectada"] == "100.0000"


async def test_plantilla_de_unidades_solo_para_admin(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    _, conjunto = _base(escenario)
    guarda = escenario.persona()
    escenario.membresia(guarda, conjunto, Rol.GUARD)
    respuesta = await cliente.get(
        "/api/v1/unidades/importacion/plantilla", headers=guarda.encabezados(conjunto)
    )
    assert respuesta.status_code == 403
