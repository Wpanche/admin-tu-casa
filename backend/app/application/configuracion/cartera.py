"""Sección CARTERA: fechas de facturación, fondo de imprevistos, tasa de mora y conceptos.

Parámetros:
    cartera.<regla>                    dia_emision, dia_limite_pago, facturacion_automatica,
                                       porcentaje_fondo_imprevistos, vigencia_certificado_dias
    cartera.tasa_mora                  {tasaMensual, vigenteDesde: "AAAA-MM"}
    cartera.concepto.<id>              {nombre, tipo, porCoeficiente, valorBase, activo}
    cartera.concepto.nuevo.<clave>     {nombre, tipo, porCoeficiente, valorBase}

La tasa de mora no puede superar el tope legal vigente (1,5 veces el interés bancario
corriente certificado, Art. 30 Ley 675) y rige desde el mes indicado, que no puede ser
anterior al actual: así no cambian los intereses ya causados.
"""

import re
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import replace
from datetime import date
from decimal import Decimal, InvalidOperation
from uuid import UUID

from app.application.configuracion.secciones import (
    ContextoCambio,
    Parametro,
    booleano,
    entero,
    invalido,
    objeto,
    opcion,
    texto,
    uuid_de,
)
from app.domain.cartera import (
    ConceptoCobro,
    ConfiguracionCartera,
    DatosConcepto,
    inicio_periodo,
    periodo_de,
)
from app.domain.entidades import Cambio, Conjunto
from app.domain.enums import SeccionConfiguracion, TipoConcepto
from app.domain.puertos import UnidadDeTrabajo

_PREFIJO = "cartera."
_TASA = "cartera.tasa_mora"
_CONCEPTO = "cartera.concepto."
_CONCEPTO_NUEVO = "cartera.concepto.nuevo."
_CLAVE = re.compile(r"^[a-z0-9-]{1,40}$")
_PERIODO = re.compile(r"^[0-9]{4}-(0[1-9]|1[0-2])$")
_CAMPOS_TASA = frozenset({"tasaMensual", "vigenteDesde"})
_CAMPOS_CONCEPTO = frozenset({"nombre", "tipo", "porCoeficiente", "valorBase", "activo"})
_DOS = Decimal("0.01")
_CUATRO = Decimal("0.0001")


def _decimal(parametro: str, valor: object, decimales: Decimal) -> Decimal:
    if isinstance(valor, bool) or not isinstance(valor, str | int | float):
        raise invalido(parametro, "debe ser un número")
    try:
        numero = Decimal(str(valor).strip().replace(",", "."))
    except InvalidOperation as error:
        raise invalido(parametro, "debe ser un número") from error
    if not numero.is_finite():
        raise invalido(parametro, "debe ser un número")
    if numero != numero.quantize(decimales):
        raise invalido(parametro, f"admite máximo {len(str(decimales)) - 2} decimales")
    return numero.quantize(decimales)


def _porcentaje_fondo(parametro: str, valor: object) -> str:
    numero = _decimal(parametro, valor, _DOS)
    if numero < 1 or numero > 100:  # noqa: PLR2004 (Art. 35 Ley 675: mínimo 1 %)
        raise invalido(parametro, "no puede ser menor al 1 % (Art. 35 Ley 675) ni mayor al 100 %")
    return str(numero)


