"""Sección CONTABILIDAD: software del contador, mapeos al PUC y facturación electrónica.

Parámetros:
    contabilidad.formato_exportacion        CSV_GENERICO, SIIGO, WORLD_OFFICE o HELISA
    contabilidad.comprobante_causacion      código del comprobante en el software (cuentas
    contabilidad.comprobante_recaudo        de cobro e intereses; pagos recibidos; egresos)
    contabilidad.comprobante_egreso
    contabilidad.empresa_software           código de la empresa (World Office)
    contabilidad.facturacion_electronica    (sí/no) exige el concepto tributario y el IVA
    contabilidad.concepto_tributario        id del documento con el concepto del contador
    contabilidad.porcentaje_iva             IVA de los ingresos gravados (0 a 100)
    contabilidad.gravar_parqueadero         (sí/no) el parqueadero de visitantes es gravado
    contabilidad.gravar_zonas_comunes       (sí/no) el alquiler de zonas comunes es gravado
    contabilidad.mapeo.<ORIGEN>.<clave>     {cuenta, centroCosto}; ``null`` elimina el mapeo

ORIGEN es CONCEPTO_COBRO o CATEGORIA_EGRESO (la clave es el id), CANAL_RECAUDO (WOMPI,
LLAVE_BRE_B, COMPROBANTE o RECAUDO_BANCARIO) o CUENTA_BASE (CARTERA, INGRESO_INTERESES,
INGRESO_MULTAS, INGRESO_PARQUEADERO, INGRESO_ZONAS, SALDO_A_FAVOR, BANCOS, CAJA, IVA_POR_PAGAR).
"""

import re
from collections.abc import Mapping, Sequence
from dataclasses import replace
from decimal import Decimal, InvalidOperation
from uuid import UUID

from app.application.configuracion.secciones import (
    ContextoCambio,
    Parametro,
    booleano,
    invalido,
    objeto,
    opcion,
    texto,
    uuid_de,
)
from app.domain.entidades import Cambio, Conjunto
from app.domain.enums import (
    CanalPagoCuota,
    CuentaBase,
    FormatoContable,
    OrigenMapeo,
    SeccionConfiguracion,
)
from app.domain.puertos import Reloj, UnidadDeTrabajo
from app.domain.transparencia import ConfiguracionContable, MapeoContable

_PREFIJO = "contabilidad."
_MAPEO = "contabilidad.mapeo."
_CODIGO = re.compile(r"^[A-Za-z0-9-]{1,10}$")
_CUENTA = re.compile(r"^[0-9]{4,10}$")
_CAMPOS_MAPEO = frozenset({"cuenta", "centroCosto"})
_DOS_DECIMALES = Decimal("0.01")
_CIEN = Decimal(100)
_CANALES = frozenset(c.value for c in CanalPagoCuota if c != CanalPagoCuota.EFECTIVO)
_CUENTAS_BASE = frozenset(c.value for c in CuentaBase)
_ETIQUETAS = {
    "formato_exportacion": "Formato de la exportación contable",
    "comprobante_causacion": "Código del comprobante de causación",
    "comprobante_recaudo": "Código del comprobante de recaudo",
    "comprobante_egreso": "Código del comprobante de egreso",
    "empresa_software": "Código de la empresa en el software contable",
    "facturacion_electronica": "Facturación electrónica de ingresos gravados",
    "concepto_tributario": "Concepto tributario del contador",
    "porcentaje_iva": "Porcentaje de IVA de los ingresos gravados",
    "gravar_parqueadero": "El parqueadero de visitantes es ingreso gravado",
    "gravar_zonas_comunes": "El alquiler de zonas comunes es ingreso gravado",
}
_CODIGOS = ("comprobante_causacion", "comprobante_recaudo", "comprobante_egreso")
_BOOLEANOS = ("facturacion_electronica", "gravar_parqueadero", "gravar_zonas_comunes")


def _porcentaje(parametro: str, valor: object) -> Decimal | None:
    if valor is None:
        return None
    if isinstance(valor, bool) or not isinstance(valor, str | int | float):
        raise invalido(parametro, "debe ser un número")
    try:
        numero = Decimal(str(valor).strip().replace(",", "."))
    except InvalidOperation as error:
        raise invalido(parametro, "debe ser un número") from error
    if not numero.is_finite() or numero < 0 or numero > _CIEN:
        raise invalido(parametro, "debe estar entre 0 y 100")
    if numero != numero.quantize(_DOS_DECIMALES):
        raise invalido(parametro, "admite máximo 2 decimales")
    return numero.quantize(_DOS_DECIMALES)


