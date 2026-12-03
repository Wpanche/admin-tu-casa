"""Facturación electrónica con Factus: cuerpos, lectura de respuestas y el adaptador HTTP.

Las respuestas simuladas siguen la forma documentada en developers.factus.com.co (API v2).
"""

import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import UUID

import httpx
import pytest

from app.core.errores import DatosInvalidos
from app.domain.enums import (
    MedioPagoFactura,
    ModoFacturacion,
    OrigenFactura,
    TipoAdquiriente,
    TipoDocumentoAdquiriente,
)
from app.domain.facturacion_electronica import (
    Adquiriente,
    CuentaFacturacion,
    DocumentoPorEnviar,
    RangoNumeracion,
    RespuestaProveedor,
    TipoResultado,
    cuerpo_factura,
    cuerpo_nota_credito,
    digito_verificacion,
    error_de_rango,
    impuesto,
    interpretar,
    normalizar_documento,
    precio_sin_iva,
    proximo_intento,
    referencia_factura,
)
from app.infrastructure.facturacion.factus import ProveedorFactus

ID = UUID("12345678-1234-5678-1234-567812345678")
URL_PRUEBAS = "https://factus-pruebas.invalid"
URL_PRODUCCION = "https://factus-produccion.invalid"


def _documento(
    total: int = 6000,
    iva: str = "19",
    adquiriente: Adquiriente | None = None,
    medio: MedioPagoFactura = MedioPagoFactura.EFECTIVO,
) -> DocumentoPorEnviar:
    return DocumentoPorEnviar(
        referencia=referencia_factura(ID, 0),
        origen=OrigenFactura.COBRO_PARQUEADERO,
        descripcion="Parqueadero visitante 2026-42",
        adquiriente=adquiriente or Adquiriente(TipoAdquiriente.CONSUMIDOR_FINAL),
        total=total,
        porcentaje_iva=Decimal(iva),
        medio_pago=medio,
    )


@pytest.mark.parametrize("total", [1, 99, 1000, 6000, 12345, 83300, 999_999])
@pytest.mark.parametrize("iva", ["19", "5", "0", "8.5"])
def test_precio_mas_iva_mas_redondeo_da_el_total_cobrado(total: int, iva: str) -> None:
    cuerpo = cuerpo_factura(_documento(total, iva), None)
    item = cuerpo["items"][0]  # type: ignore[index]
    precio = Decimal(item["price"])
    redondeo = Decimal(str(cuerpo.get("cash_rounding_amount", "0")))
    assert precio + impuesto(precio, Decimal(iva)) + redondeo == total
    assert abs(redondeo) <= Decimal("0.01")
    assert cuerpo["payment_details"][0]["amount"] == f"{total}.00"  # type: ignore[index]


def test_factura_de_consumidor_final_en_efectivo() -> None:
    cuerpo = cuerpo_factura(_documento(), 389)
    assert cuerpo["reference_code"] == f"TC-FE-{ID.hex}"
    assert cuerpo["numbering_range_id"] == 389
    assert cuerpo["document"] == "01"
    assert cuerpo["send_email"] is False
    assert cuerpo["customer"] == {
        "identification_document_code": "13",
        "identification": "22222222222",
        "names": "Consumidor Final",
    }
    assert cuerpo["payment_details"] == [
        {"payment_form": "1", "payment_method_code": "10", "amount": "6000.00"}
    ]
    assert cuerpo["items"] == [
        {
            "code_reference": "PARQUEADERO-VISITANTE",
            "name": "Parqueadero visitante 2026-42",
            "quantity": "1.00",
            "discount_rate": "0.00",
            "price": precio_sin_iva(6000, Decimal(19)).to_eng_string(),
            "unit_measure_code": "94",
            "standard_code": "999",
            "taxes": [{"code": "01", "rate": "19.00"}],
        }
    ]


def test_sin_rango_configurado_factus_usa_el_unico_activo() -> None:
    assert "numbering_range_id" not in cuerpo_factura(_documento(), None)