_Escritor = Callable[[ConfiguracionCartera, object], ConfiguracionCartera]
_CAMPOS: dict[
    str,
    tuple[
        str, Callable[[str, object], object], Callable[[ConfiguracionCartera], object], _Escritor
    ],
] = {
    "dia_emision": (
        "Día de emisión de las cuentas de cobro",
        lambda p, v: entero(p, v, 1, 28),
        lambda c: c.dia_emision,
        lambda c, v: replace(c, dia_emision=int(str(v))),
    ),
    "dia_limite_pago": (
        "Día límite de pago",
        lambda p, v: entero(p, v, 1, 28),
        lambda c: c.dia_limite_pago,
        lambda c, v: replace(c, dia_limite_pago=int(str(v))),
    ),
    "facturacion_automatica": (
        "Generar la facturación automáticamente el día de emisión",
        booleano,
        lambda c: c.facturacion_automatica,
        lambda c, v: replace(c, facturacion_automatica=bool(v)),
    ),
    "porcentaje_fondo_imprevistos": (
        "Porcentaje del presupuesto para el fondo de imprevistos",
        _porcentaje_fondo,
        lambda c: str(c.porcentaje_fondo_imprevistos),
        lambda c, v: replace(c, porcentaje_fondo_imprevistos=Decimal(str(v))),
    ),
    "vigencia_certificado_dias": (
        "Días de vigencia del paz y salvo y del certificado de deuda",
        lambda p, v: entero(p, v, 1, 90),
        lambda c: c.vigencia_certificado_dias,
        lambda c, v: replace(c, vigencia_certificado_dias=int(str(v))),
    ),
}


def _concepto_json(datos: DatosConcepto) -> dict[str, object]:
    return {
        "nombre": datos.nombre,
        "tipo": datos.tipo.value,
        "porCoeficiente": datos.calculo_por_coeficiente,
        "valorBase": datos.valor_base,
        "activo": datos.activo,
    }


def _concepto_de(parametro: str, valor: object) -> DatosConcepto:
    campos = objeto(parametro, valor, _CAMPOS_CONCEPTO)
    tipo = opcion(f"{parametro}.tipo", campos.get("tipo"), TipoConcepto)
    if tipo == TipoConcepto.FONDO_IMPREVISTOS:
        raise invalido(
            f"{parametro}.tipo",
            "el fondo de imprevistos es automático (se ajusta con su porcentaje)",
        )
    activo = booleano(f"{parametro}.activo", campos.get("activo", True))
    valor_base = entero(f"{parametro}.valorBase", campos.get("valorBase"), 0)
    if activo and valor_base == 0:
        raise invalido(f"{parametro}.valorBase", "un concepto activo debe tener valor")
    return DatosConcepto(
        nombre=texto(f"{parametro}.nombre", campos.get("nombre"), obligatorio=True, maximo=80)
        or "",
        tipo=tipo,
        calculo_por_coeficiente=booleano(
            f"{parametro}.porCoeficiente", campos.get("porCoeficiente")
        ),
        valor_base=valor_base,
        activo=activo,
    )


