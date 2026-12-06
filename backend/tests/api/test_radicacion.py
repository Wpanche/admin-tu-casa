"""Fase 14: radicación de facturas electrónicas y cuentas de cobro de proveedores."""

from datetime import timedelta

import httpx

from app.api.deps import Dependencias
from app.main import ejecutar_tareas_periodicas
from tests.api.test_transparencia import _conjunto, _hoy
from tests.conftest import Escenario
from tests.factura_dian import Factura, adjunto, invoice, paquete_zip

PDF = b"%PDF-1.4 representacion grafica"
NIT_PROVEEDOR = "900555111"  # El proveedor de _conjunto está registrado como 900555111-2.
CORREO_PROVEEDOR = "facturacion@proveedor.example.com"


def _factura(nit_conjunto: str, **cambios: object) -> Factura:
    datos: dict[str, object] = {
        "numero": "FE-1024",
        "nit_emisor": NIT_PROVEEDOR,
        "nombre_emisor": "Jardines del Valle S.A.S.",
        "nit_adquiriente": nit_conjunto,
        "total": "1190000.00",
        "iva": "190000.00",
        "fecha": _hoy() - timedelta(days=5),
        "vence": _hoy() + timedelta(days=2),
        "lineas": ("Poda de zonas verdes",),
    }
    datos.update(cambios)
    return Factura(**datos)  # type: ignore[arg-type]


def _correos(escenario: Escenario, destinatario: str, tipo: str) -> int:
    return int(
        escenario.consultar(
            "SELECT count(*) FROM envios_correo WHERE destinatario = %s AND tipo = %s",
            (destinatario, tipo),
        )
    )


async def test_radicacion_de_la_administracion_y_conversion_en_egreso(  # noqa: PLR0915
    cliente: httpx.AsyncClient, escenario: Escenario, dependencias: Dependencias
) -> None:
    c = await _conjunto(cliente, escenario)
    nit = str(escenario.consultar("SELECT nit FROM conjuntos WHERE id = %s", (c.id,)))
    admin = c.de(c.admin)

    async def radicar_factura(contenido: bytes, **otros: tuple[str, bytes, str]) -> httpx.Response:
        archivos = {"factura": ("factura.zip", contenido, "application/zip"), **otros}
        return await cliente.post(
            "/api/v1/radicados",
            headers=admin,
            data={"tipo": "FACTURA_ELECTRONICA"},
            files=archivos,
        )

    # El ZIP del correo del proveedor trae el XML y el PDF; los datos salen del XML.
    factura = _factura(nit)
    radicado = await radicar_factura(paquete_zip(adjunto(factura), PDF))
    assert radicado.status_code == 201, radicado.text
    datos = radicado.json()
    assert datos["rotulo"] == f"R-{_hoy().year}-0001"
    assert (datos["numero"], datos["valor"], datos["iva"]) == ("FE-1024", 1_190_000, 190_000)
    assert datos["proveedorId"] == c.proveedor
    assert datos["cufe"] == factura.cufe_calculado
    assert datos["concepto"] == "Poda de zonas verdes"
    assert (datos["estado"], datos["origen"], datos["tieneXml"]) == (
        "RADICADO",
        "ADMINISTRACION",
        True,
    )
    radicado_id = datos["id"]

    repetido = await radicar_factura(paquete_zip(adjunto(factura), PDF))
    assert repetido.status_code == 409
    assert repetido.json()["codigo"] == "DOCUMENTO_YA_RADICADO"
    ajena = await radicar_factura(paquete_zip(adjunto(_factura("800111222", numero="FE-2")), PDF))
    assert ajena.json()["codigo"] == "FACTURA_DE_OTRO_ADQUIRIENTE"
    desconocido = await radicar_factura(
        paquete_zip(adjunto(_factura(nit, numero="FE-3", nit_emisor="811000999")), PDF)
    )
    assert desconocido.json()["codigo"] == "PROVEEDOR_NO_REGISTRADO"
    sin_pdf = await radicar_factura(invoice(_factura(nit, numero="FE-4")).encode())
    assert sin_pdf.json()["codigo"] == "FALTA_PDF"
    # El XML suelto se acepta si el PDF va aparte.
    suelto = await radicar_factura(
        invoice(_factura(nit, numero="FE-4", vence=None)).encode(),
        documento=("FE-4.pdf", PDF, "application/pdf"),
    )
    assert suelto.status_code == 201, suelto.text

    # El consejo ve la bandeja pero no radica.
    bandeja = await cliente.get("/api/v1/radicados", headers=c.de(c.consejeros[0]))
    assert [r["numero"] for r in bandeja.json()] == ["FE-4", "FE-1024"]
    consejero = await cliente.post(
        "/api/v1/radicados",
        headers=c.de(c.consejeros[0]),
        data={"tipo": "FACTURA_ELECTRONICA"},
        files={"factura": ("f.zip", paquete_zip(adjunto(factura), PDF), "application/zip")},
    )
    assert consejero.status_code == 403
    pdf = await cliente.get(f"/api/v1/radicados/{radicado_id}/documento", headers=admin)
    assert pdf.status_code == 200, pdf.text

    # El egreso toma proveedor, fecha, valor y soporte del documento.
    egreso = await cliente.post(
        f"/api/v1/radicados/{radicado_id}/egreso",
        headers=admin,
        json={"categoriaId": c.categoria, "medioPago": "TRANSFERENCIA"},
    )
    assert egreso.status_code == 201, egreso.text
    cuerpo = egreso.json()
    assert cuerpo["egreso"]["valor"] == 1_190_000
    assert cuerpo["egreso"]["estado"] == "BORRADOR"
    assert cuerpo["egreso"]["fecha"] == factura.fecha.isoformat()
    assert cuerpo["radicado"]["estado"] == "EN_EGRESO"
    assert cuerpo["radicado"]["egresoRotulo"].startswith("E-")
    otra_vez = await cliente.post(
        f"/api/v1/radicados/{radicado_id}/egreso",
        headers=admin,
        json={"categoriaId": c.categoria, "medioPago": "TRANSFERENCIA"},
    )
    assert otra_vez.json()["codigo"] == "RADICADO_RESUELTO"

    # Si el egreso se anula, el documento vuelve a la bandeja.
    anulado = await cliente.post(
        f"/api/v1/egresos/{cuerpo['egreso']['id']}/anulacion",
        headers=admin,
        json={"motivo": "Se registró con la categoría equivocada"},
    )
    assert anulado.status_code == 200, anulado.text
    pendientes = await cliente.get(
        "/api/v1/radicados", headers=admin, params={"estado": "RADICADO"}
    )
    assert {r["numero"] for r in pendientes.json()} == {"FE-4", "FE-1024"}

    # Vence en dos días y el aviso es de tres: la administración recibe un solo aviso.
    resultado = await ejecutar_tareas_periodicas(dependencias)
    assert resultado["documentosRadicadosPorVencer"] >= 1
    assert _correos(escenario, c.admin.email, "DOCUMENTOS_POR_VENCER") == 1
    await ejecutar_tareas_periodicas(dependencias)
    assert _correos(escenario, c.admin.email, "DOCUMENTOS_POR_VENCER") == 1


