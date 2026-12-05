"""Sección DOMICILIOS: apps de domicilios que acepta el conjunto (README, 6.27).

Parámetros:
    domicilios.apps_aceptadas  apps registradas por la plataforma que el conjunto acepta (lista
                               de identificadores). Solo las aceptadas pueden vincular residentes
                               y anunciar domicilios.
    domicilios.margen_minutos  minutos que un domicilio sigue esperado después de la hora
                               estimada de llegada (0 a 240)

Todo cambio pasa por la aprobación del consejo, como el resto de la configuración.
"""

from collections.abc import Mapping, Sequence
from dataclasses import replace
from uuid import UUID

from app.application.configuracion.secciones import (
    ContextoCambio,
    Parametro,
    entero,
    invalido,
    uuid_de,
)
from app.domain.domicilios import ConfiguracionDomicilios
from app.domain.entidades import Cambio, Conjunto
from app.domain.enums import SeccionConfiguracion
from app.domain.puertos import Reloj, UnidadDeTrabajo

_PREFIJO = "domicilios."
_LIMITES_MARGEN = (0, 240)
_MAX_APPS = 50
_ETIQUETAS = {
    "apps_aceptadas": "Apps de domicilios aceptadas",
    "margen_minutos": "Minutos de margen después de la llegada estimada",
}


def _valor(configuracion: ConfiguracionDomicilios, campo: str) -> object:
    if campo == "apps_aceptadas":
        return sorted(str(a) for a in configuracion.apps_aceptadas)
    return configuracion.margen_minutos


async def _nuevo(
    uow: UnidadDeTrabajo,
    parametro: str,
    campo: str,
    valor: object,
    actual: ConfiguracionDomicilios,
) -> object:
    if campo == "margen_minutos":
        return entero(parametro, valor, *_LIMITES_MARGEN)
    if not isinstance(valor, list) or not all(isinstance(v, str) for v in valor):
        raise invalido(parametro, "debe ser una lista de apps")
    if len(valor) > _MAX_APPS:
        raise invalido(parametro, f"admite máximo {_MAX_APPS} apps")
    ids = {uuid_de(parametro, v) for v in valor}
    # Las que ya estaban aceptadas pueden quedarse aunque la plataforma las haya suspendido.
    nuevas = ids - set(actual.apps_aceptadas)
    if nuevas - await uow.domicilios.apps_activas(list(nuevas)):
        raise invalido(parametro, "incluye apps que no existen o están suspendidas")
    return sorted(str(i) for i in ids)


def _con(
    configuracion: ConfiguracionDomicilios, campo: str, valor: object
) -> ConfiguracionDomicilios:
    if campo == "margen_minutos":
        return replace(configuracion, margen_minutos=int(str(valor)))
    lista = valor if isinstance(valor, list) else []
    return replace(configuracion, apps_aceptadas=tuple(UUID(str(v)) for v in lista))


class SeccionDomicilios:
    seccion = SeccionConfiguracion.DOMICILIOS
    prefijo = _PREFIJO

    def __init__(self, reloj: Reloj) -> None:
        self._reloj = reloj

    async def preparar(
        self, uow: UnidadDeTrabajo, contexto: ContextoCambio, propuestas: Mapping[str, object]
    ) -> list[Cambio]:
        actual = await uow.domicilios.configuracion(contexto.conjunto.id)
        cambios: list[Cambio] = []
        for parametro, valor in propuestas.items():
            campo = parametro.removeprefix(_PREFIJO)
            if campo not in _ETIQUETAS:
                raise invalido(parametro, "parámetro desconocido")
            nuevo = await _nuevo(uow, parametro, campo, valor, actual)
            anterior = _valor(actual, campo)
            if nuevo != anterior:
                cambios.append(Cambio(self.seccion, parametro, _ETIQUETAS[campo], anterior, nuevo))
        return cambios

    async def aplicar(
        self, uow: UnidadDeTrabajo, contexto: ContextoCambio, cambios: Sequence[Cambio]
    ) -> None:
        configuracion = await uow.domicilios.configuracion(contexto.conjunto.id)
        for cambio in cambios:
            configuracion = _con(
                configuracion, cambio.parametro.removeprefix(_PREFIJO), cambio.nuevo
            )
        await uow.domicilios.guardar_configuracion(configuracion, self._reloj.ahora())

    async def instantanea(self, uow: UnidadDeTrabajo, conjunto: Conjunto) -> list[Parametro]:
        actual = await uow.domicilios.configuracion(conjunto.id)
        return [
            Parametro(f"{_PREFIJO}{campo}", etiqueta, _valor(actual, campo))
            for campo, etiqueta in _ETIQUETAS.items()
        ]
