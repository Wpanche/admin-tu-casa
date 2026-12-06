"""Lectura de facturas electrónicas de la DIAN y reglas de la radicación (Fase 14)."""

import io
import zipfile
from datetime import date

import pytest

from app.core.errores import DatosInvalidos
from app.domain.radicacion import mismo_nit, nit_base
from app.infrastructure.facturacion.lector_dian import LectorFacturaDian
from tests.factura_dian import Factura, adjunto, invoice, paquete_zip

PDF = b"%PDF-1.4 representacion grafica"
MAX_BYTES = 1_000_000


def _factura(**cambios: object) -> Factura:
    datos: dict[str, object] = {
        "numero": "FE-1024",
        "nit_emisor": "900555111",
        "nombre_emisor": "Jardines del Valle S.A.S.",
        "nit_adquiriente": "901234567",
        "total": "1190000.00",
        "iva": "190000.00",
        "fecha": date(2026, 11, 20),
        "vence": date(2026, 12, 20),
        "lineas": ("Poda de zonas verdes", "Retiro de residuos vegetales", "Poda de zonas verdes"),
    }
    datos.update(cambios)
    return Factura(**datos)  # type: ignore[arg-type]


def _codigo(error: pytest.ExceptionInfo[DatosInvalidos]) -> str:
    return error.value.codigo


def test_nit_sin_digito_de_verificacion() -> None:
    assert nit_base("900555111-2") == "900555111"
    assert nit_base(" 0900.555.111 ") == "900555111"
    assert mismo_nit("900555111-2", "900555111")
    assert not mismo_nit("900555111", "900555112")


def test_lee_el_attached_document_validado_por_la_dian() -> None:
    f = _factura()
    paquete = LectorFacturaDian(MAX_BYTES).leer(adjunto(f))
    leida = paquete.factura
    assert leida.numero == "FE-1024"
    assert leida.cufe == f.cufe_calculado
    assert leida.fecha_emision == date(2026, 11, 20)
    assert leida.fecha_vencimiento == date(2026, 12, 20)
    assert (leida.nit_emisor, leida.nombre_emisor) == ("900555111", "Jardines del Valle S.A.S.")
    assert leida.nit_adquiriente == "901234567"
    assert (leida.valor, leida.iva) == (1_190_000, 190_000)
    # Las descripciones repetidas de las líneas no se duplican en el concepto.
    assert leida.concepto == "Poda de zonas verdes; Retiro de residuos vegetales"
    assert leida.validada_dian
    assert paquete.pdf is None


def test_lee_el_invoice_suelto_con_bom_y_redondea_a_pesos() -> None:
    xml = b"\xef\xbb\xbf\n" + invoice(_factura(total="1000.50", iva=None, vence=None)).encode()
    leida = LectorFacturaDian(MAX_BYTES).leer(xml).factura
    assert (leida.valor, leida.iva, leida.fecha_vencimiento) == (1001, 0, None)
    assert not leida.validada_dian


def test_lee_el_zip_del_correo_con_xml_y_pdf() -> None:
    contenido = paquete_zip(adjunto(_factura()), PDF)
    paquete = LectorFacturaDian(MAX_BYTES).leer(contenido)
    assert paquete.pdf == PDF
    assert paquete.factura.numero == "FE-1024"


def test_rechaza_lo_que_no_es_una_factura_valida() -> None:
    lector = LectorFacturaDian(MAX_BYTES)
    with pytest.raises(DatosInvalidos) as no_validada:
        lector.leer(adjunto(_factura(), codigo_dian="04"))
    assert _codigo(no_validada) == "FACTURA_NO_VALIDADA"
    with pytest.raises(DatosInvalidos) as sin_respuesta:
        lector.leer(adjunto(_factura(), codigo_dian=None))
    assert _codigo(sin_respuesta) == "FACTURA_SIN_VALIDACION_DIAN"
    with pytest.raises(DatosInvalidos) as de_otra:
        lector.leer(adjunto(_factura(), cufe_validado="a" * 96))
    assert _codigo(de_otra) == "FACTURA_NO_VALIDADA"
    with pytest.raises(DatosInvalidos) as dolares:
        lector.leer(invoice(_factura(moneda="USD")).encode())
    assert _codigo(dolares) == "MONEDA_NO_SOPORTADA"
    with pytest.raises(DatosInvalidos) as nota:
        lector.leer(
            b'<CreditNote xmlns="urn:oasis:names:specification:ubl:schema:xsd:CreditNote-2"/>'
        )
    assert _codigo(nota) == "NO_ES_FACTURA"
    with pytest.raises(DatosInvalidos) as cufe:
        lector.leer(invoice(_factura(cufe="abc")).encode())
    assert _codigo(cufe) == "FACTURA_ILEGIBLE"
    with pytest.raises(DatosInvalidos) as pdf:
        lector.leer(PDF)
    assert _codigo(pdf) == "FACTURA_ILEGIBLE"


def test_no_procesa_entidades_ni_dtd() -> None:
    bomba = (
        b'<?xml version="1.0"?><!DOCTYPE r [<!ENTITY a "aaaaaaaaaa">'
        b'<!ENTITY b "&a;&a;&a;&a;&a;&a;&a;&a;&a;&a;">]><r>&b;</r>'
    )
    with pytest.raises(DatosInvalidos) as error:
        LectorFacturaDian(MAX_BYTES).leer(bomba)
    assert _codigo(error) == "FACTURA_ILEGIBLE"


def test_el_zip_debe_traer_un_solo_xml_y_respeta_el_limite() -> None:
    lector = LectorFacturaDian(MAX_BYTES)
    salida = io.BytesIO()
    with zipfile.ZipFile(salida, "w") as archivo:
        archivo.writestr("uno.xml", adjunto(_factura()))
        archivo.writestr("dos.xml", adjunto(_factura(numero="FE-2")))
    with pytest.raises(DatosInvalidos) as dos:
        lector.leer(salida.getvalue())
    assert _codigo(dos) == "FACTURA_ILEGIBLE"

    grande = io.BytesIO()
    with zipfile.ZipFile(grande, "w", compression=zipfile.ZIP_DEFLATED) as archivo:
        archivo.writestr("factura.xml", b"<" + b" " * 2_000)
    with pytest.raises(DatosInvalidos) as limite:
        LectorFacturaDian(1_000).leer(grande.getvalue())
    assert _codigo(limite) == "ARCHIVO_MUY_GRANDE"
