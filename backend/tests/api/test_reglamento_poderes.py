"""Sección «Reglamento» de la configuración y retención de los poderes escaneados (Fase 15,
migración 0033).

Cada asamblea guarda al convocarse la tolerancia del quórum y los años de retención del
reglamento vigente; el plazo de impugnación corre desde que se adjunta el acta."""

from dataclasses import dataclass
from datetime import UTC, datetime, time, timedelta
from decimal import Decimal
from typing import Any
from uuid import UUID

import httpx
import pytest

from app.api.deps import Dependencias
from app.application.asambleas import depurar_poderes
from app.domain.asambleas import sumar_meses
from app.domain.enums import Rol, TipoResidente
from app.main import ejecutar_tareas_periodicas
from tests.conftest import Escenario, Persona
from tests.dobles import AlmacenEnMemoria

PDF = b"%PDF-1.4 poder firmado"
BASE = "/api/v1/asambleas"


class _Reloj:
    """Reloj fijo que avanza solo cuando la prueba lo pide."""

    def __init__(self, instante: datetime) -> None:
        self.instante = instante

    def ahora(self) -> datetime:
        return self.instante

    def avanzar(self, **delta: float) -> None:
        self.instante += timedelta(**delta)

    def en(self, minutos: int) -> str:
        return (self.instante + timedelta(minutes=minutos)).isoformat()


@pytest.fixture
def reloj(dependencias: Dependencias, monkeypatch: pytest.MonkeyPatch) -> _Reloj:
    """Mediodía local de mañana: las reglas de hora no dependen de la hora del día, y lo que
    la prueba crea con la hora real (la política de datos, por ejemplo) queda antes."""
    manana = dependencias.hoy() + timedelta(days=1)
    fijo = _Reloj(datetime.combine(manana, time(12), dependencias.zona_horaria).astimezone(UTC))
    monkeypatch.setattr(dependencias, "reloj", fijo)
    return fijo


@dataclass
class Copropiedad:
    id: UUID
    admin: Persona
    consejero: Persona
    # Propietario por número de unidad; coeficientes 30, 30, 25 y 15.
    propietarios: dict[str, Persona]
    unidades: dict[str, UUID]

    def de(self, persona: Persona) -> dict[str, str]:
        return persona.encabezados(self.id)


def _copropiedad(escenario: Escenario) -> Copropiedad:
    super_admin = escenario.persona(super_admin=True, mfa=True)
    politica = escenario.politica(super_admin)
    escenario.acepta(super_admin, politica)
    conjunto = escenario.conjunto(super_admin)
    coeficientes = {"101": "30", "102": "30", "103": "25", "104": "15"}
    unidades = {n: escenario.unidad(conjunto, n, Decimal(c)) for n, c in coeficientes.items()}

    def persona(mfa: bool = False) -> Persona:
        return escenario.con_consentimiento(escenario.persona(mfa=mfa), politica)

    propietarios = {n: persona() for n in unidades}
    for numero, p in propietarios.items():
        escenario.membresia(p, conjunto, Rol.RESIDENT, unidades[numero], TipoResidente.PROPIETARIO)
    admin, consejero = persona(mfa=True), persona()
    escenario.membresia(admin, conjunto, Rol.ADMIN)
    escenario.consejero(consejero, conjunto, super_admin)
    escenario.en_operacion(conjunto)
    return Copropiedad(conjunto, admin, consejero, propietarios, unidades)


def _convocatoria(reloj: _Reloj, **cambios: object) -> dict[str, object]:
    datos: dict[str, object] = {
        "tipo": "EXTRAORDINARIA",
        "modalidad": "PRESENCIAL",
        "titulo": "Asamblea extraordinaria",
        "ordenDelDia": ["Verificación del quórum", "Arreglo de la fachada"],
        "fechaHora": reloj.en(30),
        "lugar": "Salón social",
    }
    datos.update(cambios)
    return datos


_ACTUALIZAR_REGLAMENTO = {
    "minutos_tolerancia_quorum": "UPDATE configuracion_reglamento "
    "SET minutos_tolerancia_quorum = %s WHERE conjunto_id = %s RETURNING 1",
    "sistema_votacion": "UPDATE configuracion_reglamento "
    "SET sistema_votacion = %s WHERE conjunto_id = %s RETURNING 1",
    "max_poderes": "UPDATE configuracion_reglamento "
    "SET max_poderes = %s WHERE conjunto_id = %s RETURNING 1",
    "anios_retencion_poderes": "UPDATE configuracion_reglamento "
    "SET anios_retencion_poderes = %s WHERE conjunto_id = %s RETURNING 1",
}


