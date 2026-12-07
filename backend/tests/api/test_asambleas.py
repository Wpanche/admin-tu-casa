"""Fase 15: asambleas de copropietarios con poderes, quórum y votaciones."""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import UUID

import httpx
import psycopg
import pytest

from app.api.deps import Dependencias
from app.domain.enums import Rol, TipoResidente
from app.infrastructure.repositories.postgres import UnidadDeTrabajoPostgres
from app.main import ejecutar_tareas_periodicas
from tests.conftest import Escenario, Persona
from tests.dobles import AlmacenEnMemoria

PDF = b"%PDF-1.4 acta firmada"


class _Reloj:
    """Reloj que avanza solo cuando la prueba lo pide: las reglas de hora no dependen de
    cuánto tarde la prueba ni de la hora del día."""

    def __init__(self) -> None:
        self.instante = datetime.now(UTC).replace(microsecond=0)

    def ahora(self) -> datetime:
        return self.instante

    def avanzar(self, **delta: float) -> None:
        self.instante += timedelta(**delta)

    def en(self, minutos: int) -> str:
        return (self.instante + timedelta(minutes=minutos)).isoformat()


@pytest.fixture
def reloj(dependencias: Dependencias, monkeypatch: pytest.MonkeyPatch) -> _Reloj:
    fijo = _Reloj()
    monkeypatch.setattr(dependencias, "reloj", fijo)
    return fijo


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


