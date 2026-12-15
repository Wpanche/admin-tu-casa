"""Libro contable neutro de un mes: los asientos que el contador importa a su software.

Las operaciones del sistema (cuentas de cobro, intereses, pagos, cobros de parqueadero,
reservas y egresos) llegan como ``HechoContable`` y se convierten en asientos con partida
doble usando los mapeos al PUC que configuró el conjunto. No hay cuentas por defecto: si falta
un mapeo, el libro lo reporta y no se exporta nada.
"""

from collections import Counter, defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from uuid import UUID

from app.domain.enums import CuentaBase, OrigenMapeo, TipoComprobante, TipoHechoContable
from app.domain.transparencia import MapeoContable

# El número de cada asiento es AAAAMM seguido de un consecutivo de cuatro dígitos por tipo de
# comprobante: único entre meses y reproducible si se vuelve a exportar el mismo mes.
_DIGITOS_CONSECUTIVO = 4
MAXIMO_ASIENTOS_POR_COMPROBANTE = 10**_DIGITOS_CONSECUTIVO - 1

# Clave del reembolso de una celda reservada por un externo (su ingreso es de parqueadero).
CLAVE_REEMBOLSO_PARQUEADERO = "PARQUEADERO"

_COMPROBANTE_DE: dict[TipoHechoContable, TipoComprobante] = {
    TipoHechoContable.CAUSACION: TipoComprobante.CAUSACION,
    TipoHechoContable.INTERES: TipoComprobante.CAUSACION,
    TipoHechoContable.RECAUDO: TipoComprobante.RECAUDO,
    TipoHechoContable.APLICACION_SALDO: TipoComprobante.RECAUDO,
    TipoHechoContable.PAGO_PARQUEADERO: TipoComprobante.RECAUDO,
    TipoHechoContable.RESERVA_ZONA: TipoComprobante.RECAUDO,
    TipoHechoContable.REEMBOLSO_RESERVA: TipoComprobante.EGRESO,
    TipoHechoContable.EGRESO: TipoComprobante.EGRESO,
    TipoHechoContable.ANULACION_CAUSACION: TipoComprobante.CAUSACION,
    TipoHechoContable.ANULACION_INTERES: TipoComprobante.CAUSACION,
    TipoHechoContable.ANULACION_RECAUDO: TipoComprobante.RECAUDO,
    TipoHechoContable.REVERSO_APLICACION: TipoComprobante.RECAUDO,
}


@dataclass(frozen=True, slots=True)
class Tercero:
    documento: str | None
    nombre: str | None

    @property
    def documento_sin_dv(self) -> str | None:
        """Identificación sin dígito de verificación (``900123456-7`` → ``900123456``)."""
        if self.documento is None:
            return None
        return self.documento.split("-", 1)[0]


SIN_TERCERO = Tercero(None, None)


@dataclass(frozen=True, slots=True)
class HechoContable:
    """Operación de un mes con lo necesario para contabilizarla.

    ``documento_id`` agrupa los hechos de un mismo asiento (los ítems de una cuenta de cobro).
    ``clave`` es el concepto de cobro (o ``None`` si el ítem es un parqueadero de visitante),
    el canal de recaudo o la categoría del egreso; ``nombre_clave`` la describe para reportar
    mapeos faltantes. ``aplicado`` es lo que un pago abonó a cartera; ``iva`` lo que de un
    ingreso gravado corresponde al impuesto según su factura electrónica. En una devolución
    (``REEMBOLSO_RESERVA``), ``iva`` es el del recaudo original y ``valor_recaudado`` lo que se
    recaudó: se reversa la parte proporcional del IVA a lo devuelto (sin ``valor_recaudado``,
    la devolución es completa).
    """

    tipo: TipoHechoContable
    documento_id: UUID
    fecha: date
    referencia: str
    valor: int
    tercero: Tercero = SIN_TERCERO
    clave: str | None = None
    nombre_clave: str | None = None
    efectivo: bool = False
    aplicado: int = 0
    iva: int = 0
    valor_recaudado: int = 0


@dataclass(frozen=True, slots=True)
class LineaAsiento:
    cuenta: str
    centro_costo: str | None
    tercero: Tercero
    descripcion: str
    debito: int
    credito: int


@dataclass(frozen=True, slots=True)
class Asiento:
    comprobante: TipoComprobante
    numero: int
    fecha: date
    descripcion: str
    lineas: tuple[LineaAsiento, ...]

    @property
    def cuadrado(self) -> bool:
        return sum(x.debito for x in self.lineas) == sum(x.credito for x in self.lineas)