def _reglamento(escenario: Escenario, conjunto: UUID, **valores: object) -> None:
    """Fija el reglamento sin pasar por el consejo (la sección se prueba aparte)."""
    for columna, valor in valores.items():
        escenario.consultar(_ACTUALIZAR_REGLAMENTO[columna], (valor, conjunto))


def _parametros(configuracion: dict[str, Any]) -> dict[str, object]:
    seccion = next(s for s in configuracion["secciones"] if s["seccion"] == "REGLAMENTO")
    return {p["parametro"]: p["valor"] for p in seccion["parametros"]}


async def test_seccion_reglamento_con_valores_por_defecto_y_aprobacion(
    cliente: httpx.AsyncClient, escenario: Escenario, dependencias: Dependencias
) -> None:
    c = _copropiedad(escenario)
    admin = c.de(c.admin)
    # Los valores por defecto los pone la base para cada conjunto (también los nuevos).
    vigente = (await cliente.get("/api/v1/configuracion", headers=admin)).json()
    assert _parametros(vigente) == {
        "reglamento.minutos_tolerancia_quorum": 0,
        "reglamento.sistema_votacion": "COEFICIENTE",
        "reglamento.max_poderes": None,
        "reglamento.anios_retencion_poderes": 10,
    }
    assert (
        escenario.consultar(
            "SELECT count(*) FROM conjuntos c LEFT JOIN configuracion_reglamento r "
            "ON r.conjunto_id = c.id WHERE r.conjunto_id IS NULL",
            (),
        )
        == 0
    )
    # El formulario de la convocatoria arranca con estos valores (solo la administración).
    arranque = await cliente.get(f"{BASE}/reglamento", headers=admin)
    assert arranque.json() == {
        "sistemaVotacion": "COEFICIENTE",
        "maxPoderes": None,
        "minutosToleranciaQuorum": 0,
        "aniosRetencionPoderes": 10,
    }
    consejo = await cliente.get(f"{BASE}/reglamento", headers=c.de(c.consejero))
    assert consejo.status_code == 403
    dueno = await cliente.get(f"{BASE}/reglamento", headers=c.de(c.propietarios["101"]))
    assert dueno.status_code == 403

    def cambios(**valores: object) -> dict[str, object]:
        return {
            "motivo": "Reglamento aprobado por la asamblea",
            "cambios": [{"parametro": f"reglamento.{k}", "valor": v} for k, v in valores.items()],
        }

    for invalido in (
        {"minutos_tolerancia_quorum": 121},
        {"minutos_tolerancia_quorum": -1},
        {"sistema_votacion": "MANO_ALZADA"},
        {"max_poderes": 0},
        {"max_poderes": 101},
        {"anios_retencion_poderes": 0},
        {"anios_retencion_poderes": 21},
        {"desconocido": 1},
    ):
        respuesta = await cliente.post(
            "/api/v1/configuracion/cambios", headers=admin, json=cambios(**invalido)
        )
        assert respuesta.json()["codigo"] == "PARAMETRO_INVALIDO", invalido
    # Solo la administración propone; el consejo aprueba.
    propuesta_consejo = await cliente.post(
        "/api/v1/configuracion/cambios",
        headers=c.de(c.consejero),
        json=cambios(minutos_tolerancia_quorum=15),
    )
    assert propuesta_consejo.status_code == 403
    solicitud = await cliente.post(
        "/api/v1/configuracion/cambios",
        headers=admin,
        json=cambios(
            minutos_tolerancia_quorum=15,
            sistema_votacion="UNIDAD",
            max_poderes=2,
            anios_retencion_poderes=5,
        ),
    )
    assert solicitud.status_code == 201, solicitud.text
    assert solicitud.json()["estado"] == "PENDIENTE"
    voto = await cliente.post(
        f"/api/v1/configuracion/solicitudes/{solicitud.json()['id']}/votos",
        headers=c.de(c.consejero),
        json={"voto": "APROBADA"},
    )
    assert voto.json()["estado"] == "APROBADA", voto.text
    assert _parametros((await cliente.get("/api/v1/configuracion", headers=admin)).json()) == {
        "reglamento.minutos_tolerancia_quorum": 15,
        "reglamento.sistema_votacion": "UNIDAD",
        "reglamento.max_poderes": 2,
        "reglamento.anios_retencion_poderes": 5,
    }
    # La auditoría guarda el antes y el después de cada parámetro.
    auditados = escenario.consultar(
        "SELECT jsonb_agg(x ORDER BY x ->> 'parametro') FROM audit_log a, "
        "jsonb_array_elements(a.datos -> 'cambios') x "
        "WHERE a.entidad_id = %s AND a.accion = 'SOLICITUD_APROBADA'",
        (solicitud.json()["id"],),
    )
    assert [(x["parametro"], x["anterior"], x["nuevo"]) for x in auditados] == [
        ("reglamento.anios_retencion_poderes", 10, 5),
        ("reglamento.max_poderes", None, 2),
        ("reglamento.minutos_tolerancia_quorum", 0, 15),
        ("reglamento.sistema_votacion", "COEFICIENTE", "UNIDAD"),
    ]
    # La tarea de retención está registrada entre las periódicas (aquí no hay nada que borrar).
    assert (await ejecutar_tareas_periodicas(dependencias))["poderesDepurados"] == 0
    # Volver a «sin límite».
    sin_limite = await cliente.post(
        "/api/v1/configuracion/cambios", headers=admin, json=cambios(max_poderes=None)
    )
    await cliente.post(
        f"/api/v1/configuracion/solicitudes/{sin_limite.json()['id']}/votos",
        headers=c.de(c.consejero),
        json={"voto": "APROBADA"},
    )
    assert (await cliente.get(f"{BASE}/reglamento", headers=admin)).json()["maxPoderes"] is None


