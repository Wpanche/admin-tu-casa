"""Vitrina pública del conjunto (README, 6.28): la administración arma la ficha, las fotos y las
vacantes; el público solo ve lo publicado, sin datos internos ni vacantes cerradas."""

from dataclasses import dataclass
from datetime import timedelta
from uuid import UUID

import httpx

from app.domain.enums import Rol, TipoResidente
from app.domain.vitrina import MAX_FOTOS
from tests.api.test_comercio import _PNG
from tests.api.test_registros import PDF
from tests.api.test_transparencia import _hoy
from tests.conftest import Escenario, Persona

_DESCRIPCION = (
    "Conjunto de 120 apartamentos con zonas verdes, piscina y portería las 24 horas del día."
)


@dataclass
class Conjunto:
    id: UUID
    admin: Persona
    consejero: Persona
    residente: Persona
    otro_admin: Persona
    otro_conjunto: UUID

    def de(self, persona: Persona) -> dict[str, str]:
        return persona.encabezados(self.id)


def _conjunto(escenario: Escenario) -> Conjunto:
    sa = escenario.persona(super_admin=True, mfa=True)
    politica = escenario.politica(sa)
    escenario.acepta(sa, politica)
    conjunto = escenario.conjunto(sa)
    otro = escenario.conjunto(sa)

    def persona(mfa: bool = False) -> Persona:
        return escenario.con_consentimiento(escenario.persona(mfa=mfa), politica)

    admin, consejero, residente, otro_admin = persona(True), persona(True), persona(), persona(True)
    escenario.membresia(admin, conjunto, Rol.ADMIN)
    escenario.consejero(consejero, conjunto, sa)
    escenario.membresia(
        residente,
        conjunto,
        Rol.RESIDENT,
        escenario.unidad(conjunto, "101"),
        TipoResidente.PROPIETARIO,
    )
    escenario.membresia(otro_admin, otro, Rol.ADMIN)
    escenario.en_operacion(conjunto)
    escenario.en_operacion(otro)
    return Conjunto(conjunto, admin, consejero, residente, otro_admin, otro)


def _ficha(**cambios: object) -> dict[str, object]:
    return {
        "direccionWeb": "los-pinos",
        "publicada": True,
        "descripcion": _DESCRIPCION,
        "servicios": ["Piscina", " piscina ", "Portería 24 horas", ""],
        "mostrarDireccion": True,
        "correoContacto": "administracion@lospinos.co",
        "telefonoContacto": "6015550000",
        **cambios,
    }