class SeccionCartera:
    seccion = SeccionConfiguracion.CARTERA
    prefijo = _PREFIJO

    def __init__(self, hoy: Callable[[], date]) -> None:
        self._hoy = hoy

    async def _tasa_de(
        self, uow: UnidadDeTrabajo, parametro: str, valor: object
    ) -> dict[str, object]:
        campos = objeto(parametro, valor, _CAMPOS_TASA)
        tasa = _decimal(f"{parametro}.tasaMensual", campos.get("tasaMensual"), _CUATRO)
        if tasa < 0:
            raise invalido(f"{parametro}.tasaMensual", "no puede ser negativa")
        desde = texto(f"{parametro}.vigenteDesde", campos.get("vigenteDesde"), obligatorio=True)
        if desde is None or not _PERIODO.match(desde):
            raise invalido(f"{parametro}.vigenteDesde", "debe ser un mes con formato AAAA-MM")
        inicio = inicio_periodo(desde)
        if inicio < self._hoy().replace(day=1):
            raise invalido(
                f"{parametro}.vigenteDesde",
                "no puede ser un mes pasado: los intereses ya causados no cambian",
            )
        referencia = await uow.tasas_referencia.vigente_en(inicio)
        if referencia is None:
            ultimas = await uow.tasas_referencia.listar(1)
            referencia = ultimas[0] if ultimas else None
        if referencia is None:
            raise invalido(
                parametro,
                "no hay tasa de referencia de la Superintendencia Financiera para validar el tope",
            )
        if tasa > referencia.tope_mensual_ph:
            raise invalido(
                f"{parametro}.tasaMensual",
                f"supera el tope legal vigente ({referencia.tope_mensual_ph} % mensual, 1,5 veces "
                "el interés bancario corriente)",
            )
        return {"tasaMensual": str(tasa), "vigenteDesde": desde}

    async def _tasa_actual(
        self, uow: UnidadDeTrabajo, conjunto_id: UUID
    ) -> dict[str, object] | None:
        tasa = await uow.configuracion_cartera.tasa_mora_en(conjunto_id, self._hoy())
        tasas = await uow.configuracion_cartera.tasas_mora(conjunto_id)
        # Si hay una tasa programada para un mes futuro, se muestra esa (la última propuesta).
        futura = (
            tasas[0]
            if tasas and (tasa is None or tasas[0].vigente_desde > tasa.vigente_desde)
            else None
        )
        elegida = futura or tasa
        if elegida is None:
            return None
        return {
            "tasaMensual": str(elegida.tasa_mensual),
            "vigenteDesde": periodo_de(elegida.vigente_desde),
        }

    async def preparar(
        self, uow: UnidadDeTrabajo, contexto: ContextoCambio, propuestas: Mapping[str, object]
    ) -> list[Cambio]:
        conjunto_id = contexto.conjunto.id
        actual = await uow.configuracion_cartera.obtener(conjunto_id)
        conceptos = {c.id: c for c in await uow.configuracion_cartera.conceptos(conjunto_id)}
        cambios: list[Cambio] = []
        for parametro, valor in propuestas.items():
            if parametro == _TASA:
                nueva = await self._tasa_de(uow, parametro, valor)
                anterior = await self._tasa_actual(uow, conjunto_id)
                if nueva != anterior:
                    cambios.append(
                        Cambio(self.seccion, parametro, "Tasa de mora mensual", anterior, nueva)
                    )
            elif parametro.startswith(_CONCEPTO):
                cambio = self._cambio_concepto(parametro, valor, conceptos)
                if cambio is not None:
                    cambios.append(cambio)
            else:
                campo = parametro.removeprefix(_PREFIJO)
                if campo not in _CAMPOS:
                    raise invalido(parametro, "parámetro desconocido")
                etiqueta, validar, leer, _ = _CAMPOS[campo]
                nuevo = validar(parametro, valor)
                anterior_valor = leer(actual)
                if nuevo != anterior_valor:
                    cambios.append(Cambio(self.seccion, parametro, etiqueta, anterior_valor, nuevo))
        final = _con_cambios(actual, cambios)
        _validar(final)
        _validar_nombres(conceptos.values(), cambios)
        return cambios

    def _cambio_concepto(
        self, parametro: str, valor: object, conceptos: Mapping[UUID, ConceptoCobro]
    ) -> Cambio | None:
        if parametro.startswith(_CONCEPTO_NUEVO):
            clave = parametro.removeprefix(_CONCEPTO_NUEVO)
            if not _CLAVE.match(clave):
                raise invalido(parametro, "clave inválida (minúsculas, números y guiones)")
            datos = _concepto_de(parametro, valor)
            if not datos.activo:
                raise invalido(parametro, "un concepto nuevo debe estar activo")
            return Cambio(
                self.seccion,
                parametro,
                f"Nuevo concepto: {datos.nombre}",
                None,
                _concepto_json(datos),
            )
        concepto = conceptos.get(uuid_de(parametro, parametro.removeprefix(_CONCEPTO)))
        if concepto is None:
            raise invalido(parametro, "el concepto no existe")
        if concepto.es_fondo:
            raise invalido(parametro, "el fondo de imprevistos se ajusta con su porcentaje")
        datos = _concepto_de(parametro, valor)
        if datos == concepto.datos:
            return None
        return Cambio(
            self.seccion,
            parametro,
            f"Concepto: {concepto.nombre}",
            _concepto_json(concepto.datos),
            _concepto_json(datos),
        )

    async def aplicar(
        self, uow: UnidadDeTrabajo, contexto: ContextoCambio, cambios: Sequence[Cambio]
    ) -> None:
        conjunto_id = contexto.conjunto.id
        actual = await uow.configuracion_cartera.obtener(conjunto_id)
        final = _con_cambios(actual, cambios)
        _validar(final)
        await uow.configuracion_cartera.guardar(final)
        for cambio in cambios:
            parametro = cambio.parametro
            if parametro == _TASA and isinstance(cambio.nuevo, dict):
                desde = inicio_periodo(str(cambio.nuevo["vigenteDesde"]))
                # Si la solicitud se aprobó ya entrado el mes, rige desde el mes en curso.
                desde = max(desde, self._hoy().replace(day=1))
                await uow.configuracion_cartera.registrar_tasa_mora(
                    conjunto_id,
                    Decimal(str(cambio.nuevo["tasaMensual"])),
                    desde,
                    contexto.usuario_id,
                )
            elif parametro.startswith(_CONCEPTO_NUEVO):
                await uow.configuracion_cartera.crear_concepto(
                    conjunto_id, _concepto_de(parametro, cambio.nuevo)
                )
            elif parametro.startswith(_CONCEPTO):
                await uow.configuracion_cartera.actualizar_concepto(
                    conjunto_id,
                    UUID(parametro.removeprefix(_CONCEPTO)),
                    _concepto_de(parametro, cambio.nuevo),
                )

    async def instantanea(self, uow: UnidadDeTrabajo, conjunto: Conjunto) -> list[Parametro]:
        actual = await uow.configuracion_cartera.obtener(conjunto.id)
        parametros = [
            Parametro(f"{_PREFIJO}{campo}", etiqueta, leer(actual))
            for campo, (etiqueta, _, leer, _) in _CAMPOS.items()
        ]
        parametros.append(
            Parametro(_TASA, "Tasa de mora mensual", await self._tasa_actual(uow, conjunto.id))
        )
        for concepto in await uow.configuracion_cartera.conceptos(conjunto.id):
            if concepto.es_fondo:
                continue
            parametros.append(
                Parametro(
                    f"{_CONCEPTO}{concepto.id}",
                    f"Concepto: {concepto.nombre}",
                    _concepto_json(concepto.datos),
                )
            )
        return parametros


