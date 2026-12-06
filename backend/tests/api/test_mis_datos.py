"""«Mis datos»: copias de los datos, solicitudes de los titulares y supresión (Ley 1581)."""

import io
import json
import zipfile
from collections.abc import Sequence
from datetime import UTC, datetime, time, timedelta
from uuid import UUID

import httpx
import pytest

from app.api.deps import Dependencias
from app.application.derechos_titular import alertar_vencimientos
from app.domain.calendario import sumar_dias_habiles
from app.domain.enums import GRUPO_SUPER_ADMIN, Rol, TipoResidente
from app.main import ejecutar_tareas_periodicas, preparar_copias_titular
from tests.conftest import Escenario, Persona
from tests.dobles import AlmacenEnMemoria, ProveedorIdentidadEnMemoria


class _RelojFijo:
    def __init__(self, instante: datetime) -> None:
        self._instante = instante

    def ahora(self) -> datetime:
        return self._instante


@pytest.fixture
def mediodia(dependencias: Dependencias, monkeypatch: pytest.MonkeyPatch) -> None:
    """Fija el reloj al mediodía local de mañana: los plazos no dependen de la hora del día.

    Mañana y no hoy: lo que la prueba crea con la hora real (la política de datos publicada,
    por ejemplo) queda antes del instante fijado aunque la prueba corra por la noche.
    """
    manana = dependencias.hoy() + timedelta(days=1)
    instante = datetime.combine(manana, time(12), dependencias.zona_horaria).astimezone(UTC)
    monkeypatch.setattr(dependencias, "reloj", _RelojFijo(instante))


pytestmark = pytest.mark.usefixtures("mediodia")


class _Base:
    def __init__(self, escenario: Escenario) -> None:
        self.super_admin = escenario.persona(super_admin=True, mfa=True)
        self.politica = escenario.politica(self.super_admin)
        escenario.acepta(self.super_admin, self.politica)
        self.conjunto = escenario.conjunto(self.super_admin)
        self.admin = escenario.con_consentimiento(escenario.persona(mfa=True), self.politica)
        escenario.membresia(self.admin, self.conjunto, Rol.ADMIN)
        self.unidad = escenario.unidad(self.conjunto, "101")
        self.residente = escenario.con_consentimiento(escenario.persona(), self.politica)
        self.membresia = escenario.membresia(
            self.residente, self.conjunto, Rol.RESIDENT, self.unidad, TipoResidente.PROPIETARIO
        )


def _correos(escenario: Escenario, destinatario: str, tipo: str) -> int:
    return int(
        escenario.consultar(
            "SELECT count(*) FROM envios_correo WHERE destinatario = %s AND tipo = %s",
            (destinatario, tipo),
        )
    )


def _auditoria(escenario: Escenario, accion: str) -> int:
    return int(escenario.consultar("SELECT count(*) FROM audit_log WHERE accion = %s", (accion,)))


def _contenido(almacen: AlmacenEnMemoria, llave: str) -> dict[str, list[dict[str, object]]]:
    """Archivos JSON de la copia por nombre (sin la carpeta del conjunto); exige el LEEME."""
    with zipfile.ZipFile(io.BytesIO(almacen.objetos[llave][0])) as zip_:
        assert "LEEME.txt" in zip_.namelist()
        return {
            n.rsplit("/", 1)[-1]: json.loads(zip_.read(n))
            for n in zip_.namelist()
            if n.endswith(".json")
        }


async def _radicar(
    cliente: httpx.AsyncClient,
    persona: Persona,
    tipo: str,
    conjunto: UUID | None,
    descripcion: str = "Quiero conocer los datos que tienen de mí.",
) -> httpx.Response:
    return await cliente.post(
        "/api/v1/me/datos/solicitudes",
        headers=persona.encabezados(),
        json={
            "conjuntoId": str(conjunto) if conjunto else None,
            "tipo": tipo,
            "descripcion": descripcion,
        },
    )


