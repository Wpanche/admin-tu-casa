"""Sección AUDITORIA: propietarios auditores, hallazgos y umbrales de las alertas de control.

Parámetros (todos enteros salvo los indicados):
    auditoria.auditores_por_mes         auditores que se sortean por mes (1 a 5)
    auditoria.dias_aceptar              días para aceptar el turno sorteado
    auditoria.dias_cierre               días después del mes para presentar el informe
    auditoria.dias_respuesta_hallazgo   días de la administración para responder un hallazgo
    auditoria.excluir_en_mora           (sí/no) excluir del sorteo a quien esté en mora
    auditoria.umbral_exoneracion        exoneración de parqueadero que alerta (vacío: ninguna)
    auditoria.dias_respaldo_pagos       días sin movimiento bancario tras los que un pago
                                        aprobado (Bre-B o comprobante) genera alerta
    auditoria.dias_ligar_debitos        días para ligar un débito a su egreso antes de alertar
    auditoria.horas_compromiso_sorteo   horas entre la publicación del compromiso (hash) del
                                        sorteo de auditores y su ejecución

Todo cambio pasa por la aprobación del consejo, porque estas reglas vigilan a la administración.
"""

from collections.abc import Mapping, Sequence
from dataclasses import replace

from app.application.configuracion.secciones import (
    ContextoCambio,
    Parametro,
    booleano,
    entero,
    invalido,
)
from app.domain.entidades import Cambio, Conjunto
from app.domain.enums import SeccionConfiguracion
from app.domain.puertos import UnidadDeTrabajo
from app.domain.transparencia import ConfiguracionAuditoria

_PREFIJO = "auditoria."
_MAX_VALOR = 10**12
# campo → (etiqueta, mínimo, máximo); los rangos son los de la base de datos.
_ENTEROS: dict[str, tuple[str, int, int]] = {
    "auditores_por_mes": ("Auditores sorteados por mes", 1, 5),
    "dias_aceptar": ("Días para aceptar el turno de auditoría", 1, 10),
    "dias_cierre": ("Días para presentar el informe de cierre", 1, 60),
    "dias_respuesta_hallazgo": ("Días para responder un hallazgo", 1, 60),
    "dias_respaldo_pagos": ("Días para que un pago aprobado tenga respaldo bancario", 1, 90),
    "dias_ligar_debitos": ("Días para ligar un débito bancario a su egreso", 1, 60),
    "horas_compromiso_sorteo": ("Horas entre el compromiso y el sorteo de auditores", 1, 168),
}
_ETIQUETAS = {
    **{campo: datos[0] for campo, datos in _ENTEROS.items()},
    "excluir_en_mora": "Excluir del sorteo a propietarios en mora",
    "umbral_exoneracion": "Exoneración de parqueadero que genera alerta",
}


def _valor(configuracion: ConfiguracionAuditoria, campo: str) -> object:
    valor: object = getattr(configuracion, campo)
    return valor


def _nuevo(parametro: str, campo: str, valor: object) -> object:
    if campo == "excluir_en_mora":
        return booleano(parametro, valor)
    if campo == "umbral_exoneracion":
        return None if valor is None else entero(parametro, valor, 1, _MAX_VALOR)
    _, minimo, maximo = _ENTEROS[campo]
    return entero(parametro, valor, minimo, maximo)


def _con(  # noqa: PLR0911 - un caso por campo, con tipos explícitos
    configuracion: ConfiguracionAuditoria, campo: str, valor: object
) -> ConfiguracionAuditoria:
    parametro = f"{_PREFIJO}{campo}"
    nuevo = _nuevo(parametro, campo, valor)
    if campo == "excluir_en_mora":
        return replace(configuracion, excluir_en_mora=bool(nuevo))
    if campo == "umbral_exoneracion":
        return replace(configuracion, umbral_exoneracion=None if nuevo is None else int(str(nuevo)))
    numero = int(str(nuevo))
    match campo:
        case "auditores_por_mes":
            return replace(configuracion, auditores_por_mes=numero)
        case "dias_aceptar":
            return replace(configuracion, dias_aceptar=numero)
        case "dias_cierre":
            return replace(configuracion, dias_cierre=numero)
        case "dias_respuesta_hallazgo":
            return replace(configuracion, dias_respuesta_hallazgo=numero)
        case "dias_respaldo_pagos":
            return replace(configuracion, dias_respaldo_pagos=numero)
        case "horas_compromiso_sorteo":
            return replace(configuracion, horas_compromiso_sorteo=numero)
        case _:
            return replace(configuracion, dias_ligar_debitos=numero)


class SeccionAuditoria:
    seccion = SeccionConfiguracion.AUDITORIA
    prefijo = _PREFIJO

    async def preparar(
        self, uow: UnidadDeTrabajo, contexto: ContextoCambio, propuestas: Mapping[str, object]
    ) -> list[Cambio]:
        actual = await uow.auditores.configuracion(contexto.conjunto.id)
        cambios: list[Cambio] = []
        for parametro, valor in propuestas.items():
            campo = parametro.removeprefix(_PREFIJO)
            if campo not in _ETIQUETAS:
                raise invalido(parametro, "parámetro desconocido")
            nuevo = _nuevo(parametro, campo, valor)
            anterior = _valor(actual, campo)
            if nuevo != anterior:
                cambios.append(Cambio(self.seccion, parametro, _ETIQUETAS[campo], anterior, nuevo))
        return cambios

    async def aplicar(
        self, uow: UnidadDeTrabajo, contexto: ContextoCambio, cambios: Sequence[Cambio]
    ) -> None:
        configuracion = await uow.auditores.configuracion(contexto.conjunto.id)
        for cambio in cambios:
            configuracion = _con(
                configuracion, cambio.parametro.removeprefix(_PREFIJO), cambio.nuevo
            )
        await uow.auditores.guardar_configuracion(configuracion)

    async def instantanea(self, uow: UnidadDeTrabajo, conjunto: Conjunto) -> list[Parametro]:
        actual = await uow.auditores.configuracion(conjunto.id)
        return [
            Parametro(f"{_PREFIJO}{campo}", etiqueta, _valor(actual, campo))
            for campo, etiqueta in _ETIQUETAS.items()
        ]
