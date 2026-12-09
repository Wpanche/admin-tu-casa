"""Registro de proveedores y licitaciones (README, 6.29): propuestas selladas hasta el cierre,
motivo al no elegir la de menor valor, justificación votada por el consejo con menos
propuestas que el mínimo y resultado público."""

import re
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID

import httpx
import pytest

from app.api.deps import Dependencias
from app.domain.enums import Rol, TipoResidente
from app.domain.licitaciones import MAX_REGISTROS_PENDIENTES
from tests.api.test_vitrina import _ficha
from tests.conftest import Escenario, Persona

_PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF"
_DIRECCION = "los-pinos"


class _Reloj:
    def __init__(self) -> None:
        self.instante = datetime.now(UTC).replace(microsecond=0)

    def ahora(self) -> datetime:
        return self.instante

    def avanzar(self, **delta: float) -> None:
        self.instante += timedelta(**delta)


@pytest.fixture
def reloj(dependencias: Dependencias, monkeypatch: pytest.MonkeyPatch) -> _Reloj:
    fijo = _Reloj()
    monkeypatch.setattr(dependencias, "reloj", fijo)
    return fijo


@dataclass
class Conjunto:
    id: UUID
    admin: Persona
    consejeros: list[Persona]
    residente: Persona
    categoria: str

    def de(self, persona: Persona) -> dict[str, str]:
        return persona.encabezados(self.id)


async def _conjunto(cliente: httpx.AsyncClient, escenario: Escenario) -> Conjunto:
    sa = escenario.persona(super_admin=True, mfa=True)
    politica = escenario.politica(sa)
    escenario.acepta(sa, politica)
    conjunto = escenario.conjunto(sa)

    def persona(mfa: bool = False) -> Persona:
        return escenario.con_consentimiento(escenario.persona(mfa=mfa), politica)

    admin = persona(True)
    consejeros = [persona(True), persona(True), persona(True)]
    residente = persona()
    escenario.membresia(admin, conjunto, Rol.ADMIN)
    for consejero in consejeros:
        escenario.consejero(consejero, conjunto, sa)
    escenario.membresia(
        residente,
        conjunto,
        Rol.RESIDENT,
        escenario.unidad(conjunto, "101"),
        TipoResidente.PROPIETARIO,
    )
    escenario.en_operacion(conjunto)
    categoria = escenario.consultar(
        "INSERT INTO categorias_egreso (conjunto_id, nombre) VALUES (%s, 'Mantenimiento') "
        "RETURNING id",
        (conjunto,),
    )
    c = Conjunto(conjunto, admin, consejeros, residente, str(categoria))
    r = await cliente.put("/api/v1/vitrina", headers=c.de(admin), json=_ficha())
    assert r.status_code == 200, r.text
    return c


def _registro(nit: str = "900123456-8", **cambios: str) -> dict[str, str]:
    return {
        "nombre": "Ascensores Andinos SAS",
        "nit": nit,
        "contactoNombre": "Laura Gómez",
        "correo": "ventas@ascensores.example.com",
        "telefono": "601 555 0101",
        "servicios": "Mantenimiento preventivo y correctivo de ascensores.",
        "autoriza": "true",
        **cambios,
    }


async def _registrar(
    cliente: httpx.AsyncClient, nit: str = "900123456-8", **cambios: str
) -> httpx.Response:
    return await cliente.post(
        f"/api/v1/publico/conjuntos/{_DIRECCION}/proveedores",
        data=_registro(nit, **cambios),
        files={"rut": ("rut.pdf", _PDF, "application/pdf")},
    )


async def _proveedor(cliente: httpx.AsyncClient, c: Conjunto, nombre: str, nit: str) -> str:
    r = await cliente.post(
        "/api/v1/proveedores",
        headers=c.de(c.admin),
        json={"nombre": nombre, "nit": nit, "contacto": None},
    )
    assert r.status_code == 201, r.text
    return str(r.json()["id"])