def test_persona_natural_y_juridica_identificadas() -> None:
    natural = Adquiriente(
        TipoAdquiriente.PERSONA_NATURAL,
        TipoDocumentoAdquiriente.CE,
        "445566",
        "Ana Residente",
        "ana@example.com",
    )
    cuerpo = cuerpo_factura(
        _documento(adquiriente=natural, medio=MedioPagoFactura.TRANSFERENCIA), 1
    )
    assert cuerpo["send_email"] is True
    assert cuerpo["customer"] == {
        "identification_document_code": "22",
        "identification": "445566",
        "tribute_code": "ZZ",
        "legal_organization_code": "2",
        "names": "Ana Residente",
        "email": "ana@example.com",
    }
    assert cuerpo["payment_details"][0]["payment_method_code"] == "47"  # type: ignore[index]
    juridica = Adquiriente(
        TipoAdquiriente.PERSONA_JURIDICA, TipoDocumentoAdquiriente.NIT, "900123456", "Eventos SAS"
    )
    cliente = juridica.cliente()
    assert cliente["identification_document_code"] == "31"
    assert cliente["legal_organization_code"] == "1"
    assert cliente["company"] == "Eventos SAS"
    assert "dv" not in cliente  # Factus calcula el dígito de verificación


def test_adquiriente_registrado_antes_de_la_fase_se_lee_como_persona_natural() -> None:
    leido = Adquiriente.desde_json(
        {"tipo": "IDENTIFICADO", "documento": "1010", "nombre": "Luis", "correo": None}
    )
    assert leido.tipo == TipoAdquiriente.PERSONA_NATURAL
    assert leido.tipo_documento == TipoDocumentoAdquiriente.CC
    assert Adquiriente.desde_json(leido.a_json()) == leido
    assert Adquiriente.desde_json({"tipo": "CONSUMIDOR_FINAL"}).cliente()["names"] == (
        "Consumidor Final"
    )


def test_nota_credito_referencia_la_factura_y_anula() -> None:
    cuerpo = cuerpo_nota_credito(_documento(), "SETP990000550", "2", "Reserva cancelada", None)
    assert cuerpo["bill_number"] == "SETP990000550"
    assert cuerpo["correction_concept_code"] == "2"
    assert cuerpo["customization_id"] == "20"
    assert cuerpo["observation"] == "Reserva cancelada"
    assert cuerpo["payment_details"][0]["amount"] == "6000.00"  # type: ignore[index]


def _validada(is_validated: bool, errores: dict[str, str] | None = None) -> dict[str, object]:
    return {
        "status": "Created",
        "message": "Documento con el código de referencia registrado y validado con éxito",
        "data": {
            "reference_code": "TC-FE-1",
            "number": "SETP990000550",
            "is_validated": is_validated,
            "validated_at": "03-12-2026 10:00:00 AM" if is_validated else None,
            "errors": errores or {},
            "cufe": "a" * 96,
            "links": {"qr": "https://dian.invalid/qr", "public_url": "https://factus.invalid/f"},
        },
    }


def test_validada_por_la_dian_con_notificaciones() -> None:
    resultado = interpretar(
        RespuestaProveedor(201, _validada(True, {"FAJ44b": "Regla: FAJ44b, Notificación"}))
    )
    assert resultado.tipo == TipoResultado.ACEPTADO
    assert resultado.numero == "SETP990000550"
    assert resultado.cufe == "a" * 96
    assert resultado.url_publica == "https://factus.invalid/f"
    assert resultado.qr_url == "https://dian.invalid/qr"
    assert resultado.notificaciones == ("Regla: FAJ44b, Notificación",)
    assert resultado.errores == ()


def test_rechazo_de_la_dian() -> None:
    resultado = interpretar(
        RespuestaProveedor(
            201, _validada(False, {"FAJ43b": "Regla: FAJ43b, Rechazo: nombre distinto al RUT"})
        )
    )
    assert resultado.tipo == TipoResultado.RECHAZADO
    assert resultado.errores == ("Regla: FAJ43b, Rechazo: nombre distinto al RUT",)
    assert "Rechazo" in resultado.detalle()


def test_dian_sin_respuesta_se_reintenta_igual() -> None:
    assert interpretar(RespuestaProveedor(201, _validada(False))).tipo == (
        TipoResultado.EN_VALIDACION
    )