def _escalar(configuracion: ConfiguracionContable, campo: str) -> object:
    """Valor del parámetro como se muestra y se guarda en el cambio (JSON)."""
    match campo:
        case "concepto_tributario":
            documento = configuracion.concepto_tributario_documento_id
            return str(documento) if documento else None
        case "porcentaje_iva":
            iva = configuracion.porcentaje_iva
            return str(iva) if iva is not None else None
        case "formato_exportacion":
            return configuracion.formato_exportacion.value
        case _:
            valor: object = getattr(configuracion, campo)
            return valor


def _normalizar(parametro: str, campo: str, valor: object) -> object:
    if campo == "formato_exportacion":
        return opcion(parametro, valor, FormatoContable).value
    if campo in _BOOLEANOS:
        return booleano(parametro, valor)
    if campo == "porcentaje_iva":
        porcentaje = _porcentaje(parametro, valor)
        return str(porcentaje) if porcentaje is not None else None
    if campo == "concepto_tributario":
        limpio = texto(parametro, valor, obligatorio=False, maximo=36)
        return str(uuid_de(parametro, limpio)) if limpio else None
    limpio = texto(parametro, valor, obligatorio=False, maximo=20)
    if limpio is not None and campo in _CODIGOS and not _CODIGO.match(limpio):
        raise invalido(parametro, "admite letras, números y guiones (máximo 10)")
    return limpio


def _con(  # noqa: PLR0911 - un caso por campo, con tipos explícitos
    configuracion: ConfiguracionContable, campo: str, valor: object
) -> ConfiguracionContable:
    match campo:
        case "formato_exportacion":
            return replace(configuracion, formato_exportacion=FormatoContable(str(valor)))
        case "facturacion_electronica":
            return replace(configuracion, facturacion_electronica=bool(valor))
        case "gravar_parqueadero":
            return replace(configuracion, gravar_parqueadero=bool(valor))
        case "gravar_zonas_comunes":
            return replace(configuracion, gravar_zonas_comunes=bool(valor))
        case "porcentaje_iva":
            iva = Decimal(str(valor)) if valor is not None else None
            return replace(configuracion, porcentaje_iva=iva)
        case "concepto_tributario":
            documento = UUID(str(valor)) if valor is not None else None
            return replace(configuracion, concepto_tributario_documento_id=documento)
        case "comprobante_causacion":
            return replace(configuracion, comprobante_causacion=_opcional(valor))
        case "comprobante_recaudo":
            return replace(configuracion, comprobante_recaudo=_opcional(valor))
        case "comprobante_egreso":
            return replace(configuracion, comprobante_egreso=_opcional(valor))
        case _:
            return replace(configuracion, empresa_software=_opcional(valor))


def _opcional(valor: object) -> str | None:
    return None if valor is None else str(valor)


def _mapeo_json(mapeo: MapeoContable | None) -> dict[str, object] | None:
    if mapeo is None:
        return None
    return {"cuenta": mapeo.cuenta_puc, "centroCosto": mapeo.centro_costo}


def _llave_mapeo(parametro: str) -> tuple[OrigenMapeo, str]:
    origen_texto, _, clave = parametro.removeprefix(_MAPEO).partition(".")
    try:
        origen = OrigenMapeo(origen_texto)
    except ValueError as error:
        raise invalido(parametro, "origen de mapeo desconocido") from error
    if not clave:
        raise invalido(parametro, "falta la clave del mapeo")
    return origen, clave


def _mapeo_de(parametro: str, origen: OrigenMapeo, clave: str, valor: object) -> MapeoContable:
    campos = objeto(parametro, valor, _CAMPOS_MAPEO)
    cuenta = texto(f"{parametro}.cuenta", campos.get("cuenta"), obligatorio=True, maximo=10)
    if cuenta is None or not _CUENTA.match(cuenta):
        raise invalido(f"{parametro}.cuenta", "debe ser una cuenta del PUC de 4 a 10 dígitos")
    centro = texto(
        f"{parametro}.centroCosto", campos.get("centroCosto"), obligatorio=False, maximo=20
    )
    return MapeoContable(origen=origen, clave=clave, cuenta_puc=cuenta, centro_costo=centro)


