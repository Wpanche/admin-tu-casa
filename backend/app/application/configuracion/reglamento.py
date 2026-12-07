"""Sección REGLAMENTO: lo que el reglamento de propiedad horizontal fija para las asambleas.

Parámetros:
    reglamento.minutos_tolerancia_quorum  espera después de la hora convocada antes de
                                          declarar la asamblea sin quórum (0 a 120)
    reglamento.sistema_votacion           sistema con que arranca cada convocatoria
                                          (COEFICIENTE o UNIDAD)
    reglamento.max_poderes                poderes por apoderado con que arranca cada
                                          convocatoria (1 a 100; ``null``: sin límite)
    reglamento.anios_retencion_poderes    años que se conservan las copias escaneadas de los
                                          poderes desde la fecha de la asamblea (1 a 20)

Los cuatro valores se copian a la asamblea al convocarla (el sistema de votación y el límite
de poderes la administración los puede ajustar en cada una; la segunda convocatoria los copia
de la primera): cambiar el reglamento no cambia las asambleas ya convocadas. Los valores por
defecto los pone la migración 0033. Todo cambio pasa por la aprobación del consejo, como el
resto de la configuración.
"""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import replace

from app.application.configuracion.secciones import (
    ContextoCambio,
    Parametro,
    entero,
    invalido,
    opcion,
)
from app.domain.asambleas import ReglamentoAsambleas
from app.domain.entidades import Cambio, Conjunto
from app.domain.enums import SeccionConfiguracion, SistemaVotacion
from app.domain.puertos import UnidadDeTrabajo

_PREFIJO = "reglamento."
# Los mismos rangos que exige la base (migración 0033).
_LIMITES_TOLERANCIA = (0, 120)
_LIMITES_PODERES = (1, 100)
_LIMITES_RETENCION = (1, 20)


def _max_poderes(parametro: str, valor: object) -> int | None:
    if valor is None or valor == "":
        return None
    return entero(parametro, valor, *_LIMITES_PODERES)


_Escritor = Callable[[ReglamentoAsambleas, object], ReglamentoAsambleas]
# campo → (etiqueta, validador, lector del valor vigente en formato JSON, escritor)
_CAMPOS: dict[
    str,
    tuple[
        str,
        Callable[[str, object], object],
        Callable[[ReglamentoAsambleas], object],
        _Escritor,
    ],
] = {
    "minutos_tolerancia_quorum": (
        "Minutos de espera después de la hora convocada antes de declarar sin quórum",
        lambda p, v: entero(p, v, *_LIMITES_TOLERANCIA),
        lambda r: r.minutos_tolerancia_quorum,
        lambda r, v: replace(r, minutos_tolerancia_quorum=int(str(v))),
    ),
    "sistema_votacion": (
        "Sistema de votación por defecto",
        lambda p, v: str(opcion(p, v, SistemaVotacion)),
        lambda r: str(r.sistema_votacion),
        lambda r, v: replace(r, sistema_votacion=SistemaVotacion(str(v))),
    ),
    "max_poderes": (
        "Poderes por apoderado por defecto (vacío: sin límite)",
        _max_poderes,
        lambda r: r.max_poderes,
        lambda r, v: replace(r, max_poderes=None if v is None else int(str(v))),
    ),
    "anios_retencion_poderes": (
        "Años de retención de los poderes escaneados",
        lambda p, v: entero(p, v, *_LIMITES_RETENCION),
        lambda r: r.anios_retencion_poderes,
        lambda r, v: replace(r, anios_retencion_poderes=int(str(v))),
    ),
}


class SeccionReglamento:
    seccion = SeccionConfiguracion.REGLAMENTO
    prefijo = _PREFIJO

    async def preparar(
        self, uow: UnidadDeTrabajo, contexto: ContextoCambio, propuestas: Mapping[str, object]
    ) -> list[Cambio]:
        actual = await uow.asambleas.reglamento(contexto.conjunto.id)
        cambios: list[Cambio] = []
        for parametro, valor in propuestas.items():
            campo = parametro.removeprefix(_PREFIJO)
            if campo not in _CAMPOS:
                raise invalido(parametro, "parámetro desconocido")
            etiqueta, validar, leer, _ = _CAMPOS[campo]
            nuevo = validar(parametro, valor)
            anterior = leer(actual)
            if nuevo != anterior:
                cambios.append(Cambio(self.seccion, parametro, etiqueta, anterior, nuevo))
        return cambios

    async def aplicar(
        self, uow: UnidadDeTrabajo, contexto: ContextoCambio, cambios: Sequence[Cambio]
    ) -> None:
        reglamento = await uow.asambleas.reglamento(contexto.conjunto.id)
        for cambio in cambios:
            _, _, _, escribir = _CAMPOS[cambio.parametro.removeprefix(_PREFIJO)]
            reglamento = escribir(reglamento, cambio.nuevo)
        await uow.asambleas.guardar_reglamento(reglamento)

    async def instantanea(self, uow: UnidadDeTrabajo, conjunto: Conjunto) -> list[Parametro]:
        actual = await uow.asambleas.reglamento(conjunto.id)
        return [
            Parametro(f"{_PREFIJO}{campo}", etiqueta, leer(actual))
            for campo, (etiqueta, _, leer, _) in _CAMPOS.items()
        ]