async def test_convocatoria_prellenada_tolerancia_y_segunda_convocatoria(
    cliente: httpx.AsyncClient, escenario: Escenario, reloj: _Reloj
) -> None:
    c = _copropiedad(escenario)
    admin = c.de(c.admin)
    _reglamento(
        escenario, c.id, sistema_votacion="UNIDAD", max_poderes=2, minutos_tolerancia_quorum=15
    )

    # Sin sistema ni límite en la convocatoria: salen del reglamento.
    del_reglamento = await cliente.post(BASE, headers=admin, json=_convocatoria(reloj))
    assert del_reglamento.status_code == 201, del_reglamento.text
    primera = del_reglamento.json()
    assert (primera["sistemaVotacion"], primera["maxPoderes"]) == ("UNIDAD", 2)
    # La asamblea guarda la tolerancia y la retención vigentes al convocarse.
    assert (primera["minutosToleranciaQuorum"], primera["aniosRetencionPoderes"]) == (15, 10)
    # La administración los ajusta para una asamblea; ``null`` enviado es «sin límite».
    ajustada = await cliente.post(
        BASE,
        headers=admin,
        json=_convocatoria(
            reloj, fechaHora=reloj.en(60 * 48), sistemaVotacion="COEFICIENTE", maxPoderes=None
        ),
    )
    assert (ajustada.json()["sistemaVotacion"], ajustada.json()["maxPoderes"]) == (
        "COEFICIENTE",
        None,
    )
    solo_limite = await cliente.post(
        BASE, headers=admin, json=_convocatoria(reloj, fechaHora=reloj.en(60 * 72), maxPoderes=5)
    )
    assert (solo_limite.json()["sistemaVotacion"], solo_limite.json()["maxPoderes"]) == (
        "UNIDAD",
        5,
    )

    # Un cambio posterior del reglamento solo aplica a las asambleas nuevas.
    _reglamento(escenario, c.id, minutos_tolerancia_quorum=60, anios_retencion_poderes=4)
    nueva = await cliente.post(
        BASE, headers=admin, json=_convocatoria(reloj, fechaHora=reloj.en(60 * 96))
    )
    assert (nueva.json()["minutosToleranciaQuorum"], nueva.json()["aniosRetencionPoderes"]) == (
        60,
        4,
    )

    # Sin quórum: hay que esperar la tolerancia que guardó la asamblea (15, no los 60 del
    # reglamento vigente) después de la hora convocada.
    url = f"{BASE}/{primera['id']}"
    guardada = (await cliente.get(url, headers=admin)).json()["asamblea"]
    assert (guardada["minutosToleranciaQuorum"], guardada["aniosRetencionPoderes"]) == (15, 10)
    assert (await cliente.post(f"{url}/inicio", headers=admin)).status_code == 200
    temprano = await cliente.post(f"{url}/sin-quorum", headers=admin)
    assert temprano.json()["codigo"] == "ANTES_DE_LA_HORA"
    reloj.avanzar(minutes=35)
    en_tolerancia = await cliente.post(f"{url}/sin-quorum", headers=admin)
    assert en_tolerancia.status_code == 409
    assert en_tolerancia.json()["codigo"] == "TOLERANCIA_SIN_QUORUM"
    assert "faltan 10 minutos" in en_tolerancia.json()["mensaje"]
    reloj.avanzar(minutes=10)
    declarada = await cliente.post(f"{url}/sin-quorum", headers=admin)
    assert declarada.json()["estado"] == "SIN_QUORUM", declarada.text

    # Cambiar el reglamento no cambia la segunda convocatoria: copia la primera.
    _reglamento(escenario, c.id, sistema_votacion="COEFICIENTE", max_poderes=None)
    segunda = await cliente.post(
        BASE,
        headers=admin,
        json=_convocatoria(
            reloj,
            tipo=None,
            ordenDelDia=None,
            asambleaPreviaId=primera["id"],
            sistemaVotacion="COEFICIENTE",
            maxPoderes=9,
        ),
    )
    assert segunda.status_code == 201, segunda.text
    assert (segunda.json()["sistemaVotacion"], segunda.json()["maxPoderes"]) == ("UNIDAD", 2)
    # También copia de la primera la tolerancia y la retención.
    assert (
        segunda.json()["minutosToleranciaQuorum"],
        segunda.json()["aniosRetencionPoderes"],
    ) == (15, 10)