class SeccionContabilidad:
    seccion = SeccionConfiguracion.CONTABILIDAD
    prefijo = _PREFIJO

    def __init__(self, reloj: Reloj) -> None:
        self._reloj = reloj

    async def _claves_validas(
        self, uow: UnidadDeTrabajo, conjunto_id: UUID
    ) -> dict[OrigenMapeo, dict[str, str]]:
        """Claves que se pueden mapear en cada origen, con su nombre para mostrar."""
        conceptos = await uow.configuracion_cartera.conceptos(conjunto_id)
        categorias = await uow.egresos.categorias(conjunto_id)
        return {
            OrigenMapeo.CONCEPTO_COBRO: {str(c.id): c.nombre for c in conceptos},
            OrigenMapeo.CATEGORIA_EGRESO: {str(c.id): c.datos.nombre for c in categorias},
            OrigenMapeo.CANAL_RECAUDO: {c: c for c in _CANALES},
            OrigenMapeo.CUENTA_BASE: {c: c for c in _CUENTAS_BASE},
        }

    async def preparar(
        self, uow: UnidadDeTrabajo, contexto: ContextoCambio, propuestas: Mapping[str, object]
    ) -> list[Cambio]:
        conjunto_id = contexto.conjunto.id
        actual = await uow.contabilidad.configuracion(conjunto_id)
        mapeos = {(m.origen, m.clave): m for m in await uow.contabilidad.mapeos(conjunto_id)}
        claves = await self._claves_validas(uow, conjunto_id)
        resultante = actual
        cambios: list[Cambio] = []
        for parametro, valor in propuestas.items():
            if parametro.startswith(_MAPEO):
                origen, clave = _llave_mapeo(parametro)
                nombre = claves.get(origen, {}).get(clave)
                if nombre is None:
                    raise invalido(parametro, "no hay nada que mapear con esa clave")
                anterior = _mapeo_json(mapeos.get((origen, clave)))
                nuevo = (
                    None
                    if valor is None
                    else _mapeo_json(_mapeo_de(parametro, origen, clave, valor))
                )
                if nuevo != anterior:
                    etiqueta = f"Cuenta del PUC: {origen.value} {nombre}"
                    cambios.append(Cambio(self.seccion, parametro, etiqueta, anterior, nuevo))
                continue
            campo = parametro.removeprefix(_PREFIJO)
            if campo not in _ETIQUETAS:
                raise invalido(parametro, "parámetro desconocido")
            nuevo_escalar = _normalizar(parametro, campo, valor)
            resultante = _con(resultante, campo, nuevo_escalar)
            anterior_escalar = _escalar(actual, campo)
            if nuevo_escalar != anterior_escalar:
                cambios.append(
                    Cambio(
                        self.seccion, parametro, _ETIQUETAS[campo], anterior_escalar, nuevo_escalar
                    )
                )
        await self._validar_facturacion(uow, resultante)
        return cambios

    async def _validar_facturacion(
        self, uow: UnidadDeTrabajo, configuracion: ConfiguracionContable
    ) -> None:
        if not configuracion.facturacion_electronica:
            return
        parametro = f"{_PREFIJO}facturacion_electronica"
        documento_id = configuracion.concepto_tributario_documento_id
        if documento_id is None:
            raise invalido(parametro, "adjunta primero el concepto tributario del contador")
        documento = await uow.documentos.por_id(configuracion.conjunto_id, documento_id)
        if documento is None:
            raise invalido(f"{_PREFIJO}concepto_tributario", "el documento no existe")
        if configuracion.porcentaje_iva is None:
            raise invalido(parametro, "indica el porcentaje de IVA")

    async def aplicar(
        self, uow: UnidadDeTrabajo, contexto: ContextoCambio, cambios: Sequence[Cambio]
    ) -> None:
        conjunto_id = contexto.conjunto.id
        configuracion = await uow.contabilidad.configuracion(conjunto_id)
        estaba_activa = configuracion.facturacion_electronica
        escalares = False
        for cambio in cambios:
            parametro = cambio.parametro
            if parametro.startswith(_MAPEO):
                origen, clave = _llave_mapeo(parametro)
                if cambio.nuevo is None:
                    await uow.contabilidad.eliminar_mapeo(conjunto_id, origen, clave)
                else:
                    await uow.contabilidad.guardar_mapeo(
                        conjunto_id, _mapeo_de(parametro, origen, clave, cambio.nuevo)
                    )
                continue
            escalares = True
            configuracion = _con(configuracion, parametro.removeprefix(_PREFIJO), cambio.nuevo)
        if not escalares:
            return
        # Se factura lo recibido desde la activación; lo anterior no se factura.
        if configuracion.facturacion_electronica and not estaba_activa:
            configuracion = replace(configuracion, facturacion_desde=self._reloj.ahora())
        elif not configuracion.facturacion_electronica:
            configuracion = replace(configuracion, facturacion_desde=None)
        await uow.contabilidad.guardar_configuracion(configuracion)

    async def instantanea(self, uow: UnidadDeTrabajo, conjunto: Conjunto) -> list[Parametro]:
        actual = await uow.contabilidad.configuracion(conjunto.id)
        parametros = [
            Parametro(f"{_PREFIJO}{campo}", etiqueta, _escalar(actual, campo))
            for campo, etiqueta in _ETIQUETAS.items()
        ]
        parametros.extend(
            Parametro(
                f"{_MAPEO}{m.origen.value}.{m.clave}",
                f"Cuenta del PUC: {m.origen.value} {m.clave}",
                _mapeo_json(m),
            )
            for m in await uow.contabilidad.mapeos(conjunto.id)
        )
        return parametros