def _con_cambios(
    configuracion: ConfiguracionCartera, cambios: Sequence[Cambio]
) -> ConfiguracionCartera:
    for cambio in cambios:
        campo = cambio.parametro.removeprefix(_PREFIJO)
        if campo in _CAMPOS:
            configuracion = _CAMPOS[campo][3](configuracion, cambio.nuevo)
    return configuracion


def _validar(configuracion: ConfiguracionCartera) -> None:
    if configuracion.dia_limite_pago < configuracion.dia_emision:
        raise invalido(f"{_PREFIJO}dia_limite_pago", "no puede ser anterior al día de emisión")


def _validar_nombres(conceptos: Iterable[ConceptoCobro], cambios: Sequence[Cambio]) -> None:
    """Los conceptos activos no pueden repetir nombre."""
    nombres: dict[str, str] = {}
    actuales = {f"{_CONCEPTO}{c.id}": c.datos for c in conceptos}
    for cambio in cambios:
        if cambio.parametro.startswith(_CONCEPTO) and isinstance(cambio.nuevo, dict):
            actuales[cambio.parametro] = _concepto_de(cambio.parametro, cambio.nuevo)
    for parametro, datos in actuales.items():
        if not datos.activo:
            continue
        clave = datos.nombre.casefold()
        if clave in nombres:
            raise invalido(parametro, f"ya existe un concepto activo llamado {datos.nombre}")
        nombres[clave] = parametro