@dataclass(frozen=True, slots=True)
class MapeoFaltante:
    origen: OrigenMapeo
    clave: str
    descripcion: str


@dataclass(frozen=True, slots=True)
class LibroContable:
    periodo: str
    asientos: tuple[Asiento, ...]
    faltantes: tuple[MapeoFaltante, ...]

    @property
    def lineas(self) -> int:
        return sum(len(a.lineas) for a in self.asientos)


@dataclass(slots=True)
class _Borrador:
    tipo: TipoHechoContable
    fecha: date
    descripcion: str
    lineas: list[LineaAsiento] = field(default_factory=list)


class _Cuentas:
    """Resuelve la cuenta del PUC de cada partida y acumula las que no están mapeadas."""

    def __init__(self, mapeos: Iterable[MapeoContable]) -> None:
        self._mapeos = {(m.origen, m.clave): m for m in mapeos}
        self.faltantes: dict[tuple[OrigenMapeo, str], MapeoFaltante] = {}

    def mapeo(self, origen: OrigenMapeo, clave: str, descripcion: str) -> MapeoContable | None:
        encontrado = self._mapeos.get((origen, clave))
        if encontrado is None:
            self.faltantes.setdefault((origen, clave), MapeoFaltante(origen, clave, descripcion))
        return encontrado

    def opcional(self, origen: OrigenMapeo, clave: str) -> MapeoContable | None:
        return self._mapeos.get((origen, clave))

    def base(self, cuenta: CuentaBase) -> MapeoContable | None:
        return self.mapeo(OrigenMapeo.CUENTA_BASE, cuenta.value, f"Cuenta base {cuenta.value}")


def _linea(
    mapeo: MapeoContable | None,
    tercero: Tercero,
    descripcion: str,
    *,
    debito: int = 0,
    credito: int = 0,
) -> LineaAsiento | None:
    if mapeo is None or (debito == 0 and credito == 0):
        return None
    return LineaAsiento(mapeo.cuenta_puc, mapeo.centro_costo, tercero, descripcion, debito, credito)


def _agregar(borrador: _Borrador, *lineas: LineaAsiento | None) -> None:
    borrador.lineas.extend(x for x in lineas if x is not None)


def _disponible(cuentas: _Cuentas, hecho: HechoContable) -> MapeoContable | None:
    """Caja si fue en efectivo; si no, la cuenta del canal o, sin ella, la de bancos."""
    if hecho.efectivo:
        return cuentas.base(CuentaBase.CAJA)
    if hecho.clave is not None:
        canal = cuentas.opcional(OrigenMapeo.CANAL_RECAUDO, hecho.clave)
        if canal is not None:
            return canal
    return cuentas.base(CuentaBase.BANCOS)


def _causacion(cuentas: _Cuentas, borrador: _Borrador, hecho: HechoContable) -> None:
    if hecho.clave is None:
        ingreso = cuentas.base(CuentaBase.INGRESO_PARQUEADERO)
    else:
        ingreso = cuentas.mapeo(
            OrigenMapeo.CONCEPTO_COBRO,
            hecho.clave,
            f"Concepto de cobro {hecho.nombre_clave or hecho.clave}",
        )
    descripcion = f"{hecho.referencia} - {hecho.nombre_clave or 'Parqueadero visitante'}"
    # Un parqueadero gravado cargado a la unidad separa el IVA de su factura electrónica.
    _agregar(
        borrador,
        _linea(cuentas.base(CuentaBase.CARTERA), hecho.tercero, descripcion, debito=hecho.valor),
        _linea(ingreso, hecho.tercero, descripcion, credito=hecho.valor - hecho.iva),
        _linea(
            cuentas.base(CuentaBase.IVA_POR_PAGAR) if hecho.iva else None,
            hecho.tercero,
            f"{descripcion} - IVA",
            credito=hecho.iva,
        ),
    )


def _anulacion_causacion(cuentas: _Cuentas, borrador: _Borrador, hecho: HechoContable) -> None:
    """Reverso de un ítem de una cuenta de cobro anulada: debita el ingreso (y el IVA del
    parqueadero gravado) y acredita la cartera, el día de la anulación."""
    if hecho.clave is None:
        ingreso = cuentas.base(CuentaBase.INGRESO_PARQUEADERO)
    else:
        ingreso = cuentas.mapeo(
            OrigenMapeo.CONCEPTO_COBRO,
            hecho.clave,
            f"Concepto de cobro {hecho.nombre_clave or hecho.clave}",
        )
    descripcion = f"Anulación {hecho.referencia} - {hecho.nombre_clave or 'Parqueadero visitante'}"
    _agregar(
        borrador,
        _linea(ingreso, hecho.tercero, descripcion, debito=hecho.valor - hecho.iva),
        _linea(
            cuentas.base(CuentaBase.IVA_POR_PAGAR) if hecho.iva else None,
            hecho.tercero,
            f"{descripcion} - IVA",
            debito=hecho.iva,
        ),
        _linea(cuentas.base(CuentaBase.CARTERA), hecho.tercero, descripcion, credito=hecho.valor),
    )


