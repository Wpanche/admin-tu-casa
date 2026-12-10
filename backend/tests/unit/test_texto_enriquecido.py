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
    ],
)
def test_quita_lo_peligroso(peligroso: str) -> None:
    limpio = limpiar_html(peligroso)
    for prohibido in ("script", "onerror", "javascript:", "onclick", "style", "iframe", "<img"):
        assert prohibido not in limpio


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