async def test_consulta_radicada_atendida_y_aislada(
    cliente: httpx.AsyncClient, escenario: Escenario, dependencias: Dependencias
) -> None:
    b = _Base(escenario)
    hoy = dependencias.hoy()
    datos = await cliente.get("/api/v1/me/datos", headers=b.residente.encabezados())
    assert datos.status_code == 200
    assert [a["conjuntoId"] for a in datos.json()["ambitos"]] == [str(b.conjunto)]
    assert datos.json()["diasRetencionCopia"] == 7

    corta = await _radicar(cliente, b.residente, "CONSULTA", b.conjunto, "corta")
    assert corta.status_code == 422
    radicada = await _radicar(cliente, b.residente, "CONSULTA", b.conjunto)
    assert radicada.status_code == 201, radicada.text
    solicitud = radicada.json()
    assert solicitud["radicado"] == f"HD-{hoy.year}-0001"
    assert solicitud["estado"] == "RADICADA"
    assert solicitud["venceEl"] == sumar_dias_habiles(hoy, 10).isoformat()
    # Acuse al titular y aviso a la administración (sin push, por correo de respaldo).
    assert _correos(escenario, b.residente.email, "SOLICITUD_TITULAR_RADICADA") == 1
    assert _correos(escenario, b.admin.email, "SOLICITUD_TITULAR_RADICADA") == 1
    assert _auditoria(escenario, "SOLICITUD_TITULAR_RADICADA") == 1

    # El consecutivo es por conjunto: la siguiente es la 0002; otro conjunto empieza en 0001.
    segunda = await _radicar(cliente, b.residente, "RECTIFICACION", b.conjunto)
    assert segunda.json()["radicado"] == f"HD-{hoy.year}-0002"
    assert segunda.json()["venceEl"] == sumar_dias_habiles(hoy, 15).isoformat()

    # Un conjunto ajeno no se puede elegir.
    otro = escenario.conjunto(b.super_admin)
    ajeno = await _radicar(cliente, b.residente, "CONSULTA", otro)
    assert ajeno.status_code == 404

    # Solo la administración del conjunto la atiende; otra administración no la ve.
    otro_admin = escenario.con_consentimiento(escenario.persona(mfa=True), b.politica)
    escenario.membresia(otro_admin, otro, Rol.ADMIN)
    ruta = f"/api/v1/solicitudes-titular/{solicitud['id']}"
    assert (await cliente.get(ruta, headers=otro_admin.encabezados(otro))).status_code == 404
    assert (await cliente.get(ruta, headers=b.residente.encabezados(b.conjunto))).status_code == 403
    listado = await cliente.get(
        "/api/v1/solicitudes-titular", headers=b.admin.encabezados(b.conjunto)
    )
    assert listado.status_code == 200
    assert [s["solicitud"]["radicado"] for s in listado.json()] == [
        f"HD-{hoy.year}-0001",
        f"HD-{hoy.year}-0002",
    ]
    assert listado.json()[0]["diasHabilesRestantes"] == 10
    assert listado.json()[0]["porVencer"] is False

    tramite = await cliente.post(f"{ruta}/tramite", headers=b.admin.encabezados(b.conjunto))
    assert tramite.json()["solicitud"]["estado"] == "EN_TRAMITE"
    respuesta = await cliente.post(
        f"{ruta}/respuesta",
        headers=b.admin.encabezados(b.conjunto),
        json={"procede": True, "respuesta": "Guardamos tu nombre, unidad y correo."},
    )
    assert respuesta.status_code == 200, respuesta.text
    assert respuesta.json()["solicitud"]["estado"] == "RESUELTA"
    assert respuesta.json()["solicitud"]["respondidaPor"] == "Persona de prueba"
    assert _correos(escenario, b.residente.email, "SOLICITUD_TITULAR_RESPONDIDA") == 1
    otra_vez = await cliente.post(
        f"{ruta}/respuesta",
        headers=b.admin.encabezados(b.conjunto),
        json={"procede": False, "respuesta": "Respuesta repetida que no aplica."},
    )
    assert otra_vez.status_code == 409

    mia = await cliente.get(
        f"/api/v1/me/datos/solicitudes/{solicitud['id']}", headers=b.residente.encabezados()
    )
    assert mia.json()["respuesta"] == "Guardamos tu nombre, unidad y correo."
    ajena = await cliente.get(
        f"/api/v1/me/datos/solicitudes/{solicitud['id']}", headers=b.admin.encabezados()
    )
    assert ajena.status_code == 404


