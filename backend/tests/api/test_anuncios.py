"""Unidades en arriendo y en venta (README, 6.30): el propietario publica, la administración
aprueba o rechaza con motivo y el público ve solo lo aprobado y vigente, sin la unidad exacta."""

from dataclasses import dataclass
from uuid import UUID

import httpx

from app.domain.anuncios import DIAS_VIGENCIA, MAX_FOTOS_ANUNCIO
from app.domain.enums import Rol, TipoResidente
from tests.api.test_comercio import _PNG
from tests.api.test_licitaciones import _Reloj, reloj  # noqa: F401
from tests.api.test_vitrina import _ficha
from tests.conftest import Escenario, Persona

_PUBLICO = "/api/v1/publico/conjuntos/los-pinos"


@dataclass
class Conjunto:
    id: UUID
    admin: Persona
    consejero: Persona
    propietario: Persona
    arrendatario: Persona
    unidad: UUID
    otra_unidad: UUID

    def de(self, persona: Persona) -> dict[str, str]:
        return persona.encabezados(self.id)


async def _conjunto(cliente: httpx.AsyncClient, escenario: Escenario) -> Conjunto:
    sa = escenario.persona(super_admin=True, mfa=True)
    politica = escenario.politica(sa)
    escenario.acepta(sa, politica)
    conjunto = escenario.conjunto(sa)

    def persona(mfa: bool = False) -> Persona:
        return escenario.con_consentimiento(escenario.persona(mfa=mfa), politica)

    admin, consejero, propietario, arrendatario = persona(True), persona(True), persona(), persona()
    unidad = escenario.unidad(conjunto, "502", torre="T3")
    otra = escenario.unidad(conjunto, "101")
    escenario.membresia(admin, conjunto, Rol.ADMIN)
    escenario.consejero(consejero, conjunto, sa)
    escenario.membresia(propietario, conjunto, Rol.RESIDENT, unidad, TipoResidente.PROPIETARIO)
    escenario.consultar(
        "INSERT INTO membresias (usuario_id, conjunto_id, unidad_id, rol, tipo_residente, "
        "reside_en_unidad, fecha_fin) VALUES (%s, %s, %s, 'RESIDENT', 'ARRENDATARIO', true, "
        "current_date + 365) RETURNING id",
        (arrendatario.id, conjunto, otra),
    )
    escenario.en_operacion(conjunto)
    c = Conjunto(conjunto, admin, consejero, propietario, arrendatario, unidad, otra)
    r = await cliente.put("/api/v1/vitrina", headers=c.de(admin), json=_ficha())
    assert r.status_code == 200, r.text
    return c


def _anuncio(c: Conjunto, **cambios: object) -> dict[str, object]:
    return {
        "unidadId": str(c.unidad),
        "tipo": "ARRIENDO",
        "titulo": "Apartamento con vista a la montaña",
        "descripcion": "Tres habitaciones, dos baños, cocina abierta y balcón con buena luz.",
        "precio": 2_300_000,
        "areaM2": 78.5,
        "habitaciones": 3,
        "banos": 2,
        "parqueaderos": 1,
        "contactoNombre": "Laura Gómez",
        "telefono": "3001234567",
        "correo": "Laura@Correo.co",
        **cambios,
    }


async def _crear(cliente: httpx.AsyncClient, c: Conjunto, **cambios: object) -> dict[str, object]:
    r = await cliente.post(
        "/api/v1/anuncios", headers=c.de(c.propietario), json=_anuncio(c, **cambios)
    )
    assert r.status_code == 201, r.text
    cuerpo: dict[str, object] = r.json()
    return cuerpo


def _correos(escenario: Escenario, c: Conjunto) -> int:
    return int(
        escenario.consultar(
            "SELECT count(*) FROM envios_correo WHERE conjunto_id = %s AND tipo = 'ANUNCIO_UNIDAD'",
            (c.id,),
        )
    )


