"""Lector de facturas electrónicas de la DIAN (UBL 2.1, anexo técnico de facturación).

Acepta:
- el ``AttachedDocument`` que el proveedor envía por correo, con la factura dentro de
  ``cac:Attachment`` y la respuesta de validación de la DIAN (``ApplicationResponse``);
- el XML ``Invoice`` suelto;
- el ZIP del correo, con el XML y la representación gráfica en PDF.

El XML se procesa con ``defusedxml`` (sin DTD ni entidades) y el ZIP con límites de tamaño y
de cantidad de archivos, porque los sube cualquier proveedor con un enlace.
"""

import io
import re
import zipfile
from collections.abc import Iterable
from datetime import date
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from xml.etree.ElementTree import Element

from defusedxml import DefusedXmlException
from defusedxml.ElementTree import ParseError, fromstring

from app.core.errores import DatosInvalidos
from app.domain.radicacion import FacturaLeida, PaqueteFactura

_CBC = "urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2"
_CAC = "urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2"
_NS = {"cbc": _CBC, "cac": _CAC}
_INVOICE = "{urn:oasis:names:specification:ubl:schema:xsd:Invoice-2}Invoice"
_ATTACHED = "{urn:oasis:names:specification:ubl:schema:xsd:AttachedDocument-2}AttachedDocument"
_RESPUESTA = (
    "{urn:oasis:names:specification:ubl:schema:xsd:ApplicationResponse-2}ApplicationResponse"
)
# Código de la DIAN para «Documento validado».
_VALIDADO = "02"
_IVA = "01"
_CUFE = re.compile(r"^[0-9a-f]{96}$")
_DECLARACION = re.compile(r"^\s*<\?xml[^>]*\?>")
_FIRMA_ZIP = b"PK\x03\x04"
_BOM = b"\xef\xbb\xbf"
_MAX_ARCHIVOS_ZIP = 20
_MAX_CONCEPTO = 500
_MAX_NUMERO = 50


def _invalido(mensaje: str) -> DatosInvalidos:
    return DatosInvalidos("FACTURA_ILEGIBLE", mensaje)


def _parsear(texto: str | bytes) -> Element:
    try:
        return fromstring(texto, forbid_dtd=True)
    except (ParseError, DefusedXmlException) as error:
        raise _invalido("El XML no es válido") from error


def _texto(nodo: Element | None, ruta: str) -> str | None:
    if nodo is None:
        return None
    hallado = nodo.find(ruta, _NS)
    if hallado is None or hallado.text is None:
        return None
    return hallado.text.strip() or None


def _obligatorio(nodo: Element, ruta: str, nombre: str) -> str:
    valor = _texto(nodo, ruta)
    if valor is None:
        raise _invalido(f"La factura no trae {nombre}")
    return valor


def _fecha(valor: str, nombre: str) -> date:
    try:
        return date.fromisoformat(valor[:10])
    except ValueError as error:
        raise _invalido(f"La {nombre} de la factura no es válida") from error


def _pesos(valor: str | None, nombre: str) -> int:
    if valor is None:
        return 0
    try:
        return int(Decimal(valor).quantize(Decimal(1), rounding=ROUND_HALF_UP))
    except InvalidOperation as error:
        raise _invalido(f"El {nombre} de la factura no es un número") from error


def _documento_interno(raiz: Element, etiqueta: str) -> Element | None:
    """Busca, en las descripciones de los adjuntos, el XML incrustado con esa raíz."""
    for descripcion in raiz.iterfind(".//cac:ExternalReference/cbc:Description", _NS):
        contenido = (descripcion.text or "").strip()
        if not contenido.startswith("<"):
            continue
        interno = _parsear(_DECLARACION.sub("", contenido, count=1))
        if interno.tag == etiqueta:
            return interno
    return None


