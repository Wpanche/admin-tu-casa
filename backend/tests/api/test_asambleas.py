"""Fase 15: asambleas de copropietarios con poderes, quórum y votaciones."""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import UUID

import httpx

from app.api.deps import Dependencias
from app.domain.enums import Rol, TipoResidente
from app.infrastructure.repositories.postgres import UnidadDeTrabajoPostgres
from app.main import ejecutar_tareas_periodicas
from tests.conftest import Escenario, Persona

PDF = b"%PDF-1.4 acta firmada"


@dataclass
class Copropiedad:
    id: UUID
    admin: Persona
    consejero: Persona
    arrendatario: Persona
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
    arrendatario = persona()
    escenario.consultar(
        "INSERT INTO membresias (usuario_id, conjunto_id, unidad_id, rol, tipo_residente, "
        "reside_en_unidad, fecha_fin) VALUES (%s, %s, %s, 'RESIDENT', 'ARRENDATARIO', true, "
        "current_date + 365) RETURNING id",
        (arrendatario.id, conjunto, unidades["104"]),
    )
    admin, consejero = persona(mfa=True), persona()
    escenario.membresia(admin, conjunto, Rol.ADMIN)
    escenario.consejero(consejero, conjunto, super_admin)
    escenario.en_operacion(conjunto)
    return Copropiedad(conjunto, admin, consejero, arrendatario, propietarios, unidades)


def _en(minutos: int) -> str:
    return (datetime.now(UTC) + timedelta(minutes=minutos)).isoformat()


def _convocatoria(**cambios: object) -> dict[str, object]:
    datos: dict[str, object] = {
        "tipo": "EXTRAORDINARIA",
        "modalidad": "MIXTA",
        "titulo": "Asamblea extraordinaria de copropietarios",
        "ordenDelDia": ["Verificación del quórum", "Cuota extraordinaria para la fachada"],
        "fechaHora": _en(30),
        "lugar": "Salón social",
        "enlaceReunion": "https://reunion.example.com/sala-1",
        "sistemaVotacion": "COEFICIENTE",
        "maxPoderes": 1,
    }
    datos.update(cambios)
    return datos


def _correos(escenario: Escenario, destinatario: str, tipo: str) -> int:
    return int(
        escenario.consultar(
            "SELECT count(*) FROM envios_correo WHERE destinatario = %s AND tipo = %s",
            (destinatario, tipo),
        )
    )


