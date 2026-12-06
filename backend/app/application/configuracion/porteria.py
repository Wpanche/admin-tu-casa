"""Sección PORTERIA: tiempos de espera, topes de las visitas, retención de datos de visitantes,
reglas de trasteo y recordatorio de la correspondencia que sigue en portería."""

import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import replace
from datetime import time

from app.application.configuracion.secciones import (
    ContextoCambio,
    Parametro,
    booleano,
    invalido,
)
from app.domain.entidades import Cambio, Conjunto
from app.domain.enums import SeccionConfiguracion
from app.domain.porteria import ConfiguracionPorteria
from app.domain.puertos import UnidadDeTrabajo

_HORA = re.compile(r"^([01][0-9]|2[0-3]):[0-5][0-9]$")
_LIMITES_ESPERA = (1, 30)
_LIMITES_RETENCION = (1, 120)
_LIMITES_RECORDATORIO = (0, 30)
# Los mismos rangos que exige la base (migración 0023).
_LIMITES_DURACION_VISITA = (1, 720)
_LIMITES_ANTELACION_VISITA = (1, 365)
_DIAS_SEMANA = frozenset(range(1, 8))


def _entero(parametro: str, valor: object, limites: tuple[int, int]) -> int:
    minimo, maximo = limites
    if isinstance(valor, bool) or not isinstance(valor, int):
        raise invalido(parametro, "debe ser un número entero")
    if not minimo <= valor <= maximo:
        raise invalido(parametro, f"debe estar entre {minimo} y {maximo}")
    return valor


def _dias(parametro: str, valor: object) -> list[int]:
    if not isinstance(valor, list) or any(
        isinstance(d, bool) or not isinstance(d, int) or d not in _DIAS_SEMANA for d in valor
    ):
        raise invalido(parametro, "debe ser una lista de días de 1 (lunes) a 7 (domingo)")
    return sorted(set(valor))


def _hora(parametro: str, valor: object) -> str | None:
    if valor is None or valor == "":
        return None
    if not isinstance(valor, str) or not _HORA.match(valor):
        raise invalido(parametro, "debe ser una hora HH:MM")
    return valor


def _a_hora(valor: object) -> time | None:
    return time.fromisoformat(str(valor)) if valor is not None else None


def _de_hora(valor: time | None) -> str | None:
    return valor.strftime("%H:%M") if valor is not None else None


# campo → (etiqueta, validador, lector del valor vigente en formato JSON, escritor)
_Escritor = Callable[[ConfiguracionPorteria, object], ConfiguracionPorteria]
_CAMPOS: dict[
    str,
    tuple[
        str,
        Callable[[str, object], object],
        Callable[[ConfiguracionPorteria], object],
        _Escritor,
    ],
] = {
    "minutos_espera_aprobacion": (
        "Minutos de espera de la aprobación del residente",
        lambda p, v: _entero(p, v, _LIMITES_ESPERA),
        lambda c: c.minutos_espera_aprobacion,
        lambda c, v: replace(c, minutos_espera_aprobacion=int(str(v))),
    ),
    "meses_retencion_visitantes": (
        "Meses de retención de los datos de visitantes",
        lambda p, v: _entero(p, v, _LIMITES_RETENCION),
        lambda c: c.meses_retencion_visitantes,
        lambda c, v: replace(c, meses_retencion_visitantes=int(str(v))),
    ),
    "trasteo_requiere_aprobacion": (
        "Los trasteos requieren aprobación de la administración",
        booleano,
        lambda c: c.trasteo_requiere_aprobacion,
        lambda c, v: replace(c, trasteo_requiere_aprobacion=bool(v)),
    ),
    "trasteo_dias": (
        "Días permitidos para trasteos",
        _dias,
        lambda c: list(c.trasteo_dias),
        lambda c, v: replace(c, trasteo_dias=tuple(v) if isinstance(v, list) else ()),
    ),
    "trasteo_hora_inicio": (
        "Hora de inicio de los trasteos",
        _hora,
        lambda c: _de_hora(c.trasteo_hora_inicio),
        lambda c, v: replace(c, trasteo_hora_inicio=_a_hora(v)),
    ),
    "trasteo_hora_fin": (
        "Hora de fin de los trasteos",
        _hora,
        lambda c: _de_hora(c.trasteo_hora_fin),
        lambda c, v: replace(c, trasteo_hora_fin=_a_hora(v)),
    ),
    "guarda_puede_exonerar": (
        "El guarda puede exonerar cobros de parqueadero",
        booleano,
        lambda c: c.guarda_puede_exonerar,
        lambda c, v: replace(c, guarda_puede_exonerar=bool(v)),
    ),
    "dias_recordatorio_correspondencia": (
        "Días en portería antes de recordar la correspondencia al residente (0 = no recordar)",
        lambda p, v: _entero(p, v, _LIMITES_RECORDATORIO),
        lambda c: c.dias_recordatorio_correspondencia,
        lambda c, v: replace(c, dias_recordatorio_correspondencia=int(str(v))),
    ),
    "horas_max_duracion_visita": (
        "Horas máximas que dura una visita registrada por el residente",
        lambda p, v: _entero(p, v, _LIMITES_DURACION_VISITA),
        lambda c: c.horas_max_duracion_visita,
        lambda c, v: replace(c, horas_max_duracion_visita=int(str(v))),
    ),
    "dias_max_antelacion_visita": (
        "Días máximos de antelación para registrar una visita",
        lambda p, v: _entero(p, v, _LIMITES_ANTELACION_VISITA),
        lambda c: c.dias_max_antelacion_visita,
        lambda c, v: replace(c, dias_max_antelacion_visita=int(str(v))),
    ),
}