async def test_prorroga_unica_antes_de_vencer(
    cliente: httpx.AsyncClient, escenario: Escenario, dependencias: Dependencias
) -> None:
    b = _Base(escenario)
    solicitud = (await _radicar(cliente, b.residente, "CONSULTA", b.conjunto)).json()
    ruta = f"/api/v1/solicitudes-titular/{solicitud['id']}/prorroga"
    encabezados = b.admin.encabezados(b.conjunto)
    prorroga = await cliente.post(
        ruta, headers=encabezados, json={"motivo": "Debemos revisar el archivo físico."}
    )
    assert prorroga.status_code == 200, prorroga.text
    vence = datetime.fromisoformat(solicitud["venceEl"]).date()
    assert prorroga.json()["solicitud"]["venceEl"] == sumar_dias_habiles(vence, 5).isoformat()
    assert prorroga.json()["solicitud"]["estado"] == "EN_TRAMITE"
    assert _correos(escenario, b.residente.email, "SOLICITUD_TITULAR_PRORROGADA") == 1
    segunda = await cliente.post(
        ruta, headers=encabezados, json={"motivo": "Otra vez necesitamos más tiempo."}
    )
    assert segunda.status_code == 409
    assert segunda.json()["codigo"] == "YA_PRORROGADA"

    # Vencida, ya no se prorroga.
    otra = (await _radicar(cliente, b.residente, "SUPRESION", b.conjunto)).json()
    escenario.consultar(
        "UPDATE solicitudes_titular SET vence_el = %s WHERE id = %s RETURNING id",
        (dependencias.hoy() - timedelta(days=1), otra["id"]),
    )
    tarde = await cliente.post(
        f"/api/v1/solicitudes-titular/{otra['id']}/prorroga",
        headers=encabezados,
        json={"motivo": "Debemos revisar el archivo físico."},
    )
    assert tarde.status_code == 409
    assert tarde.json()["codigo"] == "PLAZO_VENCIDO"


async def test_alertas_por_vencer_y_vencidas(
    cliente: httpx.AsyncClient, escenario: Escenario, dependencias: Dependencias
) -> None:
    b = _Base(escenario)
    hoy, ahora = dependencias.hoy(), dependencias.reloj.ahora()
    por_vencer = (await _radicar(cliente, b.residente, "CONSULTA", b.conjunto)).json()
    vencida = (await _radicar(cliente, b.residente, "RECTIFICACION", b.conjunto)).json()
    lejana = (await _radicar(cliente, b.residente, "SUPRESION", b.conjunto)).json()
    for solicitud, vence in ((por_vencer, hoy), (vencida, hoy - timedelta(days=1))):
        escenario.consultar(
            "UPDATE solicitudes_titular SET vence_el = %s WHERE id = %s RETURNING id",
            (vence, solicitud["id"]),
        )

    async def sin_super_admin() -> Sequence[str]:
        return []

    async def correr() -> int:
        async with dependencias.transaccion() as uow:
            return await alertar_vencimientos(
                uow, dependencias.notificaciones, sin_super_admin, hoy, ahora
            )

    assert await correr() == 2
    assert _correos(escenario, b.admin.email, "SOLICITUD_TITULAR_POR_VENCER") == 1
    assert _correos(escenario, b.admin.email, "SOLICITUD_TITULAR_VENCIDA") == 1
    # Cada aviso sale una sola vez.
    assert await correr() == 0
    marcas = escenario.consultar(
        "SELECT array_agg(id ORDER BY id) FROM solicitudes_titular "
        "WHERE aviso_por_vencer_en IS NULL AND aviso_vencida_en IS NULL",
        (),
    )
    assert [str(m) for m in marcas] == [lejana["id"]]
    # El listado marca la alerta de vencimiento para las dos.
    listado = await cliente.get(
        "/api/v1/solicitudes-titular", headers=b.admin.encabezados(b.conjunto)
    )
    alertas = {s["solicitud"]["id"]: s["porVencer"] for s in listado.json()}
    assert alertas == {por_vencer["id"]: True, vencida["id"]: True, lejana["id"]: False}
    # La tarea también corre con las demás tareas periódicas.
    assert (await ejecutar_tareas_periodicas(dependencias))["solicitudesTitularPorVencer"] == 0


