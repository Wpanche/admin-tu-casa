"""Facturación electrónica con el proveedor tecnológico (README, 6.22). Lógica pura.

Arma los cuerpos que se envían al proveedor (Factus, API v2) y lee sus respuestas. Las
llamadas HTTP, el token y los reintentos viven en la infraestructura y en la aplicación.

Los códigos (tipo de documento, medio de pago, impuesto, unidad de medida) son los de las
tablas de referencia de la DIAN que publica Factus en su documentación para desarrolladores.
"""

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import ROUND_HALF_EVEN, ROUND_HALF_UP, Decimal
from enum import StrEnum
from typing import Any
from uuid import UUID

from app.domain.enums import (
    MedioPagoFactura,
    ModoFacturacion,
    OrigenFactura,
    TipoAdquiriente,
    TipoDocumentoAdquiriente,
)

CODIGOS_DOCUMENTO: Mapping[TipoDocumentoAdquiriente, str] = {
    TipoDocumentoAdquiriente.TI: "12",
    TipoDocumentoAdquiriente.CC: "13",
    TipoDocumentoAdquiriente.CE: "22",
    TipoDocumentoAdquiriente.NIT: "31",
    TipoDocumentoAdquiriente.PASAPORTE: "41",
    TipoDocumentoAdquiriente.PPT: "48",
}
CODIGOS_MEDIO_PAGO: Mapping[MedioPagoFactura, str] = {
    MedioPagoFactura.EFECTIVO: "10",
    MedioPagoFactura.TRANSFERENCIA: "47",
    MedioPagoFactura.NO_DEFINIDO: "1",
    MedioPagoFactura.OTRO: "ZZZ",
}
# Ejemplo "Con consumidor final" de la documentación de Factus.
_CONSUMIDOR_FINAL = {
    "identification_document_code": "13",
    "identification": "22222222222",
    "names": "Consumidor Final",
}
_PERSONA_JURIDICA = "1"
_PERSONA_NATURAL = "2"
_NO_RESPONSABLE_IVA = "ZZ"
_IVA = "01"
_UNIDAD = "94"
_ESTANDAR_CONTRIBUYENTE = "999"
_PAGO_DE_CONTADO = "1"
_FACTURA_DE_VENTA = "01"
_OPERACION_ESTANDAR = "10"
_NOTA_CON_REFERENCIA = "20"
# Código de corrección de la DIAN para la nota crédito que anula la factura.
CORRECCION_ANULACION = "2"
_CENTAVO = Decimal("0.01")
_MAX_OBSERVACION = 500
_RECHAZO = "rechazo"
_ESTADOS_TEMPORALES = frozenset({401, 402, 403, 408, 409, 425, 429})
_HTTP_ERROR_CLIENTE = 400
_HTTP_ERROR_SERVIDOR = 500
_CODIGOS_ITEM: Mapping[OrigenFactura, str] = {
    OrigenFactura.COBRO_PARQUEADERO: "PARQUEADERO-VISITANTE",
    OrigenFactura.RESERVA_ZONA: "ALQUILER-ZONA-COMUN",
    OrigenFactura.RESERVA_EXTERNA: "RESERVA-EXTERNO",
    OrigenFactura.OTRO_INGRESO_GRAVADO: "INGRESO-GRAVADO",
}


# Pesos de la DIAN para el dígito de verificación del NIT, de derecha a izquierda.
_PESOS_DV = (3, 7, 13, 17, 19, 23, 29, 37, 41, 43, 47, 53, 59, 67, 71)
_SOLO_DIGITOS = re.compile(r"^[0-9]{3,15}$")
_ALFANUMERICO = re.compile(r"^[A-Z0-9]{3,20}$")
_NUMERICOS = frozenset(
    {TipoDocumentoAdquiriente.CC, TipoDocumentoAdquiriente.TI, TipoDocumentoAdquiriente.NIT}
)


