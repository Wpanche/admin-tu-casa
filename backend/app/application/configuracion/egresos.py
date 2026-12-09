"""Sección EGRESOS: reglas de aprobación del consejo y categorías de gasto con presupuesto.

Parámetros:
    egresos.umbral_unanimidad           valor (con lo pagado al mismo proveedor en 30 días)
                                        por encima del cual aprueban todos los consejeros
    egresos.dias_recordatorio           días entre recordatorios a quien no ha votado
    egresos.permite_urgentes            si la administración puede pagar antes de aprobar
    egresos.tope_urgente                valor máximo de un pago urgente
    egresos.dias_aviso_vencimiento      días antes del vencimiento de un documento radicado
                                        en que se avisa a la administración (0 = no avisar)
    egresos.licitacion_min_propuestas   propuestas que debe recibir una licitación
    egresos.umbral_licitacion           valor desde el que adjudicar con menos propuestas que
                                        el mínimo exige una justificación votada por el consejo
    egresos.categoria.<id>              {nombre, activa, presupuestos: {"<año>": valor}}
    egresos.categoria.nueva.<clave>     los mismos campos (la categoría nace activa)

Todo cambio pasa por la aprobación del consejo, porque estas reglas vigilan a la propia
administración.
"""

import re
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import replace
from uuid import UUID

from app.application.configuracion.secciones import (
    ContextoCambio,
    Parametro,
    booleano,
    entero,
    invalido,
    objeto,
    texto,
    uuid_de,
)
from app.domain.entidades import Cambio, Conjunto
from app.domain.enums import SeccionConfiguracion
from app.domain.puertos import UnidadDeTrabajo
from app.domain.transparencia import CategoriaEgreso, ConfiguracionEgresos, DatosCategoriaEgreso

_PREFIJO = "egresos."
_CATEGORIA = "egresos.categoria."
_CATEGORIA_NUEVA = "egresos.categoria.nueva."
_CLAVE = re.compile(r"^[a-z0-9-]{1,40}$")
_ANIO = re.compile(r"^(20[0-9]{2}|2100)$")
_CAMPOS_CATEGORIA = frozenset({"nombre", "activa", "presupuestos"})
_MAX_VALOR = 10**13
_ESCALARES = {
    "umbral_unanimidad": "Valor desde el que se exige unanimidad del consejo",
    "dias_recordatorio": "Días entre recordatorios de votación",
    "permite_urgentes": "Permitir pagos urgentes con ratificación posterior",
    "tope_urgente": "Valor máximo de un pago urgente",
    "dias_aviso_vencimiento": (
        "Días antes del vencimiento de una factura radicada para avisar (0 = no avisar)"
    ),
    "licitacion_min_propuestas": "Propuestas mínimas de una licitación",
    "umbral_licitacion": (
        "Valor desde el que adjudicar con menos propuestas que el mínimo exige justificación"
    ),
}


def categoria_json(datos: DatosCategoriaEgreso) -> dict[str, object]:
    return {
        "nombre": datos.nombre,
        "activa": datos.activa,
        "presupuestos": {str(anio): valor for anio, valor in sorted(datos.presupuestos.items())},
    }


def categoria_de(parametro: str, valor: object) -> DatosCategoriaEgreso:
    campos = objeto(parametro, valor, _CAMPOS_CATEGORIA)
    crudos = campos.get("presupuestos", {})
    if not isinstance(crudos, dict):
        raise invalido(f"{parametro}.presupuestos", "debe ser un objeto {año: valor}")
    presupuestos: dict[int, int] = {}
    for anio, monto in crudos.items():
        if not isinstance(anio, str) or not _ANIO.match(anio):
            raise invalido(f"{parametro}.presupuestos", f"año inválido: {anio}")
        presupuestos[int(anio)] = entero(f"{parametro}.presupuestos.{anio}", monto, 0, _MAX_VALOR)
    return DatosCategoriaEgreso(
        nombre=texto(f"{parametro}.nombre", campos.get("nombre"), obligatorio=True, maximo=100)
        or "",
        activa=booleano(f"{parametro}.activa", campos.get("activa", True)),
        presupuestos=presupuestos,
    )


def _escalar(configuracion: ConfiguracionEgresos, campo: str) -> object:
    valor: object = getattr(configuracion, campo)
    return valor


def _escalar_de(parametro: str, campo: str, valor: object) -> object:
    if campo == "permite_urgentes":
        return booleano(parametro, valor)
    if campo == "dias_recordatorio":
        return entero(parametro, valor, 1, 30)
    if campo == "dias_aviso_vencimiento":
        return entero(parametro, valor, 0, 30)
    if campo == "licitacion_min_propuestas":
        return entero(parametro, valor, 1, 10)
    # Igual que los CHECK de la tabla: un umbral o tope de 0 no tiene sentido.
    return entero(parametro, valor, 1, _MAX_VALOR)


_ENTEROS: dict[str, Callable[[ConfiguracionEgresos, int], ConfiguracionEgresos]] = {
    "umbral_unanimidad": lambda c, n: replace(c, umbral_unanimidad=n),
    "dias_recordatorio": lambda c, n: replace(c, dias_recordatorio=n),
    "tope_urgente": lambda c, n: replace(c, tope_urgente=n),
    "dias_aviso_vencimiento": lambda c, n: replace(c, dias_aviso_vencimiento=n),
    "licitacion_min_propuestas": lambda c, n: replace(c, licitacion_min_propuestas=n),
    "umbral_licitacion": lambda c, n: replace(c, umbral_licitacion=n),
}