@pytest.mark.parametrize(
    ("estado", "tipo"),
    [
        (409, TipoResultado.BLOQUEADO),
        (401, TipoResultado.ERROR_TEMPORAL),
        (402, TipoResultado.ERROR_TEMPORAL),
        (429, TipoResultado.ERROR_TEMPORAL),
        (500, TipoResultado.ERROR_TEMPORAL),
        (503, TipoResultado.ERROR_TEMPORAL),
        (422, TipoResultado.RECHAZADO),
        (400, TipoResultado.RECHAZADO),
    ],
)
def test_errores_http(estado: int, tipo: TipoResultado) -> None:
    cuerpo = {
        "message": "Errores de validación",
        "data": {"errors": {"customer.identification": ["El campo es obligatorio"]}},
    }
    resultado = interpretar(RespuestaProveedor(estado, cuerpo))
    assert resultado.tipo == tipo
    assert resultado.errores == ("customer.identification: El campo es obligatorio",)


def test_sin_comunicacion_es_temporal() -> None:
    resultado = interpretar(RespuestaProveedor(None, error_red="timeout"))
    assert resultado.tipo == TipoResultado.ERROR_TEMPORAL
    assert resultado.mensaje == "timeout"


def test_espera_entre_reintentos_crece_hasta_el_maximo() -> None:
    ahora = datetime(2026, 12, 3, tzinfo=UTC)
    esperas = [
        proximo_intento(TipoResultado.ERROR_TEMPORAL, n, ahora, 360) - ahora for n in (1, 2, 5, 20)
    ]
    assert esperas == [
        timedelta(minutes=1),
        timedelta(minutes=2),
        timedelta(minutes=16),
        timedelta(minutes=360),
    ]
    assert proximo_intento(TipoResultado.EN_VALIDACION, 1, ahora, 360) - ahora == timedelta(
        minutes=2
    )


def _rango(id_: int, activo: bool = True, vencido: bool = False) -> RangoNumeracion:
    return RangoNumeracion(id_, "SETP", "18760000001", 1, 5_000_000, 358, activo, vencido)


def test_rango_de_numeracion() -> None:
    assert error_de_rango([_rango(12)], None, "facturas") is None
    assert error_de_rango([_rango(12), _rango(13)], 13, "facturas") is None
    assert "varios" in (error_de_rango([_rango(12), _rango(13)], None, "facturas") or "")
    assert "no está vigente" in (error_de_rango([_rango(12, vencido=True)], 12, "facturas") or "")
    assert "No hay" in (error_de_rango([], None, "facturas") or "")


# -- adaptador HTTP ---------------------------------------------------------------------------

CUENTA = CuentaFacturacion(
    modo=ModoFacturacion.PRUEBAS,
    referencia="pruebas/factus/1",
    client_id="cliente",
    client_secret="secreto",
    usuario="facturador@example.com",
    contrasena="clave",
)


class FactusSimulado:
    """Atiende las rutas de Factus con respuestas de la forma documentada."""

    def __init__(self) -> None:
        self.tokens = 0
        self.vencer_token = False
        self.peticiones: list[httpx.Request] = []

    def _token(self, peticion: httpx.Request) -> httpx.Response:
        datos = dict(httpx.QueryParams(peticion.content.decode()))
        if datos.get("password") != "clave":
            return httpx.Response(401, json={"error": "invalid_grant"})
        self.tokens += 1
        return httpx.Response(
            200,
            json={
                "token_type": "Bearer",
                "expires_in": 3600,
                "access_token": f"token-{self.tokens}",
                "refresh_token": "r",
            },
        )

    def __call__(self, peticion: httpx.Request) -> httpx.Response:
        self.peticiones.append(peticion)
        ruta = peticion.url.path
        if ruta == "/oauth/token":
            return self._token(peticion)
        if self.vencer_token and peticion.headers["Authorization"] == "Bearer token-1":
            return httpx.Response(401, json={"message": "Unauthenticated."})
        if ruta == "/v2/bills/validate":
            return httpx.Response(201, json=_validada(True))
        if ruta.startswith("/v2/bills/destroy/reference/"):
            return httpx.Response(200, json={"status": "OK"})
        if ruta == "/v2/numbering-ranges":
            return httpx.Response(
                200,
                json={
                    "data": [
                        {
                            "id": 12,
                            "document": "Factura electrónica de venta",
                            "prefix": "SETP",
                            "resolution_number": "18760000001",
                            "from": 1,
                            "to": 5000000,
                            "current": 358,
                            "is_expired": False,
                            "is_active": 1,
                        }
                    ],
                    "pagination": {"total": 1},
                },
            )
        return httpx.Response(404, json={"message": "Ruta no encontrada"})