def _validar_respuesta_dian(raiz: Element, cufe: str) -> None:
    """Exige la respuesta de la DIAN con «Documento validado» para el CUFE de esta factura."""
    respuesta = _documento_interno(raiz, _RESPUESTA)
    if respuesta is None:
        raise DatosInvalidos(
            "FACTURA_SIN_VALIDACION_DIAN",
            "El documento no trae la respuesta de validación de la DIAN",
        )
    codigo = _texto(respuesta, "cac:DocumentResponse/cac:Response/cbc:ResponseCode")
    if codigo != _VALIDADO:
        raise DatosInvalidos(
            "FACTURA_NO_VALIDADA", "La DIAN no validó esta factura (revisa la respuesta adjunta)"
        )
    validado = _texto(respuesta, "cac:DocumentResponse/cac:DocumentReference/cbc:UUID")
    if validado is None or validado.lower() != cufe:
        raise DatosInvalidos(
            "FACTURA_NO_VALIDADA",
            "La respuesta de la DIAN adjunta corresponde a otra factura (el CUFE no coincide)",
        )


def _nit(parte: Element | None, nombre: str) -> tuple[str, str | None]:
    if parte is None:
        raise _invalido(f"La factura no trae el {nombre}")
    for ruta in ("cac:PartyTaxScheme", "cac:PartyLegalEntity"):
        nit = _texto(parte, f"{ruta}/cbc:CompanyID")
        if nit is not None:
            return nit, _texto(parte, f"{ruta}/cbc:RegistrationName")
    raise _invalido(f"La factura no trae el NIT del {nombre}")


def _iva(factura: Element) -> int:
    total = 0
    for impuesto in factura.findall("cac:TaxTotal", _NS):
        esquemas = {
            _texto(s, "cac:TaxCategory/cac:TaxScheme/cbc:ID")
            for s in impuesto.findall("cac:TaxSubtotal", _NS)
        }
        if _IVA in esquemas:
            total += _pesos(_texto(impuesto, "cbc:TaxAmount"), "IVA")
    return total


def _concepto(factura: Element, numero: str) -> str:
    vistos: list[str] = []
    for linea in factura.findall("cac:InvoiceLine", _NS):
        descripcion = " ".join((_texto(linea, "cac:Item/cbc:Description") or "").split())
        if descripcion and descripcion not in vistos:
            vistos.append(descripcion)
    texto = "; ".join(vistos) or _texto(factura, "cbc:Note") or f"Factura {numero}"
    return texto if len(texto) <= _MAX_CONCEPTO else texto[: _MAX_CONCEPTO - 1] + "…"


def leer_factura(xml: bytes) -> FacturaLeida:
    raiz = _parsear(xml)
    adjunto = raiz if raiz.tag == _ATTACHED else None
    if adjunto is not None:
        factura = _documento_interno(adjunto, _INVOICE)
        if factura is None:
            raise DatosInvalidos("NO_ES_FACTURA", "El documento adjunto no es una factura de venta")
    elif raiz.tag == _INVOICE:
        factura = raiz
    else:
        raise DatosInvalidos(
            "NO_ES_FACTURA",
            "El XML no es una factura electrónica de venta (las notas crédito y débito no se "
            "radican)",
        )

    moneda = _texto(factura, "cbc:DocumentCurrencyCode")
    if moneda is not None and moneda != "COP":
        raise DatosInvalidos("MONEDA_NO_SOPORTADA", f"La factura está en {moneda}, no en pesos")
    numero = _obligatorio(factura, "cbc:ID", "número")
    if len(numero) > _MAX_NUMERO:
        raise _invalido("El número de la factura es demasiado largo")
    cufe = _obligatorio(factura, "cbc:UUID", "CUFE").lower()
    if not _CUFE.match(cufe):
        raise _invalido("El CUFE de la factura no tiene el formato de la DIAN")
    if adjunto is not None:
        _validar_respuesta_dian(adjunto, cufe)
    emision = _fecha(_obligatorio(factura, "cbc:IssueDate", "fecha de emisión"), "fecha")
    vence_texto = _texto(factura, "cbc:DueDate") or _texto(
        factura, "cac:PaymentMeans/cbc:PaymentDueDate"
    )
    vence = _fecha(vence_texto, "fecha de vencimiento") if vence_texto else None
    if vence is not None and vence < emision:
        vence = None
    nit_emisor, nombre_emisor = _nit(
        factura.find("cac:AccountingSupplierParty/cac:Party", _NS), "emisor"
    )
    nit_adquiriente, _ = _nit(
        factura.find("cac:AccountingCustomerParty/cac:Party", _NS), "adquiriente"
    )
    valor = _pesos(_texto(factura, "cac:LegalMonetaryTotal/cbc:PayableAmount"), "total")
    if valor <= 0:
        raise _invalido("La factura no trae un total a pagar mayor que cero")
    iva = min(_iva(factura), valor - 1)
    return FacturaLeida(
        numero=numero,
        cufe=cufe,
        fecha_emision=emision,
        fecha_vencimiento=vence,
        nit_emisor=nit_emisor,
        nombre_emisor=nombre_emisor or nit_emisor,
        nit_adquiriente=nit_adquiriente,
        valor=valor,
        iva=iva,
        concepto=_concepto(factura, numero),
        validada_dian=adjunto is not None,
    )


