"""Revisión del módulo de comercio vecinal: un emprendimiento del conjunto es de quien vive en la
unidad, los emprendimientos del autor que deja el conjunto se retiran, los rechazados y retirados
pierden contacto y fotos pasada la retención, las fotos se cuentan antes de leerlas y se publican
sin metadatos (EXIF/GPS)."""

import io
from typing import Any

import httpx
import psycopg
from PIL import Image

from app.api.deps import Dependencias
from app.domain.comercio import MAX_FOTOS_EMPRENDIMIENTO
from app.domain.enums import Rol, TipoResidente
from app.main import ejecutar_tareas_periodicas
from tests.api.test_comercio import (
    _PNG,
    Comunidad,
    _categoria,
    _comunidad,
    _configurar,
    _emprendimiento,
)
from tests.conftest import Escenario, Persona
from tests.dobles import AlmacenEnMemoria

_RUTA = "/api/v1/comercio/emprendimientos"
# Etiqueta GPS del estándar EXIF.
_GPS_IFD = 0x8825


def _jpeg_con_gps() -> bytes:
    imagen = Image.new("RGB", (16, 8), (10, 120, 200))
    exif = Image.Exif()
    exif[0x010F] = "Telefono de prueba"
    exif[0x0112] = 6  # Orientación: girada 90°.
    exif.get_ifd(_GPS_IFD).update({1: "N", 2: (4.0, 36.0, 0.0), 3: "W", 4: (74.0, 4.0, 0.0)})
    salida = io.BytesIO()
    imagen.save(salida, format="JPEG", exif=exif.tobytes())
    return salida.getvalue()


def _valor(dsn: str, sql: str, parametros: tuple[Any, ...]) -> Any:
    with psycopg.connect(dsn, autocommit=True) as conexion:
        fila = conexion.execute(sql, parametros).fetchone()
        return fila[0] if fila else None


async def _habilitada(cliente: httpx.AsyncClient, escenario: Escenario) -> tuple[Comunidad, str]:
    c = _comunidad(escenario)
    categoria = await _categoria(cliente, c, "Comida casera")
    await _configurar(cliente, c, {"comercio.emprendimientos_habilitados": True})
    return c, categoria


async def _publicado(
    cliente: httpx.AsyncClient, c: Comunidad, persona: Persona, categoria: str, **campos: str
) -> str:
    creado = await _emprendimiento(cliente, c, persona, categoria, **campos)
    assert creado.status_code == 201, creado.text
    aprobado = await cliente.post(
        f"{_RUTA}/{creado.json()['id']}/aprobacion", headers=c.de(c.admin)
    )
    assert aprobado.status_code == 200, aprobado.text
    return str(creado.json()["id"])


# -- hallazgo 5: «vive en la unidad» ------------------------------------------------------


