"""Evaluación del motor de fraude con un conjunto de casos (fraudes simulados y casos normales).

Los casos y los parámetros los escribe quien evalúa en un archivo JSON; el código no trae
ninguno. Cada caso describe los registros de un periodo con referencias legibles ("a", "b"...)
que aquí se convierten en identificadores. Mide:

- aciertos: casos de fraude en los que aparecen todas las señales esperadas;
- falsas alarmas: casos normales con alguna señal, y señales no esperadas en los de fraude.

Con ``analizador`` (``--con-ia`` en la CLI) los egresos que tengan ``soporteArchivo`` se envían
al modelo real con su archivo; sin él, los casos marcados ``requiereIa`` no se evalúan.
"""

import hashlib
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any
from uuid import NAMESPACE_URL, UUID, uuid5

from app.application.fraude import TrabajoRevision, analizar_revision
from app.domain.enums import EstadoRevisionIA, FrecuenciaRevision, TipoSenal
from app.domain.fraude import (
    TIPO_PDF,
    ArchivoRevisado,
    AsambleaRevisada,
    AsistenciaRevisada,
    CambioRevisado,
    CobroRevisado,
    ContratoRevisado,
    DatosRevision,
    EgresoRevisado,
    HabilitacionIA,
    MovimientoRevisado,
    PagoRevisado,
    ParametrosRevision,
    PoderRevisado,
    PresupuestoCategoria,
    RadicadoRevisado,
    RevisionIA,
    TurnoCajaRevisado,
    VotacionRevisada,
    analizar,
    problema_parametros,
)
from app.domain.puertos_fraude import AnalizadorIA

_SIN_ARCHIVO = "application/octet-stream"
_TIPOS_POR_EXTENSION = {".pdf": TIPO_PDF, ".png": "image/png", ".jpg": "image/jpeg"}


@dataclass(frozen=True, slots=True)
class CasoEvaluacion:
    nombre: str
    fraude: bool
    esperadas: frozenset[TipoSenal]
    requiere_ia: bool
    datos: DatosRevision
    # Llave del soporte -> ruta local del archivo (solo para la evaluación con IA).
    archivos: Mapping[str, Path]


@dataclass(frozen=True, slots=True)
class ResultadoCaso:
    nombre: str
    fraude: bool
    esperadas: frozenset[TipoSenal]
    detectadas: frozenset[TipoSenal]
    error: str | None

    @property
    def acierto(self) -> bool:
        return self.fraude and self.esperadas <= self.detectadas

    @property
    def inesperadas(self) -> frozenset[TipoSenal]:
        return self.detectadas - self.esperadas


@dataclass(frozen=True, slots=True)
class Metricas:
    resultados: tuple[ResultadoCaso, ...]
    omitidos: tuple[str, ...]

    @property
    def fraudes(self) -> int:
        return sum(r.fraude for r in self.resultados)

    @property
    def aciertos(self) -> int:
        return sum(r.acierto for r in self.resultados)

    @property
    def normales(self) -> int:
        return sum(not r.fraude for r in self.resultados)

    @property
    def falsas_alarmas(self) -> int:
        """Casos normales con alguna señal."""
        return sum(not r.fraude and bool(r.detectadas) for r in self.resultados)

    @property
    def senales_inesperadas(self) -> int:
        return sum(len(r.inesperadas) for r in self.resultados if r.fraude)

    def como_dict(self) -> dict[str, object]:
        return {
            "fraudes": self.fraudes,
            "aciertos": self.aciertos,
            "tasaAciertos": _tasa(self.aciertos, self.fraudes),
            "normales": self.normales,
            "falsasAlarmas": self.falsas_alarmas,
            "tasaFalsasAlarmas": _tasa(self.falsas_alarmas, self.normales),
            "senalesInesperadasEnFraudes": self.senales_inesperadas,
            "omitidos": list(self.omitidos),
            "casos": [
                {
                    "nombre": r.nombre,
                    "fraude": r.fraude,
                    "esperadas": sorted(r.esperadas),
                    "detectadas": sorted(r.detectadas),
                    "error": r.error,
                }
                for r in self.resultados
            ],
        }


def _tasa(parte: int, total: int) -> str | None:
    return str((Decimal(parte) / Decimal(total)).quantize(Decimal("0.001"))) if total else None


# -- lectura del archivo de casos ----------------------------------------------------------------


class _Ids:
    """Convierte las referencias legibles del caso en UUID estables (por caso y referencia)."""

    def __init__(self, caso: str) -> None:
        self._caso = caso

    def __call__(self, referencia: str) -> UUID:
        return uuid5(NAMESPACE_URL, f"caso:{self._caso}/{referencia}")


def _fecha(valor: Any) -> date:
    return date.fromisoformat(str(valor))