def _token(escenario: Escenario, correo: str) -> str:
    cuerpo = escenario.consultar(
        "SELECT cuerpo FROM envios_correo WHERE destinatario = %s "
        "AND tipo = 'INVITACION_LICITACION' ORDER BY creado_en DESC LIMIT 1",
        (correo,),
    )
    encontrado = re.search(r"/licitacion/([A-Za-z0-9_-]+)", cuerpo)
    assert encontrado is not None
    return encontrado.group(1)


async def _licitacion(
    cliente: httpx.AsyncClient, c: Conjunto, reloj: _Reloj, **cambios: object
) -> str:
    r = await cliente.post(
        "/api/v1/licitaciones",
        headers=c.de(c.admin),
        json={
            "titulo": "Mantenimiento de ascensores 2027",
            "descripcion": "Mantenimiento preventivo mensual de los 4 ascensores de las torres.",
            "categoriaId": c.categoria,
            "publica": True,
            "cierraEn": (reloj.ahora() + timedelta(days=5)).isoformat(),
            **cambios,
        },
    )
    assert r.status_code == 201, r.text
    return str(r.json()["id"])


async def _proponer(
    cliente: httpx.AsyncClient, token: str, valor: int, plazo: int = 30
) -> httpx.Response:
    return await cliente.post(
        f"/api/v1/publico/licitaciones/{token}",
        data={"valor": str(valor), "plazoDias": str(plazo), "descripcion": "Incluye repuestos."},
        files={"documento": ("propuesta.pdf", _PDF, "application/pdf")},
    )