async def test_propietario_no_residente_solo_publica_del_vecindario(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    c, categoria = await _habilitada(cliente, escenario)
    propietario = c.residentes["103"]
    escenario.consultar(
        "UPDATE membresias SET reside_en_unidad = false WHERE usuario_id = %s RETURNING id",
        (propietario.id,),
    )
    del_conjunto = await _emprendimiento(
        cliente, c, propietario, categoria, unidadId=str(c.unidades["103"])
    )
    assert del_conjunto.status_code == 422
    assert del_conjunto.json()["codigo"] == "UNIDAD_INVALIDA"
    del_vecindario = await _emprendimiento(cliente, c, propietario, categoria, origen="VECINDARIO")
    assert del_vecindario.status_code == 201, del_vecindario.text


# -- hallazgo 6: salida del autor y retención ---------------------------------------------


async def test_emprendimientos_del_autor_que_sale_se_retiran(
    cliente: httpx.AsyncClient, escenario: Escenario, dsn: str
) -> None:
    c, categoria = await _habilitada(cliente, escenario)
    autor, vecino = c.residentes["101"], c.residentes["102"]
    # Un copropietario sigue en la 101: la unidad no se queda sin propietario.
    escenario.membresia(
        escenario.persona(), c.id, Rol.RESIDENT, c.unidades["101"], TipoResidente.PROPIETARIO
    )
    del_conjunto = await _publicado(cliente, c, autor, categoria, unidadId=str(c.unidades["101"]))
    del_vecindario = await _publicado(cliente, c, autor, categoria, origen="VECINDARIO")
    pendiente = await _emprendimiento(cliente, c, autor, categoria, origen="VECINDARIO")
    ajeno = await _publicado(cliente, c, vecino, categoria, unidadId=str(c.unidades["102"]))

    membresia = _valor(
        dsn,
        "SELECT id FROM membresias WHERE usuario_id = %s AND conjunto_id = %s",
        (autor.id, c.id),
    )
    terminada = await cliente.post(f"/api/v1/ocupantes/{membresia}/terminar", headers=c.de(c.admin))
    assert terminada.status_code == 204, terminada.text

    for emprendimiento_id in (del_conjunto, del_vecindario, pendiente.json()["id"]):
        assert (
            _valor(dsn, "SELECT estado FROM emprendimientos WHERE id = %s", (emprendimiento_id,))
            == "RETIRADO"
        )
        assert (
            _valor(
                dsn,
                "SELECT count(*) FROM audit_log "
                "WHERE accion = 'EMPRENDIMIENTO_RETIRADO_POR_SALIDA' AND entidad_id = %s",
                (emprendimiento_id,),
            )
            == 1
        )
    publicados = await cliente.get(_RUTA, headers=c.de(vecino))
    assert [e["id"] for e in publicados.json()] == [ajeno]


async def test_rechazados_y_retirados_pierden_contacto_y_fotos(
    cliente: httpx.AsyncClient,
    escenario: Escenario,
    dependencias: Dependencias,
    almacen: AlmacenEnMemoria,
    dsn: str,
) -> None:
    c, categoria = await _habilitada(cliente, escenario)
    autor = c.residentes["101"]
    rechazado = await _emprendimiento(cliente, c, autor, categoria, origen="VECINDARIO")
    rechazo = await cliente.post(
        f"{_RUTA}/{rechazado.json()['id']}/rechazo",
        headers=c.de(c.admin),
        json={"motivo": "No cumple las normas"},
    )
    assert rechazo.status_code == 200, rechazo.text
    retirado = await _publicado(cliente, c, autor, categoria, origen="VECINDARIO")
    assert (await cliente.post(f"{_RUTA}/{retirado}/retiro", headers=c.de(autor))).status_code == (
        200
    )
    reciente = await _emprendimiento(cliente, c, autor, categoria, origen="VECINDARIO")
    await cliente.post(
        f"{_RUTA}/{reciente.json()['id']}/rechazo",
        headers=c.de(c.admin),
        json={"motivo": "No cumple las normas"},
    )
    viejos = [rechazado.json()["id"], retirado]
    fotos = [rechazado.json()["fotoIds"][0], reciente.json()["fotoIds"][0]]
    llaves = {f: _valor(dsn, "SELECT llave FROM archivos WHERE id = %s", (f,)) for f in fotos}
    assert all(llave in almacen.objetos for llave in llaves.values())
    # Un día más que el plazo vigente del conjunto (90 por defecto, migración 0036).
    dias = _valor(
        dsn,
        "SELECT dias_emprendimientos_cerrados FROM configuracion_retencion WHERE conjunto_id = %s",
        (c.id,),
    )
    assert dias == 90
    with psycopg.connect(dsn, autocommit=True) as conexion:
        conexion.execute(
            "UPDATE emprendimientos SET actualizado_en = now() - make_interval(days => %s) "
            "WHERE id = ANY(%s)",
            (dias + 1, viejos),
        )

    resultado = await ejecutar_tareas_periodicas(dependencias)
    assert resultado["emprendimientosAnonimizados"] >= 2
    for emprendimiento_id in viejos:
        assert (
            _valor(
                dsn,
                "SELECT count(*) FROM emprendimientos WHERE id = %s AND anonimizado_en IS NOT NULL "
                "AND whatsapp IS NULL AND telefono IS NULL AND sitio_web IS NULL "
                "AND cardinality(foto_ids) = 0",
                (emprendimiento_id,),
            )
            == 1
        )
    # La foto del viejo se borró del almacén y de la base; la del reciente sigue.
    assert llaves[fotos[0]] not in almacen.objetos
    assert _valor(dsn, "SELECT count(*) FROM archivos WHERE id = %s", (fotos[0],)) == 0
    assert llaves[fotos[1]] in almacen.objetos
    # El autor sigue viendo el estado y el motivo de su publicación.
    mios = await cliente.get(f"{_RUTA}/mios", headers=c.de(autor))
    estados = {e["id"]: e["estado"] for e in mios.json()}
    assert (estados[viejos[0]], estados[viejos[1]]) == ("RECHAZADO", "RETIRADO")


# -- hallazgos 9 y 10: fotos --------------------------------------------------------------


async def test_fotos_se_cuentan_antes_y_se_publican_sin_metadatos(
    cliente: httpx.AsyncClient, escenario: Escenario, almacen: AlmacenEnMemoria, dsn: str
) -> None:
    c, categoria = await _habilitada(cliente, escenario)
    autor = c.residentes["101"]
    datos = {
        "origen": "VECINDARIO",
        "nombre": "Panadería del parque",
        "responsableNombre": "Persona de prueba",
        "categoriaId": categoria,
        "descripcion": "Pan artesanal todos los días",
        "whatsapp": "3009876543",
        "aceptaDatos": "true",
        "declaraCumplimiento": "true",
    }
    demasiadas = await cliente.post(
        _RUTA,
        headers=c.de(autor),
        data=datos,
        files=[
            ("fotos", (f"f{i}.png", _PNG, "image/png")) for i in range(MAX_FOTOS_EMPRENDIMIENTO + 1)
        ],
    )
    assert demasiadas.status_code == 422
    assert demasiadas.json()["codigo"] == "DEMASIADAS_FOTOS"

    original = _jpeg_con_gps()
    assert Image.open(io.BytesIO(original)).getexif().get_ifd(_GPS_IFD)
    creado = await cliente.post(
        _RUTA,
        headers=c.de(autor),
        data=datos,
        files=[("fotos", ("pan.jpg", original, "image/jpeg"))],
    )
    assert creado.status_code == 201, creado.text
    llave = _valor(dsn, "SELECT llave FROM archivos WHERE id = %s", (creado.json()["fotoIds"][0],))
    guardada, tipo = almacen.objetos[llave]
    assert tipo == "image/jpeg"
    assert b"Exif" not in guardada
    assert b"Telefono de prueba" not in guardada
    imagen = Image.open(io.BytesIO(guardada))
    assert len(imagen.getexif()) == 0
    # La orientación se aplicó al quitar el EXIF: la foto queda derecha.
    assert imagen.size == (8, 16)