async def test_copia_de_datos_respeta_la_visibilidad_y_vence(
    cliente: httpx.AsyncClient,
    escenario: Escenario,
    dependencias: Dependencias,
    almacen: AlmacenEnMemoria,
) -> None:
    b = _Base(escenario)
    arrendatario = escenario.con_consentimiento(escenario.persona(), b.politica)
    escenario.consultar(
        "INSERT INTO membresias (usuario_id, conjunto_id, unidad_id, rol, tipo_residente, "
        "reside_en_unidad, fecha_fin) VALUES (%s, %s, %s, 'RESIDENT', 'ARRENDATARIO', true, "
        "current_date + 100) RETURNING id",
        (arrendatario.id, b.conjunto, b.unidad),
    )
    hoy = dependencias.hoy()
    actual = escenario.consultar("SELECT to_char(current_date, 'YYYY-MM')", ())
    for numero, periodo in ((1, "2020-01"), (2, actual)):
        escenario.consultar(
            "INSERT INTO cuentas_cobro (conjunto_id, unidad_id, periodo, anio, numero, "
            "fecha_emision, fecha_vencimiento, valor_capital, estado, creada_en) "
            "VALUES (%s, %s, %s, %s, %s, current_date, current_date, 350000, 'PENDIENTE', "
            "now()) RETURNING id",
            (b.conjunto, b.unidad, periodo, hoy.year, numero),
        )
    escenario.consultar(
        "INSERT INTO autorizaciones_visita (conjunto_id, unidad_id, creado_por_id, "
        "nombre_visitante, documento_visitante, codigo_corto, fecha_inicio, fecha_fin, origen, "
        "estado) VALUES (%s, %s, %s, 'Visitante Uno', '123', 'ABC234', now(), "
        "now() + interval '1 hour', 'PREVIA', 'PENDIENTE') RETURNING id",
        (b.conjunto, b.unidad, arrendatario.id),
    )

    pedida = await cliente.post("/api/v1/me/datos/copias", headers=arrendatario.encabezados())
    assert pedida.status_code == 202, pedida.text
    assert pedida.json()["estado"] == "PENDIENTE"
    repetida = await cliente.post("/api/v1/me/datos/copias", headers=arrendatario.encabezados())
    assert repetida.status_code == 409
    sin_lista = await cliente.get(
        f"/api/v1/me/datos/copias/{pedida.json()['id']}/descarga",
        headers=arrendatario.encabezados(),
    )
    assert sin_lista.status_code == 409

    assert await preparar_copias_titular(dependencias) == 1
    datos = (await cliente.get("/api/v1/me/datos", headers=arrendatario.encabezados())).json()
    copia = datos["copias"][0]
    assert copia["estado"] == "LISTA"
    assert copia["expiraEn"] is not None
    descarga = await cliente.get(
        f"/api/v1/me/datos/copias/{copia['id']}/descarga", headers=arrendatario.encabezados()
    )
    assert descarga.status_code == 200
    assert "expira=600" in descarga.json()["url"]
    # Nadie más la descarga.
    ajena = await cliente.get(
        f"/api/v1/me/datos/copias/{copia['id']}/descarga", headers=b.residente.encabezados()
    )
    assert ajena.status_code == 404
    assert _auditoria(escenario, "COPIA_DATOS_DESCARGADA") == 1

    llave = f"titulares/{arrendatario.id}/{copia['id']}.zip"
    archivos = _contenido(almacen, llave)
    assert archivos["perfil.json"][0]["email"] == arrendatario.email
    assert len(archivos["consentimientos.json"]) == 1
    # El arrendatario no recibe la cartera anterior a su arriendo.
    assert [c["periodo"] for c in archivos["cuentas_de_cobro.json"]] == [actual]
    visitas = archivos["visitas_autorizadas.json"]
    assert [v["nombre_visitante"] for v in visitas] == ["Visitante Uno"]
    assert "codigo_corto" not in visitas[0]

    # El propietario sí recibe toda la cartera de su unidad.
    await cliente.post("/api/v1/me/datos/copias", headers=b.residente.encabezados())
    await preparar_copias_titular(dependencias)
    llaves = [k for k in almacen.objetos if k.startswith(f"titulares/{b.residente.id}/")]
    archivos = _contenido(almacen, llaves[0])
    assert sorted(c["periodo"] for c in archivos["cuentas_de_cobro.json"]) == ["2020-01", actual]
    assert archivos["visitas_autorizadas.json"] == []

    # Pasado el plazo se borra el objeto.
    escenario.consultar(
        "UPDATE exportaciones_titular SET expira_en = now() - interval '1 day' "
        "WHERE usuario_id = %s RETURNING id",
        (arrendatario.id,),
    )
    tareas = await ejecutar_tareas_periodicas(dependencias)
    assert tareas["copiasDatosTitularVencidas"] == 1
    assert llave not in almacen.objetos
    vencida = await cliente.get(
        f"/api/v1/me/datos/copias/{copia['id']}/descarga", headers=arrendatario.encabezados()
    )
    assert vencida.status_code == 409