async def test_registro_publico_y_revision(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    c = await _conjunto(cliente, escenario)
    sin_autorizar = await _registrar(cliente, autoriza="false")
    assert sin_autorizar.json()["codigo"] == "AUTORIZACION_REQUERIDA"
    mal_dv = await _registrar(cliente, nit="900123456-1")
    assert mal_dv.json()["codigo"] == "NIT_INVALIDO"
    sin_pdf = await cliente.post(
        f"/api/v1/publico/conjuntos/{_DIRECCION}/proveedores",
        data=_registro(),
        files={"rut": ("rut.png", b"\x89PNG\r\n\x1a\n", "image/png")},
    )
    assert sin_pdf.status_code == 422
    no_publicada = await cliente.post(
        "/api/v1/publico/conjuntos/no-existe/proveedores",
        data=_registro(),
        files={"rut": ("rut.pdf", _PDF, "application/pdf")},
    )
    assert no_publicada.status_code == 404

    r = await _registrar(cliente)
    assert r.status_code == 201, r.text
    assert set(r.json()) == {"recibidoEn"}
    # El mismo NIT (con o sin dígito) no se registra dos veces mientras está pendiente.
    repetido = await _registrar(cliente, nit="900123456")
    assert repetido.json()["codigo"] == "REGISTRO_PENDIENTE"

    # El residente no ve la bandeja; el consejo sí la consulta pero no decide.
    assert (
        await cliente.get("/api/v1/proveedores/registros", headers=c.de(c.residente))
    ).status_code == 403
    bandeja = await cliente.get("/api/v1/proveedores/registros", headers=c.de(c.consejeros[0]))
    assert bandeja.status_code == 200
    registro = bandeja.json()[0]
    assert registro["estado"] == "PENDIENTE" and registro["telefono"] == "6015550101"
    assert (
        await cliente.post(
            f"/api/v1/proveedores/registros/{registro['id']}/aprobacion",
            headers=c.de(c.consejeros[0]),
        )
    ).status_code == 403
    rut = await cliente.get(
        f"/api/v1/proveedores/registros/{registro['id']}/rut", headers=c.de(c.admin)
    )
    assert rut.status_code == 200, rut.text

    # Un proveedor con el mismo NIT ya existía inactivo: la aprobación lo reactiva.
    existente = await _proveedor(cliente, c, "Ascensores Andinos", "900123456")
    await cliente.put(
        f"/api/v1/proveedores/{existente}",
        headers=c.de(c.admin),
        json={
            "nombre": "Ascensores Andinos",
            "nit": "900123456",
            "contacto": None,
            "activo": False,
        },
    )
    aprobado = await cliente.post(
        f"/api/v1/proveedores/registros/{registro['id']}/aprobacion", headers=c.de(c.admin)
    )
    assert aprobado.status_code == 200, aprobado.text
    assert aprobado.json()["proveedorId"] == existente
    proveedores = (await cliente.get("/api/v1/proveedores", headers=c.de(c.admin))).json()
    reactivado = next(p for p in proveedores if p["id"] == existente)
    assert reactivado["activo"] is True
    assert "ventas@ascensores.example.com" in reactivado["contacto"]
    otra_vez = await cliente.post(
        f"/api/v1/proveedores/registros/{registro['id']}/aprobacion", headers=c.de(c.admin)
    )
    assert otra_vez.json()["codigo"] == "REGISTRO_RESUELTO"

    # Un rechazo exige motivo y se avisa por correo.
    await _registrar(cliente, nit="800765432")
    pendiente = next(
        r
        for r in (await cliente.get("/api/v1/proveedores/registros", headers=c.de(c.admin))).json()
        if r["estado"] == "PENDIENTE"
    )
    sin_motivo = await cliente.post(
        f"/api/v1/proveedores/registros/{pendiente['id']}/rechazo",
        headers=c.de(c.admin),
        json={"motivo": ""},
    )
    assert sin_motivo.json()["codigo"] == "MOTIVO_REQUERIDO"
    rechazado = await cliente.post(
        f"/api/v1/proveedores/registros/{pendiente['id']}/rechazo",
        headers=c.de(c.admin),
        json={"motivo": "El RUT no corresponde a la razón social"},
    )
    assert rechazado.json()["estado"] == "RECHAZADO"
    correos = escenario.consultar(
        "SELECT count(*) FROM envios_correo WHERE tipo = 'REGISTRO_PROVEEDOR'", ()
    )
    assert correos == 2


async def test_cupo_de_registros_pendientes(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    c = await _conjunto(cliente, escenario)
    assert (await _registrar(cliente, nit="100000")).status_code == 201
    # Los demás pendientes se cargan directo en la base, con el mismo RUT.
    escenario.consultar(
        """
        INSERT INTO registros_proveedor (conjunto_id, nombre, nit, contacto_nombre, correo,
            telefono, servicios, rut_archivo_id, autorizado_en, recibido_en)
        SELECT r.conjunto_id, 'Proveedor', (100000 + n)::text, 'Contacto', 'a@b.co',
               '6015550000', 'Servicios de prueba', r.rut_archivo_id, now(), now()
          FROM registros_proveedor r, generate_series(1, %s) n
         WHERE r.conjunto_id = %s
        RETURNING 1
        """,
        (MAX_REGISTROS_PENDIENTES - 1, c.id),
    )
    lleno = await _registrar(cliente, nit="700111222")
    assert lleno.status_code == 429
    assert lleno.json()["codigo"] == "REGISTROS_SATURADOS"


async def _abrir_e_invitar(
    cliente: httpx.AsyncClient, escenario: Escenario, c: Conjunto, url: str, proveedores: list[str]
) -> list[str]:
    """Abre la licitación, invita a cada proveedor y devuelve sus tokens (del correo)."""
    assert (await cliente.post(f"{url}/apertura", headers=c.de(c.admin))).status_code == 200
    tokens = []
    for i, proveedor in enumerate(proveedores, start=1):
        r = await cliente.post(
            f"{url}/invitaciones",
            headers=c.de(c.admin),
            json={"proveedorId": proveedor, "correo": f"p{i}@example.com"},
        )
        assert r.status_code == 201, r.text
        tokens.append(_token(escenario, f"p{i}@example.com"))
    repetida = await cliente.post(
        f"{url}/invitaciones",
        headers=c.de(c.admin),
        json={"proveedorId": proveedores[0], "correo": "p1@example.com"},
    )
    assert repetida.json()["codigo"] == "YA_INVITADO"
    return tokens


async def test_licitacion_sellada_adjudicada_y_publicada(
    cliente: httpx.AsyncClient, escenario: Escenario, reloj: _Reloj
) -> None:
    c = await _conjunto(cliente, escenario)
    proveedores = [
        await _proveedor(cliente, c, f"Proveedor {i}", f"90000000{i}") for i in range(1, 4)
    ]
    licitacion = await _licitacion(cliente, c, reloj)
    url = f"/api/v1/licitaciones/{licitacion}"
    # En borrador no se invita ni aparece en la página pública.
    temprano = await cliente.post(
        f"{url}/invitaciones",
        headers=c.de(c.admin),
        json={"proveedorId": proveedores[0], "correo": "p1@example.com"},
    )
    assert temprano.json()["codigo"] == "LICITACION_NO_ABIERTA"
    publica = await cliente.get(f"/api/v1/publico/conjuntos/{_DIRECCION}")
    assert publica.json()["licitaciones"] == []

    tokens = await _abrir_e_invitar(cliente, escenario, c, url, proveedores)

    portal = await cliente.get(f"/api/v1/publico/licitaciones/{tokens[0]}")
    assert portal.status_code == 200
    assert portal.json()["abierta"] is True and portal.json()["propuesta"] is None
    assert (await _proponer(cliente, tokens[0], 9_000_000)).status_code == 200
    # El proveedor reemplaza su propuesta mientras está abierta.
    reemplazo = await _proponer(cliente, tokens[0], 8_000_000)
    assert reemplazo.json()["propuesta"]["valor"] == 8_000_000
    assert reemplazo.json()["propuesta"]["versiones"] == 2
    await _proponer(cliente, tokens[1], 7_000_000)
    await _proponer(cliente, tokens[2], 7_500_000)

    # Sellada: antes del cierre solo se sabe cuántas llegaron.
    detalle = (await cliente.get(url, headers=c.de(c.consejeros[0]))).json()
    assert detalle["recibidas"] == 3
    assert detalle["propuestas"] == []
    assert detalle["cerrada"] is False
    antes = await cliente.post(
        f"{url}/adjudicacion", headers=c.de(c.admin), json={"propuestaId": str(c.id)}
    )
    assert antes.json()["codigo"] == "LICITACION_ABIERTA"
    publica = (await cliente.get(f"/api/v1/publico/conjuntos/{_DIRECCION}")).json()
    assert publica["licitaciones"][0]["estado"] == "ABIERTA"
    assert publica["licitaciones"][0]["adjudicadaA"] is None

    reloj.avanzar(days=6)
    tarde = await _proponer(cliente, tokens[0], 1_000_000)
    assert tarde.json()["codigo"] == "LICITACION_CERRADA"
    detalle = (await cliente.get(url, headers=c.de(c.admin))).json()
    valores = [p["valor"] for p in detalle["propuestas"]]
    assert valores == [7_000_000, 7_500_000, 8_000_000]
    assert (await cliente.get(f"/api/v1/publico/conjuntos/{_DIRECCION}")).json()["licitaciones"][0][
        "estado"
    ] == "EN_EVALUACION"

    # Elegir una que no es la de menor valor exige motivo.
    segunda = detalle["propuestas"][1]["id"]
    sin_motivo = await cliente.post(
        f"{url}/adjudicacion", headers=c.de(c.admin), json={"propuestaId": segunda}
    )
    assert sin_motivo.json()["codigo"] == "MOTIVO_REQUERIDO"
    documento = await cliente.get(
        f"{url}/propuestas/{segunda}/documento", headers=c.de(c.consejeros[1])
    )
    assert documento.status_code == 200
    adjudicada = await cliente.post(
        f"{url}/adjudicacion",
        headers=c.de(c.admin),
        json={"propuestaId": segunda, "motivo": "Incluye repuestos originales y mejor garantía."},
    )
    assert adjudicada.status_code == 200, adjudicada.text
    assert adjudicada.json()["licitacion"]["estado"] == "ADJUDICADA"

    resultado = (await cliente.get(f"/api/v1/publico/conjuntos/{_DIRECCION}")).json()
    publicada = resultado["licitaciones"][0]
    assert publicada["estado"] == "ADJUDICADA"
    assert publicada["adjudicadaA"] == "Proveedor 3"
    assert publicada["valorAdjudicado"] == 7_500_000
    assert publicada["propuestasRecibidas"] == 3


async def test_pocas_propuestas_desde_el_umbral_las_vota_el_consejo(
    cliente: httpx.AsyncClient, escenario: Escenario, reloj: _Reloj
) -> None:
    c = await _conjunto(cliente, escenario)
    proveedor = await _proveedor(cliente, c, "Único Proveedor", "900000009")
    licitacion = await _licitacion(cliente, c, reloj)
    url = f"/api/v1/licitaciones/{licitacion}"
    await cliente.post(f"{url}/apertura", headers=c.de(c.admin))
    await cliente.post(
        f"{url}/invitaciones",
        headers=c.de(c.admin),
        json={"proveedorId": proveedor, "correo": "unico@example.com"},
    )
    token = _token(escenario, "unico@example.com")
    await _proponer(cliente, token, 6_000_000)
    reloj.avanzar(days=6)
    propuesta = (await cliente.get(url, headers=c.de(c.admin))).json()["propuestas"][0]["id"]

    # Una propuesta de 3 y el valor supera el umbral (5.000.000): justificación obligatoria.
    sin_justificar = await cliente.post(
        f"{url}/adjudicacion", headers=c.de(c.admin), json={"propuestaId": propuesta}
    )
    assert sin_justificar.json()["codigo"] == "JUSTIFICACION_REQUERIDA"
    justificacion = "Solo un proveedor certificado presta este servicio en la ciudad."
    enviada = await cliente.post(
        f"{url}/adjudicacion",
        headers=c.de(c.admin),
        json={"propuestaId": propuesta, "justificacion": justificacion},
    )
    assert enviada.json()["licitacion"]["estado"] == "EN_JUSTIFICACION"
    # Por encima del umbral de unanimidad votan todos: un rechazo la devuelve.
    assert enviada.json()["licitacion"]["reglaAprobacion"] == "UNANIMIDAD"
    assert (
        await cliente.post(f"{url}/votos", headers=c.de(c.admin), json={"decision": "APROBAR"})
    ).status_code == 403
    primero = await cliente.post(
        f"{url}/votos", headers=c.de(c.consejeros[0]), json={"decision": "APROBAR"}
    )
    assert primero.json()["licitacion"]["estado"] == "EN_JUSTIFICACION"
    assert primero.json()["puedeVotar"] is False
    repetido = await cliente.post(
        f"{url}/votos", headers=c.de(c.consejeros[0]), json={"decision": "APROBAR"}
    )
    assert repetido.json()["codigo"] == "VOTO_REPETIDO"
    sin_motivo = await cliente.post(
        f"{url}/votos", headers=c.de(c.consejeros[1]), json={"decision": "RECHAZAR"}
    )
    assert sin_motivo.json()["codigo"] == "MOTIVO_REQUERIDO"
    rechazo = await cliente.post(
        f"{url}/votos",
        headers=c.de(c.consejeros[1]),
        json={"decision": "RECHAZAR", "comentario": "Hay al menos otros dos proveedores."},
    )
    assert rechazo.json()["licitacion"]["estado"] == "ABIERTA"
    assert rechazo.json()["licitacion"]["propuestaId"] is None

    # Segunda ronda: votos nuevos; todos aprueban.
    await cliente.post(
        f"{url}/adjudicacion",
        headers=c.de(c.admin),
        json={"propuestaId": propuesta, "justificacion": justificacion + " Se verificó."},
    )
    for consejero in c.consejeros:
        r = await cliente.post(
            f"{url}/votos", headers=c.de(consejero), json={"decision": "APROBAR"}
        )
        assert r.status_code == 200, r.text
    assert r.json()["licitacion"]["estado"] == "ADJUDICADA"


async def test_bajo_el_umbral_no_hace_falta_justificar_y_desierta(
    cliente: httpx.AsyncClient, escenario: Escenario, reloj: _Reloj
) -> None:
    c = await _conjunto(cliente, escenario)
    proveedor = await _proveedor(cliente, c, "Jardines SAS", "900000010")
    url = f"/api/v1/licitaciones/{await _licitacion(cliente, c, reloj)}"
    await cliente.post(f"{url}/apertura", headers=c.de(c.admin))
    await cliente.post(
        f"{url}/invitaciones",
        headers=c.de(c.admin),
        json={"proveedorId": proveedor, "correo": "jardines@example.com"},
    )
    await _proponer(cliente, _token(escenario, "jardines@example.com"), 1_200_000)
    # Ampliar solo hacia adelante y antes del cierre.
    atras = await cliente.post(
        f"{url}/ampliacion",
        headers=c.de(c.admin),
        json={"cierraEn": (reloj.ahora() + timedelta(days=1)).isoformat()},
    )
    assert atras.json()["codigo"] == "CIERRE_INVALIDO"
    ampliada = await cliente.post(
        f"{url}/ampliacion",
        headers=c.de(c.admin),
        json={"cierraEn": (reloj.ahora() + timedelta(days=8)).isoformat()},
    )
    assert ampliada.status_code == 200
    desierta_temprano = await cliente.post(
        f"{url}/termino",
        headers=c.de(c.admin),
        json={"estado": "DESIERTA", "motivo": "No llegaron propuestas suficientes."},
    )
    assert desierta_temprano.json()["codigo"] == "LICITACION_ABIERTA"
    reloj.avanzar(days=9)
    tarde = await cliente.post(
        f"{url}/ampliacion",
        headers=c.de(c.admin),
        json={"cierraEn": (reloj.ahora() + timedelta(days=3)).isoformat()},
    )
    assert tarde.json()["codigo"] == "LICITACION_CERRADA"
    # Ya cerrada no se cancela (saldría de la página sin resultado): se declara desierta.
    cancelar_tarde = await cliente.post(
        f"{url}/termino",
        headers=c.de(c.admin),
        json={"estado": "CANCELADA", "motivo": "Mejor la repetimos con otros proveedores."},
    )
    assert cancelar_tarde.json()["codigo"] == "LICITACION_CERRADA"
    desierta = await cliente.post(
        f"{url}/termino",
        headers=c.de(c.admin),
        json={"estado": "DESIERTA", "motivo": "La única propuesta no cumple los requisitos."},
    )
    assert desierta.json()["licitacion"]["estado"] == "DESIERTA"
    publica = (await cliente.get(f"/api/v1/publico/conjuntos/{_DIRECCION}")).json()
    assert publica["licitaciones"][0]["estado"] == "DESIERTA"
    assert publica["licitaciones"][0]["motivoDesierta"].startswith("La única")

    # Con una sola propuesta bajo el umbral se adjudica sin justificación.
    url2 = f"/api/v1/licitaciones/{await _licitacion(cliente, c, reloj)}"
    await cliente.post(f"{url2}/apertura", headers=c.de(c.admin))
    await cliente.post(
        f"{url2}/invitaciones",
        headers=c.de(c.admin),
        json={"proveedorId": proveedor, "correo": "jardines2@example.com"},
    )
    await _proponer(cliente, _token(escenario, "jardines2@example.com"), 1_200_000)
    reloj.avanzar(days=6)
    propuesta = (await cliente.get(url2, headers=c.de(c.admin))).json()["propuestas"][0]["id"]
    r = await cliente.post(
        f"{url2}/adjudicacion", headers=c.de(c.admin), json={"propuestaId": propuesta}
    )
    assert r.json()["licitacion"]["estado"] == "ADJUDICADA"


async def test_reglas_de_la_licitacion(
    cliente: httpx.AsyncClient, escenario: Escenario, reloj: _Reloj
) -> None:
    c = await _conjunto(cliente, escenario)
    pronto = await cliente.post(
        "/api/v1/licitaciones",
        headers=c.de(c.admin),
        json={
            "titulo": "Pintura de fachada",
            "descripcion": "Pintura de la fachada de las dos torres con andamio certificado.",
            "categoriaId": c.categoria,
            "publica": False,
            "cierraEn": (reloj.ahora() + timedelta(hours=2)).isoformat(),
        },
    )
    assert pronto.json()["codigo"] == "CIERRE_MUY_PRONTO"
    assert (
        await cliente.post(
            "/api/v1/licitaciones",
            headers=c.de(c.consejeros[0]),
            json={
                "titulo": "Pintura de fachada",
                "descripcion": "Pintura de la fachada de las dos torres con andamio.",
                "categoriaId": c.categoria,
                "publica": False,
                "cierraEn": (reloj.ahora() + timedelta(days=3)).isoformat(),
            },
        )
    ).status_code == 403
    privada = await _licitacion(cliente, c, reloj, publica=False)
    await cliente.post(f"/api/v1/licitaciones/{privada}/apertura", headers=c.de(c.admin))
    publica = (await cliente.get(f"/api/v1/publico/conjuntos/{_DIRECCION}")).json()
    assert publica["licitaciones"] == []
    abierta = await cliente.put(
        f"/api/v1/licitaciones/{privada}",
        headers=c.de(c.admin),
        json={
            "titulo": "Otro título",
            "descripcion": "Otra descripción lo bastante larga para pasar.",
            "categoriaId": c.categoria,
            "publica": True,
            "cierraEn": (reloj.ahora() + timedelta(days=3)).isoformat(),
        },
    )
    assert abierta.json()["codigo"] == "LICITACION_ABIERTA"
    cancelada = await cliente.post(
        f"/api/v1/licitaciones/{privada}/termino",
        headers=c.de(c.admin),
        json={"estado": "CANCELADA", "motivo": "Se resolvió con la garantía del contratista."},
    )
    assert cancelada.json()["licitacion"]["estado"] == "CANCELADA"
    assert (
        await cliente.get("/api/v1/publico/licitaciones/token-que-no-existe-en-la-base")
    ).status_code == 404


async def test_umbral_y_minimo_se_configuran_con_aprobacion_del_consejo(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    c = await _conjunto(cliente, escenario)
    instantanea = await cliente.get("/api/v1/configuracion", headers=c.de(c.admin))
    parametros = {
        p["parametro"]: p["valor"] for s in instantanea.json()["secciones"] for p in s["parametros"]
    }
    # Por defecto: tres propuestas y el mismo umbral de la unanimidad.
    assert parametros["egresos.licitacion_min_propuestas"] == 3
    assert parametros["egresos.umbral_licitacion"] == parametros["egresos.umbral_unanimidad"]
    for valor in (0, 11):
        fuera = await cliente.post(
            "/api/v1/configuracion/cambios",
            headers=c.de(c.admin),
            json={
                "motivo": "Mínimo",
                "cambios": [{"parametro": "egresos.licitacion_min_propuestas", "valor": valor}],
            },
        )
        assert fuera.status_code == 422, fuera.text
    solicitud = await cliente.post(
        "/api/v1/configuracion/cambios",
        headers=c.de(c.admin),
        json={
            "motivo": "Reglas de licitaciones",
            "cambios": [
                {"parametro": "egresos.licitacion_min_propuestas", "valor": 2},
                {"parametro": "egresos.umbral_licitacion", "valor": 10_000_000},
            ],
        },
    )
    assert solicitud.status_code == 201, solicitud.text
    # En operación, el cambio espera la aprobación del consejo.
    assert solicitud.json()["estado"] == "PENDIENTE"
    for consejero in c.consejeros:
        voto = await cliente.post(
            f"/api/v1/configuracion/solicitudes/{solicitud.json()['id']}/votos",
            headers=c.de(consejero),
            json={"voto": "APROBADA"},
        )
        assert voto.status_code == 200, voto.text
    aplicada = await cliente.get("/api/v1/configuracion", headers=c.de(c.admin))
    valores = {
        p["parametro"]: p["valor"] for s in aplicada.json()["secciones"] for p in s["parametros"]
    }
    assert valores["egresos.licitacion_min_propuestas"] == 2
    assert valores["egresos.umbral_licitacion"] == 10_000_000