def _interes(
    cuentas: _Cuentas, borrador: _Borrador, hecho: HechoContable, *, reverso: bool = False
) -> None:
    """Intereses causados (cartera contra ingreso). Un valor negativo (un ajuste a la baja) o
    el reverso de una cuenta anulada invierten las partidas."""
    valor = -hecho.valor if reverso else hecho.valor
    descripcion = (
        f"Anulación intereses de mora {hecho.referencia}"
        if reverso
        else f"Intereses de mora {hecho.referencia}"
    )
    cartera = cuentas.base(CuentaBase.CARTERA)
    ingreso = cuentas.base(CuentaBase.INGRESO_INTERESES)
    if valor >= 0:
        _agregar(
            borrador,
            _linea(cartera, hecho.tercero, descripcion, debito=valor),
            _linea(ingreso, hecho.tercero, descripcion, credito=valor),
        )
    else:
        _agregar(
            borrador,
            _linea(ingreso, hecho.tercero, descripcion, debito=-valor),
            _linea(cartera, hecho.tercero, descripcion, credito=-valor),
        )


def _recaudo(cuentas: _Cuentas, borrador: _Borrador, hecho: HechoContable) -> None:
    saldo_a_favor = hecho.valor - hecho.aplicado
    _agregar(
        borrador,
        _linea(_disponible(cuentas, hecho), hecho.tercero, hecho.referencia, debito=hecho.valor),
        _linea(
            cuentas.base(CuentaBase.CARTERA) if hecho.aplicado else None,
            hecho.tercero,
            hecho.referencia,
            credito=hecho.aplicado,
        ),
        _linea(
            cuentas.base(CuentaBase.SALDO_A_FAVOR) if saldo_a_favor else None,
            hecho.tercero,
            f"{hecho.referencia} - saldo a favor",
            credito=saldo_a_favor,
        ),
    )


def _anulacion_recaudo(cuentas: _Cuentas, borrador: _Borrador, hecho: HechoContable) -> None:
    """Reverso de un pago aprobado que se anuló: lo que abonaba vuelve a la cartera, lo que era
    saldo a favor sale de ella y la caja o el banco devuelven el valor del pago."""
    saldo_a_favor = hecho.valor - hecho.aplicado
    descripcion = f"Anulación {hecho.referencia}"
    _agregar(
        borrador,
        _linea(
            cuentas.base(CuentaBase.CARTERA) if hecho.aplicado else None,
            hecho.tercero,
            descripcion,
            debito=hecho.aplicado,
        ),
        _linea(
            cuentas.base(CuentaBase.SALDO_A_FAVOR) if saldo_a_favor else None,
            hecho.tercero,
            f"{descripcion} - saldo a favor",
            debito=saldo_a_favor,
        ),
        _linea(_disponible(cuentas, hecho), hecho.tercero, descripcion, credito=hecho.valor),
    )


def _reverso_aplicacion(cuentas: _Cuentas, borrador: _Borrador, hecho: HechoContable) -> None:
    """Lo que un pago abonó a una cuenta anulada vuelve a ser saldo a favor de la unidad."""
    descripcion = f"Reverso de aplicación por cuenta anulada - {hecho.referencia}"
    _agregar(
        borrador,
        _linea(cuentas.base(CuentaBase.CARTERA), hecho.tercero, descripcion, debito=hecho.valor),
        _linea(
            cuentas.base(CuentaBase.SALDO_A_FAVOR), hecho.tercero, descripcion, credito=hecho.valor
        ),
    )


def _aplicacion_saldo(cuentas: _Cuentas, borrador: _Borrador, hecho: HechoContable) -> None:
    descripcion = f"Aplicación de saldo a favor - {hecho.referencia}"
    _agregar(
        borrador,
        _linea(
            cuentas.base(CuentaBase.SALDO_A_FAVOR), hecho.tercero, descripcion, debito=hecho.valor
        ),
        _linea(cuentas.base(CuentaBase.CARTERA), hecho.tercero, descripcion, credito=hecho.valor),
    )