def _proveedor(simulado: FactusSimulado) -> ProveedorFactus:
    return ProveedorFactus(URL_PRUEBAS, URL_PRODUCCION, 5, httpx.MockTransport(simulado))


async def test_emite_con_token_en_cache_y_lo_renueva_ante_401() -> None:
    simulado = FactusSimulado()
    proveedor = _proveedor(simulado)
    respuesta = await proveedor.emitir_factura(CUENTA, cuerpo_factura(_documento(), None))
    assert respuesta.estado_http == 201
    assert interpretar(respuesta).tipo == TipoResultado.ACEPTADO
    envio = simulado.peticiones[-1]
    assert str(envio.url) == f"{URL_PRUEBAS}/v2/bills/validate"
    assert envio.headers["Authorization"] == "Bearer token-1"
    assert json.loads(envio.content)["reference_code"] == f"TC-FE-{ID.hex}"
    token = simulado.peticiones[0]
    assert token.headers["Content-Type"] == "application/x-www-form-urlencoded"
    assert dict(httpx.QueryParams(token.content.decode()))["grant_type"] == "password"

    await proveedor.emitir_factura(CUENTA, cuerpo_factura(_documento(), None))
    assert simulado.tokens == 1  # el token se reutiliza

    simulado.vencer_token = True
    respuesta = await proveedor.emitir_factura(CUENTA, cuerpo_factura(_documento(), None))
    assert respuesta.estado_http == 201
    assert simulado.tokens == 2


async def test_credenciales_rechazadas() -> None:
    simulado = FactusSimulado()
    proveedor = _proveedor(simulado)
    mala = CuentaFacturacion(
        ModoFacturacion.PRUEBAS, "pruebas/factus/2", "cliente", "secreto", "u", "otra"
    )
    respuesta = await proveedor.emitir_factura(mala, cuerpo_factura(_documento(), None))
    assert interpretar(respuesta).tipo == TipoResultado.ERROR_TEMPORAL
    with pytest.raises(DatosInvalidos):
        await proveedor.rangos(mala, "21")


async def test_rangos_y_eliminacion() -> None:
    simulado = FactusSimulado()
    proveedor = _proveedor(simulado)
    rangos = await proveedor.rangos(CUENTA, "21")
    assert rangos == [RangoNumeracion(12, "SETP", "18760000001", 1, 5_000_000, 358, True, False)]
    assert simulado.peticiones[-1].url.params["filter[document]"] == "21"
    await proveedor.eliminar_factura(CUENTA, "TC-FE-1")
    assert simulado.peticiones[-1].method == "DELETE"
    assert simulado.peticiones[-1].url.path == "/v2/bills/destroy/reference/TC-FE-1"


async def test_sin_comunicacion() -> None:
    def caido(_: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("sin red")

    proveedor = ProveedorFactus(URL_PRUEBAS, URL_PRODUCCION, 5, httpx.MockTransport(caido))
    respuesta = await proveedor.emitir_factura(CUENTA, cuerpo_factura(_documento(), None))
    assert respuesta.estado_http is None
    assert interpretar(respuesta).tipo == TipoResultado.ERROR_TEMPORAL


@pytest.mark.parametrize(
    ("nit", "dv"),
    [("800197268", "4"), ("890903938", "8"), ("860034313", "7"), ("900123456", "8")],
)
def test_digito_de_verificacion_del_nit(nit: str, dv: str) -> None:
    assert digito_verificacion(nit) == dv


@pytest.mark.parametrize(
    ("tipo", "texto", "esperado"),
    [
        (TipoDocumentoAdquiriente.NIT, "800.197.268-4", "800197268"),
        (TipoDocumentoAdquiriente.NIT, "800197268", "800197268"),
        (TipoDocumentoAdquiriente.NIT, "800.197.268-5", None),
        (TipoDocumentoAdquiriente.NIT, "80O197268", None),
        (TipoDocumentoAdquiriente.CC, "1.020.304.050", "1020304050"),
        (TipoDocumentoAdquiriente.CC, "AB1234", None),
        (TipoDocumentoAdquiriente.PASAPORTE, "ab 123456", "AB123456"),
        (TipoDocumentoAdquiriente.CE, "12", None),
    ],
)
def test_normaliza_el_documento_segun_su_tipo(
    tipo: TipoDocumentoAdquiriente, texto: str, esperado: str | None
) -> None:
    assert normalizar_documento(tipo, texto) == esperado
