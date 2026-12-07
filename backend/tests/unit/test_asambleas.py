"""Quórum y mayorías de las asambleas (Ley 675, arts. 41, 45 y 46)."""

from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

from app.application.evaluacion_fraude import cargar_casos
from app.domain.asambleas import (
    Asamblea,
    Asistencia,
    ConteoOpcion,
    DatosAsamblea,
    Poder,
    ReglasAsamblea,
    UnidadAsamblea,
    Votacion,
    estado_escaneo,
    fin_plazo_impugnacion,
    normalizar_documento,
    peso_de,
    quorum,
    resultado,
    sumar_meses,
)
from app.domain.enums import (
    Convocatoria,
    EstadoAsamblea,
    EstadoEscaneoPoder,
    EstadoVotacion,
    MayoriaVotacion,
    ModalidadAsamblea,
    Representacion,
    SistemaVotacion,
    TipoAsamblea,
    TipoSenal,
)
from app.domain.fraude import (
    AsambleaRevisada,
    AsistenciaRevisada,
    DatosRevision,
    VotacionRevisada,
    analizar,
)

CASOS = Path(__file__).resolve().parent.parent / "casos_fraude" / "casos.json"
AHORA = datetime(2026, 3, 15, 19, 0, tzinfo=UTC)


def _unidades(*coeficientes: str) -> list[UnidadAsamblea]:
    return [
        UnidadAsamblea(id=uuid4(), etiqueta=str(101 + i), coeficiente=Decimal(c))
        for i, c in enumerate(coeficientes)
    ]


def _presentes(unidades: list[UnidadAsamblea]) -> list[Asistencia]:
    return [
        Asistencia(
            id=uuid4(),
            asamblea_id=uuid4(),
            unidad_id=u.id,
            unidad_etiqueta=u.etiqueta,
            representacion=Representacion.PROPIETARIO,
            poder_id=None,
            usuario_id=None,
            asistente_nombre=None,
            coeficiente=u.coeficiente,
            llegada_en=AHORA,
            retiro_en=None,
        )
        for u in unidades
    ]


def _votacion(mayoria: MayoriaVotacion, *pesos: str) -> Votacion:
    return Votacion(
        id=uuid4(),
        asamblea_id=uuid4(),
        orden=1,
        enunciado="¿Se aprueba?",
        opciones=tuple(f"Opción {i}" for i in range(len(pesos))),
        mayoria=mayoria,
        estado=EstadoVotacion.CERRADA,
        abierta_en=AHORA,
        cerrada_en=AHORA,
        presentes_apertura=None,
        peso_apertura=None,
        presentes_cierre=None,
        peso_cierre=None,
        conteo=tuple(ConteoOpcion(unidades=1, peso=Decimal(p)) for p in pesos),
    )


def test_quorum_deliberatorio_exige_mas_de_la_mitad_del_coeficiente() -> None:
    unidades = _unidades("25", "25", "25", "25")
    mitad = quorum(_presentes(unidades[:2]), unidades)
    assert mitad.porcentaje == Decimal("50.00")
    assert not mitad.deliberatorio
    assert not mitad.permite_decidir(Convocatoria.PRIMERA)
    tres = quorum(_presentes(unidades[:3]), unidades)
    assert tres.deliberatorio
    assert tres.permite_decidir(Convocatoria.PRIMERA)


def test_el_quorum_se_mide_por_coeficiente_aunque_se_vote_por_unidad() -> None:
    unidades = _unidades("60", "20", "20")
    q = quorum(_presentes(unidades[:1]), unidades)
    # Una de tres unidades, pero con el 60 % del coeficiente: hay quórum.
    assert q.deliberatorio
    assert q.peso_presente(SistemaVotacion.UNIDAD) == Decimal(1)
    assert q.peso_total(SistemaVotacion.UNIDAD) == Decimal(3)
    assert q.peso_presente(SistemaVotacion.COEFICIENTE) == Decimal(60)
    assert peso_de(SistemaVotacion.UNIDAD, Decimal("60")) == Decimal(1)


def test_segunda_convocatoria_decide_con_un_numero_plural() -> None:
    unidades = _unidades("10", "10", "80")
    una = quorum(_presentes(unidades[:1]), unidades)
    dos = quorum(_presentes(unidades[:2]), unidades)
    assert not una.permite_decidir(Convocatoria.SEGUNDA)
    assert dos.permite_decidir(Convocatoria.SEGUNDA)
    assert not dos.deliberatorio


def test_mayoria_simple_es_mas_de_la_mitad_de_lo_representado() -> None:
    adoptada = resultado(_votacion(MayoriaVotacion.SIMPLE, "35", "25"), Decimal(60), Decimal(100))
    assert (adoptada.opcion_ganadora, adoptada.decision_adoptada) == (0, True)
    # Con abstenciones, ganar no basta: 30 de 60 presentes no supera la mitad.
    mitad = resultado(_votacion(MayoriaVotacion.SIMPLE, "30", "20"), Decimal(60), Decimal(100))
    assert (mitad.opcion_ganadora, mitad.decision_adoptada) == (0, False)
    assert mitad.umbral == Decimal(30)