async def test_sin_publicar_el_publico_no_ve_nada(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    c = _conjunto(escenario)
    borrador = await cliente.get("/api/v1/vitrina", headers=c.de(c.admin))
    assert borrador.status_code == 200, borrador.text
    cuerpo = borrador.json()
    # Aún no se guarda: dirección sugerida con el nombre y contacto del conjunto.
    assert cuerpo["guardada"] is False
    assert cuerpo["publicada"] is False
    assert cuerpo["direccionWeb"].startswith("conjunto-")
    assert cuerpo["puedeEditar"] is True

    r = await cliente.put("/api/v1/vitrina", headers=c.de(c.admin), json=_ficha(publicada=False))
    assert r.status_code == 200, r.text
    assert (await cliente.get("/api/v1/publico/conjuntos/los-pinos")).status_code == 404
    assert (await cliente.get("/api/v1/publico/conjuntos/no-existe")).status_code == 404


async def test_la_administracion_publica_y_el_publico_ve_solo_lo_publico(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    c = _conjunto(escenario)
    r = await cliente.put("/api/v1/vitrina", headers=c.de(c.admin), json=_ficha())
    assert r.status_code == 200, r.text
    assert r.json()["servicios"] == ["Piscina", "Portería 24 horas"]

    foto = await cliente.post(
        "/api/v1/vitrina/fotos",
        headers=c.de(c.admin),
        data={"descripcion": "Piscina"},
        files={"foto": ("piscina.png", _PNG, "image/png")},
    )
    assert foto.status_code == 201, foto.text
    foto_id = foto.json()["fotos"][0]["id"]

    hoy = _hoy()
    vacante = {
        "cargo": "Jardinero",
        "descripcion": "Mantenimiento de zonas verdes, poda y riego de jardines.",
        "tipoContrato": "TERMINO_FIJO",
        "salario": 1_600_000,
        "comoPostular": "Hoja de vida a administracion@lospinos.co",
        "cierra": str(hoy + timedelta(days=15)),
    }
    r = await cliente.post("/api/v1/vitrina/vacantes", headers=c.de(c.admin), json=vacante)
    assert r.status_code == 201, r.text
    r = await cliente.post(
        "/api/v1/vitrina/vacantes",
        headers=c.de(c.admin),
        json={**vacante, "cargo": "Vigilante"},
    )
    cerrar = next(v["id"] for v in r.json()["vacantes"] if v["cargo"] == "Vigilante")
    r = await cliente.post(f"/api/v1/vitrina/vacantes/{cerrar}/cierre", headers=c.de(c.admin))
    assert r.status_code == 200, r.text

    publica = await cliente.get("/api/v1/publico/conjuntos/LOS-PINOS")
    assert publica.status_code == 200, publica.text
    p = publica.json()
    assert p["descripcion"] == _DESCRIPCION
    assert p["direccion"] == "Dirección"
    assert [v["cargo"] for v in p["vacantes"]] == ["Jardinero"]
    # Nada interno: ni ids del conjunto, ni NIT, ni quién la editó.
    assert not {"id", "conjuntoId", "nit", "actualizadaEn", "puedeEditar"} & set(p)

    imagen = await cliente.get(f"/api/v1/publico/conjuntos/los-pinos/fotos/{foto_id}")
    assert imagen.status_code == 200
    assert imagen.headers["content-type"] == "image/png"
    assert "public" in imagen.headers["cache-control"]

    # Sin mostrar la dirección física, el público no la recibe.
    await cliente.put("/api/v1/vitrina", headers=c.de(c.admin), json=_ficha(mostrarDireccion=False))
    assert (await cliente.get("/api/v1/publico/conjuntos/los-pinos")).json()["direccion"] is None

    # Al retirarla desaparece, también sus fotos.
    await cliente.put("/api/v1/vitrina", headers=c.de(c.admin), json=_ficha(publicada=False))
    assert (await cliente.get("/api/v1/publico/conjuntos/los-pinos")).status_code == 404
    assert (
        await cliente.get(f"/api/v1/publico/conjuntos/los-pinos/fotos/{foto_id}")
    ).status_code == 404


async def test_publicar_exige_descripcion_y_contacto(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    c = _conjunto(escenario)
    corta = await cliente.put(
        "/api/v1/vitrina", headers=c.de(c.admin), json=_ficha(descripcion="Muy corta")
    )
    assert corta.status_code == 422
    assert corta.json()["codigo"] == "VITRINA_INCOMPLETA"
    sin_contacto = await cliente.put(
        "/api/v1/vitrina",
        headers=c.de(c.admin),
        json=_ficha(correoContacto=" ", telefonoContacto=None),
    )
    assert sin_contacto.json()["codigo"] == "VITRINA_SIN_CONTACTO"
    # El correo y el teléfono se validan antes de llegar a la base (antes respondía 500).
    for cambios, codigo in (
        ({"correoContacto": "admin@conjunto"}, "CORREO_INVALIDO"),
        ({"telefonoContacto": "123"}, "TELEFONO_INVALIDO"),
        ({"telefonoContacto": "llámenos ya"}, "TELEFONO_INVALIDO"),
    ):
        invalido = await cliente.put(
            "/api/v1/vitrina", headers=c.de(c.admin), json=_ficha(**cambios)
        )
        assert (invalido.status_code, invalido.json()["codigo"]) == (422, codigo)
    for invalida in ("-pinos", "Pi", "los pinos", "los_pinos", "pinos-"):
        r = await cliente.put(
            "/api/v1/vitrina", headers=c.de(c.admin), json=_ficha(direccionWeb=invalida)
        )
        assert r.status_code == 422, invalida


async def test_telefono_guardado_antes_de_la_validacion_no_bloquea_la_pagina(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    c = _conjunto(escenario)
    assert (
        await cliente.put("/api/v1/vitrina", headers=c.de(c.admin), json=_ficha())
    ).status_code == 200
    escenario.consultar(
        "UPDATE vitrinas SET telefono_contacto = 'llámenos ya' WHERE conjunto_id = %s "
        "RETURNING conjunto_id",
        (c.id,),
    )
    # Guardar otros campos con el mismo teléfono sigue funcionando; cambiarlo exige uno válido.
    igual = await cliente.put(
        "/api/v1/vitrina",
        headers=c.de(c.admin),
        json=_ficha(telefonoContacto="llámenos ya", sector="Cerca del parque"),
    )
    assert igual.status_code == 200, igual.text
    otro = await cliente.put(
        "/api/v1/vitrina", headers=c.de(c.admin), json=_ficha(telefonoContacto="llame ya")
    )
    assert otro.json()["codigo"] == "TELEFONO_INVALIDO"


async def test_la_direccion_web_es_unica(cliente: httpx.AsyncClient, escenario: Escenario) -> None:
    c = _conjunto(escenario)
    assert (
        await cliente.put("/api/v1/vitrina", headers=c.de(c.admin), json=_ficha())
    ).status_code == 200
    otro = await cliente.put(
        "/api/v1/vitrina", headers=c.otro_admin.encabezados(c.otro_conjunto), json=_ficha()
    )
    assert otro.status_code == 409
    assert otro.json()["codigo"] == "DIRECCION_WEB_OCUPADA"


async def test_solo_la_administracion_edita_y_el_residente_no_entra(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    c = _conjunto(escenario)
    lectura = await cliente.get("/api/v1/vitrina", headers=c.de(c.consejero))
    assert lectura.status_code == 200
    assert lectura.json()["puedeEditar"] is False
    assert (
        await cliente.put("/api/v1/vitrina", headers=c.de(c.consejero), json=_ficha())
    ).status_code == 403
    assert (await cliente.get("/api/v1/vitrina", headers=c.de(c.residente))).status_code == 403


async def test_fotos_con_cupo_orden_y_sin_cruce_de_conjuntos(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    c = _conjunto(escenario)
    ids: list[str] = []
    for i in range(MAX_FOTOS):
        r = await cliente.post(
            "/api/v1/vitrina/fotos",
            headers=c.de(c.admin),
            data={"descripcion": f"Foto {i}"},
            files={"foto": (f"f{i}.png", _PNG, "image/png")},
        )
        assert r.status_code == 201, r.text
        ids = [f["id"] for f in r.json()["fotos"]]
    extra = await cliente.post(
        "/api/v1/vitrina/fotos",
        headers=c.de(c.admin),
        data={"descripcion": "Una más"},
        files={"foto": ("extra.png", _PNG, "image/png")},
    )
    assert extra.status_code == 409
    assert extra.json()["codigo"] == "DEMASIADAS_FOTOS"
    pdf = await cliente.post(
        "/api/v1/vitrina/fotos",
        headers=c.de(c.admin),
        data={"descripcion": "No es foto"},
        files={"foto": ("doc.pdf", b"%PDF-1.4 x", "application/pdf")},
    )
    assert pdf.status_code in (409, 422)

    invertido = list(reversed(ids))
    r = await cliente.put(
        "/api/v1/vitrina/fotos/orden", headers=c.de(c.admin), json={"ids": invertido}
    )
    assert [f["id"] for f in r.json()["fotos"]] == invertido
    incompleto = await cliente.put(
        "/api/v1/vitrina/fotos/orden", headers=c.de(c.admin), json={"ids": invertido[1:]}
    )
    assert incompleto.status_code == 422

    # El admin de otro conjunto no ve ni borra fotos ajenas.
    ajeno = c.otro_admin.encabezados(c.otro_conjunto)
    assert (await cliente.get(f"/api/v1/vitrina/fotos/{ids[0]}", headers=ajeno)).status_code == 404
    assert (
        await cliente.delete(f"/api/v1/vitrina/fotos/{ids[0]}", headers=ajeno)
    ).status_code == 404
    vista_previa = await cliente.get(f"/api/v1/vitrina/fotos/{ids[0]}", headers=c.de(c.consejero))
    assert vista_previa.status_code == 200
    r = await cliente.delete(f"/api/v1/vitrina/fotos/{ids[0]}", headers=c.de(c.admin))
    assert r.status_code == 200
    assert len(r.json()["fotos"]) == MAX_FOTOS - 1


async def test_vacantes_validan_fechas_y_no_se_editan_cerradas(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    c = _conjunto(escenario)
    hoy = _hoy()
    base = {
        "cargo": "Aseo",
        "descripcion": "Aseo de zonas comunes y apoyo en jardinería.",
        "tipoContrato": "MEDIO_TIEMPO",
        "comoPostular": "Llamar al 6015550000",
        "cierra": str(hoy - timedelta(days=1)),
    }
    pasada = await cliente.post("/api/v1/vitrina/vacantes", headers=c.de(c.admin), json=base)
    assert pasada.status_code == 422
    assert pasada.json()["codigo"] == "CIERRE_PASADO"
    creada = await cliente.post(
        "/api/v1/vitrina/vacantes",
        headers=c.de(c.admin),
        json={**base, "cierra": str(hoy)},
    )
    assert creada.status_code == 201, creada.text
    vacante_id = creada.json()["vacantes"][0]["id"]
    await cliente.post(f"/api/v1/vitrina/vacantes/{vacante_id}/cierre", headers=c.de(c.admin))
    editar = await cliente.put(
        f"/api/v1/vitrina/vacantes/{vacante_id}",
        headers=c.de(c.admin),
        json={**base, "cierra": str(hoy + timedelta(days=3))},
    )
    assert editar.status_code == 404
    otra_vez = await cliente.post(
        f"/api/v1/vitrina/vacantes/{vacante_id}/cierre", headers=c.de(c.admin)
    )
    assert otra_vez.status_code == 404


async def test_horario_sector_y_documentos_publicos(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    c = _conjunto(escenario)

    async def documento(titulo: str, categoria: str) -> str:
        r = await cliente.post(
            "/api/v1/documentos",
            headers=c.de(c.admin),
            files={"archivo": (f"{titulo}.pdf", PDF, "application/pdf")},
            data={"titulo": titulo, "categoria": categoria, "visibleParaResidentes": "true"},
        )
        assert r.status_code == 201, r.text
        return str(r.json()["id"])

    reglamento = await documento("Reglamento de propiedad horizontal", "REGLAMENTO_PH")
    estados = await documento("Estados financieros 2026", "ESTADOS_FINANCIEROS")

    borrador = (await cliente.get("/api/v1/vitrina", headers=c.de(c.admin))).json()
    # Solo el reglamento y el manual de convivencia se pueden publicar.
    assert [d["id"] for d in borrador["documentosPublicables"]] == [reglamento]

    # Los estados financieros no se publican.
    r = await cliente.put(
        "/api/v1/vitrina", headers=c.de(c.admin), json=_ficha(documentosPublicos=[estados])
    )
    assert r.status_code == 422, r.text
    assert r.json()["codigo"] == "DOCUMENTO_NO_PUBLICABLE"

    r = await cliente.put(
        "/api/v1/vitrina",
        headers=c.de(c.admin),
        json=_ficha(
            horarioAtencion=["Lunes a viernes: 8:00 a. m. a 5:00 p. m.", "  ", "Sábados: 9 a 12"],
            sector=" Cerca a TransMilenio y al centro comercial. ",
            documentosPublicos=[reglamento, reglamento],
        ),
    )
    assert r.status_code == 200, r.text
    ficha = r.json()
    assert ficha["horarioAtencion"] == [
        "Lunes a viernes: 8:00 a. m. a 5:00 p. m.",
        "Sábados: 9 a 12",
    ]
    assert ficha["sector"] == "Cerca a TransMilenio y al centro comercial."
    assert ficha["documentosPublicos"] == [reglamento]

    p = (await cliente.get("/api/v1/publico/conjuntos/los-pinos")).json()
    assert p["horarioAtencion"] == ficha["horarioAtencion"]
    assert p["sector"] == ficha["sector"]
    assert p["documentos"] == [
        {
            "id": reglamento,
            "titulo": "Reglamento de propiedad horizontal",
            "categoria": "REGLAMENTO_PH",
        }
    ]
    descarga = await cliente.get(f"/api/v1/publico/conjuntos/los-pinos/documentos/{reglamento}")
    assert descarga.status_code == 200
    assert descarga.content == PDF
    assert descarga.headers["content-type"] == "application/pdf"
    # Un documento que no se publicó no se descarga, aunque exista.
    oculto = await cliente.get(f"/api/v1/publico/conjuntos/los-pinos/documentos/{estados}")
    assert oculto.status_code == 404

    # Si la administración lo retira de Documentos, deja de verse en la página pública.
    retiro = await cliente.delete(f"/api/v1/documentos/{reglamento}", headers=c.de(c.admin))
    assert retiro.status_code in (200, 204), retiro.text
    assert (await cliente.get("/api/v1/publico/conjuntos/los-pinos")).json()["documentos"] == []


async def test_color_principal_de_la_pagina(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    c = _conjunto(escenario)
    borrador = (await cliente.get("/api/v1/vitrina", headers=c.de(c.admin))).json()
    # Sin elegir, la página usa el verde de tuCasa.
    assert borrador["colorPrincipal"] is None

    r = await cliente.put(
        "/api/v1/vitrina", headers=c.de(c.admin), json=_ficha(colorPrincipal="rojo")
    )
    assert r.status_code == 422, r.text
    assert r.json()["codigo"] == "COLOR_INVALIDO"

    r = await cliente.put(
        "/api/v1/vitrina", headers=c.de(c.admin), json=_ficha(colorPrincipal=" #1565C0 ")
    )
    assert r.status_code == 200, r.text
    assert r.json()["colorPrincipal"] == "#1565c0"
    publica = (await cliente.get("/api/v1/publico/conjuntos/los-pinos")).json()
    assert publica["colorPrincipal"] == "#1565c0"

    # Vacío vuelve al color de tuCasa.
    r = await cliente.put("/api/v1/vitrina", headers=c.de(c.admin), json=_ficha(colorPrincipal=""))
    assert r.json()["colorPrincipal"] is None


async def test_imagen_de_portada(cliente: httpx.AsyncClient, escenario: Escenario) -> None:
    c = _conjunto(escenario)
    portada = {"imagen": ("portada.png", _PNG, "image/png")}

    # Sin la ficha guardada no hay dónde poner la portada.
    r = await cliente.put("/api/v1/vitrina/banner", headers=c.de(c.admin), files=portada)
    assert r.status_code == 409, r.text
    assert r.json()["codigo"] == "VITRINA_SIN_GUARDAR"

    await cliente.put("/api/v1/vitrina", headers=c.de(c.admin), json=_ficha())
    assert (await cliente.get("/api/v1/vitrina", headers=c.de(c.admin))).json()[
        "bannerVersion"
    ] is None

    # El consejo la consulta, pero no la cambia.
    r = await cliente.put("/api/v1/vitrina/banner", headers=c.de(c.consejero), files=portada)
    assert r.status_code == 403, r.text

    r = await cliente.put("/api/v1/vitrina/banner", headers=c.de(c.admin), files=portada)
    assert r.status_code == 200, r.text
    primera = r.json()["bannerVersion"]
    assert primera

    publica = (await cliente.get("/api/v1/publico/conjuntos/los-pinos")).json()
    assert publica["bannerVersion"] == primera
    imagen = await cliente.get(f"/api/v1/publico/conjuntos/los-pinos/banner?v={primera}")
    assert imagen.status_code == 200
    assert imagen.headers["content-type"] == "image/png"
    interna = await cliente.get("/api/v1/vitrina/banner", headers=c.de(c.consejero))
    assert interna.status_code == 200

    # Reemplazarla cambia la versión, así la caché del navegador no muestra la anterior.
    r = await cliente.put("/api/v1/vitrina/banner", headers=c.de(c.admin), files=portada)
    assert r.json()["bannerVersion"] not in (None, primera)

    # Un PDF no sirve de portada.
    r = await cliente.put(
        "/api/v1/vitrina/banner",
        headers=c.de(c.admin),
        files={"imagen": ("portada.pdf", b"%PDF-1.4 nada", "application/pdf")},
    )
    assert r.status_code == 422, r.text

    # Guardar la ficha no la borra; quitarla sí.
    r = await cliente.put("/api/v1/vitrina", headers=c.de(c.admin), json=_ficha())
    assert r.json()["bannerVersion"]
    r = await cliente.delete("/api/v1/vitrina/banner", headers=c.de(c.admin))
    assert r.status_code == 200, r.text
    assert r.json()["bannerVersion"] is None
    sin = await cliente.get("/api/v1/publico/conjuntos/los-pinos/banner")
    assert sin.status_code == 404


async def test_lema_whatsapp_anio_y_total_de_viviendas(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    c = _conjunto(escenario)
    borrador = (await cliente.get("/api/v1/vitrina", headers=c.de(c.admin))).json()
    assert {
        k: borrador[k]
        for k in (
            "lema",
            "fotoPortadaId",
            "whatsappContacto",
            "anioConstruccion",
            "mostrarTotalUnidades",
            "usarColorEnPortal",
        )
    } == {
        "lema": None,
        "fotoPortadaId": None,
        "whatsappContacto": None,
        "anioConstruccion": None,
        "mostrarTotalUnidades": False,
        "usarColorEnPortal": False,
    }

    for cambios, codigo in (
        ({"whatsappContacto": "trescientos"}, "WHATSAPP_INVALIDO"),
        ({"anioConstruccion": _hoy().year + 1}, "ANIO_CONSTRUCCION_INVALIDO"),
    ):
        r = await cliente.put("/api/v1/vitrina", headers=c.de(c.admin), json=_ficha(**cambios))
        assert (r.status_code, r.json()["codigo"]) == (422, codigo), r.text
    # Límites de forma que corta el API antes de llegar al dominio.
    for cambios in (
        {"lema": "a" * 141},
        {"anioConstruccion": 1899},
        {"whatsappContacto": "1" * 21},
    ):
        r = await cliente.put("/api/v1/vitrina", headers=c.de(c.admin), json=_ficha(**cambios))
        assert r.status_code == 422, cambios

    # Un local no es vivienda: el total solo cuenta apartamentos y casas activos.
    escenario.consultar(
        "INSERT INTO unidades (conjunto_id, numero, tipo, coeficiente) "
        "VALUES (%s, 'L1', 'LOCAL', 1) RETURNING id",
        (c.id,),
    )
    escenario.unidad(c.id, "102")
    r = await cliente.put(
        "/api/v1/vitrina",
        headers=c.de(c.admin),
        json=_ficha(
            lema="  Vivir  bien, cerca de todo ",
            whatsappContacto="300 123 4567",
            anioConstruccion=2004,
        ),
    )
    assert r.status_code == 200, r.text
    guardada = r.json()
    assert guardada["lema"] == "Vivir bien, cerca de todo"
    assert guardada["whatsappContacto"] == "573001234567"
    assert guardada["anioConstruccion"] == 2004
    publica = (await cliente.get("/api/v1/publico/conjuntos/los-pinos")).json()
    assert publica["lema"] == "Vivir bien, cerca de todo"
    assert publica["whatsappContacto"] == "573001234567"
    assert publica["anioConstruccion"] == 2004
    # Sin permiso de la administración no se publica cuántas viviendas tiene.
    assert publica["totalViviendas"] is None

    # Un cliente que aún no conoce los campos nuevos no los borra al guardar.
    r = await cliente.put(
        "/api/v1/vitrina", headers=c.de(c.admin), json=_ficha(mostrarTotalUnidades=True)
    )
    assert r.status_code == 200, r.text
    assert r.json()["lema"] == "Vivir bien, cerca de todo"
    assert r.json()["whatsappContacto"] == "573001234567"
    publica = (await cliente.get("/api/v1/publico/conjuntos/los-pinos")).json()
    assert publica["totalViviendas"] == 2

    # Enviarlos vacíos sí los quita; el WhatsApp basta como único contacto para publicar.
    r = await cliente.put(
        "/api/v1/vitrina",
        headers=c.de(c.admin),
        json=_ficha(
            lema=None,
            anioConstruccion=None,
            correoContacto=None,
            telefonoContacto=None,
            mostrarTotalUnidades=False,
        ),
    )
    assert r.status_code == 200, r.text
    assert (r.json()["lema"], r.json()["anioConstruccion"]) == (None, None)
    assert r.json()["whatsappContacto"] == "573001234567"
    publica = (await cliente.get("/api/v1/publico/conjuntos/los-pinos")).json()
    assert publica["totalViviendas"] is None
    r = await cliente.put(
        "/api/v1/vitrina",
        headers=c.de(c.admin),
        json=_ficha(whatsappContacto="", correoContacto=None, telefonoContacto=None),
    )
    assert r.json()["codigo"] == "VITRINA_SIN_CONTACTO"


async def test_foto_de_portada_elegida(cliente: httpx.AsyncClient, escenario: Escenario) -> None:
    c = _conjunto(escenario)
    fotos: list[str] = []
    for nombre in ("Fachada", "Piscina"):
        r = await cliente.post(
            "/api/v1/vitrina/fotos",
            headers=c.de(c.admin),
            data={"descripcion": nombre},
            files={"foto": (f"{nombre}.png", _PNG, "image/png")},
        )
        assert r.status_code == 201, r.text
        fotos = [f["id"] for f in r.json()["fotos"]]
    ajena = await cliente.post(
        "/api/v1/vitrina/fotos",
        headers=c.otro_admin.encabezados(c.otro_conjunto),
        data={"descripcion": "De otro conjunto"},
        files={"foto": ("otra.png", _PNG, "image/png")},
    )
    assert ajena.status_code == 201, ajena.text
    for invalida in (ajena.json()["fotos"][0]["id"], "00000000-0000-0000-0000-000000000000"):
        r = await cliente.put(
            "/api/v1/vitrina", headers=c.de(c.admin), json=_ficha(fotoPortadaId=invalida)
        )
        assert (r.status_code, r.json()["codigo"]) == (422, "FOTO_PORTADA_INVALIDA")

    r = await cliente.put(
        "/api/v1/vitrina", headers=c.de(c.admin), json=_ficha(fotoPortadaId=fotos[1])
    )
    assert r.status_code == 200, r.text
    assert r.json()["fotoPortadaId"] == fotos[1]
    publica = (await cliente.get("/api/v1/publico/conjuntos/los-pinos")).json()
    assert publica["fotoPortadaId"] == fotos[1]
    assert fotos[1] in [f["id"] for f in publica["fotos"]]

    # Si se borra la foto de portada, la página vuelve a la primera.
    borrada = await cliente.delete(f"/api/v1/vitrina/fotos/{fotos[1]}", headers=c.de(c.admin))
    assert borrada.status_code == 200, borrada.text
    assert borrada.json()["fotoPortadaId"] is None
    publica = (await cliente.get("/api/v1/publico/conjuntos/los-pinos")).json()
    assert publica["fotoPortadaId"] is None


async def test_color_del_conjunto_en_el_portal(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    c = _conjunto(escenario)
    sin_pagina = (await cliente.get("/api/v1/conjunto", headers=c.de(c.residente))).json()
    assert (sin_pagina["colorPrincipal"], sin_pagina["usarColorEnPortal"]) == (None, False)

    r = await cliente.put(
        "/api/v1/vitrina", headers=c.de(c.admin), json=_ficha(colorPrincipal="#6A1B9A")
    )
    assert r.status_code == 200, r.text
    conjunto = (await cliente.get("/api/v1/conjunto", headers=c.de(c.residente))).json()
    # El color existe, pero el portal sigue con el de tuCasa hasta que la administración lo pida.
    assert (conjunto["colorPrincipal"], conjunto["usarColorEnPortal"]) == ("#6a1b9a", False)

    r = await cliente.put(
        "/api/v1/vitrina",
        headers=c.de(c.admin),
        json=_ficha(colorPrincipal="#6A1B9A", usarColorEnPortal=True),
    )
    assert r.json()["usarColorEnPortal"] is True
    for persona in (c.admin, c.consejero, c.residente):
        conjunto = (await cliente.get("/api/v1/conjunto", headers=c.de(persona))).json()
        assert (conjunto["colorPrincipal"], conjunto["usarColorEnPortal"]) == ("#6a1b9a", True)
    # Un null (lo que envía un cliente que no conoce el campo) conserva lo guardado.
    r = await cliente.put(
        "/api/v1/vitrina",
        headers=c.de(c.admin),
        json=_ficha(colorPrincipal="#6A1B9A", usarColorEnPortal=None, mostrarTotalUnidades=None),
    )
    assert r.status_code == 200, r.text
    assert (r.json()["usarColorEnPortal"], r.json()["mostrarTotalUnidades"]) == (True, False)
    # Otro conjunto no hereda el color.
    otro = (
        await cliente.get("/api/v1/conjunto", headers=c.otro_admin.encabezados(c.otro_conjunto))
    ).json()
    assert (otro["colorPrincipal"], otro["usarColorEnPortal"]) == (None, False)