def _ingreso_directo(
    cuentas: _Cuentas, borrador: _Borrador, hecho: HechoContable, ingreso: CuentaBase
) -> None:
    base = hecho.valor - hecho.iva
    _agregar(
        borrador,
        _linea(_disponible(cuentas, hecho), hecho.tercero, hecho.referencia, debito=hecho.valor),
        _linea(cuentas.base(ingreso), hecho.tercero, hecho.referencia, credito=base),
        _linea(
            cuentas.base(CuentaBase.IVA_POR_PAGAR) if hecho.iva else None,
            hecho.tercero,
            f"{hecho.referencia} - IVA",
            credito=hecho.iva,
        ),
    )


def _devolucion_ingreso(
    cuentas: _Cuentas, borrador: _Borrador, hecho: HechoContable, ingreso: CuentaBase
) -> None:
    """Reversa de un ingreso directo devuelto (el alquiler de una reserva cancelada): debita
    el ingreso y la parte proporcional del IVA, y acredita la caja o el banco con lo devuelto.
    Lo que el conjunto retiene sigue como ingreso (y su IVA) del mes del recaudo."""
    iva = iva_proporcional(hecho.iva, hecho.valor, hecho.valor_recaudado or hecho.valor)
    base = hecho.valor - iva
    descripcion = f"Devolución {hecho.referencia}"
    _agregar(
        borrador,
        _linea(cuentas.base(ingreso), hecho.tercero, descripcion, debito=base),
        _linea(
            cuentas.base(CuentaBase.IVA_POR_PAGAR) if iva else None,
            hecho.tercero,
            f"{descripcion} - IVA",
            debito=iva,
        ),
        _linea(_disponible(cuentas, hecho), hecho.tercero, descripcion, credito=hecho.valor),
    )


def _egreso(cuentas: _Cuentas, borrador: _Borrador, hecho: HechoContable) -> None:
    gasto = cuentas.mapeo(
        OrigenMapeo.CATEGORIA_EGRESO,
        hecho.clave or "",
        f"Categoría de egreso {hecho.nombre_clave or hecho.clave}",
    )
    pago = cuentas.base(CuentaBase.CAJA if hecho.efectivo else CuentaBase.BANCOS)
    _agregar(
        borrador,
        _linea(gasto, hecho.tercero, hecho.referencia, debito=hecho.valor),
        _linea(pago, hecho.tercero, hecho.referencia, credito=hecho.valor),
    )


def _contabilizar(cuentas: _Cuentas, borrador: _Borrador, hecho: HechoContable) -> None:
    match hecho.tipo:
        case TipoHechoContable.CAUSACION:
            _causacion(cuentas, borrador, hecho)
        case TipoHechoContable.INTERES:
            _interes(cuentas, borrador, hecho)
        case TipoHechoContable.RECAUDO:
            _recaudo(cuentas, borrador, hecho)
        case TipoHechoContable.APLICACION_SALDO:
            _aplicacion_saldo(cuentas, borrador, hecho)
        case TipoHechoContable.PAGO_PARQUEADERO:
            _ingreso_directo(cuentas, borrador, hecho, CuentaBase.INGRESO_PARQUEADERO)
        case TipoHechoContable.RESERVA_ZONA:
            _ingreso_directo(cuentas, borrador, hecho, CuentaBase.INGRESO_ZONAS)
        case TipoHechoContable.REEMBOLSO_RESERVA:
            # La reserva de una celda por un externo devuelve ingreso de parqueadero.
            _devolucion_ingreso(
                cuentas,
                borrador,
                hecho,
                CuentaBase.INGRESO_PARQUEADERO
                if hecho.clave == CLAVE_REEMBOLSO_PARQUEADERO
                else CuentaBase.INGRESO_ZONAS,
            )
        case TipoHechoContable.EGRESO:
            _egreso(cuentas, borrador, hecho)
        case TipoHechoContable.ANULACION_CAUSACION:
            _anulacion_causacion(cuentas, borrador, hecho)
        case TipoHechoContable.ANULACION_INTERES:
            _interes(cuentas, borrador, hecho, reverso=True)
        case TipoHechoContable.ANULACION_RECAUDO:
            _anulacion_recaudo(cuentas, borrador, hecho)
        case TipoHechoContable.REVERSO_APLICACION:
            _reverso_aplicacion(cuentas, borrador, hecho)