async def _asamblea_con_poder_en_papel(
    cliente: httpx.AsyncClient, c: Copropiedad, reloj: _Reloj, titulo: str
) -> tuple[str, str]:
    """Asamblea cerrada con un poder en papel (la 101, que vota por la mesa) y uno dado
    desde la app (la 104). Devuelve la URL de la asamblea y el id del poder en papel."""
    admin = c.de(c.admin)
    convocada = await cliente.post(BASE, headers=admin, json=_convocatoria(reloj, titulo=titulo))
    url = f"{BASE}/{convocada.json()['id']}"
    papel = await cliente.post(
        f"{url}/poderes-en-papel",
        headers=admin,
        data={
            "unidadId": str(c.unidades["101"]),
            "apoderadoNombre": "Hermana del propietario",
            "apoderadoDocumento": "52.111.222",
        },
        files={"documento": ("poder.pdf", PDF, "application/pdf")},
    )
    assert papel.status_code == 201, papel.text
    assert (papel.json()["enPapel"], papel.json()["estadoEscaneo"]) == (True, "DISPONIBLE")
    app = await cliente.post(
        f"{url}/poderes",
        headers=c.de(c.propietarios["104"]),
        json={
            "unidadId": str(c.unidades["104"]),
            "apoderadoNombre": "Vecino",
            "apoderadoDocumento": "80123456",
        },
    )
    assert (app.json()["enPapel"], app.json()["estadoEscaneo"]) == (False, None)
    assert (await cliente.post(f"{url}/inicio", headers=admin)).status_code == 200
    mesa = await cliente.post(
        f"{url}/asistencias",
        headers=admin,
        json={"unidadId": str(c.unidades["101"]), "representacion": "APODERADO"},
    )
    assert mesa.status_code == 201, mesa.text
    llegada = await cliente.post(
        f"{url}/asistencias",
        headers=admin,
        json={"unidadId": str(c.unidades["102"]), "representacion": "PROPIETARIO"},
    )
    assert llegada.status_code == 201, llegada.text
    reloj.avanzar(minutes=31)
    votacion = await cliente.post(
        f"{url}/votaciones",
        headers=admin,
        json={"enunciado": "¿Aprueba el arreglo?", "opciones": ["Sí", "No"], "mayoria": "SIMPLE"},
    )
    votacion_url = f"{url}/votaciones/{votacion.json()['id']}"
    assert (await cliente.post(f"{votacion_url}/apertura", headers=admin)).status_code == 200
    voto = await cliente.post(
        f"{votacion_url}/votos-mesa",
        headers=admin,
        json={"unidadId": str(c.unidades["101"]), "opcion": 0},
    )
    assert voto.status_code == 201, voto.text
    assert (await cliente.post(f"{votacion_url}/cierre", headers=admin)).status_code == 200
    cerrada = await cliente.post(f"{url}/cierre", headers=admin)
    assert cerrada.json()["estado"] == "CERRADA", cerrada.text
    return url, str(papel.json()["id"])