def digito_verificacion(nit: str) -> str:
    """Dígito de verificación de un NIT según el algoritmo de la DIAN (módulo 11)."""
    suma = sum(int(d) * p for d, p in zip(reversed(nit), _PESOS_DV, strict=False))
    residuo = suma % 11
    return str(11 - residuo if residuo > 1 else residuo)


def normalizar_documento(tipo: TipoDocumentoAdquiriente, texto: str) -> str | None:
    """Número de documento sin puntos ni espacios, o ``None`` si no es válido para su tipo.
    Un NIT se guarda sin el dígito de verificación (Factus lo calcula); si se escribe con
    guion, el dígito debe coincidir."""
    limpio = "".join(texto.split()).replace(".", "").upper()
    if tipo == TipoDocumentoAdquiriente.NIT and "-" in limpio:
        numero, _, dv = limpio.partition("-")
        if not _SOLO_DIGITOS.match(numero) or dv != digito_verificacion(numero):
            return None
        return numero
    limpio = limpio.replace("-", "")
    patron = _SOLO_DIGITOS if tipo in _NUMERICOS else _ALFANUMERICO
    return limpio if patron.match(limpio) else None


@dataclass(frozen=True, slots=True)
class Adquiriente:
    """A quién se le factura. Sin datos de identificación es consumidor final."""

    tipo: TipoAdquiriente
    tipo_documento: TipoDocumentoAdquiriente | None = None
    documento: str | None = None
    nombre: str | None = None
    correo: str | None = None

    @classmethod
    def desde_json(cls, datos: Mapping[str, Any]) -> "Adquiriente":
        documento = datos.get("documento")
        tipo_texto = datos.get("tipo")
        if tipo_texto in TipoAdquiriente.__members__:
            tipo = TipoAdquiriente(str(tipo_texto))
        elif documento:
            tipo = TipoAdquiriente.PERSONA_NATURAL
        else:
            tipo = TipoAdquiriente.CONSUMIDOR_FINAL
        if tipo == TipoAdquiriente.CONSUMIDOR_FINAL:
            return cls(tipo)
        tipo_documento = datos.get("tipoDocumento")
        if tipo_documento in TipoDocumentoAdquiriente.__members__:
            documento_de = TipoDocumentoAdquiriente(str(tipo_documento))
        elif tipo == TipoAdquiriente.PERSONA_JURIDICA:
            documento_de = TipoDocumentoAdquiriente.NIT
        else:
            documento_de = TipoDocumentoAdquiriente.CC
        return cls(
            tipo=tipo,
            tipo_documento=documento_de,
            documento=str(documento) if documento else None,
            nombre=str(datos["nombre"]) if datos.get("nombre") else None,
            correo=str(datos["correo"]) if datos.get("correo") else None,
        )

    def a_json(self) -> dict[str, str | None]:
        return {
            "tipo": self.tipo.value,
            "tipoDocumento": self.tipo_documento.value if self.tipo_documento else None,
            "documento": self.documento,
            "nombre": self.nombre,
            "correo": self.correo,
        }

    def cliente(self) -> dict[str, object]:
        """Objeto ``customer`` de Factus."""
        if self.tipo == TipoAdquiriente.CONSUMIDOR_FINAL or not self.documento:
            return dict(_CONSUMIDOR_FINAL)
        tipo_documento = self.tipo_documento or TipoDocumentoAdquiriente.CC
        cliente: dict[str, object] = {
            "identification_document_code": CODIGOS_DOCUMENTO[tipo_documento],
            "identification": self.documento,
            "tribute_code": _NO_RESPONSABLE_IVA,
        }
        if self.tipo == TipoAdquiriente.PERSONA_JURIDICA:
            cliente["legal_organization_code"] = _PERSONA_JURIDICA
            cliente["company"] = self.nombre
        else:
            cliente["legal_organization_code"] = _PERSONA_NATURAL
            cliente["names"] = self.nombre
        if self.correo:
            cliente["email"] = self.correo
        return cliente