async def test_supresion_en_el_conjunto_con_propiedad_es_parcial(
    cliente: httpx.AsyncClient,
    escenario: Escenario,
    dependencias: Dependencias,
    identidad: ProveedorIdentidadEnMemoria,
) -> None:
    b = _Base(escenario)
    familiar = escenario.con_consentimiento(escenario.persona(), b.politica)
    escenario.consultar(
        "INSERT INTO membresias (usuario_id, conjunto_id, unidad_id, rol, tipo_residente, "
        "reside_en_unidad, hogar_de_id) VALUES (%s, %s, %s, 'RESIDENT', 'FAMILIAR', true, %s) "
        "RETURNING id",
        (familiar.id, b.conjunto, b.unidad, b.membresia),
    )
    pqrs = escenario.consultar(
        "INSERT INTO pqrs (conjunto_id, unidad_id, creado_por_id, anio, numero, tipo, asunto, "
        "descripcion, estado, creado_en, actualizado_en) VALUES (%s, %s, %s, 2026, 1, 'QUEJA', "
        "'Ruido', 'Mi vecino del 102, Juan, hace ruido.', 'ABIERTO', now(), now()) RETURNING id",
        (b.conjunto, b.unidad, b.residente.id),
    )

    revocacion = await _radicar(
        cliente, b.residente, "REVOCACION", b.conjunto, "Revoco la autorización de mis datos."
    )
    assert revocacion.status_code == 201
    assert _auditoria(escenario, "AUTORIZACION_DATOS_REVOCADA") == 1
    duplicada = await _radicar(cliente, b.residente, "SUPRESION", b.conjunto)
    assert duplicada.status_code == 409
    # Mientras se tramita, el titular sigue entrando.
    assert (await cliente.get("/api/v1/me", headers=b.residente.encabezados())).status_code == 200

    ruta = f"/api/v1/solicitudes-titular/{revocacion.json()['id']}"
    detalle = await cliente.get(ruta, headers=b.admin.encabezados(b.conjunto))
    alcance = detalle.json()["alcance"]
    assert len(alcance["obligaciones"]) == 1
    assert "propietario de T1 101" in alcance["obligaciones"][0]
    assert alcance["familiares"] == ["Persona de prueba"]
    assert alcance["rolesVigentes"] == []

    respuesta = await cliente.post(
        f"{ruta}/respuesta",
        headers=b.admin.encabezados(b.conjunto),
        json={"procede": True, "respuesta": "Retiramos tu acceso y suprimimos tus datos."},
    )
    assert respuesta.status_code == 200, respuesta.text
    resuelta = respuesta.json()["solicitud"]
    assert resuelta["estado"] == "RESUELTA"
    assert resuelta["supresionAplicadaEn"] is not None
    assert "propietario de T1 101" in resuelta["conservado"][0]
    assert any("Ley 962" in c for c in resuelta["conservado"])

    # El acceso se cierra (con su hogar) y la cuenta se deshabilita: no tiene otras membresías.
    assert (
        escenario.consultar(
            "SELECT bool_or(activo) FROM membresias WHERE conjunto_id = %s AND unidad_id = %s "
            "AND rol = 'RESIDENT'",
            (b.conjunto, b.unidad),
        )
        is False
    )
    assert not identidad.cuentas[b.residente.sub].habilitada
    assert (await cliente.get("/api/v1/me", headers=b.residente.encabezados())).status_code == 403
    # Lo no obligatorio se anonimiza; la identidad del propietario se conserva.
    assert (
        escenario.consultar("SELECT descripcion FROM pqrs WHERE id = %s", (pqrs,))
        == "[Suprimido por solicitud del titular]"
    )
    assert escenario.consultar(
        "SELECT parcial FROM titulares_suprimidos WHERE usuario_id = %s AND conjunto_id = %s",
        (b.residente.id, b.conjunto),
    )
    assert (
        escenario.consultar("SELECT nombre_completo FROM usuarios WHERE id = %s", (b.residente.id,))
        == "Persona de prueba"
    )
    assert _auditoria(escenario, "TITULAR_SUPRIMIDO") == 1
    # La respuesta le llega al correo con que radicó, con lo que se conservó.
    cuerpo = escenario.consultar(
        "SELECT cuerpo FROM envios_correo WHERE destinatario = %s "
        "AND tipo = 'SOLICITUD_TITULAR_RESPONDIDA'",
        (b.residente.email,),
    )
    assert "Lo que se conserva y por qué" in cuerpo