def test_mayoria_calificada_es_el_70_por_ciento_del_total() -> None:
    justa = resultado(
        _votacion(MayoriaVotacion.CALIFICADA_70, "70", "10"), Decimal(80), Decimal(100)
    )
    assert justa.decision_adoptada
    corta = resultado(
        _votacion(MayoriaVotacion.CALIFICADA_70, "69.9999", "10"), Decimal(80), Decimal(100)
    )
    assert (corta.opcion_ganadora, corta.decision_adoptada) == (0, False)
    assert corta.base == Decimal(100)


def test_empate_o_sin_votos_no_adopta_decision() -> None:
    empate = resultado(_votacion(MayoriaVotacion.SIMPLE, "40", "40"), Decimal(80), Decimal(100))
    assert (empate.opcion_ganadora, empate.decision_adoptada) == (None, False)
    vacia = resultado(_votacion(MayoriaVotacion.SIMPLE, "0", "0"), Decimal(0), Decimal(100))
    assert (vacia.opcion_ganadora, vacia.decision_adoptada) == (None, False)


def test_segunda_convocatoria_cuenta_personas_distintas_no_unidades() -> None:
    unidades = _unidades("10", "10", "80")
    # La misma persona (un apoderado) representa dos unidades: no es un número plural.
    misma = [replace(a, representante="D:1020304050") for a in _presentes(unidades[:2])]
    una_persona = quorum(misma, unidades)
    assert (una_persona.unidades_presentes, una_persona.representantes) == (2, 1)
    assert not una_persona.permite_decidir(Convocatoria.SEGUNDA)
    otra = replace(_presentes(unidades[2:])[0], representante="U:otra-cuenta")
    assert quorum([*misma, otra], unidades).permite_decidir(Convocatoria.SEGUNDA)


def test_votacion_sin_quorum_al_cierre_no_adopta_decision() -> None:
    sin_quorum = replace(_votacion(MayoriaVotacion.SIMPLE, "35", "5"), sin_quorum_al_cierre=True)
    final = resultado(sin_quorum, Decimal(40), Decimal(100))
    # Hay una opción con más votos, pero no hubo quórum al cerrar.
    assert (final.opcion_ganadora, final.decision_adoptada) == (0, False)


def test_la_base_no_es_menor_que_el_peso_de_los_votos_emitidos() -> None:
    # Votaron 60 y al cerrar quedaban 30 representados (los demás se retiraron).
    simple = resultado(_votacion(MayoriaVotacion.SIMPLE, "20", "40"), Decimal(30), Decimal(100))
    assert simple.base == Decimal(60)
    assert (simple.opcion_ganadora, simple.decision_adoptada) == (1, True)
    # Sin el ajuste, 25 votos superarían la mitad de 30 y la opción 2 parecería adoptada.
    minoria = resultado(
        _votacion(MayoriaVotacion.SIMPLE, "20", "15", "25"), Decimal(30), Decimal(100)
    )
    assert minoria.base == Decimal(60)
    assert (minoria.opcion_ganadora, minoria.decision_adoptada) == (2, False)
    calificada = resultado(
        _votacion(MayoriaVotacion.CALIFICADA_70, "70", "40"), Decimal(110), Decimal(100)
    )
    assert calificada.base == Decimal(110)
    assert not calificada.decision_adoptada


def test_pesos_al_cierre_usan_lo_guardado() -> None:
    votacion = replace(
        _votacion(MayoriaVotacion.SIMPLE, "10"),
        presentes_cierre=3,
        peso_cierre=Decimal("55.5"),
        unidades_total_cierre=8,
        coeficiente_total_cierre=Decimal(100),
    )
    assert votacion.pesos_al_cierre(SistemaVotacion.COEFICIENTE) == (Decimal("55.5"), Decimal(100))
    assert votacion.pesos_al_cierre(SistemaVotacion.UNIDAD) == (Decimal(3), Decimal(8))


def test_el_retiro_por_cierre_no_es_quorum_de_paso() -> None:
    """Al cerrar la asamblea se marca el retiro de todos: no es «llegó y se fue»."""
    parametros, _ = cargar_casos(CASOS.read_text(encoding="utf-8"), CASOS.parent)
    asamblea_id = uuid4()
    abierta = datetime(2026, 11, 10, 19, 0, tzinfo=UTC)
    cerrada = abierta + timedelta(minutes=20)
    llegadas = [abierta - timedelta(minutes=5)] * parametros.min_repeticiones

    def datos(por_cierre: bool) -> DatosRevision:
        return DatosRevision(
            desde=date(2026, 11, 1),
            hasta=date(2026, 11, 30),
            egresos=(),
            pagos=(),
            cobros=(),
            turnos=(),
            umbral_unanimidad=100_000_000,
            asambleas=(
                AsambleaRevisada(
                    id=asamblea_id,
                    fecha=abierta.date(),
                    titulo="Asamblea extraordinaria",
                    asistencias=tuple(
                        AsistenciaRevisada(
                            asamblea_id, llegada, cerrada + timedelta(minutes=1), por_cierre
                        )
                        for llegada in llegadas
                    ),
                    votaciones=(VotacionRevisada(asamblea_id, abierta, cerrada, 1, 0, 0),),
                ),
            ),
        )

    def atipicas(d: DatosRevision) -> list[TipoSenal]:
        return [s.tipo for s in analizar(d, parametros) if s.tipo == TipoSenal.VOTACION_ATIPICA]

    assert atipicas(datos(por_cierre=False)) == [TipoSenal.VOTACION_ATIPICA]
    assert atipicas(datos(por_cierre=True)) == []