async def test_asamblea_con_poderes_quorum_y_votaciones(  # noqa: PLR0915
    cliente: httpx.AsyncClient, escenario: Escenario, dependencias: Dependencias
) -> None:
    c = _copropiedad(escenario)
    admin = c.de(c.admin)
    p = {n: c.de(persona) for n, persona in c.propietarios.items()}
    base = "/api/v1/asambleas"

    # La ordinaria exige 15 días calendario de antelación; la virtual, el enlace.
    ordinaria = await cliente.post(base, headers=admin, json=_convocatoria(tipo="ORDINARIA"))
    assert ordinaria.json()["codigo"] == "ANTELACION_INSUFICIENTE"
    sin_enlace = await cliente.post(
        base, headers=admin, json=_convocatoria(modalidad="VIRTUAL", enlaceReunion=None)
    )
    assert sin_enlace.json()["codigo"] == "FALTA_ENLACE"
    consejero = await cliente.post(base, headers=c.de(c.consejero), json=_convocatoria())
    assert consejero.status_code == 403

    convocada = await cliente.post(base, headers=admin, json=_convocatoria())
    assert convocada.status_code == 201, convocada.text
    asamblea = convocada.json()
    assert (asamblea["estado"], asamblea["convocatoria"]) == ("CONVOCADA", "PRIMERA")
    url = f"{base}/{asamblea['id']}"
    assert _correos(escenario, c.propietarios["101"].email, "ASAMBLEA_CONVOCADA") == 1
    assert _correos(escenario, c.arrendatario.email, "ASAMBLEA_CONVOCADA") == 0

    # El arrendatario no participa; el consejo ve todo.
    assert (await cliente.get(base, headers=c.de(c.arrendatario))).json() == []
    assert (await cliente.get(url, headers=c.de(c.arrendatario))).status_code == 403
    assert (await cliente.get(url, headers=c.de(c.consejero))).json()["esControl"] is True

    # Poderes: el de la 104 para el propietario de la 103 (que tiene cuenta).
    poder = await cliente.post(
        f"{url}/poderes",
        headers=p["104"],
        json={
            "unidadId": str(c.unidades["104"]),
            "apoderadoNombre": "Vecino de la 103",
            "apoderadoDocumento": "1020304050",
            "apoderadoCorreo": c.propietarios["103"].email,
        },
    )
    assert poder.status_code == 201, poder.text
    assert poder.json()["apoderadoTieneCuenta"] is True
    ajeno = await cliente.post(
        f"{url}/poderes",
        headers=p["101"],
        json={
            "unidadId": str(c.unidades["102"]),
            "apoderadoNombre": "Otra persona",
            "apoderadoDocumento": "99887766",
        },
    )
    assert ajeno.json()["codigo"] == "NO_ES_PROPIETARIO"
    # El reglamento (maxPoderes = 1) no deja que la misma persona reciba otro.
    limite = await cliente.post(
        f"{url}/poderes",
        headers=p["102"],
        json={
            "unidadId": str(c.unidades["102"]),
            "apoderadoNombre": "Vecino de la 103",
            "apoderadoDocumento": "1020304050",
        },
    )
    assert limite.json()["codigo"] == "LIMITE_PODERES"
    papel = await cliente.post(
        f"{url}/poderes-en-papel",
        headers=admin,
        data={
            "unidadId": str(c.unidades["102"]),
            "apoderadoNombre": "Hermana del propietario",
            "apoderadoDocumento": "52111222",
        },
        files={"documento": ("poder.pdf", PDF, "application/pdf")},
    )
    assert papel.status_code == 201, papel.text
    assert papel.json()["enPapel"] is True
    # El propietario revoca el poder de papel: asistirá él mismo.
    revocado = await cliente.delete(f"{url}/poderes/{papel.json()['id']}", headers=p["102"])
    assert revocado.status_code == 204

    estados = await cliente.post(
        f"{url}/votaciones",
        headers=admin,
        json={
            "enunciado": "¿Aprueba la cuota extraordinaria para la fachada?",
            "opciones": ["Sí", "No"],
            "mayoria": "SIMPLE",
        },
    )
    assert estados.status_code == 201, estados.text
    votacion = estados.json()["id"]

    inicio = await cliente.post(f"{url}/inicio", headers=admin)
    assert inicio.status_code == 200, inicio.text
    assert inicio.json()["estado"] == "EN_CURSO"
    assert _correos(escenario, c.propietarios["101"].email, "ASAMBLEA_INICIADA") == 1
    tarde = await cliente.post(
        f"{url}/poderes",
        headers=p["101"],
        json={
            "unidadId": str(c.unidades["101"]),
            "apoderadoNombre": "Alguien",
            "apoderadoDocumento": "11223344",
        },
    )
    assert tarde.json()["codigo"] == "PODERES_CERRADOS"

    # Llega la 101 (30 %): sin quórum no se abre la votación.
    llegada = await cliente.post(f"{url}/mi-asistencia", headers=p["101"])
    assert llegada.status_code == 201, llegada.text
    sin_quorum = await cliente.post(f"{url}/votaciones/{votacion}/apertura", headers=admin)
    assert sin_quorum.json()["codigo"] == "SIN_QUORUM"
    # El propietario de la 103 entra por su unidad y por la 104 (poder): 70 %.
    doble = await cliente.post(f"{url}/mi-asistencia", headers=p["103"])
    assert sorted(a["unidad"] for a in doble.json()) == ["T1 103", "T1 104"]
    # La 104 la representa el apoderado: su propietario ya no la registra.
    duenio = await cliente.post(f"{url}/mi-asistencia", headers=p["104"])
    assert duenio.json()["codigo"] == "SIN_UNIDADES_POR_REGISTRAR"
    # La mesa registra a la 102, que llegó al salón: 100 %.
    mesa = await cliente.post(
        f"{url}/asistencias",
        headers=admin,
        json={"unidadId": str(c.unidades["102"]), "representacion": "PROPIETARIO"},
    )
    assert mesa.status_code == 201, mesa.text
    detalle = (await cliente.get(url, headers=admin)).json()
    assert detalle["quorum"]["porcentaje"] == 100
    assert detalle["quorum"]["deliberatorio"] is True

    abierta = await cliente.post(f"{url}/votaciones/{votacion}/apertura", headers=admin)
    assert abierta.status_code == 200, abierta.text
    assert abierta.json()["quorumApertura"] == 100
    votos = f"{url}/votaciones/{votacion}/votos"
    assert (await cliente.post(votos, headers=p["101"], json={"opcion": 0})).json() == {"votos": 1}
    repetido = await cliente.post(votos, headers=p["101"], json={"opcion": 1})
    assert repetido.json()["codigo"] == "YA_VOTASTE"
    # El apoderado vota distinto por cada unidad que representa.
    solo_104 = await cliente.post(
        votos, headers=p["103"], json={"opcion": 1, "unidadIds": [str(c.unidades["104"])]}
    )
    assert solo_104.json() == {"votos": 1}
    assert (await cliente.post(votos, headers=p["103"], json={"opcion": 0})).json() == {"votos": 1}
    sin_asistir = await cliente.post(votos, headers=p["104"], json={"opcion": 0})
    assert sin_asistir.json()["codigo"] == "NO_ESTAS_PRESENTE"
    mano_alzada = await cliente.post(
        f"{url}/votaciones/{votacion}/votos-mesa",
        headers=admin,
        json={"unidadId": str(c.unidades["102"]), "opcion": 1},
    )
    assert mano_alzada.status_code == 201, mano_alzada.text

    cierre = await cliente.post(f"{url}/votaciones/{votacion}/cierre", headers=admin)
    assert cierre.status_code == 200, cierre.text
    del_103 = (await cliente.get(url, headers=p["103"])).json()
    resultado = del_103["votaciones"][0]
    # Sí: 101 + 103 = 55 %; No: 102 + 104 = 45 %. Supera la mitad de lo representado.
    assert [(x["opcion"], x["unidades"], x["peso"]) for x in resultado["conteo"]] == [
        ("Sí", 2, 55.0),
        ("No", 2, 45.0),
    ]
    assert (resultado["opcionGanadora"], resultado["decisionAdoptada"]) == (0, True)
    assert resultado["quorumCierre"] == 100
    assert resultado["misVotos"] == {str(c.unidades["103"]): 0, str(c.unidades["104"]): 1}
    # El propietario no ve los votos nominales ni la historia de asistencia.
    assert (del_103["votos"], del_103["asistencias"], del_103["esControl"]) == ([], [], False)
    assert len((await cliente.get(url, headers=c.de(c.consejero))).json()["votos"]) == 4

    # Se retira la 101: queda el 70 %. La reforma exige el 70 % del total (art. 46).
    assert (await cliente.delete(f"{url}/mi-asistencia", headers=p["101"])).status_code == 204
    reforma = await cliente.post(
        f"{url}/votaciones",
        headers=admin,
        json={
            "enunciado": "¿Aprueba la reforma del reglamento?",
            "opciones": ["Sí", "No"],
            "mayoria": "CALIFICADA_70",
        },
    )
    reforma_id = reforma.json()["id"]
    assert (
        await cliente.post(f"{url}/votaciones/{reforma_id}/apertura", headers=admin)
    ).status_code == 200
    en_curso = await cliente.post(f"{url}/cierre", headers=admin)
    assert en_curso.json()["codigo"] == "VOTACION_ABIERTA"
    votos = f"{url}/votaciones/{reforma_id}/votos"
    assert (await cliente.post(votos, headers=p["103"], json={"opcion": 0})).json() == {"votos": 2}
    await cliente.post(
        f"{url}/votaciones/{reforma_id}/votos-mesa",
        headers=admin,
        json={"unidadId": str(c.unidades["102"]), "opcion": 0},
    )
    await cliente.post(f"{url}/votaciones/{reforma_id}/cierre", headers=admin)
    reforma_final = (await cliente.get(url, headers=admin)).json()["votaciones"][1]
    assert (reforma_final["umbral"], reforma_final["decisionAdoptada"]) == (70.0, True)
    assert reforma_final["quorumApertura"] == 70

    cerrada = await cliente.post(f"{url}/cierre", headers=admin)
    assert cerrada.json()["estado"] == "CERRADA"
    final = (await cliente.get(url, headers=admin)).json()
    assert final["quorum"]["unidadesPresentes"] == 0
    assert [a["retiroEn"] is not None for a in final["asistencias"]] == [True] * 4
    acta = await cliente.post(
        f"{url}/acta", headers=admin, files={"acta": ("acta.pdf", PDF, "application/pdf")}
    )
    assert acta.json()["tieneActa"] is True
    assert (await cliente.get(f"{url}/acta", headers=p["101"])).status_code == 200

    # La vigilancia antifraude lee la asamblea sin datos personales: el apoderado es una clave
    # opaca y los votos de la mesa se cuentan por quien los registró.
    hoy = datetime.now(UTC).date()
    async with dependencias.pool.connection() as conexion:
        datos = await UnidadDeTrabajoPostgres(conexion).fraude.datos(
            c.id,
            hoy - timedelta(days=1),
            hoy + timedelta(days=1),
            hoy - timedelta(days=90),
            hoy,
            hoy - timedelta(days=90),
        )
    [revisada] = [a for a in datos.asambleas if str(a.id) == url.rsplit("/", 1)[1]]
    assert revisada.poderes
    assert all(len(poder.apoderado) == 32 and not poder.allegado for poder in revisada.poderes)
    assert len(revisada.asistencias) == 4
    # La mesa (la administración) registró votos por unidades presentes en el salón.
    con_mesa = [v for v in revisada.votaciones if v.votos_mesa]
    assert con_mesa
    assert all(v.votos_mesa_una_persona == v.votos_mesa <= v.votos for v in con_mesa)
    # Y se sabe quién es esa persona, para no mostrarle una señal que la involucre.
    assert all(v.registrador_principal is not None for v in con_mesa)