def _poder(detalle: dict[str, Any], poder_id: str) -> dict[str, Any]:
    return next(p for p in detalle["poderes"] if p["id"] == poder_id)


async def test_escaneo_solo_admin_dos_meses_despues_del_acta(
    cliente: httpx.AsyncClient, escenario: Escenario, reloj: _Reloj
) -> None:
    c = _copropiedad(escenario)
    admin, consejo = c.de(c.admin), c.de(c.consejero)
    url, poder_id = await _asamblea_con_poder_en_papel(cliente, c, reloj, "Asamblea de 2026")
    documento = f"{url}/poderes/{poder_id}/documento"

    # Sin acta el plazo de impugnación no ha empezado, aunque pase más de un año del cierre:
    # rigen las reglas de siempre.
    detalle = (await cliente.get(url, headers=admin)).json()
    assert detalle["escaneosSoloAdminDesde"] is None
    assert detalle["asamblea"]["actaAdjuntadaEn"] is None
    reloj.avanzar(days=400)
    detalle = (await cliente.get(url, headers=admin)).json()
    assert _poder(detalle, poder_id)["estadoEscaneo"] == "DISPONIBLE"
    assert (await cliente.get(documento, headers=consejo)).status_code == 200
    assert (await cliente.get(documento, headers=admin)).status_code == 200
    assert (
        escenario.consultar(
            "SELECT count(*) FROM accesos_datos_sensibles WHERE conjunto_id = %s "
            "AND recurso = 'PODER_ASAMBLEA'",
            (c.id,),
        )
        == 1
    )

    # Con el acta adjunta corren los dos meses, contados desde su carga. (El conjunto se da
    # por creado hoy para que la prueba de tuCasa no lo deje en solo lectura.)
    escenario.consultar(
        "UPDATE conjuntos SET creado_en = %s WHERE id = %s RETURNING 1", (reloj.instante, c.id)
    )
    acta = await cliente.post(
        f"{url}/acta", headers=admin, files={"acta": ("acta.pdf", PDF, "application/pdf")}
    )
    assert acta.status_code == 200, acta.text
    acta_en = datetime.fromisoformat(acta.json()["actaAdjuntadaEn"])
    assert acta_en == reloj.instante
    detalle = (await cliente.get(url, headers=consejo)).json()
    assert datetime.fromisoformat(detalle["escaneosSoloAdminDesde"]) == sumar_meses(acta_en, 2)
    reloj.instante = sumar_meses(acta_en, 2) - timedelta(minutes=1)
    assert (await cliente.get(documento, headers=consejo)).status_code == 200

    # Vencidos los dos meses: solo la administración, y cada descarga queda auditada.
    reloj.instante = sumar_meses(acta_en, 2) + timedelta(minutes=1)
    detalle = (await cliente.get(url, headers=consejo)).json()
    assert _poder(detalle, poder_id)["estadoEscaneo"] == "SOLO_ADMIN"
    negado = await cliente.get(documento, headers=consejo)
    assert (negado.status_code, negado.json()["codigo"]) == (403, "ESCANEO_SOLO_ADMIN")
    for _ in range(2):
        assert (await cliente.get(documento, headers=admin)).status_code == 200
    auditadas = escenario.consultar(
        "SELECT jsonb_agg(datos) FROM audit_log WHERE accion = 'PODER_ESCANEO_DESCARGADO' "
        "AND entidad_id = %s AND usuario_id = %s",
        (poder_id, c.admin.id),
    )
    assert len(auditadas) == 2
    assert auditadas[0]["unidadId"] == str(c.unidades["101"])


