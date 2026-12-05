"""Sección COMERCIO: comercio vecinal del conjunto (README, 6.26).

Parámetros:
    comercio.emprendimientos_habilitados  (sí/no) muestra la sección de emprendimientos. El
                                          reglamento puede limitar el comercio en las viviendas,
                                          por eso empieza apagada y la enciende el consejo.
    comercio.reportes_para_pausar         reportes abiertos de usuarios distintos que pausan una
                                          publicación en el conjunto (1 a 20)
    comercio.tiendas_habilitadas          (sí/no) muestra la publicidad de tiendas cercanas.
                                          Encendida por defecto; apagada, ninguna tienda
                                          aparece en el conjunto
    comercio.tiendas_bloqueadas           tiendas cercanas que el conjunto no quiere mostrar
                                          (lista de identificadores; el motivo va en la solicitud)

Todo cambio pasa por la aprobación del consejo, como el resto de la configuración.
"""

from collections.abc import Mapping, Sequence
from dataclasses import replace
from uuid import UUID

from app.application.configuracion.secciones import (
    ContextoCambio,
    Parametro,
    booleano,
    entero,
    invalido,
    uuid_de,
)
from app.domain.comercio import ConfiguracionComercio
from app.domain.entidades import Cambio, Conjunto
from app.domain.enums import SeccionConfiguracion
from app.domain.puertos import Reloj, UnidadDeTrabajo

_PREFIJO = "comercio."
_LIMITES_REPORTES = (1, 20)
_MAX_BLOQUEOS = 500
_BOOLEANOS = frozenset({"emprendimientos_habilitados", "tiendas_habilitadas"})
_ETIQUETAS = {
    "emprendimientos_habilitados": "Mostrar la sección de emprendimientos",
    "reportes_para_pausar": "Reportes que pausan una publicación",
    "tiendas_habilitadas": "Mostrar la publicidad de tiendas cercanas",
    "tiendas_bloqueadas": "Tiendas cercanas bloqueadas en el conjunto",
}


def _valor(configuracion: ConfiguracionComercio, campo: str) -> object:
    if campo == "tiendas_bloqueadas":
        return sorted(str(t) for t in configuracion.tiendas_bloqueadas)
    valor: object = getattr(configuracion, campo)
    return valor


async def _nuevo(uow: UnidadDeTrabajo, parametro: str, campo: str, valor: object) -> object:
    if campo in _BOOLEANOS:
        return booleano(parametro, valor)
    if campo == "reportes_para_pausar":
        return entero(parametro, valor, *_LIMITES_REPORTES)
    if not isinstance(valor, list) or not all(isinstance(v, str) for v in valor):
        raise invalido(parametro, "debe ser una lista de tiendas")
    if len(valor) > _MAX_BLOQUEOS:
        raise invalido(parametro, f"admite máximo {_MAX_BLOQUEOS} tiendas")
    ids = {uuid_de(parametro, v) for v in valor}
    if ids - await uow.comercio.tiendas_existentes(list(ids)):
        raise invalido(parametro, "incluye tiendas que no existen")
    return sorted(str(i) for i in ids)


def _con(configuracion: ConfiguracionComercio, campo: str, valor: object) -> ConfiguracionComercio:
    if campo == "emprendimientos_habilitados":
        return replace(configuracion, emprendimientos_habilitados=bool(valor))
    if campo == "tiendas_habilitadas":
        return replace(configuracion, tiendas_habilitadas=bool(valor))
    if campo == "reportes_para_pausar":
        return replace(configuracion, reportes_para_pausar=int(str(valor)))
    lista = valor if isinstance(valor, list) else []
    return replace(configuracion, tiendas_bloqueadas=tuple(UUID(str(v)) for v in lista))


class SeccionComercio:
    seccion = SeccionConfiguracion.COMERCIO
    prefijo = _PREFIJO

    def __init__(self, reloj: Reloj) -> None:
        self._reloj = reloj

    async def preparar(
        self, uow: UnidadDeTrabajo, contexto: ContextoCambio, propuestas: Mapping[str, object]
    ) -> list[Cambio]:
        actual = await uow.comercio.configuracion(contexto.conjunto.id)
        cambios: list[Cambio] = []
        for parametro, valor in propuestas.items():
            campo = parametro.removeprefix(_PREFIJO)
            if campo not in _ETIQUETAS:
                raise invalido(parametro, "parámetro desconocido")
            nuevo = await _nuevo(uow, parametro, campo, valor)
            anterior = _valor(actual, campo)
            if nuevo != anterior:
                cambios.append(Cambio(self.seccion, parametro, _ETIQUETAS[campo], anterior, nuevo))
        return cambios

    async def aplicar(
        self, uow: UnidadDeTrabajo, contexto: ContextoCambio, cambios: Sequence[Cambio]
    ) -> None:
        configuracion = await uow.comercio.configuracion(contexto.conjunto.id)
        for cambio in cambios:
            configuracion = _con(
                configuracion, cambio.parametro.removeprefix(_PREFIJO), cambio.nuevo
            )
        await uow.comercio.guardar_configuracion(configuracion, self._reloj.ahora())

    async def instantanea(self, uow: UnidadDeTrabajo, conjunto: Conjunto) -> list[Parametro]:
        actual = await uow.comercio.configuracion(conjunto.id)
        return [
            Parametro(f"{_PREFIJO}{campo}", etiqueta, _valor(actual, campo))
            for campo, etiqueta in _ETIQUETAS.items()
        ]