def test_documento_normalizado_a_letras_y_numeros() -> None:
    assert normalizar_documento(" 1.020-304 050 ") == "1020304050"
    assert normalizar_documento("pa-12ab") == "PA12AB"


def _asamblea_cerrada(
    cerrada_en: datetime | None, acta_adjuntada_en: datetime | None = None
) -> Asamblea:
    return Asamblea(
        id=uuid4(),
        conjunto_id=uuid4(),
        datos=DatosAsamblea(
            tipo=TipoAsamblea.ORDINARIA,
            modalidad=ModalidadAsamblea.PRESENCIAL,
            titulo="Ordinaria",
            orden_del_dia=("Quórum",),
            fecha_hora=AHORA,
            lugar="Salón",
            enlace_reunion=None,
            sistema_votacion=SistemaVotacion.COEFICIENTE,
            max_poderes=None,
        ),
        convocatoria=Convocatoria.PRIMERA,
        asamblea_previa_id=None,
        estado=EstadoAsamblea.CERRADA if cerrada_en else EstadoAsamblea.EN_CURSO,
        convocada_por_nombre="Administración",
        convocada_en=AHORA - timedelta(days=20),
        iniciada_en=AHORA,
        cerrada_en=cerrada_en,
        motivo_cancelacion=None,
        recordada_en=None,
        acta_archivo_id=uuid4() if acta_adjuntada_en else None,
        reglas=ReglasAsamblea(minutos_tolerancia_quorum=0, anios_retencion_poderes=10),
        acta_adjuntada_en=acta_adjuntada_en,
    )


def _poder(*, en_papel: bool, archivo: bool = True) -> Poder:
    return Poder(
        id=uuid4(),
        asamblea_id=uuid4(),
        unidad_id=uuid4(),
        unidad_etiqueta="T1 101",
        otorgado_por_id=None if en_papel else uuid4(),
        otorgado_por_nombre=None,
        apoderado_usuario_id=None,
        apoderado_nombre="Apoderado",
        apoderado_documento="123456" if archivo else None,
        documento_archivo_id=uuid4() if en_papel and archivo else None,
        registrado_en=AHORA,
        revocado_en=None,
    )


def test_sumar_meses_al_ultimo_dia_del_mes() -> None:
    assert sumar_meses(datetime(2026, 12, 31, 20, tzinfo=UTC), 2) == datetime(
        2027, 2, 28, 20, tzinfo=UTC
    )
    assert sumar_meses(datetime(2027, 12, 31, tzinfo=UTC), 2) == datetime(2028, 2, 29, tzinfo=UTC)
    assert sumar_meses(datetime(2026, 11, 15, tzinfo=UTC), 2) == datetime(2027, 1, 15, tzinfo=UTC)


def test_estado_del_escaneo_segun_el_plazo_de_impugnacion() -> None:
    """Los dos meses corren desde que se adjunta el acta, no desde el cierre."""
    cierre = AHORA + timedelta(hours=3)
    acta = datetime(2026, 4, 2, 10, 0, tzinfo=UTC)
    asamblea = _asamblea_cerrada(cierre, acta)
    fin = fin_plazo_impugnacion(asamblea)
    assert fin == datetime(2026, 6, 2, 10, 0, tzinfo=UTC)
    papel = _poder(en_papel=True)
    assert estado_escaneo(papel, asamblea, fin - timedelta(seconds=1)) == (
        EstadoEscaneoPoder.DISPONIBLE
    )
    assert estado_escaneo(papel, asamblea, fin) == EstadoEscaneoPoder.SOLO_ADMIN
    # Cerrada sin acta: el plazo no ha empezado, aunque pase más de un año del cierre.
    sin_acta = _asamblea_cerrada(cierre)
    assert fin_plazo_impugnacion(sin_acta) is None
    assert estado_escaneo(papel, sin_acta, AHORA + timedelta(days=400)) == (
        EstadoEscaneoPoder.DISPONIBLE
    )
    # Mientras la asamblea no termina tampoco corre el plazo.
    en_curso = _asamblea_cerrada(None)
    assert fin_plazo_impugnacion(en_curso) is None
    assert estado_escaneo(papel, en_curso, AHORA + timedelta(days=400)) == (
        EstadoEscaneoPoder.DISPONIBLE
    )
    assert estado_escaneo(_poder(en_papel=True, archivo=False), asamblea, AHORA) == (
        EstadoEscaneoPoder.ELIMINADO
    )
    assert estado_escaneo(_poder(en_papel=False), asamblea, fin) is None