def _descripcion(hecho: HechoContable) -> str:
    if hecho.tipo == TipoHechoContable.INTERES:
        return f"Intereses de mora {hecho.referencia}"
    if hecho.tipo == TipoHechoContable.ANULACION_INTERES:
        return f"Anulación intereses de mora {hecho.referencia}"
    if hecho.tipo in {TipoHechoContable.ANULACION_CAUSACION, TipoHechoContable.ANULACION_RECAUDO}:
        return f"Anulación {hecho.referencia}"
    if hecho.tipo == TipoHechoContable.REVERSO_APLICACION:
        return f"Reverso de aplicación {hecho.referencia}"
    if hecho.tipo == TipoHechoContable.REEMBOLSO_RESERVA:
        return f"Devolución {hecho.referencia}"
    return hecho.referencia


def _consolidar(lineas: Sequence[LineaAsiento]) -> tuple[LineaAsiento, ...]:
    """Suma las partidas de una misma cuenta, tercero y naturaleza dentro del asiento (la
    cartera de una cuenta de cobro queda en una sola línea y no una por ítem)."""
    acumuladas: dict[tuple[str, str | None, str | None, bool], LineaAsiento] = {}
    for linea in lineas:
        llave = (linea.cuenta, linea.centro_costo, linea.tercero.documento, linea.debito > 0)
        previa = acumuladas.get(llave)
        if previa is None:
            acumuladas[llave] = linea
            continue
        descripcion = (
            previa.descripcion
            if previa.descripcion == linea.descripcion
            else previa.descripcion.split(" - ", 1)[0]
        )
        acumuladas[llave] = LineaAsiento(
            previa.cuenta,
            previa.centro_costo,
            previa.tercero,
            descripcion,
            previa.debito + linea.debito,
            previa.credito + linea.credito,
        )
    return tuple(acumuladas.values())


def construir_libro(
    periodo: str, hechos: Sequence[HechoContable], mapeos: Iterable[MapeoContable]
) -> LibroContable:
    """Asientos del mes (uno por documento de origen), numerados por tipo de comprobante en
    orden de fecha."""
    cuentas = _Cuentas(mapeos)
    borradores: dict[tuple[TipoHechoContable, UUID], _Borrador] = {}
    for hecho in sorted(hechos, key=lambda h: (h.fecha, h.tipo, h.referencia)):
        borrador = borradores.get((hecho.tipo, hecho.documento_id))
        if borrador is None:
            borrador = _Borrador(hecho.tipo, hecho.fecha, _descripcion(hecho))
            borradores[(hecho.tipo, hecho.documento_id)] = borrador
        borrador.fecha = max(borrador.fecha, hecho.fecha)
        _contabilizar(cuentas, borrador, hecho)

    prefijo = int(periodo.replace("-", "")) * 10**_DIGITOS_CONSECUTIVO
    consecutivos: dict[TipoComprobante, int] = defaultdict(int)
    asientos: list[Asiento] = []
    for borrador in sorted(borradores.values(), key=lambda b: (b.fecha, b.tipo, b.descripcion)):
        lineas = _consolidar(borrador.lineas)
        if not lineas:
            continue
        comprobante = _COMPROBANTE_DE[borrador.tipo]
        consecutivos[comprobante] += 1
        asientos.append(
            Asiento(
                comprobante=comprobante,
                numero=prefijo + consecutivos[comprobante],
                fecha=borrador.fecha,
                descripcion=borrador.descripcion,
                lineas=lineas,
            )
        )
    return LibroContable(
        periodo=periodo,
        asientos=tuple(asientos),
        faltantes=tuple(
            sorted(cuentas.faltantes.values(), key=lambda f: (f.origen, f.descripcion))
        ),
    )


def excede_consecutivo(libro: LibroContable) -> bool:
    conteo = Counter(a.comprobante for a in libro.asientos)
    return any(n > MAXIMO_ASIENTOS_POR_COMPROBANTE for n in conteo.values())


def base_e_iva(total: int, porcentaje_iva: Decimal) -> tuple[int, int]:
    """Separa un ingreso cobrado con IVA incluido en base gravable e impuesto (en pesos)."""
    base = int((Decimal(total) * 100 / (100 + porcentaje_iva)).quantize(Decimal(1), ROUND_HALF_UP))
    return base, total - base


def iva_proporcional(iva: int, devuelto: int, recaudado: int) -> int:
    """IVA de lo devuelto: la parte del IVA del recaudo proporcional a lo devuelto, en pesos
    (la mitad hacia arriba). Una devolución completa reversa todo el IVA."""
    if iva <= 0 or recaudado <= 0 or devuelto <= 0:
        return 0
    if devuelto >= recaudado:
        return iva
    return int((Decimal(iva) * devuelto / recaudado).quantize(Decimal(1), ROUND_HALF_UP))