def _fecha_opcional(valor: Any) -> date | None:
    return None if valor is None else _fecha(valor)


def _archivo(ids: _Ids, referencia: str, ruta: Path | None) -> ArchivoRevisado:
    """El hash identifica el contenido: dos egresos con la misma referencia de soporte
    comparten archivo. Solo los que tienen archivo (y tipo legible) se envían a la IA."""
    tipo = _TIPOS_POR_EXTENSION.get(ruta.suffix.lower(), _SIN_ARCHIVO) if ruta else _SIN_ARCHIVO
    return ArchivoRevisado(
        id=ids(f"archivo/{referencia}"),
        llave=f"evaluacion/{referencia}",
        tipo_contenido=tipo,
        hash_sha256=hashlib.sha256(referencia.encode()).hexdigest(),
    )


def _egreso(
    ids: _Ids, e: Mapping[str, Any], base: Path, archivos: dict[str, Path]
) -> EgresoRevisado:
    fecha = _fecha(e["fecha"])
    ruta = base / e["soporteArchivo"] if e.get("soporteArchivo") else None
    soporte = _archivo(ids, str(e["soporte"]), ruta)
    if ruta is not None:
        archivos[soporte.llave] = ruta
    comprobante = (
        _archivo(ids, str(e["comprobante"]), None) if e.get("comprobante") is not None else None
    )
    return EgresoRevisado(
        id=ids(f"egreso/{e['ref']}"),
        anio=fecha.year,
        numero=int(e.get("numero", 0)),
        fecha=fecha,
        categoria_id=ids(f"categoria/{e['categoria']}"),
        categoria=str(e["categoria"]),
        proveedor_id=ids(f"proveedor/{e['proveedor']}"),
        proveedor_nit=str(e.get("proveedorNit", e["proveedor"])),
        proveedor_creado_en=_fecha(e["proveedorCreadoEn"]),
        descripcion=str(e.get("descripcion", "")),
        valor=int(e["valor"]),
        medio_pago=str(e.get("medioPago", "TRANSFERENCIA")),
        estado=str(e["estado"]),
        urgente=bool(e.get("urgente", False)),
        fecha_pago=_fecha_opcional(e.get("fechaPago")),
        soporte=soporte,
        comprobante=comprobante,
        anulado_por_id=ids(f"persona/{e['anuladoPor']}") if e.get("anuladoPor") else None,
        anulado_en=_fecha_opcional(e.get("anuladoEn")),
    )


def _pago(ids: _Ids, p: Mapping[str, Any]) -> PagoRevisado:
    return PagoRevisado(
        id=ids(f"pago/{p['ref']}"),
        fecha_pago=_fecha(p["fechaPago"]),
        monto=int(p["monto"]),
        canal=str(p["canal"]),
        estado=str(p["estado"]),
        movimiento_bancario_id=ids(f"movimiento/{p['ref']}") if p.get("conMovimiento") else None,
        resuelto_por_id=ids(f"persona/{p['resueltoPor']}") if p.get("resueltoPor") else None,
        resuelto_en=_fecha_opcional(p.get("resueltoEn")),
    )


def _cobro(ids: _Ids, c: Mapping[str, Any]) -> CobroRevisado:
    return CobroRevisado(
        id=ids(f"cobro/{c['ref']}"),
        fecha=_fecha(c["fecha"]),
        valor_calculado=int(c["valor"]),
        estado=str(c["estado"]),
        placa=c.get("placa"),
        resuelto_por_id=ids(f"persona/{c['resueltoPor']}") if c.get("resueltoPor") else None,
    )


def _turno(ids: _Ids, t: Mapping[str, Any]) -> TurnoCajaRevisado:
    return TurnoCajaRevisado(
        id=ids(f"turno/{t['ref']}"),
        guarda_id=ids(f"persona/{t['guarda']}"),
        cierre=_fecha(t["cierre"]),
        diferencia=int(t["diferencia"]),
        efectivo_entregado=int(t.get("efectivoEntregado", 0)),
    )


def _radicado(ids: _Ids, r: Mapping[str, Any]) -> RadicadoRevisado:
    return RadicadoRevisado(
        id=ids(f"radicado/{r['ref']}"),
        proveedor_id=ids(f"proveedor/{r['proveedor']}"),
        tipo=str(r.get("tipo", "FACTURA_ELECTRONICA")),
        numero=str(r["numero"]),
        fecha_emision=_fecha(r["fechaEmision"]),
        valor=int(r["valor"]),
        concepto=str(r.get("concepto", "")),
        estado=str(r.get("estado", "EN_EGRESO" if r.get("egreso") else "RADICADO")),
        egreso_id=ids(f"egreso/{r['egreso']}") if r.get("egreso") else None,
        documento=_archivo(ids, str(r["documento"]), None),
        xml=_archivo(ids, str(r["xml"]), None) if r.get("xml") else None,
    )