def _con(configuracion: ConfiguracionEgresos, campo: str, valor: object) -> ConfiguracionEgresos:
    parametro = f"{_PREFIJO}{campo}"
    if campo == "permite_urgentes":
        return replace(configuracion, permite_urgentes=booleano(parametro, valor))
    if campo not in _ENTEROS:
        raise invalido(parametro, "parámetro desconocido")
    return _ENTEROS[campo](configuracion, int(str(_escalar_de(parametro, campo, valor))))


class SeccionEgresos:
    seccion = SeccionConfiguracion.EGRESOS
    prefijo = _PREFIJO

    async def preparar(
        self, uow: UnidadDeTrabajo, contexto: ContextoCambio, propuestas: Mapping[str, object]
    ) -> list[Cambio]:
        conjunto_id = contexto.conjunto.id
        actual = await uow.egresos.configuracion(conjunto_id)
        categorias = {c.id: c for c in await uow.egresos.categorias(conjunto_id)}
        cambios: list[Cambio] = []
        for parametro, valor in propuestas.items():
            if parametro.startswith(_CATEGORIA):
                cambio = self._cambio_categoria(parametro, valor, categorias)
            else:
                campo = parametro.removeprefix(_PREFIJO)
                if campo not in _ESCALARES:
                    raise invalido(parametro, "parámetro desconocido")
                nuevo = _escalar_de(parametro, campo, valor)
                anterior = _escalar(actual, campo)
                cambio = (
                    Cambio(self.seccion, parametro, _ESCALARES[campo], anterior, nuevo)
                    if nuevo != anterior
                    else None
                )
            if cambio is not None:
                cambios.append(cambio)
        _validar_nombres(categorias.values(), cambios)
        return cambios

    def _cambio_categoria(
        self, parametro: str, valor: object, categorias: Mapping[UUID, CategoriaEgreso]
    ) -> Cambio | None:
        if parametro.startswith(_CATEGORIA_NUEVA):
            if not _CLAVE.match(parametro.removeprefix(_CATEGORIA_NUEVA)):
                raise invalido(parametro, "clave inválida (minúsculas, números y guiones)")
            datos = categoria_de(parametro, valor)
            if not datos.activa:
                raise invalido(parametro, "una categoría nueva debe estar activa")
            return Cambio(
                self.seccion,
                parametro,
                f"Nueva categoría de egreso: {datos.nombre}",
                None,
                categoria_json(datos),
            )
        categoria = categorias.get(uuid_de(parametro, parametro.removeprefix(_CATEGORIA)))
        if categoria is None:
            raise invalido(parametro, "la categoría no existe")
        datos = categoria_de(parametro, valor)
        if categoria_json(datos) == categoria_json(categoria.datos):
            return None
        return Cambio(
            self.seccion,
            parametro,
            f"Categoría de egreso: {categoria.datos.nombre}",
            categoria_json(categoria.datos),
            categoria_json(datos),
        )

    async def aplicar(
        self, uow: UnidadDeTrabajo, contexto: ContextoCambio, cambios: Sequence[Cambio]
    ) -> None:
        conjunto_id = contexto.conjunto.id
        configuracion = await uow.egresos.configuracion(conjunto_id)
        escalares = False
        for cambio in cambios:
            parametro = cambio.parametro
            if parametro.startswith(_CATEGORIA_NUEVA):
                await uow.egresos.crear_categoria(
                    conjunto_id, categoria_de(parametro, cambio.nuevo)
                )
            elif parametro.startswith(_CATEGORIA):
                await uow.egresos.actualizar_categoria(
                    conjunto_id,
                    UUID(parametro.removeprefix(_CATEGORIA)),
                    categoria_de(parametro, cambio.nuevo),
                )
            else:
                escalares = True
                campo = parametro.removeprefix(_PREFIJO)
                configuracion = _con(configuracion, campo, cambio.nuevo)
        if escalares:
            await uow.egresos.guardar_configuracion(configuracion)

    async def instantanea(self, uow: UnidadDeTrabajo, conjunto: Conjunto) -> list[Parametro]:
        actual = await uow.egresos.configuracion(conjunto.id)
        parametros = [
            Parametro(f"{_PREFIJO}{campo}", etiqueta, _escalar(actual, campo))
            for campo, etiqueta in _ESCALARES.items()
        ]
        parametros.extend(
            Parametro(
                f"{_CATEGORIA}{c.id}",
                f"Categoría de egreso: {c.datos.nombre}",
                categoria_json(c.datos),
            )
            for c in await uow.egresos.categorias(conjunto.id)
        )
        return parametros


def _validar_nombres(categorias: Iterable[CategoriaEgreso], cambios: Sequence[Cambio]) -> None:
    actuales = {f"{_CATEGORIA}{c.id}": c.datos for c in categorias}
    for cambio in cambios:
        if cambio.parametro.startswith(_CATEGORIA):
            actuales[cambio.parametro] = categoria_de(cambio.parametro, cambio.nuevo)
    nombres: set[str] = set()
    for parametro, datos in actuales.items():
        if not datos.activa:
            continue
        clave = datos.nombre.casefold()
        if clave in nombres:
            raise invalido(parametro, f"ya existe una categoría activa llamada {datos.nombre}")
        nombres.add(clave)