async def test_el_proveedor_radica_con_su_enlace(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    c = await _conjunto(cliente, escenario)
    nit = str(escenario.consultar("SELECT nit FROM conjuntos WHERE id = %s", (c.id,)))
    admin = c.de(c.admin)

    invalido = await cliente.post(
        "/api/v1/radicacion/enlaces",
        headers=admin,
        json={"proveedorId": c.proveedor, "correo": "no-es-correo", "dias": 30},
    )
    assert invalido.json()["codigo"] == "CORREO_INVALIDO"
    creado = await cliente.post(
        "/api/v1/radicacion/enlaces",
        headers=admin,
        json={"proveedorId": c.proveedor, "correo": CORREO_PROVEEDOR, "dias": 30},
    )
    assert creado.status_code == 201, creado.text
    url = creado.json()["url"]
    assert "/radicar/" in url
    token = url.rsplit("/", 1)[-1]
    assert _correos(escenario, CORREO_PROVEEDOR, "ENLACE_RADICACION") == 1
    vigentes = await cliente.get("/api/v1/radicacion/enlaces", headers=admin)
    assert [e["correo"] for e in vigentes.json()] == [CORREO_PROVEEDOR]
    assert (
        await cliente.get("/api/v1/radicacion/enlaces", headers=c.de(c.auditor))
    ).status_code == 403

    # Sin sesión: el enlace es la credencial.
    publica = f"/api/v1/publico/radicacion/{token}"
    portal = await cliente.get(publica)
    assert portal.status_code == 200, portal.text
    assert portal.json()["proveedor"] == "Jardines del Valle"
    assert portal.json()["radicados"] == []

    cuenta = await cliente.post(
        publica,
        data={
            "tipo": "CUENTA_COBRO",
            "numero": "CC-7",
            "fechaEmision": _hoy().isoformat(),
            "valor": "350000",
            "concepto": "Arreglo de la puerta del shut de basuras",
        },
        files={"documento": ("cc-7.pdf", PDF, "application/pdf")},
    )
    assert cuenta.status_code == 201, cuenta.text
    assert cuenta.json()["estado"] == "RECIBIDO"
    assert _correos(escenario, c.admin.email, "DOCUMENTO_RADICADO") == 1
    sin_datos = await cliente.post(
        publica,
        data={"tipo": "CUENTA_COBRO"},
        files={"documento": ("cc.pdf", PDF, "application/pdf")},
    )
    assert sin_datos.status_code == 422
    de_otro = await cliente.post(
        publica,
        data={"tipo": "FACTURA_ELECTRONICA"},
        files={
            "factura": (
                "f.zip",
                paquete_zip(adjunto(_factura(nit, nit_emisor="811000999")), PDF),
                "application/zip",
            )
        },
    )
    assert de_otro.json()["codigo"] == "FACTURA_DE_OTRO_EMISOR"
    factura = await cliente.post(
        publica,
        data={"tipo": "FACTURA_ELECTRONICA"},
        files={"factura": ("f.zip", paquete_zip(adjunto(_factura(nit)), PDF), "application/zip")},
    )
    assert factura.status_code == 201, factura.text

    bandeja = (await cliente.get("/api/v1/radicados", headers=admin)).json()
    [del_proveedor] = [r for r in bandeja if r["numero"] == "CC-7"]
    assert (del_proveedor["origen"], del_proveedor["radicadoPor"]) == ("PROVEEDOR", None)
    assert (del_proveedor["iva"], del_proveedor["tieneXml"]) == (0, False)

    # Devolución: el proveedor recibe el motivo por correo y lo ve en su página.
    devuelto = await cliente.post(
        f"/api/v1/radicados/{del_proveedor['id']}/devolucion",
        headers=admin,
        json={"motivo": "Falta la firma del contratista"},
    )
    assert devuelto.status_code == 200, devuelto.text
    assert devuelto.json()["estado"] == "DEVUELTO"
    assert _correos(escenario, CORREO_PROVEEDOR, "RADICADO_DEVUELTO") == 1
    estados = {
        r["numero"]: (r["estado"], r["motivoDevolucion"])
        for r in (await cliente.get(publica)).json()["radicados"]
    }
    assert estados == {
        "FE-1024": ("RECIBIDO", None),
        "CC-7": ("DEVUELTO", "Falta la firma del contratista"),
    }
    # Lo devuelto se puede volver a radicar corregido.
    corregida = await cliente.post(
        publica,
        data={
            "tipo": "CUENTA_COBRO",
            "numero": "CC-7",
            "fechaEmision": _hoy().isoformat(),
            "valor": "350000",
            "concepto": "Arreglo de la puerta del shut de basuras",
        },
        files={"documento": ("cc-7-firmada.pdf", PDF, "application/pdf")},
    )
    assert corregida.status_code == 201, corregida.text

    # Un enlace nuevo reemplaza al anterior; uno revocado deja de funcionar.
    nuevo = await cliente.post(
        "/api/v1/radicacion/enlaces",
        headers=admin,
        json={"proveedorId": c.proveedor, "dias": 10},
    )
    assert nuevo.status_code == 201, nuevo.text
    assert (await cliente.get(publica)).status_code == 404
    enlace_id = nuevo.json()["enlace"]["id"]
    otro_token = nuevo.json()["url"].rsplit("/", 1)[-1]
    revocado = await cliente.delete(f"/api/v1/radicacion/enlaces/{enlace_id}", headers=admin)
    assert revocado.status_code == 204
    assert (await cliente.get(f"/api/v1/publico/radicacion/{otro_token}")).status_code == 404
    assert (
        await cliente.get("/api/v1/publico/radicacion/token-que-no-existe-en-la-base")
    ).status_code == 404


async def test_por_el_enlace_solo_entra_la_factura_validada_por_la_dian(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    c = await _conjunto(cliente, escenario)
    nit = str(escenario.consultar("SELECT nit FROM conjuntos WHERE id = %s", (c.id,)))
    creado = await cliente.post(
        "/api/v1/radicacion/enlaces",
        headers=c.de(c.admin),
        json={"proveedorId": c.proveedor, "correo": CORREO_PROVEEDOR, "dias": 30},
    )
    publica = f"/api/v1/publico/radicacion/{creado.json()['url'].rsplit('/', 1)[-1]}"
    suelta = await cliente.post(
        publica,
        data={"tipo": "FACTURA_ELECTRONICA"},
        files={"factura": ("f.xml", invoice(_factura(nit)).encode(), "text/xml")},
    )
    assert suelta.json()["codigo"] == "FACTURA_SIN_VALIDACION_DIAN"
    sin_respuesta = await cliente.post(
        publica,
        data={"tipo": "FACTURA_ELECTRONICA"},
        files={"factura": ("f.xml", adjunto(_factura(nit), codigo_dian=None), "text/xml")},
    )
    assert sin_respuesta.json()["codigo"] == "FACTURA_SIN_VALIDACION_DIAN"