async def test_solo_el_propietario_publica_y_queda_pendiente(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    c = await _conjunto(cliente, escenario)
    mios = await cliente.get("/api/v1/anuncios/mios", headers=c.de(c.propietario))
    assert mios.status_code == 200, mios.text
    assert [u["numero"] for u in mios.json()["unidades"]] == ["502"]
    assert mios.json()["anuncios"] == []

    # El arrendatario no puede anunciar la unidad en la que vive, ni la de otro.
    for unidad in (c.otra_unidad, c.unidad):
        r = await cliente.post(
            "/api/v1/anuncios",
            headers=c.de(c.arrendatario),
            json=_anuncio(c, unidadId=str(unidad)),
        )
        assert r.status_code == 403, r.text
    assert (await cliente.get("/api/v1/anuncios/mios", headers=c.de(c.arrendatario))).json()[
        "unidades"
    ] == []

    anuncio = await _crear(cliente, c)
    assert anuncio["estado"] == "PENDIENTE"
    assert anuncio["correo"] == "laura@correo.co"
    assert anuncio["unidadEtiqueta"] == "T3 502"
    assert anuncio["areaM2"] == 78.5
    # La administración recibe el aviso (sin dispositivos suscritos, por correo).
    assert _correos(escenario, c) == 1

    # Uno vigente por unidad y tipo; la venta de la misma unidad sí se admite.
    repetido = await cliente.post("/api/v1/anuncios", headers=c.de(c.propietario), json=_anuncio(c))
    assert repetido.status_code == 409
    assert repetido.json()["codigo"] == "ANUNCIO_VIGENTE"
    await _crear(cliente, c, tipo="VENTA", precio=450_000_000)

    # Aún no se ve en la página pública.
    assert (await cliente.get(_PUBLICO)).json()["anuncios"] == []


async def test_validaciones(cliente: httpx.AsyncClient, escenario: Escenario) -> None:
    c = await _conjunto(cliente, escenario)
    casos: dict[str, dict[str, object]] = {
        "SIN_CONTACTO": {"telefono": None, "correo": None},
        "CORREO_INVALIDO": {"correo": "no-es-correo"},
        "TELEFONO_INVALIDO": {"telefono": "12"},
        "TITULO_INVALIDO": {"titulo": "   "},
        "DESCRIPCION_INVALIDA": {"descripcion": "Muy corta"},
    }
    for codigo, cambios in casos.items():
        r = await cliente.post(
            "/api/v1/anuncios", headers=c.de(c.propietario), json=_anuncio(c, **cambios)
        )
        assert r.status_code == 422, (codigo, r.text)
        assert r.json()["codigo"] == codigo


async def test_revision_publicacion_y_vencimiento(
    cliente: httpx.AsyncClient,
    escenario: Escenario,
    reloj: _Reloj,  # noqa: F811
) -> None:
    c = await _conjunto(cliente, escenario)
    anuncio = await _crear(cliente, c)
    url = f"/api/v1/anuncios/{anuncio['id']}"

    foto = await cliente.post(
        f"{url}/fotos",
        headers=c.de(c.propietario),
        data={"descripcion": "Sala comedor"},
        files={"foto": ("sala.png", _PNG, "image/png")},
    )
    assert foto.status_code == 201, foto.text
    foto_id = foto.json()["fotos"][0]["id"]

    # El residente no revisa; el consejo consulta pero no decide.
    assert (await cliente.get("/api/v1/anuncios", headers=c.de(c.propietario))).status_code == 403
    bandeja = await cliente.get("/api/v1/anuncios", headers=c.de(c.consejero))
    assert bandeja.status_code == 200
    assert [a["id"] for a in bandeja.json()] == [anuncio["id"]]
    assert (await cliente.post(f"{url}/aprobacion", headers=c.de(c.consejero))).status_code == 403
    # El consejo puede ver la foto para revisar; otro residente no.
    assert (
        await cliente.get(f"{url}/fotos/{foto_id}", headers=c.de(c.consejero))
    ).status_code == 200
    assert (
        await cliente.get(f"{url}/fotos/{foto_id}", headers=c.de(c.arrendatario))
    ).status_code == 403

    aprobado = await cliente.post(f"{url}/aprobacion", headers=c.de(c.admin))
    assert aprobado.status_code == 200, aprobado.text
    assert aprobado.json()["estado"] == "APROBADO"
    assert (await cliente.post(f"{url}/aprobacion", headers=c.de(c.admin))).status_code == 409

    publica = (await cliente.get(_PUBLICO)).json()["anuncios"]
    assert len(publica) == 1
    # El público no ve la unidad exacta ni quién publicó.
    assert "unidadEtiqueta" not in publica[0]
    assert "unidadId" not in publica[0]
    assert "publicadoPorNombre" not in publica[0]
    assert publica[0]["tipoUnidad"] == "APARTAMENTO"
    servida = await cliente.get(f"{_PUBLICO}/anuncios/{anuncio['id']}/fotos/{foto_id}")
    assert servida.status_code == 200
    assert servida.headers["content-type"] == "image/png"

    # Renovar mueve el vencimiento; al vencer deja de verse.
    reloj.avanzar(days=DIAS_VIGENCIA - 1)
    renovado = await cliente.post(f"{url}/renovacion", headers=c.de(c.propietario))
    assert renovado.status_code == 200, renovado.text
    reloj.avanzar(days=2)
    assert len((await cliente.get(_PUBLICO)).json()["anuncios"]) == 1
    reloj.avanzar(days=DIAS_VIGENCIA)
    assert (await cliente.get(_PUBLICO)).json()["anuncios"] == []
    assert (
        await cliente.get(f"{_PUBLICO}/anuncios/{anuncio['id']}/fotos/{foto_id}")
    ).status_code == 404
    # Vencido, renovarlo no lo publica de nuevo sin revisión: vuelve a la administración.
    vencido = await cliente.post(f"{url}/renovacion", headers=c.de(c.propietario))
    assert vencido.status_code == 200, vencido.text
    assert vencido.json()["estado"] == "PENDIENTE"
    assert (await cliente.get(_PUBLICO)).json()["anuncios"] == []


async def test_rechazo_y_correccion_vuelven_a_revision(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    c = await _conjunto(cliente, escenario)
    anuncio = await _crear(cliente, c)
    url = f"/api/v1/anuncios/{anuncio['id']}"
    sin_motivo = await cliente.post(f"{url}/rechazo", headers=c.de(c.admin), json={"motivo": ""})
    assert sin_motivo.status_code == 422
    rechazado = await cliente.post(
        f"{url}/rechazo", headers=c.de(c.admin), json={"motivo": "Falta una foto de la fachada"}
    )
    assert rechazado.status_code == 200, rechazado.text
    assert rechazado.json()["estado"] == "RECHAZADO"
    assert rechazado.json()["motivoRechazo"] == "Falta una foto de la fachada"
    # Aviso a la administración al crear y al autor al rechazar.
    assert _correos(escenario, c) == 2

    datos = _anuncio(c, precio=2_100_000)
    del datos["unidadId"], datos["tipo"]
    corregido = await cliente.put(url, headers=c.de(c.propietario), json=datos)
    assert corregido.status_code == 200, corregido.text
    assert corregido.json()["estado"] == "PENDIENTE"
    assert corregido.json()["precio"] == 2_100_000
    assert corregido.json()["motivoRechazo"] is None

    # Aprobado, un cambio del propietario lo saca de la página hasta nueva revisión.
    assert (await cliente.post(f"{url}/aprobacion", headers=c.de(c.admin))).status_code == 200
    assert len((await cliente.get(_PUBLICO)).json()["anuncios"]) == 1
    editado = await cliente.put(url, headers=c.de(c.propietario), json=datos)
    assert editado.json()["estado"] == "PENDIENTE"
    assert (await cliente.get(_PUBLICO)).json()["anuncios"] == []

    # Nadie más lo edita.
    otro = await cliente.put(url, headers=c.de(c.arrendatario), json=datos)
    assert otro.status_code == 404


async def test_retiro_por_el_autor_y_por_la_administracion(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    c = await _conjunto(cliente, escenario)
    primero = await _crear(cliente, c)
    url = f"/api/v1/anuncios/{primero['id']}"
    retirado = await cliente.post(f"{url}/retiro", headers=c.de(c.propietario), json={})
    assert retirado.status_code == 200, retirado.text
    assert retirado.json()["estado"] == "RETIRADO"
    assert (
        await cliente.post(f"{url}/retiro", headers=c.de(c.propietario), json={})
    ).status_code == 409
    # Retirado, se puede publicar otro de arriendo.
    segundo = await _crear(cliente, c)
    url2 = f"/api/v1/anuncios/{segundo['id']}"
    assert (await cliente.post(f"{url2}/aprobacion", headers=c.de(c.admin))).status_code == 200

    # La administración retira con motivo y le avisa al autor.
    sin_motivo = await cliente.post(f"{url2}/retiro", headers=c.de(c.admin), json={})
    assert sin_motivo.status_code == 422
    antes = _correos(escenario, c)
    por_admin = await cliente.post(
        f"{url2}/retiro", headers=c.de(c.admin), json={"motivo": "La unidad ya fue arrendada"}
    )
    assert por_admin.status_code == 200, por_admin.text
    assert por_admin.json()["motivoRetiro"] == "La unidad ya fue arrendada"
    assert _correos(escenario, c) == antes + 1
    assert (await cliente.get(_PUBLICO)).json()["anuncios"] == []
    # Un retirado ya no se edita.
    datos = _anuncio(c)
    del datos["unidadId"], datos["tipo"]
    assert (await cliente.put(url2, headers=c.de(c.propietario), json=datos)).status_code == 409


async def test_deja_de_verse_si_el_autor_deja_de_ser_propietario(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    c = await _conjunto(cliente, escenario)
    anuncio = await _crear(cliente, c)
    assert (
        await cliente.post(f"/api/v1/anuncios/{anuncio['id']}/aprobacion", headers=c.de(c.admin))
    ).status_code == 200
    assert len((await cliente.get(_PUBLICO)).json()["anuncios"]) == 1
    # La membresía terminó (fecha de fin pasada) aunque la tarea aún no la desactive.
    escenario.consultar(
        "UPDATE membresias SET fecha_inicio = current_date - 30, fecha_fin = current_date - 1 "
        "WHERE usuario_id = %s RETURNING id",
        (c.propietario.id,),
    )
    assert (await cliente.get(_PUBLICO)).json()["anuncios"] == []


async def test_el_anuncio_del_anterior_propietario_no_bloquea_al_nuevo(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    c = await _conjunto(cliente, escenario)
    anterior = await _crear(cliente, c)
    # Vende antes de que lo aprueben: ya no se puede aprobar.
    escenario.consultar(
        "UPDATE membresias SET activo = false WHERE usuario_id = %s RETURNING id",
        (c.propietario.id,),
    )
    aprobar = await cliente.post(
        f"/api/v1/anuncios/{anterior['id']}/aprobacion", headers=c.de(c.admin)
    )
    assert (aprobar.status_code, aprobar.json()["codigo"]) == (409, "AUTOR_NO_PROPIETARIO")
    # El nuevo propietario publica el suyo; el del anterior queda retirado.
    escenario.consultar(
        "UPDATE membresias SET unidad_id = %s, tipo_residente = 'PROPIETARIO', fecha_fin = NULL "
        "WHERE usuario_id = %s RETURNING id",
        (c.unidad, c.arrendatario.id),
    )
    nuevo = await cliente.post("/api/v1/anuncios", headers=c.de(c.arrendatario), json=_anuncio(c))
    assert nuevo.status_code == 201, nuevo.text
    assert (
        escenario.consultar("SELECT estado FROM anuncios_unidad WHERE id = %s", (anterior["id"],))
        == "RETIRADO"
    )


async def test_cupo_de_fotos(cliente: httpx.AsyncClient, escenario: Escenario) -> None:
    c = await _conjunto(cliente, escenario)
    anuncio = await _crear(cliente, c)
    url = f"/api/v1/anuncios/{anuncio['id']}/fotos"
    ultima: dict[str, object] = {}
    for i in range(MAX_FOTOS_ANUNCIO):
        r = await cliente.post(
            url,
            headers=c.de(c.propietario),
            data={"descripcion": f"Foto {i + 1}"},
            files={"foto": ("f.png", _PNG, "image/png")},
        )
        assert r.status_code == 201, r.text
        ultima = r.json()
    extra = await cliente.post(
        url,
        headers=c.de(c.propietario),
        data={"descripcion": "Otra"},
        files={"foto": ("f.png", _PNG, "image/png")},
    )
    assert extra.status_code == 409
    fotos = ultima["fotos"]
    assert isinstance(fotos, list)
    quitada = await cliente.delete(f"{url}/{fotos[0]['id']}", headers=c.de(c.propietario))
    assert quitada.status_code == 200, quitada.text
    assert len(quitada.json()["fotos"]) == MAX_FOTOS_ANUNCIO - 1
    texto = await cliente.post(
        url,
        headers=c.de(c.propietario),
        data={"descripcion": "Plano"},
        files={"foto": ("plano.pdf", b"%PDF-1.4", "application/pdf")},
    )
    assert texto.status_code == 422
