import re

import pytest

from app.core.errores import DatosInvalidos
from app.domain.texto_enriquecido import a_texto, es_html, limpiar_html, texto_enriquecido


def test_conserva_el_formato_permitido() -> None:
    entrada = (
        "<p>Hola <strong>vecinos</strong>, <em>cursiva</em> y <u>subrayado</u>.</p>"
        "<ul><li>Uno</li><li>Dos</li></ul><ol><li>Primero</li></ol>"
        '<p><a href="https://tucasa.co/x">enlace</a></p>'
    )
    limpio = limpiar_html(entrada)
    for fragmento in (
        "<strong>vecinos</strong>",
        "<em>cursiva</em>",
        "<u>subrayado</u>",
        "<ul>",
        "<ol>",
    ):
        assert fragmento in limpio
    assert 'href="https://tucasa.co/x"' in limpio
    assert 'rel="noopener noreferrer nofollow"' in limpio


@pytest.mark.parametrize(
    "peligroso",
    [
        "<p>a<script>alert(1)</script></p>",
        '<p><img src=x onerror="alert(1)"></p>',
        '<p><a href="javascript:alert(1)">x</a></p>',
        '<p onclick="alert(1)" style="color:red">x</p>',
        "<p><iframe src='https://malo.example'></iframe></p>",
        '<p><a href="jav&#x09;ascript:alert(1)">tab</a></p>',
        '<p><a href="JaVaScRiPt:alert(1)">mayúsculas</a></p>',
        '<p><a href="data:text/html;base64,PHNjcmlwdD5hbGVydCgxKTwvc2NyaXB0Pg==">data</a></p>',
        '<p><a href="vbscript:msgbox(1)">vb</a></p>',
        "<p><svg onload=alert(1)><circle /></svg></p>",
        "<p><math><mtext><table><mglyph><style><img src=x onerror=alert(1)></style></p>",
        '<p><noscript><p title="</noscript><img src=x onerror=alert(1)>"></noscript></p>',
        "<p><style>@import url(https://malo.example/x.css);</style>texto</p>",
        '<table style="background:url(javascript:alert(1))"><tr><td background="javascript:x">'
        "a</td></tr></table>",
        '<p><a href="https://ejemplo.com" onmouseover="alert(1)" target="_self">x</a></p>',
        '<p><form action="https://malo.example"><input name="clave"></form></p>',
        '<p><base href="https://malo.example"><meta http-equiv="refresh" content="0">'
        '<link rel="stylesheet" href="https://malo.example"></p>',
        "<p><!--<img src=x onerror=alert(1)>--></p>",
        '<p class="tc-alinear-centro" style="position:fixed;inset:0" id="x" data-x="1">x</p>',
        "<p>x</p><object data='x.swf'></object><embed src='x.swf'>",
    ],
)
def test_quita_lo_peligroso(peligroso: str) -> None:
    limpio = limpiar_html(peligroso).lower()
    for prohibido in (
        "<script",
        "javascript",
        "vbscript",
        "data:",
        "style",
        "<iframe",
        "<img",
        "<svg",
        "<math",
        "<form",
        "<input",
        "<base",
        "<meta",
        "<link",
        "<object",
        "<embed",
        "<noscript",
        "background",
        "_self",
        " id=",
        "data-",
        "<!--",
    ):
        assert prohibido not in limpio, (prohibido, limpio)
    assert not re.search(r"\son\w+\s*=", limpio), limpio


def test_los_enlaces_abren_en_otra_pestana_sin_acceso_a_la_pagina() -> None:
    limpio = limpiar_html('<p><a href="https://ejemplo.com" target="_self">x</a></p>')
    assert 'target="_blank"' in limpio
    assert 'rel="noopener noreferrer nofollow"' in limpio


def test_conserva_titulos_resaltado_separador_y_alineacion() -> None:
    entrada = (
        '<h2 class="tc-alinear-centro">Asamblea</h2><p class="tc-alinear-justificado otra">'
        "Texto <mark>importante</mark> y <s>tachado</s></p><hr><h4>Notas</h4>"
    )
    limpio = limpiar_html(entrada)
    assert '<h2 class="tc-alinear-centro">Asamblea</h2>' in limpio
    assert '<p class="tc-alinear-justificado">' in limpio
    assert "<mark>importante</mark>" in limpio
    assert "<s>tachado</s>" in limpio
    assert "<hr>" in limpio


def test_conserva_tablas_sin_estilos() -> None:
    entrada = (
        '<table style="min-width: 75px"><colgroup><col style="min-width: 25px"></colgroup>'
        '<tbody><tr><th colspan="1" rowspan="1"><p>Torre</p></th>'
        '<th colspan="2" rowspan="1"><p>Horario</p></th></tr>'
        '<tr><td colspan="1" rowspan="1"><p>1</p></td><td><p>8 a. m.</p></td>'
        "<td><p>12 m.</p></td></tr></tbody></table>"
    )
    limpio = limpiar_html(entrada)
    assert limpio.startswith("<table><tbody><tr><th><p>Torre</p></th>")
    assert '<th colspan="2"><p>Horario</p></th>' in limpio
    assert "style" not in limpio
    assert "colgroup" not in limpio
    assert a_texto(limpio) == "Torre | Horario\n1 | 8 a. m. | 12 m."


def test_texto_plano_pasa_a_parrafos_escapados() -> None:
    assert limpiar_html("Hola <vecinos>\nsegunda línea\n\nOtro párrafo") == (
        "<p>Hola &lt;vecinos&gt;<br>segunda línea</p><p>Otro párrafo</p>"
    )
    assert es_html(limpiar_html("hola"))
    assert not es_html("a < b")


def test_quita_parrafos_vacios_del_final() -> None:
    assert limpiar_html("<p>Hola</p><p></p><p><br></p>") == "<p>Hola</p>"


def test_texto_plano_para_notificaciones() -> None:
    assert a_texto("<p>Hola <strong>A &amp; B</strong></p><ul><li>Uno</li><li>Dos</li></ul>") == (
        "Hola A & B\n• Uno\n• Dos"
    )
    # Un texto anterior, sin formato, queda igual.
    assert a_texto("  a < b  ") == "a < b"


def test_el_largo_cuenta_el_texto_visible() -> None:
    con_formato = "<p><strong>" + "a" * 10 + "</strong></p>"
    assert texto_enriquecido(con_formato, "X", "El texto", 10) == con_formato
    with pytest.raises(DatosInvalidos):
        texto_enriquecido("<p>" + "a" * 11 + "</p>", "X", "El texto", 10)
    with pytest.raises(DatosInvalidos):
        texto_enriquecido("<p><br></p>", "X", "El texto", 10)