async def test_borrado_del_escaneo_al_vencer_la_retencion_de_la_asamblea(
    cliente: httpx.AsyncClient,
    escenario: Escenario,
    dependencias: Dependencias,
    reloj: _Reloj,
    almacen: AlmacenEnMemoria,
) -> None:
    c = _copropiedad(escenario)
    admin = c.de(c.admin)
    # La asamblea se convoca con 3 años de retención en el reglamento.
    _reglamento(escenario, c.id, anios_retencion_poderes=3)
    url, poder_id = await _asamblea_con_poder_en_papel(cliente, c, reloj, "Asamblea de 2026")
    documento = f"{url}/poderes/{poder_id}/documento"
    detalle = (await cliente.get(url, headers=admin)).json()

    # Subir después la retención del reglamento no cambia la que guardó la asamblea (3 años);
    # antes de que se cumplan la tarea no borra nada.
    _reglamento(escenario, c.id, anios_retencion_poderes=20)
    fecha = datetime.fromisoformat(detalle["asamblea"]["fechaHora"])
    llave = escenario.consultar(
        "SELECT a.llave FROM archivos a JOIN poderes_asamblea p ON p.documento_archivo_id = a.id "
        "WHERE p.id = %s",
        (poder_id,),
    )
    assert llave in almacen.objetos
    async with dependencias.transaccion() as uow:
        antes = sumar_meses(fecha, 36) - timedelta(minutes=1)
        assert await depurar_poderes(uow, almacen, antes) == 0

    # Vencida la retención: se borra la copia (almacén y archivo) y el documento del
    # apoderado; queda la constancia de que la unidad votó por poder.
    vencida = sumar_meses(fecha, 36)
    async with dependencias.transaccion() as uow:
        assert await depurar_poderes(uow, almacen, vencida) == 1
    async with dependencias.transaccion() as uow:
        assert await depurar_poderes(uow, almacen, vencida) == 0
    assert llave not in almacen.objetos
    assert escenario.consultar("SELECT count(*) FROM archivos WHERE llave = %s", (llave,)) == 0
    fila = escenario.consultar(
        "SELECT row_to_json(p) FROM poderes_asamblea p WHERE p.id = %s", (poder_id,)
    )
    assert (fila["apoderado_documento"], fila["documento_archivo_id"]) == (None, None)
    assert fila["apoderado_nombre"] == "Hermana del propietario"
    assert fila["depurado_en"] is not None
    # El poder dado desde la app también pierde el documento del apoderado.
    assert (
        escenario.consultar(
            "SELECT count(*) FROM poderes_asamblea WHERE asamblea_id = %s "
            "AND apoderado_documento IS NOT NULL",
            (url.rsplit("/", 1)[-1],),
        )
        == 0
    )
    constancia = escenario.consultar(
        "SELECT row_to_json(x) FROM (SELECT s.representacion, s.poder_id, v.opcion "
        "FROM asistencias_asamblea s JOIN votos_asamblea v ON v.asistencia_id = s.id "
        "WHERE s.unidad_id = %s) x",
        (c.unidades["101"],),
    )
    assert constancia == {"representacion": "APODERADO", "poder_id": poder_id, "opcion": 0}
    assert escenario.consultar(
        "SELECT datos FROM audit_log WHERE accion = 'PODERES_DEPURADOS' AND entidad_id = %s",
        (url.rsplit("/", 1)[-1],),
    ) == {"escaneosBorrados": 1}

    # El detalle dice que la copia ya no está; la descarga responde 404.
    reloj.instante = vencida
    detalle = (await cliente.get(url, headers=admin)).json()
    depurado = _poder(detalle, poder_id)
    assert (depurado["estadoEscaneo"], depurado["apoderadoDocumento"], depurado["enPapel"]) == (
        "ELIMINADO",
        None,
        True,
    )
    assert detalle["asamblea"]["poderesDepuradosEn"] is not None
    # La asistencia por poder sigue contando como apoderado.
    assert sorted(
        (a["unidad"], a["representacion"], a["asistente"]) for a in detalle["asistencias"]
    ) == [
        ("T1 101", "APODERADO", "Hermana del propietario"),
        ("T1 102", "PROPIETARIO", None),
    ]
    eliminado = await cliente.get(documento, headers=admin)
    assert (eliminado.status_code, eliminado.json()["codigo"]) == (404, "ESCANEO_ELIMINADO")