def _convocatoria(reloj: _Reloj, **cambios: object) -> dict[str, object]:
    datos: dict[str, object] = {
        "tipo": "EXTRAORDINARIA",
        "modalidad": "MIXTA",
        "titulo": "Asamblea extraordinaria de copropietarios",
        "ordenDelDia": ["Verificación del quórum", "Cuota extraordinaria para la fachada"],
        "fechaHora": reloj.en(30),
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
    cliente: httpx.AsyncClient,
    escenario: Escenario,
    dependencias: Dependencias,
    reloj: _Reloj,
    almacen: AlmacenEnMemoria,
) -> None:
    c = _copropiedad(escenario)
    admin = c.de(c.admin)
    p = {n: c.de(persona) for n, persona in c.propietarios.items()}
    base = "/api/v1/asambleas"

    # La ordinaria exige 15 días calendario de antelación; la virtual, el enlace.
    ordinaria = await cliente.post(base, headers=admin, json=_convocatoria(reloj, tipo="ORDINARIA"))
    assert ordinaria.json()["codigo"] == "ANTELACION_INSUFICIENTE"
    sin_enlace = await cliente.post(
        base, headers=admin, json=_convocatoria(reloj, modalidad="VIRTUAL", enlaceReunion=None)
    )
    assert sin_enlace.json()["codigo"] == "FALTA_ENLACE"
    sin_tipo = await cliente.post(base, headers=admin, json=_convocatoria(reloj, tipo=None))
    assert sin_tipo.json()["codigo"] == "DATO_REQUERIDO"
    consejero = await cliente.post(base, headers=c.de(c.consejero), json=_convocatoria(reloj))
    assert consejero.status_code == 403

    convocada = await cliente.post(base, headers=admin, json=_convocatoria(reloj))
    assert convocada.status_code == 201, convocada.text
    asamblea = convocada.json()
    assert (asamblea["estado"], asamblea["convocatoria"]) == ("CONVOCADA", "PRIMERA")
    url = f"{base}/{asamblea['id']}"
    assert _correos(escenario, c.propietarios["101"].email, "ASAMBLEA_CONVOCADA") == 1
    assert _correos(escenario, c.arrendatario.email, "ASAMBLEA_CONVOCADA") == 0

    # El arrendatario no participa (403, como dice el README); el consejo ve todo.
    assert (await cliente.get(base, headers=c.de(c.arrendatario))).status_code == 403
    assert (await cliente.get(url, headers=c.de(c.arrendatario))).status_code == 403
    assert (await cliente.get(url, headers=c.de(c.consejero))).json()["esControl"] is True

    # Poderes: el de la 104 para el propietario de la 103 (que tiene cuenta). El documento se
    # guarda solo con letras y números; al propietario no se le dice si el correo tiene cuenta.
    poder = await cliente.post(
        f"{url}/poderes",
        headers=p["104"],
        json={
            "unidadId": str(c.unidades["104"]),
            "apoderadoNombre": "Vecino de la 103",
            "apoderadoDocumento": "1.020.304-050",
            "apoderadoCorreo": c.propietarios["103"].email,
        },
    )
    assert poder.status_code == 201, poder.text
    assert poder.json()["apoderadoDocumento"] == "1020304050"
    assert poder.json()["apoderadoTieneCuenta"] is None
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
    # El reglamento (maxPoderes = 1) no deja que la misma persona reciba otro, aunque el
    # documento se escriba distinto.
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
    # Un poder en papel rechazado no deja la copia escaneada en el almacén.
    objetos = len(almacen.objetos)
    papel_rechazado = await cliente.post(
        f"{url}/poderes-en-papel",
        headers=admin,
        data={
            "unidadId": str(c.unidades["102"]),
            "apoderadoNombre": "Vecino de la 103",
            "apoderadoDocumento": "10203-04050",
        },
        files={"documento": ("poder.pdf", PDF, "application/pdf")},
    )
    assert papel_rechazado.json()["codigo"] == "LIMITE_PODERES"
    assert len(almacen.objetos) == objetos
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
    assert (papel.json()["enPapel"], papel.json()["apoderadoTieneCuenta"]) == (True, False)
    # Solo la administración sabe si el apoderado tiene cuenta.
    poderes_admin = (await cliente.get(url, headers=admin)).json()["poderes"]
    assert {x["apoderadoTieneCuenta"] for x in poderes_admin} == {True, False}
    poderes_104 = (await cliente.get(url, headers=p["104"])).json()["poderes"]
    assert [x["apoderadoTieneCuenta"] for x in poderes_104] == [None]
    # La consulta del poder firmado por el consejo queda en el control del control.
    documento = f"{url}/poderes/{papel.json()['id']}/documento"
    assert (await cliente.get(documento, headers=c.de(c.consejero))).status_code == 200
    assert (await cliente.get(documento, headers=admin)).status_code == 200
    accesos = escenario.consultar(
        "SELECT count(*) FROM accesos_datos_sensibles WHERE conjunto_id = %s "
        "AND recurso = 'PODER_ASAMBLEA'",
        (c.id,),
    )
    assert accesos == 1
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

    # Se instala media hora antes para registrar la llegada.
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

    # Llega la 101 (30 %). Antes de la hora convocada solo se registra la llegada.
    llegada = await cliente.post(f"{url}/mi-asistencia", headers=p["101"])
    assert llegada.status_code == 201, llegada.text
    assert llegada.json()[0]["origen"] == "APP"
    temprano = await cliente.post(f"{url}/votaciones/{votacion}/apertura", headers=admin)
    assert temprano.json()["codigo"] == "ANTES_DE_LA_HORA"
    sin_quorum_temprano = await cliente.post(f"{url}/sin-quorum", headers=admin)
    assert sin_quorum_temprano.json()["codigo"] == "ANTES_DE_LA_HORA"
    reloj.avanzar(minutes=31)
    # Sin quórum no se abre la votación.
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
    assert mesa.json()["origen"] == "MESA"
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
    votos_mesa = f"{url}/votaciones/{votacion}/votos-mesa"
    # La mesa no vota por quien asiste desde la app.
    remoto = await cliente.post(
        votos_mesa, headers=admin, json={"unidadId": str(c.unidades["101"]), "opcion": 1}
    )
    assert remoto.json()["codigo"] == "ASISTENCIA_DESDE_LA_APP"
    mano_alzada = await cliente.post(
        votos_mesa, headers=admin, json={"unidadId": str(c.unidades["102"]), "opcion": 1}
    )
    assert mano_alzada.status_code == 201, mano_alzada.text
    # El voto de la mesa no queda a nombre de ningún usuario.
    assert (
        escenario.consultar(
            "SELECT usuario_id IS NULL FROM votos_asamblea WHERE votacion_id = %s "
            "AND unidad_id = %s",
            (votacion, c.unidades["102"]),
        )
        is True
    )
    # Retirar desde la mesa una asistencia hecha desde la app exige motivo.
    sin_motivo = await cliente.post(
        f"{url}/asistencias/{c.unidades['103']}/retiro", headers=admin, json={}
    )
    assert sin_motivo.json()["codigo"] == "MOTIVO_REQUERIDO"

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
    assert (resultado["quorumCierre"], resultado["sinQuorumAlCierre"]) == (100, False)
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
    # El retiro de la 101 fue suyo; el de las demás, por el cierre de la asamblea.
    assert sorted((a["unidad"], a["retiradaPor"]) for a in final["asistencias"]) == [
        ("T1 101", "ASISTENTE"),
        ("T1 102", "CIERRE"),
        ("T1 103", "CIERRE"),
        ("T1 104", "CIERRE"),
    ]
    acta = await cliente.post(
        f"{url}/acta", headers=admin, files={"acta": ("acta.pdf", PDF, "application/pdf")}
    )
    assert acta.json()["tieneActa"] is True
    assert (await cliente.get(f"{url}/acta", headers=p["101"])).status_code == 200
    # El acta no se reemplaza y la auditoría guarda el archivo y su huella.
    otra_acta = await cliente.post(
        f"{url}/acta", headers=admin, files={"acta": ("acta-2.pdf", PDF, "application/pdf")}
    )
    assert otra_acta.json()["codigo"] == "ACTA_YA_ADJUNTA"
    huella = escenario.consultar(
        "SELECT datos ->> 'hashSha256' FROM audit_log WHERE accion = 'ACTA_ASAMBLEA_ADJUNTA' "
        "AND entidad_id = %s AND datos ? 'archivoId'",
        (asamblea["id"],),
    )
    assert len(huella) == 64

    # Los resultados de las votaciones cerradas usan el total guardado al cerrarlas: una
    # unidad nueva no los cambia.
    escenario.unidad(c.id, "105", Decimal("10"))
    tras_cambio = (await cliente.get(url, headers=admin)).json()
    assert tras_cambio["quorum"]["coeficienteTotal"] == 110
    assert [
        (v["quorumApertura"], v["quorumCierre"], v["umbral"]) for v in tras_cambio["votaciones"]
    ] == [(100, 100, 50.0), (70, 70, 70.0)]

    # La base de datos no deja cambiar votos, votaciones cerradas ni asistencias cerradas.
    for sentencia in (
        "UPDATE votos_asamblea SET opcion = 0 WHERE asamblea_id = %s RETURNING 1",
        "DELETE FROM votos_asamblea WHERE asamblea_id = %s RETURNING 1",
        "UPDATE votaciones_asamblea SET enunciado = 'Otra' WHERE asamblea_id = %s RETURNING 1",
        "UPDATE asistencias_asamblea SET retiro_en = now() WHERE asamblea_id = %s RETURNING 1",
        "UPDATE asambleas SET acta_archivo_id = NULL WHERE id = %s RETURNING 1",
        "UPDATE asambleas SET acta_adjuntada_en = now() WHERE id = %s RETURNING 1",
    ):
        with pytest.raises(psycopg.errors.RaiseException):
            escenario.consultar(sentencia, (asamblea["id"],))

    # La vigilancia antifraude lee la asamblea sin datos personales: el apoderado es una clave
    # opaca y los votos de la mesa se cuentan por quien los registró.
    hoy = reloj.ahora().date()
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
    # Los retiros por el cierre no cuentan como «se fue justo después de votar».
    assert sorted(a.por_cierre for a in revisada.asistencias) == [False, True, True, True]
    # La mesa (la administración) registró votos por unidades presentes en el salón.
    con_mesa = [v for v in revisada.votaciones if v.votos_mesa]
    assert con_mesa
    assert all(v.votos_mesa_una_persona == v.votos_mesa <= v.votos for v in con_mesa)
    # Y se sabe quién es esa persona, para no mostrarle una señal que la involucre.
    assert all(v.registrador_principal is not None for v in con_mesa)