async def test_supresion_bloqueada_por_roles_vigentes(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    b = _Base(escenario)
    escenario.membresia(b.residente, b.conjunto, Rol.GUARD)
    solicitud = (await _radicar(cliente, b.residente, "SUPRESION", b.conjunto)).json()
    respuesta = await cliente.post(
        f"/api/v1/solicitudes-titular/{solicitud['id']}/respuesta",
        headers=b.admin.encabezados(b.conjunto),
        json={"procede": True, "respuesta": "Suprimimos tus datos del conjunto."},
    )
    assert respuesta.status_code == 409
    assert respuesta.json()["codigo"] == "TITULAR_CON_ROLES"
    rechazo = await cliente.post(
        f"/api/v1/solicitudes-titular/{solicitud['id']}/respuesta",
        headers=b.admin.encabezados(b.conjunto),
        json={"procede": False, "respuesta": "Eres guarda activo del conjunto: no procede."},
    )
    assert rechazo.json()["solicitud"]["estado"] == "RECHAZADA"
    assert _auditoria(escenario, "SOLICITUD_TITULAR_RECHAZADA") == 1


async def test_supresion_de_la_cuenta_en_la_plataforma(
    cliente: httpx.AsyncClient,
    escenario: Escenario,
    dependencias: Dependencias,
    identidad: ProveedorIdentidadEnMemoria,
) -> None:
    super_admin = escenario.persona(super_admin=True, mfa=True)
    politica = escenario.politica(super_admin)
    escenario.acepta(super_admin, politica)
    titular = escenario.con_consentimiento(escenario.persona(), politica)
    hoy = dependencias.hoy()

    solicitud = await _radicar(
        cliente, titular, "SUPRESION", None, "Eliminen mi cuenta, por favor."
    )
    assert solicitud.status_code == 201
    assert solicitud.json()["radicado"] == f"HDP-{hoy.year}-0001"
    assert solicitud.json()["conjuntoId"] is None
    assert identidad.cuentas[super_admin.sub].grupos == {GRUPO_SUPER_ADMIN}
    assert _correos(escenario, super_admin.email, "SOLICITUD_TITULAR_RADICADA") == 1

    # La administración de un conjunto no la ve; el SUPER_ADMIN sí.
    listado = await cliente.get(
        "/api/v1/plataforma/solicitudes-titular", headers=super_admin.encabezados()
    )
    assert [s["solicitud"]["radicado"] for s in listado.json()] == [f"HDP-{hoy.year}-0001"]
    assert (
        await cliente.get("/api/v1/plataforma/solicitudes-titular", headers=titular.encabezados())
    ).status_code == 403

    pedida = await cliente.post("/api/v1/me/datos/copias", headers=titular.encabezados())
    assert pedida.status_code == 202
    respuesta = await cliente.post(
        f"/api/v1/plataforma/solicitudes-titular/{solicitud.json()['id']}/respuesta",
        headers=super_admin.encabezados(),
        json={"procede": True, "respuesta": "Eliminamos tu cuenta de tuCasa."},
    )
    assert respuesta.status_code == 200, respuesta.text
    conservado = respuesta.json()["solicitud"]["conservado"]
    assert conservado == [c for c in conservado if "aceptaciones de la política" in c]
    nombre, email, documento = (
        escenario.consultar("SELECT nombre_completo FROM usuarios WHERE id = %s", (titular.id,)),
        escenario.consultar("SELECT email::text FROM usuarios WHERE id = %s", (titular.id,)),
        escenario.consultar(
            "SELECT coalesce(documento_identidad, 'sin documento') FROM usuarios WHERE id = %s",
            (titular.id,),
        ),
    )
    assert nombre == "Titular suprimido"
    assert email.endswith("@suprimido.invalid")
    assert documento == "sin documento"
    assert titular.sub not in identidad.cuentas
    assert ("eliminar", titular.sub) in identidad.llamadas
    assert (
        escenario.consultar(
            "SELECT count(*) FROM exportaciones_titular WHERE usuario_id = %s", (titular.id,)
        )
        == 0
    )
    assert _auditoria(escenario, "CUENTA_TITULAR_SUPRIMIDA") == 1
    # La respuesta sale a la dirección original, aunque la cuenta ya esté anonimizada.
    assert _correos(escenario, titular.email, "SOLICITUD_TITULAR_RESPONDIDA") == 1
