"""Motor de fraude: periodos, salida del modelo, costo y el conjunto de casos de evaluación
(fraudes simulados y casos normales)."""

import json
from dataclasses import replace
from datetime import date
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

import pytest

from app.application.evaluacion_fraude import cargar_casos, evaluar
from app.domain.enums import FrecuenciaRevision, OrigenSenal, TipoSenal
from app.domain.fraude import (
    Seudonimos,
    contexto_para_ia,
    costo_usd,
    datos_del_contexto,
    periodo_a_revisar,
    problema_parametros,
    validar_respuesta_ia,
)
from app.domain.puertos_fraude import ErrorIA, RespuestaIA
from tests.dobles import AnalizadorIAEnMemoria

CASOS = Path(__file__).resolve().parent.parent / "casos_fraude" / "casos.json"


def test_periodo_semanal_y_mensual() -> None:
    # Miércoles 2 de diciembre de 2026: la semana anterior va del lunes 23 al domingo 29.
    assert periodo_a_revisar(FrecuenciaRevision.SEMANAL, date(2026, 12, 2)) == (
        date(2026, 11, 23),
        date(2026, 11, 29),
    )
    # Un lunes revisa la semana que terminó el día anterior.
    assert periodo_a_revisar(FrecuenciaRevision.SEMANAL, date(2026, 11, 30)) == (
        date(2026, 11, 23),
        date(2026, 11, 29),
    )
    assert periodo_a_revisar(FrecuenciaRevision.MENSUAL, date(2026, 12, 3)) == (
        date(2026, 11, 1),
        date(2026, 11, 30),
    )
    assert periodo_a_revisar(FrecuenciaRevision.MENSUAL, date(2027, 1, 1)) == (
        date(2026, 12, 1),
        date(2026, 12, 31),
    )


def test_respuesta_del_modelo_se_valida() -> None:
    s = Seudonimos()
    real = uuid4()
    referencia = s.de(real)
    assert s.de(real) == referencia
    base = {
        "tipo": "FACTURA_POSTERIOR_AL_PAGO",
        "severidad": "MEDIA",
        "confianza": 0.666,
        "explicacion": "  La factura es del 20 de mayo y el pago del 10.  ",
        "referencias": [referencia, "E404"],
    }
    descartadas = [
        {**base, "referencias": ["E404"]},  # solo referencias que no se enviaron
        {**base, "tipo": "SOPORTE_REPETIDO"},  # tipo que no es de la IA
        {**base, "confianza": 1.5},
        {**base, "explicacion": "   "},
        {**base, "severidad": "GRAVISIMA"},
        "no es un objeto",
    ]
    senales = validar_respuesta_ia(json.dumps({"senales": [base, *descartadas]}), s)
    assert len(senales) == 1
    senal = senales[0]
    assert senal.origen == OrigenSenal.IA
    assert senal.tipo == TipoSenal.FACTURA_POSTERIOR_AL_PAGO
    assert senal.confianza == Decimal("0.67")
    assert senal.explicacion == "La factura es del 20 de mayo y el pago del 10."
    assert [e.id for e in senal.evidencias] == [real]
    with pytest.raises(ValueError, match="JSON"):
        validar_respuesta_ia("no es json", s)
    with pytest.raises(ValueError, match="esquema"):
        validar_respuesta_ia(json.dumps({"otra": []}), s)


def test_costo_con_precios_por_millon() -> None:
    assert costo_usd(1_000_000, 0, Decimal("3"), Decimal("15")) == Decimal("3.000000")
    assert costo_usd(7_000, 700, Decimal("3"), Decimal("15")) == Decimal("0.031500")


def test_parametros_fuera_de_rango() -> None:
    parametros, _ = cargar_casos(CASOS.read_text(encoding="utf-8"), CASOS.parent)
    assert problema_parametros(parametros) is None
    problema = problema_parametros(replace(parametros, min_repeticiones=1))
    assert problema is not None
    assert "repeticiones" in problema


def test_contexto_para_ia_no_lleva_identificadores_reales() -> None:
    _, casos = cargar_casos(CASOS.read_text(encoding="utf-8"), CASOS.parent)
    datos = casos[0].datos
    caso = datos.egresos_periodo[0]
    contexto = contexto_para_ia(caso, datos, [], Seudonimos(), 10)
    assert str(caso.id) not in contexto
    assert str(caso.proveedor_id) not in contexto
    # Los datos van delimitados (antes eran el JSON suelto).
    egreso = datos_del_contexto(contexto)["egreso"]
    assert egreso["ref"] == "E1"
    assert egreso["proveedor"] == "P1"


async def test_conjunto_de_casos_aciertos_y_falsas_alarmas() -> None:
    parametros, casos = cargar_casos(CASOS.read_text(encoding="utf-8"), CASOS.parent)
    metricas = await evaluar(parametros, casos)
    assert metricas.fraudes >= 10
    assert metricas.normales >= 8
    fallidos = [r.nombre for r in metricas.resultados if r.fraude and not r.acierto]
    assert fallidos == []
    assert metricas.falsas_alarmas == 0
    assert metricas.senales_inesperadas == 0
    resumen = metricas.como_dict()
    assert resumen["tasaAciertos"] == "1.000"
    assert resumen["tasaFalsasAlarmas"] == "0.000"


async def test_evaluacion_con_ia_lee_los_soportes(tmp_path: Path) -> None:
    contenido = json.loads(CASOS.read_text(encoding="utf-8"))
    normal = next(c for c in contenido["casos"] if c["nombre"] == "periodo sin novedades")
    factura = tmp_path / "factura.pdf"
    factura.write_bytes(b"%PDF-1.4 factura de 8.500.000 del 20/05/2026")
    con_soporte = {
        **normal,
        "nombre": "factura que no coincide con el egreso",
        "fraude": True,
        "requiereIa": True,
        "esperadas": ["SOPORTE_NO_COINCIDE"],
        "egresos": [
            {**e, "soporteArchivo": "factura.pdf"} if e["ref"] == "vig-p" else e
            for e in normal["egresos"]
        ],
    }
    archivo = tmp_path / "casos.json"
    archivo.write_text(
        json.dumps({"parametros": contenido["parametros"], "casos": [con_soporte]}),
        encoding="utf-8",
    )
    parametros, casos = cargar_casos(archivo.read_text(encoding="utf-8"), tmp_path)

    sin_ia = await evaluar(parametros, casos)
    assert sin_ia.omitidos == ("factura que no coincide con el egreso",)

    analizador = AnalizadorIAEnMemoria(Decimal("3"), Decimal("15"))
    respuesta = {
        "senales": [
            {
                "tipo": "SOPORTE_NO_COINCIDE",
                "severidad": "ALTA",
                "confianza": 0.9,
                "explicacion": "La factura es por 8.500.000 y el egreso por 8.000.000.",
                "referencias": ["E1"],
            }
        ]
    }
    analizador.programadas = [RespuestaIA(json.dumps(respuesta), 3_000, 300, "end_turn")]
    with pytest.raises(ValueError, match="límite"):
        await evaluar(parametros, casos, analizador)
    metricas = await evaluar(parametros, casos, analizador, Decimal("1"))
    assert metricas.aciertos == 1
    assert analizador.llamadas[0].documentos[0].contenido == factura.read_bytes()

    # Si la IA falla, el caso queda con el error y sin la señal de la IA.
    analizador.programadas = [ErrorIA("sin respuesta")]
    fallida = await evaluar(parametros, casos, analizador, Decimal("1"))
    assert fallida.aciertos == 0
    assert fallida.resultados[0].error == "sin respuesta"