async def test_sin_quorum_segunda_convocatoria_y_recordatorio(
    cliente: httpx.AsyncClient, escenario: Escenario, dependencias: Dependencias
) -> None:
    c = _copropiedad(escenario)
    admin = c.de(c.admin)
    p = {n: c.de(persona) for n, persona in c.propietarios.items()}
    base = "/api/v1/asambleas"

    primera = (await cliente.post(base, headers=admin, json=_convocatoria())).json()
    url = f"{base}/{primera['id']}"
    await cliente.post(f"{url}/inicio", headers=admin)
    await cliente.post(f"{url}/mi-asistencia", headers=p["101"])
    sin_quorum = await cliente.post(f"{url}/sin-quorum", headers=admin)
    assert sin_quorum.json()["estado"] == "SIN_QUORUM"

    segunda = await cliente.post(
        base,
        headers=admin,
        json=_convocatoria(titulo="Segunda convocatoria", asambleaPreviaId=primera["id"]),
    )
    assert segunda.status_code == 201, segunda.text
    assert segunda.json()["convocatoria"] == "SEGUNDA"
    otra = await cliente.post(
        base, headers=admin, json=_convocatoria(asambleaPreviaId=primera["id"])
    )
    assert otra.json()["codigo"] == "SEGUNDA_CONVOCATORIA_EXISTE"
    assert (await cliente.get(url, headers=admin)).json()[
        "segundaConvocatoriaId"
    ] == segunda.json()["id"]

    url2 = f"{base}/{segunda.json()['id']}"
    await cliente.post(f"{url2}/inicio", headers=admin)
    votacion = (
        await cliente.post(
            f"{url2}/votaciones",
            headers=admin,
            json={"enunciado": "¿Aprueba la cuota?", "opciones": ["Sí", "No"], "mayoria": "SIMPLE"},
        )
    ).json()["id"]
    await cliente.post(f"{url2}/mi-asistencia", headers=p["104"])
    # Una sola unidad no es un número plural.
    sola = await cliente.post(f"{url2}/votaciones/{votacion}/apertura", headers=admin)
    assert sola.json()["codigo"] == "SIN_QUORUM"
    await cliente.post(f"{url2}/mi-asistencia", headers=p["103"])
    # Con 40 % del coeficiente la segunda convocatoria sí decide.
    abierta = await cliente.post(f"{url2}/votaciones/{votacion}/apertura", headers=admin)
    assert abierta.status_code == 200, abierta.text
    no_aplica = await cliente.post(f"{url2}/sin-quorum", headers=admin)
    assert no_aplica.json()["codigo"] == "SEGUNDA_SIN_QUORUM_NO_APLICA"

    # Cancelación con motivo y recordatorio de la que empieza en menos de 24 horas.
    lejana = (
        await cliente.post(base, headers=admin, json=_convocatoria(fechaHora=_en(20 * 60)))
    ).json()
    cancelada = await cliente.post(
        f"{base}/{lejana['id']}/cancelacion", headers=admin, json={"motivo": "Cambio de fecha"}
    )
    assert cancelada.json()["estado"] == "CANCELADA"
    proxima = (
        await cliente.post(base, headers=admin, json=_convocatoria(fechaHora=_en(20 * 60)))
    ).json()
    resultado = await ejecutar_tareas_periodicas(dependencias)
    assert resultado["asambleasProximas"] == 1
    assert _correos(escenario, c.propietarios["102"].email, "ASAMBLEA_PROXIMA") == 1
    await ejecutar_tareas_periodicas(dependencias)
    assert _correos(escenario, c.propietarios["102"].email, "ASAMBLEA_PROXIMA") == 1
    assert proxima["estado"] == "CONVOCADA"