async def test_sin_quorum_segunda_convocatoria_y_recordatorio(  # noqa: PLR0915
    cliente: httpx.AsyncClient, escenario: Escenario, dependencias: Dependencias, reloj: _Reloj
) -> None:
    c = _copropiedad(escenario)
    admin = c.de(c.admin)
    p = {n: c.de(persona) for n, persona in c.propietarios.items()}
    base = "/api/v1/asambleas"

    primera = (await cliente.post(base, headers=admin, json=_convocatoria(reloj))).json()
    url = f"{base}/{primera['id']}"
    await cliente.post(f"{url}/inicio", headers=admin)
    await cliente.post(f"{url}/mi-asistencia", headers=p["101"])
    temprano = await cliente.post(f"{url}/sin-quorum", headers=admin)
    assert temprano.json()["codigo"] == "ANTES_DE_LA_HORA"
    reloj.avanzar(minutes=31)
    sin_quorum = await cliente.post(f"{url}/sin-quorum", headers=admin)
    assert sin_quorum.json()["estado"] == "SIN_QUORUM"

    # La segunda convocatoria copia de la primera el tipo, el orden del día, el sistema de
    # votación y el límite de poderes: lo que se envíe distinto se ignora.
    segunda = await cliente.post(
        base,
        headers=admin,
        json=_convocatoria(
            reloj,
            titulo="Segunda convocatoria",
            asambleaPreviaId=primera["id"],
            fechaHora=reloj.en(45),
            tipo="ORDINARIA",
            ordenDelDia=["Otro tema"],
            sistemaVotacion="UNIDAD",
            maxPoderes=5,
        ),
    )
    assert segunda.status_code == 201, segunda.text
    s = segunda.json()
    assert s["convocatoria"] == "SEGUNDA"
    assert (s["tipo"], s["ordenDelDia"], s["sistemaVotacion"], s["maxPoderes"]) == (
        primera["tipo"],
        primera["ordenDelDia"],
        primera["sistemaVotacion"],
        primera["maxPoderes"],
    )
    otra = await cliente.post(
        base, headers=admin, json=_convocatoria(reloj, asambleaPreviaId=primera["id"])
    )
    assert otra.json()["codigo"] == "SEGUNDA_CONVOCATORIA_EXISTE"
    assert (await cliente.get(url, headers=admin)).json()["segundaConvocatoriaId"] == s["id"]

    url2 = f"{base}/{s['id']}"
    # El propietario de la 103 recibe el poder de la 104: una sola persona, dos unidades.
    poder = await cliente.post(
        f"{url2}/poderes",
        headers=p["104"],
        json={
            "unidadId": str(c.unidades["104"]),
            "apoderadoNombre": "Vecino de la 103",
            "apoderadoDocumento": "1020304050",
            "apoderadoCorreo": c.propietarios["103"].email,
        },
    )
    assert poder.status_code == 201, poder.text
    await cliente.post(f"{url2}/inicio", headers=admin)
    votacion = (
        await cliente.post(
            f"{url2}/votaciones",
            headers=admin,
            json={"enunciado": "¿Aprueba la cuota?", "opciones": ["Sí", "No"], "mayoria": "SIMPLE"},
        )
    ).json()["id"]
    reloj.avanzar(minutes=46)
    doble = await cliente.post(f"{url2}/mi-asistencia", headers=p["103"])
    assert len(doble.json()) == 2
    # Dos unidades de una misma persona no son un número plural (art. 41).
    sola = await cliente.post(f"{url2}/votaciones/{votacion}/apertura", headers=admin)
    assert sola.json()["codigo"] == "SIN_QUORUM"
    # En segunda convocatoria la mesa pide el documento de quien llega por su unidad.
    sin_documento = await cliente.post(
        f"{url2}/asistencias",
        headers=admin,
        json={"unidadId": str(c.unidades["101"]), "representacion": "PROPIETARIO"},
    )
    assert sin_documento.json()["codigo"] == "FALTA_DOCUMENTO_ASISTENTE"
    con_documento = await cliente.post(
        f"{url2}/asistencias",
        headers=admin,
        json={
            "unidadId": str(c.unidades["101"]),
            "representacion": "PROPIETARIO",
            "asistenteDocumento": "52.111.222",
        },
    )
    assert con_documento.status_code == 201, con_documento.text
    quorum = (await cliente.get(url2, headers=admin)).json()["quorum"]
    assert (quorum["unidadesPresentes"], quorum["representantes"]) == (3, 2)
    abierta = await cliente.post(f"{url2}/votaciones/{votacion}/apertura", headers=admin)
    assert abierta.status_code == 200, abierta.text
    no_aplica = await cliente.post(f"{url2}/sin-quorum", headers=admin)
    assert no_aplica.json()["codigo"] == "SEGUNDA_SIN_QUORUM_NO_APLICA"

    # Cancelación con motivo.
    lejana = (
        await cliente.post(base, headers=admin, json=_convocatoria(reloj, fechaHora=reloj.en(600)))
    ).json()
    cancelada = await cliente.post(
        f"{base}/{lejana['id']}/cancelacion", headers=admin, json={"motivo": "Cambio de fecha"}
    )
    assert cancelada.json()["estado"] == "CANCELADA"

    # Recordatorio 24 horas antes, una sola vez, y no para la convocada con menos de 24 horas
    # de anticipación (el aviso de la convocatoria es reciente).
    corta = (
        await cliente.post(
            base, headers=admin, json=_convocatoria(reloj, fechaHora=reloj.en(20 * 60))
        )
    ).json()
    proxima = (
        await cliente.post(
            base, headers=admin, json=_convocatoria(reloj, fechaHora=reloj.en(48 * 60))
        )
    ).json()
    resultado = await ejecutar_tareas_periodicas(dependencias)
    assert resultado["asambleasProximas"] == 0
    reloj.avanzar(hours=26)
    resultado = await ejecutar_tareas_periodicas(dependencias)
    assert resultado["asambleasProximas"] == 1
    assert _correos(escenario, c.propietarios["102"].email, "ASAMBLEA_PROXIMA") == 1
    await ejecutar_tareas_periodicas(dependencias)
    assert _correos(escenario, c.propietarios["102"].email, "ASAMBLEA_PROXIMA") == 1
    recordadas = escenario.consultar(
        "SELECT array_agg(id::text) FROM asambleas WHERE recordada_en IS NOT NULL", ()
    )
    assert recordadas == [proxima["id"]]
    assert corta["id"] not in recordadas