async def test_depuracion_por_asamblea_en_su_propio_punto_de_guardado(
    cliente: httpx.AsyncClient,
    escenario: Escenario,
    dependencias: Dependencias,
    reloj: _Reloj,
    almacen: AlmacenEnMemoria,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    c = _copropiedad(escenario)
    url_a, poder_a = await _asamblea_con_poder_en_papel(cliente, c, reloj, "Primera")
    reloj.avanzar(hours=2)
    url_b, poder_b = await _asamblea_con_poder_en_papel(cliente, c, reloj, "Segunda")
    llave_a = escenario.consultar(
        "SELECT a.llave FROM archivos a JOIN poderes_asamblea p ON p.documento_archivo_id = a.id "
        "WHERE p.id = %s",
        (poder_a,),
    )
    original = almacen.eliminar

    async def eliminar(llave: str) -> None:
        if llave == llave_a:
            raise RuntimeError("S3 no responde")
        await original(llave)

    monkeypatch.setattr(almacen, "eliminar", eliminar)
    despues = reloj.instante + timedelta(days=366 * 11)
    async with dependencias.transaccion() as uow:
        assert await depurar_poderes(uow, almacen, despues) == 1
    # La que falló queda intacta (fila del archivo, copia y documento) y se reintenta.
    assert llave_a in almacen.objetos
    assert (
        escenario.consultar(
            "SELECT apoderado_documento FROM poderes_asamblea WHERE id = %s", (poder_a,)
        )
        == "52111222"
    )
    assert escenario.consultar(
        "SELECT poderes_depurados_en IS NULL FROM asambleas WHERE id = %s",
        (url_a.rsplit("/", 1)[-1],),
    )
    assert escenario.consultar(
        "SELECT depurado_en IS NOT NULL FROM poderes_asamblea WHERE id = %s", (poder_b,)
    )
    monkeypatch.setattr(almacen, "eliminar", original)
    async with dependencias.transaccion() as uow:
        assert await depurar_poderes(uow, almacen, despues) == 1
    assert llave_a not in almacen.objetos
    assert url_b != url_a


async def test_depuracion_con_los_anios_que_guardo_cada_asamblea(
    cliente: httpx.AsyncClient,
    escenario: Escenario,
    dependencias: Dependencias,
    reloj: _Reloj,
    almacen: AlmacenEnMemoria,
) -> None:
    """Cada asamblea se depura con la retención del reglamento vigente cuando se convocó."""
    c = _copropiedad(escenario)
    _reglamento(escenario, c.id, anios_retencion_poderes=2)
    url_corta, poder_corta = await _asamblea_con_poder_en_papel(cliente, c, reloj, "Con 2 años")
    _reglamento(escenario, c.id, anios_retencion_poderes=5)
    reloj.avanzar(hours=2)
    url_larga, poder_larga = await _asamblea_con_poder_en_papel(cliente, c, reloj, "Con 5 años")
    # Bajar el reglamento después no adelanta la depuración de las ya convocadas.
    _reglamento(escenario, c.id, anios_retencion_poderes=1)
    corta = (await cliente.get(url_corta, headers=c.de(c.admin))).json()["asamblea"]
    larga = (await cliente.get(url_larga, headers=c.de(c.admin))).json()["asamblea"]
    assert (corta["aniosRetencionPoderes"], larga["aniosRetencionPoderes"]) == (2, 5)

    def depurado(poder_id: str) -> bool:
        return bool(
            escenario.consultar(
                "SELECT depurado_en IS NOT NULL FROM poderes_asamblea WHERE id = %s", (poder_id,)
            )
        )

    fecha_corta = datetime.fromisoformat(corta["fechaHora"])
    fecha_larga = datetime.fromisoformat(larga["fechaHora"])
    async with dependencias.transaccion() as uow:
        assert await depurar_poderes(uow, almacen, sumar_meses(fecha_larga, 12 * 2)) == 1
    assert (depurado(poder_corta), depurado(poder_larga)) == (True, False)
    async with dependencias.transaccion() as uow:
        antes = sumar_meses(fecha_larga, 12 * 5) - timedelta(minutes=1)
        assert await depurar_poderes(uow, almacen, antes) == 0
    async with dependencias.transaccion() as uow:
        assert await depurar_poderes(uow, almacen, sumar_meses(fecha_larga, 12 * 5)) == 1
    assert depurado(poder_larga)
    assert fecha_corta < fecha_larga
