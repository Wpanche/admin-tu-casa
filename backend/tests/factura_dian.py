"""Construye facturas electrónicas con la estructura del anexo técnico de la DIAN (UBL 2.1)
para las pruebas: el ``Invoice`` y el ``AttachedDocument`` que el proveedor envía por correo,
con la respuesta de validación de la DIAN, y el ZIP que los acompaña.

Los valores los fija cada prueba; aquí solo está la forma del documento.
"""

import hashlib
import io
import zipfile
from dataclasses import dataclass, field
from datetime import date

_ESPACIOS = (
    'xmlns:cac="urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2" '
    'xmlns:cbc="urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2"'
)


@dataclass(frozen=True)
class Factura:
    numero: str
    nit_emisor: str
    nombre_emisor: str
    nit_adquiriente: str
    total: str
    fecha: date
    vence: date | None = None
    iva: str | None = None
    lineas: tuple[str, ...] = ("Servicio",)
    moneda: str = "COP"
    cufe: str = field(default="")

    @property
    def cufe_calculado(self) -> str:
        # El CUFE real es un SHA-384 de los datos de la factura; aquí basta con su forma.
        return self.cufe or hashlib.sha384(f"{self.numero}{self.nit_emisor}".encode()).hexdigest()


def _parte(nit: str, nombre: str) -> str:
    return (
        "<cac:Party><cac:PartyTaxScheme>"
        f"<cbc:RegistrationName>{nombre}</cbc:RegistrationName>"
        f'<cbc:CompanyID schemeAgencyID="195" schemeID="7" schemeName="31">{nit}</cbc:CompanyID>'
        "</cac:PartyTaxScheme></cac:Party>"
    )


def invoice(f: Factura) -> str:
    impuestos = ""
    if f.iva is not None:
        impuestos = (
            f'<cac:TaxTotal><cbc:TaxAmount currencyID="COP">{f.iva}</cbc:TaxAmount>'
            "<cac:TaxSubtotal><cac:TaxCategory><cac:TaxScheme><cbc:ID>01</cbc:ID>"
            "<cbc:Name>IVA</cbc:Name></cac:TaxScheme></cac:TaxCategory></cac:TaxSubtotal>"
            "</cac:TaxTotal>"
        )
    vence = f"<cbc:DueDate>{f.vence.isoformat()}</cbc:DueDate>" if f.vence else ""
    lineas = "".join(
        f"<cac:InvoiceLine><cbc:ID>{i}</cbc:ID><cac:Item><cbc:Description>{texto}"
        "</cbc:Description></cac:Item></cac:InvoiceLine>"
        for i, texto in enumerate(f.lineas, start=1)
    )
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        f'<Invoice xmlns="urn:oasis:names:specification:ubl:schema:xsd:Invoice-2" {_ESPACIOS}>'
        "<cbc:CustomizationID>10</cbc:CustomizationID>"
        f"<cbc:ID>{f.numero}</cbc:ID>"
        f'<cbc:UUID schemeID="1" schemeName="CUFE-SHA384">{f.cufe_calculado}</cbc:UUID>'
        f"<cbc:IssueDate>{f.fecha.isoformat()}</cbc:IssueDate>{vence}"
        "<cbc:InvoiceTypeCode>01</cbc:InvoiceTypeCode>"
        f"<cbc:DocumentCurrencyCode>{f.moneda}</cbc:DocumentCurrencyCode>"
        f"<cac:AccountingSupplierParty>{_parte(f.nit_emisor, f.nombre_emisor)}"
        "</cac:AccountingSupplierParty>"
        f"<cac:AccountingCustomerParty>{_parte(f.nit_adquiriente, 'Conjunto')}"
        "</cac:AccountingCustomerParty>"
        f"{impuestos}"
        "<cac:LegalMonetaryTotal>"
        f'<cbc:PayableAmount currencyID="COP">{f.total}</cbc:PayableAmount>'
        f"</cac:LegalMonetaryTotal>{lineas}</Invoice>"
    )


def _respuesta(codigo: str, cufe: str) -> str:
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<ApplicationResponse xmlns="urn:oasis:names:specification:ubl:schema:xsd:'
        f'ApplicationResponse-2" {_ESPACIOS}><cac:DocumentResponse><cac:Response>'
        f"<cbc:ResponseCode>{codigo}</cbc:ResponseCode></cac:Response>"
        f"<cac:DocumentReference><cbc:UUID>{cufe}</cbc:UUID></cac:DocumentReference>"
        "</cac:DocumentResponse></ApplicationResponse>"
    )


def adjunto(f: Factura, codigo_dian: str | None = "02", cufe_validado: str | None = None) -> bytes:
    """``AttachedDocument`` con la factura y la respuesta de la DIAN en CDATA.

    Sin ``codigo_dian`` no lleva respuesta; ``cufe_validado`` simula una respuesta de otra factura.
    """
    respuesta = (
        ""
        if codigo_dian is None
        else "<cac:ParentDocumentLineReference><cac:DocumentReference>"
        f"<cbc:ID>{f.numero}</cbc:ID>"
        "<cac:Attachment><cac:ExternalReference><cbc:Description><![CDATA["
        f"{_respuesta(codigo_dian, cufe_validado or f.cufe_calculado)}"
        "]]></cbc:Description></cac:ExternalReference></cac:Attachment>"
        "</cac:DocumentReference></cac:ParentDocumentLineReference>"
    )
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<AttachedDocument xmlns="urn:oasis:names:specification:ubl:schema:xsd:'
        f'AttachedDocument-2" {_ESPACIOS}>'
        f"<cbc:ID>{f.numero}</cbc:ID>"
        "<cac:Attachment><cac:ExternalReference><cbc:MimeCode>text/xml</cbc:MimeCode>"
        f"<cbc:Description><![CDATA[{invoice(f)}]]></cbc:Description>"
        "</cac:ExternalReference></cac:Attachment>"
        f"{respuesta}</AttachedDocument>"
    ).encode()


def paquete_zip(xml: bytes, pdf: bytes | None, nombre: str = "factura") -> bytes:
    salida = io.BytesIO()
    with zipfile.ZipFile(salida, "w") as archivo:
        archivo.writestr(f"ad{nombre}.xml", xml)
        if pdf is not None:
            archivo.writestr(f"{nombre}.pdf", pdf)
    return salida.getvalue()