async def test_virtual_apoderado_y_sin_quorum_al_cierre(
    cliente: httpx.AsyncClient, escenario: Escenario, reloj: _Reloj
) -> None:
    c = _copropiedad(escenario)
    admin = c.de(c.admin)
    p = {n: c.de(persona) for n, persona in c.propietarios.items()}
    base = "/api/v1/asambleas"

    virtual = (
        await cliente.post(
            base, headers=admin, json=_convocatoria(reloj, modalidad="VIRTUAL", lugar=None)
        )
    ).json()
    url = f"{base}/{virtual['id']}"
    # El propietario de la 104 da poder al arrendatario, que tiene cuenta en el conjunto.
    poder = await cliente.post(
        f"{url}/poderes",
        headers=p["104"],
        json={
            "unidadId": str(c.unidades["104"]),
            "apoderadoNombre": "Arrendatario de la 104",
            "apoderadoDocumento": "77665544",
            "apoderadoCorreo": c.arrendatario.email,
        },
    )
    assert poder.status_code == 201, poder.text
    # Como apoderado ve la asamblea en la lista y recibe el aviso de que empezó.
    lista = await cliente.get(base, headers=c.de(c.arrendatario))
    assert [a["id"] for a in lista.json()] == [virtual["id"]]
    assert (await cliente.post(f"{url}/inicio", headers=admin)).status_code == 200
    assert _correos(escenario, c.arrendatario.email, "ASAMBLEA_INICIADA") == 1

    # En una asamblea virtual la mesa no registra asistencias.
    mesa = await cliente.post(
        f"{url}/asistencias",
        headers=admin,
        json={"unidadId": str(c.unidades["101"]), "representacion": "PROPIETARIO"},
    )
    assert mesa.json()["codigo"] == "ASAMBLEA_VIRTUAL"

    reloj.avanzar(minutes=30)
    for numero in ("101", "102"):
        assert (await cliente.post(f"{url}/mi-asistencia", headers=p[numero])).status_code == 201
    votacion = (
        await cliente.post(
            f"{url}/votaciones",
            headers=admin,
            json={
                "enunciado": "¿Aprueba el informe?",
                "opciones": ["Sí", "No"],
                "mayoria": "SIMPLE",
            },
        )
    ).json()["id"]
    assert (
        await cliente.post(f"{url}/votaciones/{votacion}/apertura", headers=admin)
    ).status_code == 200
    votos = f"{url}/votaciones/{votacion}/votos"
    for numero in ("101", "102"):
        assert (await cliente.post(votos, headers=p[numero], json={"opcion": 0})).status_code == 201
    # Se retira la 102: queda el 30 %, sin quórum para decidir.
    assert (await cliente.delete(f"{url}/mi-asistencia", headers=p["102"])).status_code == 204
    cierre = await cliente.post(f"{url}/votaciones/{votacion}/cierre", headers=admin)
    assert cierre.status_code == 200, cierre.text
    final = cierre.json()
    assert (final["sinQuorumAlCierre"], final["decisionAdoptada"]) == (True, False)
    # La base no es menor que el peso de los votos emitidos (60 %), aunque al cerrar solo
    # quedara el 30 % representado.
    assert (final["opcionGanadora"], final["base"], final["quorumCierre"]) == (0, 60.0, 30.0)

    # La mesa retira con motivo una asistencia hecha desde la app; queda en la historia.
    retiro = await cliente.post(
        f"{url}/asistencias/{c.unidades['101']}/retiro",
        headers=admin,
        json={"motivo": "Se desconectó y avisó por teléfono que no volvía"},
    )
    assert retiro.status_code == 204, retiro.text
    asistencias = (await cliente.get(url, headers=admin)).json()["asistencias"]
    [de_101] = [a for a in asistencias if a["unidad"] == "T1 101"]
    assert (de_101["retiradaPor"], de_101["motivoRetiro"]) == (
        "MESA",
        "Se desconectó y avisó por teléfono que no volvía",
    )
    auditoria = escenario.consultar(
        "SELECT datos ->> 'motivo' FROM audit_log WHERE accion = 'ASISTENCIA_RETIRADA' "
        "AND datos ->> 'origen' = 'APP' AND datos ? 'motivo' AND datos ->> 'motivo' IS NOT NULL",
        (),
    )
    assert auditoria == "Se desconectó y avisó por teléfono que no volvía"