def _validar_horario(configuracion: ConfiguracionPorteria) -> None:
    inicio, fin = configuracion.trasteo_hora_inicio, configuracion.trasteo_hora_fin
    if (inicio is None) != (fin is None):
        raise invalido("porteria.trasteo_hora_inicio", "define la hora de inicio y la de fin")
    if inicio is not None and fin is not None and fin <= inicio:
        raise invalido("porteria.trasteo_hora_fin", "debe ser posterior a la hora de inicio")


def _con_cambios(
    configuracion: ConfiguracionPorteria, prefijo: str, cambios: Sequence[Cambio]
) -> ConfiguracionPorteria:
    for cambio in cambios:
        _, _, _, escribir = _CAMPOS[cambio.parametro.removeprefix(prefijo)]
        configuracion = escribir(configuracion, cambio.nuevo)
    return configuracion


class SeccionPorteria:
    seccion = SeccionConfiguracion.PORTERIA
    prefijo = "porteria."

    async def preparar(
        self, uow: UnidadDeTrabajo, contexto: ContextoCambio, propuestas: Mapping[str, object]
    ) -> list[Cambio]:
        actual = await uow.configuracion_porteria.obtener(contexto.conjunto.id)
        cambios: list[Cambio] = []
        for parametro, valor in propuestas.items():
            campo = parametro.removeprefix(self.prefijo)
            if campo not in _CAMPOS:
                raise invalido(parametro, "parámetro desconocido")
            etiqueta, validar, leer, _ = _CAMPOS[campo]
            nuevo = validar(parametro, valor)
            anterior = leer(actual)
            if nuevo != anterior:
                cambios.append(Cambio(self.seccion, parametro, etiqueta, anterior, nuevo))
        _validar_horario(_con_cambios(actual, self.prefijo, cambios))
        return cambios

    async def aplicar(
        self, uow: UnidadDeTrabajo, contexto: ContextoCambio, cambios: Sequence[Cambio]
    ) -> None:
        actual = await uow.configuracion_porteria.obtener(contexto.conjunto.id)
        nueva = _con_cambios(actual, self.prefijo, cambios)
        _validar_horario(nueva)
        await uow.configuracion_porteria.guardar(nueva)

    async def instantanea(self, uow: UnidadDeTrabajo, conjunto: Conjunto) -> list[Parametro]:
        actual = await uow.configuracion_porteria.obtener(conjunto.id)
        return [
            Parametro(f"{self.prefijo}{campo}", etiqueta, leer(actual))
            for campo, (etiqueta, _, leer, _) in _CAMPOS.items()
        ]
