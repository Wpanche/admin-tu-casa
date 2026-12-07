"""Sección RETENCION: plazos de retención de datos que decide el conjunto.

Parámetros:
    retencion.dias_emprendimientos_cerrados  días que un emprendimiento rechazado o retirado
                                             conserva sus canales de contacto (WhatsApp,
                                             teléfono, sitio web) y sus fotos; después se
                                             borran y quedan el nombre, la categoría, el estado
                                             y el motivo (1 a 3650)

El valor por defecto lo pone la migración 0036 y la tarea periódica lee el vigente en cada
corrida. Todo cambio pasa por la aprobación del consejo, como el resto de la configuración.
Los plazos que fija tuCasa para todos los conjuntos están en ``/plataforma/retencion``.
"""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import replace

from app.application.configuracion.secciones import (
    ContextoCambio,
    Parametro,
    entero,
    invalido,
)
from app.domain.entidades import Cambio, Conjunto
from app.domain.enums import SeccionConfiguracion
from app.domain.puertos import UnidadDeTrabajo
from app.domain.retencion import MAX_DIAS_RETENCION, MIN_DIAS_RETENCION, RetencionConjunto

_PREFIJO = "retencion."

_Escritor = Callable[[RetencionConjunto, object], RetencionConjunto]
# campo → (etiqueta, lector del valor vigente, escritor)
_CAMPOS: dict[str, tuple[str, Callable[[RetencionConjunto], object], _Escritor]] = {
    "dias_emprendimientos_cerrados": (
        "Días para anonimizar emprendimientos cerrados",
        lambda r: r.dias_emprendimientos_cerrados,
        lambda r, v: replace(r, dias_emprendimientos_cerrados=int(str(v))),
    ),
}


class SeccionRetencion:
    seccion = SeccionConfiguracion.RETENCION
    prefijo = _PREFIJO

    async def preparar(
        self, uow: UnidadDeTrabajo, contexto: ContextoCambio, propuestas: Mapping[str, object]
    ) -> list[Cambio]:
        actual = await uow.retencion.configuracion(contexto.conjunto.id)
        cambios: list[Cambio] = []
        for parametro, valor in propuestas.items():
            campo = parametro.removeprefix(_PREFIJO)
            if campo not in _CAMPOS:
                raise invalido(parametro, "parámetro desconocido")
            etiqueta, leer, _ = _CAMPOS[campo]
            nuevo = entero(parametro, valor, MIN_DIAS_RETENCION, MAX_DIAS_RETENCION)
            anterior = leer(actual)
            if nuevo != anterior:
                cambios.append(Cambio(self.seccion, parametro, etiqueta, anterior, nuevo))
        return cambios

    async def aplicar(
        self, uow: UnidadDeTrabajo, contexto: ContextoCambio, cambios: Sequence[Cambio]
    ) -> None:
        configuracion = await uow.retencion.configuracion(contexto.conjunto.id)
        for cambio in cambios:
            _, _, escribir = _CAMPOS[cambio.parametro.removeprefix(_PREFIJO)]
            configuracion = escribir(configuracion, cambio.nuevo)
        await uow.retencion.guardar_configuracion(configuracion)

    async def instantanea(self, uow: UnidadDeTrabajo, conjunto: Conjunto) -> list[Parametro]:
        actual = await uow.retencion.configuracion(conjunto.id)
        return [
            Parametro(f"{_PREFIJO}{campo}", etiqueta, leer(actual))
            for campo, (etiqueta, leer, _) in _CAMPOS.items()
        ]