@dataclass(frozen=True, slots=True)
class DocumentoPorEnviar:
    """Lo que se factura: un ingreso gravado cobrado con el IVA incluido."""

    referencia: str
    origen: OrigenFactura
    descripcion: str
    adquiriente: Adquiriente
    total: int
    porcentaje_iva: Decimal
    medio_pago: MedioPagoFactura


def referencia_factura(factura_id: UUID, reenvios: int) -> str:
    """``reference_code`` de la factura. Cambia solo al reenviar una factura rechazada, que
    se elimina antes en el proveedor; un reintento usa la misma y el proveedor no duplica."""
    base = f"TC-FE-{factura_id.hex}"
    return f"{base}-{reenvios}" if reenvios else base


def referencia_nota_credito(nota_id: UUID, reenvios: int) -> str:
    base = f"TC-NC-{nota_id.hex}"
    return f"{base}-{reenvios}" if reenvios else base


def precio_sin_iva(total: int, porcentaje_iva: Decimal) -> Decimal:
    """Precio unitario sin impuesto, con dos decimales, del que sale el total cobrado."""
    return (Decimal(total) * 100 / (100 + porcentaje_iva)).quantize(_CENTAVO, ROUND_HALF_UP)


def impuesto(precio: Decimal, porcentaje_iva: Decimal) -> Decimal:
    """IVA del precio con redondeo bancario, como lo calcula el proveedor."""
    return (precio * porcentaje_iva / 100).quantize(_CENTAVO, ROUND_HALF_EVEN)


def _decimal(valor: Decimal | int) -> str:
    return f"{Decimal(valor).quantize(_CENTAVO):f}"


def _item(documento: DocumentoPorEnviar, precio: Decimal) -> dict[str, object]:
    return {
        "code_reference": _CODIGOS_ITEM[documento.origen],
        "name": documento.descripcion,
        "quantity": "1.00",
        "discount_rate": "0.00",
        "price": _decimal(precio),
        "unit_measure_code": _UNIDAD,
        "standard_code": _ESTANDAR_CONTRIBUYENTE,
        "taxes": [{"code": _IVA, "rate": _decimal(documento.porcentaje_iva)}],
    }


def _pago_y_redondeo(documento: DocumentoPorEnviar) -> tuple[Decimal, dict[str, object]]:
    precio = precio_sin_iva(documento.total, documento.porcentaje_iva)
    pago: dict[str, object] = {
        "payment_details": [
            {
                "payment_form": _PAGO_DE_CONTADO,
                "payment_method_code": CODIGOS_MEDIO_PAGO[documento.medio_pago],
                "amount": _decimal(documento.total),
            }
        ]
    }
    # El pago es el total cobrado en pesos; la diferencia de centavos con precio + IVA se
    # informa como ajuste por redondeo (Factus admite hasta ±500).
    redondeo = Decimal(documento.total) - precio - impuesto(precio, documento.porcentaje_iva)
    if redondeo:
        pago["cash_rounding_amount"] = _decimal(redondeo)
    return precio, pago


def cuerpo_factura(documento: DocumentoPorEnviar, rango_id: int | None) -> dict[str, object]:
    """Cuerpo de ``POST /v2/bills/validate``: factura de venta estándar, de contado."""
    precio, pago = _pago_y_redondeo(documento)
    cuerpo: dict[str, object] = {
        "reference_code": documento.referencia,
        "document": _FACTURA_DE_VENTA,
        "operation_type": _OPERACION_ESTANDAR,
        "observation": documento.descripcion[:_MAX_OBSERVACION],
        "send_email": bool(documento.adquiriente.correo),
        **pago,
        "customer": documento.adquiriente.cliente(),
        "items": [_item(documento, precio)],
    }
    if rango_id is not None:
        cuerpo["numbering_range_id"] = rango_id
    return cuerpo


