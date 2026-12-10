"""Logo del conjunto: lo sube la administración y lo ven el portal, la página pública y los
documentos PDF."""

import io
from zoneinfo import ZoneInfo

import httpx
from PIL import Image

from app.application.logo_conjunto import Logo
from app.infrastructure.pdf.generador import GeneradorPdfWeasyprint
from tests.api.test_comercio import _PNG
from tests.api.test_vitrina import _conjunto, _ficha
from tests.conftest import Escenario


def _otro_png() -> bytes:
    salida = io.BytesIO()
    Image.new("RGB", (10, 4), (10, 80, 30)).save(salida, format="PNG")
    return salida.getvalue()


async def test_la_administracion_sube_el_logo_y_todos_lo_ven(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    c = _conjunto(escenario)
    sin_logo = await cliente.get("/api/v1/conjunto/logo", headers=c.de(c.residente))
    assert sin_logo.status_code == 404

    # Solo la administración lo cambia, y solo imágenes.
    archivo = {"logo": ("logo.png", _PNG, "image/png")}
    negado = await cliente.put("/api/v1/conjunto/logo", headers=c.de(c.residente), files=archivo)
    assert negado.status_code == 403
    pdf = {"logo": ("logo.pdf", b"%PDF-1.4 falso", "application/pdf")}
    invalido = await cliente.put("/api/v1/conjunto/logo", headers=c.de(c.admin), files=pdf)
    assert invalido.status_code == 422
    subido = await cliente.put("/api/v1/conjunto/logo", headers=c.de(c.admin), files=archivo)
    assert subido.status_code == 204, subido.text

    # Cualquier miembro lo ve en el portal; se revalida con la ETag.
    visto = await cliente.get("/api/v1/conjunto/logo", headers=c.de(c.residente))
    assert visto.status_code == 200
    assert visto.headers["content-type"] == "image/png"
    assert visto.content.startswith(b"\x89PNG")
    etiqueta = visto.headers["etag"]
    igual = await cliente.get(
        "/api/v1/conjunto/logo", headers={**c.de(c.residente), "If-None-Match": etiqueta}
    )
    assert igual.status_code == 304
    # Otro conjunto no lo tiene.
    ajeno = await cliente.get(
        "/api/v1/conjunto/logo", headers=c.otro_admin.encabezados(c.otro_conjunto)
    )
    assert ajeno.status_code == 404

    # La página pública lo muestra con su versión, solo si está publicada.
    await cliente.put("/api/v1/vitrina", headers=c.de(c.admin), json=_ficha())
    publica = (await cliente.get("/api/v1/publico/conjuntos/los-pinos")).json()
    assert publica["logoVersion"] == etiqueta.strip('"')
    imagen = await cliente.get("/api/v1/publico/conjuntos/los-pinos/logo")
    assert imagen.status_code == 200
    assert imagen.content == visto.content
    await cliente.put("/api/v1/vitrina", headers=c.de(c.admin), json=_ficha(publicada=False))
    oculta = await cliente.get("/api/v1/publico/conjuntos/los-pinos/logo")
    assert oculta.status_code == 404

    # Al reemplazarlo cambia la versión y el archivo anterior se borra.
    reemplazo = await cliente.put(
        "/api/v1/conjunto/logo",
        headers=c.de(c.admin),
        files={"logo": ("nuevo.png", _otro_png(), "image/png")},
    )
    assert reemplazo.status_code == 204
    nueva = await cliente.get("/api/v1/conjunto/logo", headers=c.de(c.residente))
    assert nueva.headers["etag"] != etiqueta
    cantidad = escenario.consultar(
        "SELECT count(*) FROM archivos WHERE conjunto_id = %s AND llave LIKE %s",
        (c.id, "%/logo/%"),
    )
    assert cantidad == 1

    quitado = await cliente.delete("/api/v1/conjunto/logo", headers=c.de(c.admin))
    assert quitado.status_code == 204
    otra_vez = await cliente.delete("/api/v1/conjunto/logo", headers=c.de(c.admin))
    assert otra_vez.status_code == 404
    assert (await cliente.get("/api/v1/conjunto/logo", headers=c.de(c.admin))).status_code == 404


def test_el_logo_encabeza_los_documentos_pdf() -> None:
    generador = GeneradorPdfWeasyprint(ZoneInfo("America/Bogota"))
    conjunto = {
        "nombre": "Conjunto Los Pinos",
        "nit": "900123456-7",
        "direccion": "Calle 1 # 2-3",
        "ciudad": "Bogotá",
        "telefono": None,
        "email": None,
    }
    sin_logo = generador.generar("base.html", {"conjunto": {**conjunto, "logo": None}})
    logo = Logo("abc", _PNG, "image/png").data_uri()
    con_logo = generador.generar("base.html", {"conjunto": {**conjunto, "logo": logo}})
    assert b"/Subtype /Image" not in sin_logo
    assert b"/Subtype /Image" in con_logo