def _contrato(ids: _Ids, c: Mapping[str, Any]) -> ContratoRevisado:
    return ContratoRevisado(
        id=ids(f"contrato/{c['ref']}"),
        proveedor_id=ids(f"proveedor/{c['proveedor']}"),
        proveedor_nit=str(c.get("proveedorNit", c["proveedor"])),
        valor_mensual=int(c["valorMensual"]) if c.get("valorMensual") is not None else None,
        inicio=_fecha(c["inicio"]),
        fin=_fecha(c["fin"]),
        cotizaciones=int(c["cotizaciones"]) if c.get("cotizaciones") is not None else None,
        creado_en=_fecha(c["creadoEn"]),
    )


def _presupuesto(ids: _Ids, p: Mapping[str, Any]) -> PresupuestoCategoria:
    return PresupuestoCategoria(
        categoria_id=ids(f"categoria/{p['categoria']}"),
        categoria=str(p["categoria"]),
        valor_anual=int(p["valorAnual"]),
        ejecutado=int(p["ejecutado"]),
    )


def _movimiento(ids: _Ids, m: Mapping[str, Any]) -> MovimientoRevisado:
    return MovimientoRevisado(
        id=ids(f"movimiento/{m['ref']}"), fecha=_fecha(m["fecha"]), valor=int(m["valor"])
    )


def _cambio(ids: _Ids, c: Mapping[str, Any]) -> CambioRevisado:
    return CambioRevisado(
        id=ids(f"cambio/{c['ref']}"),
        aplicado_en=_fecha(c["aplicadoEn"]),
        secciones=tuple(str(x) for x in c["secciones"]),
        parametros=tuple(str(x) for x in c.get("parametros", [])),
        titular_recaudo_distinto=bool(c.get("titularRecaudoDistinto", False)),
    )


def _momento(valor: Any) -> datetime:
    return datetime.fromisoformat(str(valor))


def _asamblea(ids: _Ids, a: Mapping[str, Any]) -> AsambleaRevisada:
    asamblea_id = ids(f"asamblea/{a['ref']}")
    return AsambleaRevisada(
        id=asamblea_id,
        fecha=_fecha(a["fecha"]),
        titulo=str(a.get("titulo", "Asamblea")),
        poderes=tuple(
            PoderRevisado(asamblea_id, str(p["apoderado"]), bool(p.get("allegado", False)))
            for p in a.get("poderes", [])
        ),
        asistencias=tuple(
            AsistenciaRevisada(
                asamblea_id,
                _momento(x["llegada"]),
                _momento(x["retiro"]) if x.get("retiro") else None,
            )
            for x in a.get("asistencias", [])
        ),
        votaciones=tuple(
            VotacionRevisada(
                asamblea_id,
                _momento(v["abiertaEn"]),
                _momento(v["cerradaEn"]) if v.get("cerradaEn") else None,
                int(v["votos"]),
                int(v.get("votosMesa", 0)),
                int(v.get("votosMesaUnaPersona", 0)),
            )
            for v in a.get("votaciones", [])
        ),
    )


def parametros_de(datos: Mapping[str, Any]) -> ParametrosRevision:
    parametros = ParametrosRevision(
        dias_historial=int(datos["diasHistorial"]),
        factor_desviacion=Decimal(str(datos["factorDesviacion"])),
        pct_bajo_umbral=int(datos["pctBajoUmbral"]),
        dias_proveedor_nuevo=int(datos["diasProveedorNuevo"]),
        min_repeticiones=int(datos["minRepeticiones"]),
        pct_concentracion=int(datos["pctConcentracion"]),
        dias_sin_movimiento=int(datos["diasSinMovimiento"]),
        max_documentos_ia=int(datos["maxDocumentosIa"]),
        pct_sobrecosto=int(datos["pctSobrecosto"]),
        min_cotizaciones=int(datos["minCotizaciones"]),
    )
    problema = problema_parametros(parametros)
    if problema:
        raise ValueError(problema)
    return parametros