def cuerpo_nota_credito(
    documento: DocumentoPorEnviar,
    numero_factura: str,
    codigo_correccion: str,
    motivo: str,
    rango_id: int | None,
) -> dict[str, object]:
    """Cuerpo de ``POST /v2/credit-notes/validate``: nota que referencia la factura y la
    anula por su valor total."""
    precio, pago = _pago_y_redondeo(documento)
    cuerpo: dict[str, object] = {
        "reference_code": documento.referencia,
        "correction_concept_code": codigo_correccion,
        "customization_id": _NOTA_CON_REFERENCIA,
        "bill_number": numero_factura,
        "observation": motivo[:_MAX_OBSERVACION],
        "send_email": bool(documento.adquiriente.correo),
        **pago,
        "customer": documento.adquiriente.cliente(),
        "items": [_item(documento, precio)],
    }
    if rango_id is not None:
        cuerpo["numbering_range_id"] = rango_id
    return cuerpo


# -- respuestas ------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class RespuestaProveedor:
    """Lo que devolvió el proveedor: estado HTTP y cuerpo JSON, o el error de red."""

    estado_http: int | None
    cuerpo: Mapping[str, Any] | None = None
    error_red: str | None = None


class TipoResultado(StrEnum):
    ACEPTADO = "ACEPTADO"
    # El proveedor recibió el documento pero la DIAN no ha respondido: se reintenta igual.
    EN_VALIDACION = "EN_VALIDACION"
    RECHAZADO = "RECHAZADO"
    # Otro documento quedó pendiente en el proveedor y bloquea el envío (HTTP 409).
    BLOQUEADO = "BLOQUEADO"
    ERROR_TEMPORAL = "ERROR_TEMPORAL"


@dataclass(frozen=True, slots=True)
class ResultadoEnvio:
    tipo: TipoResultado
    mensaje: str | None = None
    errores: tuple[str, ...] = ()
    notificaciones: tuple[str, ...] = ()
    numero: str | None = None
    cufe: str | None = None
    url_publica: str | None = None
    qr_url: str | None = None
    estado_http: int | None = None

    def respuesta(self) -> dict[str, object]:
        """Lo que se guarda de la respuesta (sin datos personales del adquiriente)."""
        return {
            "http": self.estado_http,
            "mensaje": self.mensaje,
            "errores": list(self.errores),
            "notificaciones": list(self.notificaciones),
        }

    def detalle(self) -> str:
        partes = [p for p in (self.mensaje, *self.errores) if p]
        return "; ".join(partes) or "Sin detalle del proveedor"


def _textos(valor: object) -> list[str]:
    """Mensajes de un campo ``errors`` (lista, objeto por campo o regla, o texto)."""
    if isinstance(valor, str):
        return [valor.strip()] if valor.strip() else []
    if isinstance(valor, Mapping):
        textos: list[str] = []
        for clave, dato in valor.items():
            for texto in _textos(dato):
                textos.append(texto if str(clave) in texto else f"{clave}: {texto}")
        return textos
    if isinstance(valor, Sequence):
        return [t for dato in valor for t in _textos(dato)]
    return []


def _texto(valor: object) -> str | None:
    return valor.strip() if isinstance(valor, str) and valor.strip() else None


def _datos(cuerpo: Mapping[str, Any]) -> Mapping[str, Any]:
    datos = cuerpo.get("data")
    return datos if isinstance(datos, Mapping) else {}


def _de_error_http(respuesta: RespuestaProveedor, cuerpo: Mapping[str, Any]) -> ResultadoEnvio:
    estado = respuesta.estado_http or 0
    mensaje = _texto(cuerpo.get("message")) or f"El proveedor respondió HTTP {estado}"
    errores = _textos(cuerpo.get("errors")) + _textos(_datos(cuerpo).get("errors"))
    if estado == 409:  # noqa: PLR2004 - documento pendiente en el proveedor
        tipo = TipoResultado.BLOQUEADO
    elif estado in _ESTADOS_TEMPORALES or estado >= _HTTP_ERROR_SERVIDOR:
        tipo = TipoResultado.ERROR_TEMPORAL
    else:
        tipo = TipoResultado.RECHAZADO
    return ResultadoEnvio(tipo, mensaje, tuple(errores), estado_http=estado)