def _miembros(archivo: zipfile.ZipFile) -> Iterable[zipfile.ZipInfo]:
    miembros = archivo.infolist()
    if len(miembros) > _MAX_ARCHIVOS_ZIP:
        raise _invalido("El ZIP tiene demasiados archivos")
    for miembro in miembros:
        nombre = miembro.filename.rsplit("/", 1)[-1]
        if miembro.is_dir() or nombre.startswith(".") or miembro.filename.startswith("__MACOSX"):
            continue
        yield miembro


class LectorFacturaDian:
    def __init__(self, max_bytes: int) -> None:
        self._max_bytes = max_bytes

    def _extraer(self, archivo: zipfile.ZipFile, miembro: zipfile.ZipInfo) -> bytes:
        if miembro.file_size > self._max_bytes:
            raise DatosInvalidos("ARCHIVO_MUY_GRANDE", "Un archivo del ZIP es demasiado grande")
        with archivo.open(miembro) as origen:
            contenido = origen.read(self._max_bytes + 1)
        if len(contenido) > self._max_bytes:
            raise DatosInvalidos("ARCHIVO_MUY_GRANDE", "Un archivo del ZIP es demasiado grande")
        return contenido

    def _desempacar(self, contenido: bytes) -> tuple[bytes, bytes | None]:
        try:
            archivo = zipfile.ZipFile(io.BytesIO(contenido))
        except zipfile.BadZipFile as error:
            raise _invalido("El ZIP está dañado") from error
        with archivo:
            xmls: list[zipfile.ZipInfo] = []
            pdfs: list[zipfile.ZipInfo] = []
            for miembro in _miembros(archivo):
                extension = miembro.filename.lower().rsplit(".", 1)[-1]
                if extension == "xml":
                    xmls.append(miembro)
                elif extension == "pdf":
                    pdfs.append(miembro)
            if len(xmls) != 1:
                raise _invalido("El ZIP debe traer exactamente un XML de factura")
            try:
                xml = self._extraer(archivo, xmls[0])
                pdf = self._extraer(archivo, pdfs[0]) if len(pdfs) == 1 else None
            except (zipfile.BadZipFile, RuntimeError, NotImplementedError) as error:
                raise _invalido("No se pudo descomprimir el ZIP") from error
        return xml, pdf

    def leer(self, contenido: bytes) -> PaqueteFactura:
        if contenido.startswith(_FIRMA_ZIP):
            xml, pdf = self._desempacar(contenido)
        else:
            xml, pdf = contenido, None
        xml = xml.removeprefix(_BOM).lstrip()
        if not xml.startswith(b"<"):
            raise _invalido("El archivo no es un XML ni un ZIP de factura electrónica")
        return PaqueteFactura(xml=xml, pdf=pdf, factura=leer_factura(xml))