def cargar_casos(texto: str, base: Path) -> tuple[ParametrosRevision, list[CasoEvaluacion]]:
    """``base`` es la carpeta desde la que se resuelven los ``soporteArchivo``."""
    contenido = json.loads(texto)
    parametros = parametros_de(contenido["parametros"])
    casos = []
    for c in contenido["casos"]:
        ids = _Ids(str(c["nombre"]))
        archivos: dict[str, Path] = {}
        datos = DatosRevision(
            desde=_fecha(c["desde"]),
            hasta=_fecha(c["hasta"]),
            egresos=tuple(_egreso(ids, e, base, archivos) for e in c.get("egresos", [])),
            pagos=tuple(_pago(ids, p) for p in c.get("pagos", [])),
            cobros=tuple(_cobro(ids, x) for x in c.get("cobros", [])),
            turnos=tuple(_turno(ids, t) for t in c.get("turnos", [])),
            umbral_unanimidad=int(c["umbralUnanimidad"]),
            radicados=tuple(_radicado(ids, r) for r in c.get("radicados", [])),
            contratos=tuple(_contrato(ids, x) for x in c.get("contratos", [])),
            presupuesto=tuple(_presupuesto(ids, x) for x in c.get("presupuesto", [])),
            creditos_sin_conciliar=tuple(
                _movimiento(ids, m) for m in c.get("creditosSinConciliar", [])
            ),
            cambios=tuple(_cambio(ids, x) for x in c.get("cambios", [])),
            proveedores_vinculados=frozenset(
                ids(f"proveedor/{x}") for x in c.get("proveedoresVinculados", [])
            ),
            asambleas=tuple(_asamblea(ids, a) for a in c.get("asambleas", [])),
        )
        casos.append(
            CasoEvaluacion(
                nombre=str(c["nombre"]),
                fraude=bool(c["fraude"]),
                esperadas=frozenset(TipoSenal(t) for t in c.get("esperadas", [])),
                requiere_ia=bool(c.get("requiereIa", False)),
                datos=datos,
                archivos=archivos,
            )
        )
    return parametros, casos


# -- evaluación -------------------------------------------------------------------------------


class _AlmacenLocal:
    """Lee los soportes de la evaluación desde el disco."""

    def __init__(self, archivos: Mapping[str, Path]) -> None:
        self._archivos = archivos

    async def leer(self, llave: str) -> bytes:
        return self._archivos[llave].read_bytes()


def _trabajo(
    caso: CasoEvaluacion, parametros: ParametrosRevision, limite: Decimal
) -> TrabajoRevision:
    ahora = datetime.now(UTC)
    conjunto = uuid5(NAMESPACE_URL, f"caso:{caso.nombre}")
    habilitacion = HabilitacionIA(
        conjunto_id=conjunto,
        conjunto_nombre=caso.nombre,
        habilitada=True,
        habilitada_por_id=conjunto,
        habilitada_en=ahora,
        motivo="Evaluación",
        limite_mensual_usd=limite,
        frecuencia=FrecuenciaRevision.MENSUAL,
        parametros=parametros,
        deshabilitada_en=None,
        motivo_deshabilitacion=None,
    )
    revision = RevisionIA(
        id=conjunto,
        conjunto_id=conjunto,
        conjunto_nombre=caso.nombre,
        periodo_desde=caso.datos.desde,
        periodo_hasta=caso.datos.hasta,
        estado=EstadoRevisionIA.EN_PROCESO,
        manual=True,
        registros_revisados=0,
        documentos_leidos=0,
        tokens_entrada=0,
        tokens_salida=0,
        costo_estimado_usd=Decimal(0),
        version_reglas=None,
        version_prompt=None,
        modelo=None,
        limite_alcanzado=False,
        error=None,
        intentos=1,
        senales=0,
        encolada_en=ahora,
        iniciada_en=ahora,
        terminada_en=None,
    )
    return TrabajoRevision(revision, habilitacion, caso.datos, Decimal(0))


async def evaluar(
    parametros: ParametrosRevision,
    casos: Sequence[CasoEvaluacion],
    analizador: AnalizadorIA | None = None,
    limite_usd: Decimal | None = None,
) -> Metricas:
    """Sin analizador evalúa reglas y estadística. Con analizador, cada caso pasa por el mismo
    flujo del worker (incluida la IA, hasta ``limite_usd`` por caso)."""
    if analizador is not None and limite_usd is None:
        raise ValueError("Con IA indica el límite de costo por caso")
    resultados = []
    omitidos = []
    for caso in casos:
        if caso.requiere_ia and analizador is None:
            omitidos.append(caso.nombre)
            continue
        error = None
        if analizador is None:
            senales = analizar(caso.datos, parametros)
        else:
            _, resultado = await analizar_revision(
                _trabajo(caso, parametros, limite_usd or Decimal(0)),
                analizador,
                _AlmacenLocal(caso.archivos),
            )
            senales = list(resultado.senales)
            error = resultado.error
        resultados.append(
            ResultadoCaso(
                nombre=caso.nombre,
                fraude=caso.fraude,
                esperadas=caso.esperadas,
                detectadas=frozenset(s.tipo for s in senales),
                error=error,
            )
        )
    return Metricas(tuple(resultados), tuple(omitidos))