def interpretar(respuesta: RespuestaProveedor) -> ResultadoEnvio:
    """Clasifica la respuesta de ``validate`` (factura o nota crédito).

    Según la guía "Manejo de respuestas" de Factus v2: el documento quedó aprobado cuando
    ``is_validated`` es verdadero; si no, se revisa ``errors``: las reglas con la palabra
    "Rechazo" son un rechazo de la DIAN y las demás son notificaciones. Sin rechazo, la DIAN
    no ha respondido y se reintenta con los mismos datos.
    """
    if respuesta.estado_http is None:
        return ResultadoEnvio(
            TipoResultado.ERROR_TEMPORAL,
            respuesta.error_red or "No fue posible comunicarse con el proveedor",
        )
    cuerpo = respuesta.cuerpo or {}
    if respuesta.estado_http >= _HTTP_ERROR_CLIENTE:
        return _de_error_http(respuesta, cuerpo)
    datos = _datos(cuerpo)
    reglas = _textos(datos.get("errors"))
    rechazos = tuple(r for r in reglas if _RECHAZO in r.lower())
    enlaces_datos = datos.get("links")
    enlaces: Mapping[str, Any] = enlaces_datos if isinstance(enlaces_datos, Mapping) else {}
    numero = _texto(datos.get("number"))
    cufe = _texto(datos.get("cufe"))
    if datos.get("is_validated") is True and cufe and numero:
        tipo = TipoResultado.ACEPTADO
    elif rechazos:
        tipo = TipoResultado.RECHAZADO
    else:
        tipo = TipoResultado.EN_VALIDACION
    return ResultadoEnvio(
        tipo,
        mensaje=_texto(cuerpo.get("message")),
        errores=rechazos if tipo == TipoResultado.RECHAZADO else (),
        notificaciones=tuple(r for r in reglas if _RECHAZO not in r.lower()),
        numero=numero,
        cufe=cufe,
        url_publica=_texto(enlaces.get("public_url")),
        qr_url=_texto(enlaces.get("qr")),
        estado_http=respuesta.estado_http,
    )


def proximo_intento(
    resultado: TipoResultado, intentos: int, ahora: datetime, maximo_minutos: int
) -> datetime:
    """Espera antes de reintentar: crece al doble con cada intento, hasta ``maximo_minutos``.
    Mientras la DIAN valida, se vuelve a consultar pronto."""
    if resultado == TipoResultado.EN_VALIDACION:
        minutos = min(2 * max(intentos, 1), maximo_minutos)
    else:
        minutos = min(2 ** max(intentos - 1, 0), maximo_minutos)
    return ahora + timedelta(minutes=minutos)


# -- rangos de numeración -------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class RangoNumeracion:
    id: int
    prefijo: str
    resolucion: str | None
    desde: int
    hasta: int
    actual: int
    activo: bool
    vencido: bool

    @property
    def vigente(self) -> bool:
        return self.activo and not self.vencido and self.actual <= self.hasta


def error_de_rango(
    rangos: Sequence[RangoNumeracion], configurado: int | None, documento: str
) -> str | None:
    """Explica por qué no se puede emitir con el rango configurado, o ``None`` si se puede.
    Sin rango configurado, el proveedor usa el único vigente."""
    vigentes = [r for r in rangos if r.vigente]
    if configurado is not None:
        if any(r.id == configurado for r in vigentes):
            return None
        return f"El rango {configurado} no existe en Factus o no está vigente para {documento}"
    if len(vigentes) == 1:
        return None
    if not vigentes:
        return f"No hay un rango de numeración vigente para {documento} en Factus"
    return f"Hay varios rangos vigentes para {documento}: indica cuál usar"


@dataclass(frozen=True, slots=True)
class CuentaFacturacion:
    """Credenciales de un conjunto en el proveedor (leídas de Secrets Manager)."""

    modo: ModoFacturacion
    referencia: str
    client_id: str
    client_secret: str
    usuario: str
    contrasena: str
